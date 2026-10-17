from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import psycopg

from .conftest import TEST_DB, next_weekday

PATIENT = {"customer_name": "Ravi Kumar", "customer_email": "ravi@example.com", "customer_phone": "+91 98765 43210"}


def first_service(client, specialty="General physician"):
    p = next(p for p in client.get("/api/providers").json() if p["specialty"] == specialty)
    return p, p["services"][0]


def slots(client, service_id, day):
    return client.get(f"/api/services/{service_id}/slots", params={"date": str(day)}).json()["slots"]


def test_providers_and_slots(client):
    p, svc = first_service(client)
    day = next_weekday(0)  # Monday
    s = slots(client, svc["id"], day)
    assert s and s[0]["local"] == "09:30"
    # 15 min consult + 5 min buffer on a 15 min grid -> the morning ends with a 12:30 start (12:30+20 <= 13:00)
    morning = [x["local"] for x in s if x["local"] < "13:00"]
    assert morning[-1] == "12:30"
    assert slots(client, svc["id"], next_weekday(6)) == []   # Sunday off


def test_hold_confirm_and_slot_disappears(client):
    _, svc = first_service(client)
    day = next_weekday(0)
    start = slots(client, svc["id"], day)[0]["starts_at"]
    h = client.post("/api/holds", json={"service_id": svc["id"], "starts_at": start})
    assert h.status_code == 201 and h.json()["status"] == "held"
    assert start not in [x["starts_at"] for x in slots(client, svc["id"], day)]
    c = client.post(f"/api/holds/{h.json()['manage_token']}/confirm", json=PATIENT)
    assert c.status_code == 200 and c.json()["status"] == "confirmed"
    # confirming twice is harmless
    assert client.post(f"/api/holds/{h.json()['manage_token']}/confirm", json=PATIENT).json()["status"] == "confirmed"


def test_cannot_double_book(client):
    _, svc = first_service(client)
    start = slots(client, svc["id"], next_weekday(0))[0]["starts_at"]
    assert client.post("/api/bookings", json={"service_id": svc["id"], "starts_at": start, **PATIENT}).status_code == 201
    r = client.post("/api/bookings", json={"service_id": svc["id"], "starts_at": start, **PATIENT})
    assert r.status_code == 409


def test_overlap_blocked_even_off_grid_via_database(client):
    """The EXCLUDE constraint is the last line of defence: bypass the API and insert directly."""
    _, svc = first_service(client)
    start = slots(client, svc["id"], next_weekday(0))[0]["starts_at"]
    client.post("/api/bookings", json={"service_id": svc["id"], "starts_at": start, **PATIENT})
    with psycopg.connect(TEST_DB) as c:
        try:
            c.execute("""INSERT INTO bookings (provider_id, service_id, starts_at, ends_at, blocks, status, manage_token)
                         SELECT provider_id, service_id, starts_at + interval '7 minutes', ends_at + interval '7 minutes',
                                tstzrange(starts_at + interval '7 minutes', ends_at + interval '7 minutes'), 'confirmed', 'x'
                         FROM bookings LIMIT 1""")
            raise AssertionError("overlapping insert should have failed")
        except psycopg.errors.ExclusionViolation:
            pass


def test_concurrent_requests_exactly_one_wins(client):
    """15 patients grab the same slot at the same moment, on separate DB connections."""
    from app.main import app, insert_booking, load_service
    from fastapi import HTTPException

    _, svc = first_service(client)
    start = slots(client, svc["id"], next_weekday(0, 2))[3]["starts_at"]
    pool = app.state.pool

    def attempt(i):
        with pool.connection() as c:
            s = load_service(c, svc["id"])
            try:
                from datetime import datetime
                insert_booking(c, s, datetime.fromisoformat(start), "confirmed", None, {**PATIENT, "customer_name": f"P{i}"})
                return "ok"
            except HTTPException as e:
                return e.status_code

    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(attempt, range(15)))
    assert results.count("ok") == 1 and results.count(409) == 14


def test_expired_hold_is_released(client):
    _, svc = first_service(client)
    day = next_weekday(0)
    start = slots(client, svc["id"], day)[0]["starts_at"]
    h = client.post("/api/holds", json={"service_id": svc["id"], "starts_at": start}).json()
    with psycopg.connect(TEST_DB, autocommit=True) as c:
        c.execute("UPDATE bookings SET hold_expires_at = now() - interval '1 second'")
    assert client.post(f"/api/holds/{h['manage_token']}/confirm", json=PATIENT).status_code == 410
    assert start in [x["starts_at"] for x in slots(client, svc["id"], day)]
    assert client.post("/api/holds", json={"service_id": svc["id"], "starts_at": start}).status_code == 201


def test_idempotency_key(client):
    _, svc = first_service(client)
    start = slots(client, svc["id"], next_weekday(0))[1]["starts_at"]
    body = {"service_id": svc["id"], "starts_at": start, **PATIENT}
    a = client.post("/api/bookings", json=body, headers={"Idempotency-Key": "abc-123"}).json()
    b = client.post("/api/bookings", json=body, headers={"Idempotency-Key": "abc-123"}).json()
    assert a["id"] == b["id"]


def test_reschedule_is_atomic_and_cancel(client):
    _, svc = first_service(client)
    day = next_weekday(0)
    s = slots(client, svc["id"], day)
    b = client.post("/api/bookings", json={"service_id": svc["id"], "starts_at": s[0]["starts_at"], **PATIENT}).json()
    other = client.post("/api/bookings", json={"service_id": svc["id"], "starts_at": s[4]["starts_at"], **PATIENT}).json()
    # moving onto a taken slot fails and leaves the original booking where it was
    r = client.post(f"/api/bookings/{b['manage_token']}/reschedule", json={"starts_at": other["starts_at"]})
    assert r.status_code == 409
    assert client.get(f"/api/bookings/{b['manage_token']}").json()["starts_at"] == b["starts_at"]
    # moving to a free slot frees the old one
    r = client.post(f"/api/bookings/{b['manage_token']}/reschedule", json={"starts_at": s[8]["starts_at"]})
    assert r.status_code == 200
    assert s[0]["starts_at"] in [x["starts_at"] for x in slots(client, svc["id"], day)]
    assert client.post(f"/api/bookings/{b['manage_token']}/cancel").json()["status"] == "cancelled"
    assert client.post(f"/api/bookings/{b['manage_token']}/cancel").status_code == 409


def test_validation(client):
    _, svc = first_service(client)
    day = next_weekday(0)
    start = slots(client, svc["id"], day)[0]["starts_at"]
    from datetime import datetime
    bad_time = (datetime.fromisoformat(start) + timedelta(minutes=7)).isoformat()   # off the 15-minute grid
    assert client.post("/api/holds", json={"service_id": svc["id"], "starts_at": bad_time}).status_code == 409
    assert client.post("/api/holds", json={"service_id": svc["id"], "starts_at": "2026-10-26T09:30:00"}).status_code == 422
    assert client.post("/api/bookings", json={"service_id": svc["id"], "starts_at": start, **PATIENT,
                                              "customer_email": "nope"}).status_code == 422


def test_admin_agenda_and_time_off(client):
    from datetime import datetime

    p, svc = first_service(client)
    day = next_weekday(0)
    s = slots(client, svc["id"], day)
    client.post("/api/bookings", json={"service_id": svc["id"], "starts_at": s[0]["starts_at"], **PATIENT})
    assert client.get(f"/api/admin/providers/{p['id']}/agenda", params={"date": str(day)}).status_code == 401
    ag = client.get(f"/api/admin/providers/{p['id']}/agenda", params={"date": str(day)},
                    headers={"X-Admin-Key": "dev-admin-key"}).json()
    assert len(ag["appointments"]) == 1
    # block the whole morning -> no morning slots, and the API reports the clash
    r = client.post(f"/api/admin/providers/{p['id']}/time-off", headers={"X-Admin-Key": "dev-admin-key"},
                    json={"starts_at": s[0]["starts_at"], "reason": "conference",
                          "ends_at": (datetime.fromisoformat(s[0]["starts_at"]) + timedelta(hours=3, minutes=30)).isoformat()})
    assert r.json()["existing_bookings_affected"] == 1
    left = [x["local"] for x in slots(client, svc["id"], day)]
    assert all(t >= "13:00" for t in left)
