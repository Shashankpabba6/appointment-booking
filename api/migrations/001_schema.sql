CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE TABLE IF NOT EXISTS providers (
    id          serial PRIMARY KEY,
    name        text NOT NULL,
    specialty   text NOT NULL,
    timezone    text NOT NULL DEFAULT 'Asia/Kolkata',
    bio         text
);

CREATE TABLE IF NOT EXISTS services (
    id               serial PRIMARY KEY,
    provider_id      int NOT NULL REFERENCES providers(id) ON DELETE CASCADE,
    name             text NOT NULL,
    duration_min     int NOT NULL CHECK (duration_min BETWEEN 5 AND 480),
    buffer_after_min int NOT NULL DEFAULT 0 CHECK (buffer_after_min >= 0),
    price_inr        int NOT NULL DEFAULT 0
);

-- weekly recurring working hours, in the provider's local time
CREATE TABLE IF NOT EXISTS availability_rules (
    id          serial PRIMARY KEY,
    provider_id int NOT NULL REFERENCES providers(id) ON DELETE CASCADE,
    weekday     int NOT NULL CHECK (weekday BETWEEN 0 AND 6),   -- 0 = Monday
    start_time  time NOT NULL,
    end_time    time NOT NULL,
    CHECK (end_time > start_time)
);

-- one-off blocks: leave, conferences, lunch overruns...
CREATE TABLE IF NOT EXISTS time_off (
    id          serial PRIMARY KEY,
    provider_id int NOT NULL REFERENCES providers(id) ON DELETE CASCADE,
    during      tstzrange NOT NULL,
    reason      text
);

CREATE TABLE IF NOT EXISTS bookings (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    provider_id     int NOT NULL REFERENCES providers(id),
    service_id      int NOT NULL REFERENCES services(id),
    -- the slot the patient sees, and the time actually blocked on the calendar (slot + buffer)
    starts_at       timestamptz NOT NULL,
    ends_at         timestamptz NOT NULL,
    blocks          tstzrange NOT NULL,
    status          text NOT NULL CHECK (status IN ('held', 'confirmed', 'cancelled', 'expired')),
    hold_expires_at timestamptz,
    customer_name   text,
    customer_email  text,
    customer_phone  text,
    notes           text,
    manage_token    text NOT NULL UNIQUE,
    idempotency_key text UNIQUE,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    -- THE rule: a provider can't have two live bookings that overlap. Enforced by the database,
    -- so it holds even with concurrent requests across many API instances.
    CONSTRAINT no_double_booking EXCLUDE USING gist (provider_id WITH =, blocks WITH &&)
        WHERE (status IN ('held', 'confirmed'))
);

CREATE INDEX IF NOT EXISTS bookings_provider_time ON bookings (provider_id, starts_at);
CREATE INDEX IF NOT EXISTS bookings_holds ON bookings (hold_expires_at) WHERE status = 'held';
