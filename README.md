# CareSlot: Clinic Appointment Booking

A full-stack booking system for a multi-doctor clinic: **FastAPI + PostgreSQL** API, **React + TypeScript**
frontend, Docker Compose and CI. The hard part of any booking system is making sure two people can never get the
same slot, even when they click at the same instant on different servers. Here that guarantee lives in the database.

<p float="left">
  <img src="docs/slots.png" width="58%" />
  <img src="docs/mobile.png" width="27%" />
</p>

## Features

- providers with **weekly working hours** in their own timezone, plus one-off **time off**
- services with duration **and buffer time** (notes / cleaning between patients)
- **slot engine** on a 15-minute local-time grid, with minimum notice, booking horizon, buffers that must fit inside working hours, and DST-correct
- **5-minute hold** while the patient fills in details, with a live countdown. Expired holds release the slot automatically.
- **one-shot booking with `Idempotency-Key`** for integrations, so retries never create duplicates
- **manage link** (unguessable token) to view, **reschedule** or **cancel** without an account
- **atomic reschedule**: the old slot is only released if the new one is secured
- provider **admin**: day agenda, plus adding time off (reports how many existing bookings it clashes with)

## No double booking: enforced by Postgres, not by hope

```sql
CONSTRAINT no_double_booking EXCLUDE USING gist (provider_id WITH =, blocks WITH &&)
    WHERE (status IN ('held', 'confirmed'))
```

`blocks` is a `tstzrange` covering the appointment **plus its buffer**. The exclusion constraint makes it
impossible for one provider to have two live bookings whose ranges overlap, whatever the application code does.
The API checks availability first for a friendly error, but correctness doesn't depend on that check:

- **15 concurrent requests** for the same slot on separate DB connections → exactly **1 succeeds, 14 get 409** (`test_concurrent_requests_exactly_one_wins`)
- a raw SQL insert that overlaps an existing booking by 7 minutes is rejected (`test_overlap_blocked_even_off_grid_via_database`)

"Check then insert" in application code passes every single-user test and fails in production under load. That's
why the rule is in the schema.

## Booking flow

```
GET  /api/providers                              providers + services
GET  /api/services/{id}/slots?date=2026-10-26    free start times (UTC + local label)
POST /api/holds                     -> 201       hold a slot for 5 minutes, returns manage_token
POST /api/holds/{token}/confirm     -> 200       patient details, held -> confirmed (410 if the hold expired)
GET  /api/bookings/{token}
POST /api/bookings/{token}/reschedule
POST /api/bookings/{token}/cancel
POST /api/bookings                  -> 201       one-shot booking, honours Idempotency-Key
GET  /api/admin/providers/{id}/agenda?date=...   (X-Admin-Key)
POST /api/admin/providers/{id}/time-off          (X-Admin-Key)
```

<p float="left">
  <img src="docs/hold-and-details.png" width="49%" />
  <img src="docs/confirmed.png" width="49%" />
</p>

## Time zones

Working hours are stored as local wall-clock times (`Mon 09:30–13:00`) and expanded per day in the provider's
`ZoneInfo`, then converted to UTC. A test runs a New York provider across the 1 Nov 2026 DST change: 9am stays 9am
local, which lands on a different UTC hour, as it should. The UI always shows times in the clinic's timezone,
whatever the visitor's device is set to.

## Run it

```bash
make up      # postgres + api + web -> http://localhost:8080 (demo providers are seeded)
make test    # API test suite against a throwaway Postgres database
```

Local development:

```bash
cd api && pip install -r requirements.txt
DATABASE_URL=postgresql://booking:booking@localhost:5432/booking uvicorn app.main:app --reload
cd web && npm install && npm run dev            # http://localhost:5174, proxies /api
```

## Tests (17)

- **slot engine (pure):** grid and window end, buffer must fit, busy intervals, the previous booking's buffer, minimum notice, days off, DST
- **API (real Postgres):** hold → confirm → slot disappears, double booking → 409, DB-level overlap rejection, **15-way race**,
  expired hold → 410 and the slot comes back, idempotency key, atomic reschedule (a failed move keeps the original), cancel,
  validation (off-grid time, naive datetime, bad email), admin auth, agenda and time-off clash reporting

Found while testing in a real browser: Chrome compiles HTML `pattern` attributes with the regex `v` flag, where
an unescaped `(` inside a character class is a syntax error. The phone pattern was silently ignored until it was escaped.

## Layout

```
api/
  app/slots.py        slot generation (pure, unit-tested)
  app/main.py         FastAPI routes, holds, idempotency, reschedule
  app/db.py           connection pool + SQL migrations
  migrations/         schema incl. the exclusion constraint
  tests/
web/
  src/pages/          Home, Book (slots -> hold -> details -> confirmation), Manage
  src/components/     SlotPicker
docker-compose.yml    db, api, web (nginx), tests
```
