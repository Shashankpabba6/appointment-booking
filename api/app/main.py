"""Booking API.

Flow for patients:  list providers -> GET slots -> POST hold (5 min) -> POST confirm -> manage link
Flow for integrations: POST /api/bookings with an Idempotency-Key (hold + confirm in one call)
"""
from __future__ import annotations

import os
import secrets
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr, Field, field_validator

from .db import make_pool
from .seed import seed
from .slots import Interval, Rule, available_slots

HOLD_MINUTES = int(os.getenv("HOLD_MINUTES", "5"))
MAX_DAYS_AHEAD = 60
ADMIN_KEY = os.getenv("ADMIN_KEY", "dev-admin-key")


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.pool = make_pool()
    if os.getenv("SEED_DEMO", "true") == "true":
        seed(app.state.pool)
    yield
    app.state.pool.close()


app = FastAPI(title="Clinic booking API", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("CORS_ORIGINS", "*").split(","),
                   allow_methods=["*"], allow_headers=["*"])


def conn(request: Request):
    with request.app.state.pool.connection() as c:
        yield c


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


# ---------- schemas ------------------------------------------------------------------------------
class HoldIn(BaseModel):
    service_id: int
    starts_at: datetime

    @field_validator("starts_at")
    @classmethod
    def aware(cls, v: datetime):
        if v.tzinfo is None:
            raise ValueError("starts_at must include a timezone offset")
        return v.astimezone(timezone.utc)


class Customer(BaseModel):
    customer_name: str = Field(min_length=2, max_length=80)
    customer_email: EmailStr
    customer_phone: str = Field(pattern=r"^\+?[0-9 ()-]{8,20}$")
    notes: str | None = Field(default=None, max_length=500)


class BookingIn(HoldIn, Customer):
    pass


class RescheduleIn(BaseModel):
    starts_at: datetime

    @field_validator("starts_at")
    @classmethod
    def aware(cls, v: datetime):
        if v.tzinfo is None:
            raise ValueError("starts_at must include a timezone offset")
        return v.astimezone(timezone.utc)


# ---------- helpers ------------------------------------------------------------------------------
def load_service(c, service_id: int) -> dict:
    s = c.execute("""SELECT s.*, p.timezone, p.name AS provider_name FROM services s
                     JOIN providers p ON p.id = s.provider_id WHERE s.id = %s""", [service_id]).fetchone()
    if not s:
        raise HTTPException(404, "service not found")
    return s


def busy_intervals(c, provider_id: int, start: datetime, end: datetime, exclude_booking=None) -> list[Interval]:
    rows = c.execute("""
        SELECT lower(blocks) AS s, upper(blocks) AS e FROM bookings
        WHERE provider_id = %s AND blocks && tstzrange(%s, %s)
          AND (status = 'confirmed' OR (status = 'held' AND hold_expires_at > now()))
          AND (%s::uuid IS NULL OR id <> %s::uuid)
        UNION ALL
        SELECT lower(during), upper(during) FROM time_off WHERE provider_id = %s AND during && tstzrange(%s, %s)
    """, [provider_id, start, end, exclude_booking, exclude_booking, provider_id, start, end]).fetchall()
    return [Interval(r["s"], r["e"]) for r in rows]


def slots_for(c, svc: dict, day: date, exclude_booking=None) -> list[datetime]:
    tz = ZoneInfo(svc["timezone"])
    start = datetime.combine(day, datetime.min.time(), tzinfo=tz)
    end = start + timedelta(days=1)
    rules = [Rule(r["weekday"], r["start_time"], r["end_time"]) for r in
             c.execute("SELECT * FROM availability_rules WHERE provider_id = %s", [svc["provider_id"]]).fetchall()]
    return available_slots(rules, svc["timezone"], day, timedelta(minutes=svc["duration_min"]),
                           timedelta(minutes=svc["buffer_after_min"]),
                           busy_intervals(c, svc["provider_id"], start, end, exclude_booking), now_utc())


def validate_slot(c, svc: dict, starts_at: datetime, exclude_booking=None):
    local_day = starts_at.astimezone(ZoneInfo(svc["timezone"])).date()
    if local_day > (now_utc() + timedelta(days=MAX_DAYS_AHEAD)).date():
        raise HTTPException(422, f"bookings open {MAX_DAYS_AHEAD} days ahead")
    if starts_at not in slots_for(c, svc, local_day, exclude_booking):
        raise HTTPException(409, "that time isn't available")


def expire_holds(c, provider_id: int):
    c.execute("UPDATE bookings SET status = 'expired', updated_at = now() "
              "WHERE provider_id = %s AND status = 'held' AND hold_expires_at <= now()", [provider_id])


def public(b: dict, svc: dict | None = None) -> dict:
    out = {k: b[k] for k in ("id", "provider_id", "service_id", "starts_at", "ends_at", "status", "hold_expires_at",
                             "customer_name", "manage_token")}
    if svc:
        out |= {"service_name": svc["name"], "provider_name": svc["provider_name"], "timezone": svc["timezone"]}
    return out


def insert_booking(c, svc: dict, starts_at: datetime, status: str, idem: str | None = None, customer: dict | None = None):
    dur = timedelta(minutes=svc["duration_min"])
    blocks = (starts_at, starts_at + dur + timedelta(minutes=svc["buffer_after_min"]))
    customer = customer or {}
    try:
        with c.transaction():
            expire_holds(c, svc["provider_id"])
            return c.execute("""
                INSERT INTO bookings (provider_id, service_id, starts_at, ends_at, blocks, status, hold_expires_at,
                                      customer_name, customer_email, customer_phone, notes, manage_token, idempotency_key)
                VALUES (%s, %s, %s, %s, tstzrange(%s, %s), %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *""",
                [svc["provider_id"], svc["id"], starts_at, starts_at + dur, *blocks, status,
                 now_utc() + timedelta(minutes=HOLD_MINUTES) if status == "held" else None,
                 customer.get("customer_name"), customer.get("customer_email"), customer.get("customer_phone"),
                 customer.get("notes"), secrets.token_urlsafe(24), idem]).fetchone()
    except psycopg.errors.ExclusionViolation:
        raise HTTPException(409, "someone just took that slot, please pick another") from None


def by_token(c, token: str) -> dict:
    b = c.execute("SELECT * FROM bookings WHERE manage_token = %s", [token]).fetchone()
    if not b:
        raise HTTPException(404, "booking not found")
    return b


# ---------- routes ---------------------------------------------------------------------------------
@app.get("/api/health")
def health(c=Depends(conn)):
    c.execute("SELECT 1")
    return {"status": "ok"}


@app.get("/api/providers")
def providers(c=Depends(conn)):
    ps = c.execute("SELECT * FROM providers ORDER BY id").fetchall()
    svcs = c.execute("SELECT * FROM services ORDER BY provider_id, id").fetchall()
    return [{**p, "services": [s for s in svcs if s["provider_id"] == p["id"]]} for p in ps]


@app.get("/api/services/{service_id}/slots")
def slots(service_id: int, day: date = Query(alias="date"), c=Depends(conn)):
    svc = load_service(c, service_id)
    tz = ZoneInfo(svc["timezone"])
    return {"date": day, "timezone": svc["timezone"],
            "slots": [{"starts_at": s, "local": s.astimezone(tz).strftime("%H:%M")} for s in slots_for(c, svc, day)]}


@app.post("/api/holds", status_code=201)
def hold(body: HoldIn, c=Depends(conn)):
    svc = load_service(c, body.service_id)
    validate_slot(c, svc, body.starts_at)
    return public(insert_booking(c, svc, body.starts_at, "held"), svc)


@app.post("/api/holds/{token}/confirm")
def confirm(token: str, body: Customer, c=Depends(conn)):
    with c.transaction():
        b = c.execute("SELECT * FROM bookings WHERE manage_token = %s FOR UPDATE", [token]).fetchone()
        if not b:
            raise HTTPException(404, "hold not found")
        if b["status"] == "confirmed":
            return public(b, load_service(c, b["service_id"]))
        if b["status"] != "held" or b["hold_expires_at"] <= now_utc():
            raise HTTPException(410, "this hold has expired, please pick the slot again")
        b = c.execute("""UPDATE bookings SET status = 'confirmed', hold_expires_at = NULL, customer_name = %s,
                         customer_email = %s, customer_phone = %s, notes = %s, updated_at = now()
                         WHERE id = %s RETURNING *""",
                      [body.customer_name, body.customer_email, body.customer_phone, body.notes, b["id"]]).fetchone()
    return public(b, load_service(c, b["service_id"]))


@app.post("/api/bookings", status_code=201)
def book(body: BookingIn, idempotency_key: str | None = Header(default=None), c=Depends(conn)):
    """One-shot booking for integrations. Retrying with the same Idempotency-Key returns the
    original booking instead of creating a second one."""
    if idempotency_key:
        prev = c.execute("SELECT * FROM bookings WHERE idempotency_key = %s", [idempotency_key]).fetchone()
        if prev:
            return public(prev, load_service(c, prev["service_id"]))
    svc = load_service(c, body.service_id)
    validate_slot(c, svc, body.starts_at)
    try:
        return public(insert_booking(c, svc, body.starts_at, "confirmed", idempotency_key,
                                     body.model_dump(include=set(Customer.model_fields))), svc)
    except psycopg.errors.UniqueViolation:   # two concurrent retries with the same key
        prev = c.execute("SELECT * FROM bookings WHERE idempotency_key = %s", [idempotency_key]).fetchone()
        if prev is None:  # the other request hasn't committed yet
            raise HTTPException(409, "a request with this Idempotency-Key is in progress, retry shortly") from None
        return public(prev, svc)


@app.get("/api/bookings/{token}")
def get_booking(token: str, c=Depends(conn)):
    b = by_token(c, token)
    return public(b, load_service(c, b["service_id"]))


@app.post("/api/bookings/{token}/cancel")
def cancel(token: str, c=Depends(conn)):
    b = by_token(c, token)
    if b["status"] != "confirmed":
        raise HTTPException(409, f"booking is {b['status']}")
    if b["starts_at"] <= now_utc():
        raise HTTPException(409, "can't cancel an appointment that has started")
    b = c.execute("UPDATE bookings SET status = 'cancelled', updated_at = now() WHERE id = %s RETURNING *", [b["id"]]).fetchone()
    return public(b, load_service(c, b["service_id"]))


@app.post("/api/bookings/{token}/reschedule")
def reschedule(token: str, body: RescheduleIn, c=Depends(conn)):
    """Move a booking atomically: the old slot is only released if the new one is secured."""
    b = by_token(c, token)
    if b["status"] != "confirmed":
        raise HTTPException(409, f"booking is {b['status']}")
    svc = load_service(c, b["service_id"])
    validate_slot(c, svc, body.starts_at, exclude_booking=b["id"])
    dur = timedelta(minutes=svc["duration_min"])
    try:
        with c.transaction():
            expire_holds(c, svc["provider_id"])
            b = c.execute("""UPDATE bookings SET starts_at = %s, ends_at = %s, blocks = tstzrange(%s, %s), updated_at = now()
                             WHERE id = %s RETURNING *""",
                          [body.starts_at, body.starts_at + dur, body.starts_at,
                           body.starts_at + dur + timedelta(minutes=svc["buffer_after_min"]), b["id"]]).fetchone()
    except psycopg.errors.ExclusionViolation:
        raise HTTPException(409, "someone just took that slot, please pick another") from None
    return public(b, svc)


# ---------- provider admin -----------------------------------------------------------------------
def admin(x_admin_key: str = Header(default="")):
    if not secrets.compare_digest(x_admin_key, ADMIN_KEY):
        raise HTTPException(401, "admin key required")


@app.get("/api/admin/providers/{provider_id}/agenda", dependencies=[Depends(admin)])
def agenda(provider_id: int, day: date = Query(alias="date"), c=Depends(conn)):
    p = c.execute("SELECT * FROM providers WHERE id = %s", [provider_id]).fetchone()
    if not p:
        raise HTTPException(404, "provider not found")
    tz = ZoneInfo(p["timezone"])
    start = datetime.combine(day, datetime.min.time(), tzinfo=tz)
    rows = c.execute("""SELECT b.starts_at, b.ends_at, b.status, b.customer_name, b.customer_phone, b.notes, s.name AS service
                        FROM bookings b JOIN services s ON s.id = b.service_id
                        WHERE b.provider_id = %s AND b.starts_at >= %s AND b.starts_at < %s AND b.status = 'confirmed'
                        ORDER BY b.starts_at""", [provider_id, start, start + timedelta(days=1)]).fetchall()
    return {"provider": p["name"], "date": day, "appointments": rows}


class TimeOffIn(BaseModel):
    starts_at: datetime
    ends_at: datetime
    reason: str | None = None


@app.post("/api/admin/providers/{provider_id}/time-off", status_code=201, dependencies=[Depends(admin)])
def add_time_off(provider_id: int, body: TimeOffIn, c=Depends(conn)):
    if body.ends_at <= body.starts_at:
        raise HTTPException(422, "ends_at must be after starts_at")
    clash = c.execute("""SELECT count(*) AS n FROM bookings WHERE provider_id = %s AND status = 'confirmed'
                         AND blocks && tstzrange(%s, %s)""", [provider_id, body.starts_at, body.ends_at]).fetchone()["n"]
    c.execute("INSERT INTO time_off (provider_id, during, reason) VALUES (%s, tstzrange(%s, %s), %s)",
              [provider_id, body.starts_at, body.ends_at, body.reason])
    return {"ok": True, "existing_bookings_affected": clash}
