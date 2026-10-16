"""Demo providers, services and weekly hours (idempotent)."""
from __future__ import annotations

DEMO = [
    ("Dr. Ananya Rao", "General physician", "Asia/Kolkata", "15 years in family medicine.",
     [("Consultation", 15, 5, 600), ("Follow-up", 10, 5, 300)],
     [(d, "09:30", "13:00") for d in range(0, 5)] + [(d, "17:00", "20:00") for d in range(0, 5)] + [(5, "10:00", "13:00")]),
    ("Dr. Kabir Mehta", "Dermatologist", "Asia/Kolkata", "Skin, hair and nails.",
     [("Skin consultation", 20, 10, 900), ("Acne follow-up", 15, 5, 500)],
     [(d, "11:00", "18:00") for d in (0, 2, 4)] + [(5, "09:00", "12:00")]),
    ("Dr. Sara Thomas", "Physiotherapist", "Asia/Kolkata", "Sports injuries and rehab.",
     [("Physio session", 45, 15, 1200), ("Assessment", 30, 10, 800)],
     [(d, "08:00", "12:00") for d in range(0, 6)] + [(d, "16:00", "19:00") for d in (1, 3)]),
]


def seed(pool) -> bool:
    with pool.connection() as conn:
        if conn.execute("SELECT count(*) AS n FROM providers").fetchone()["n"]:
            return False
        for name, spec, tz, bio, services, rules in DEMO:
            pid = conn.execute("INSERT INTO providers (name, specialty, timezone, bio) VALUES (%s,%s,%s,%s) RETURNING id",
                               [name, spec, tz, bio]).fetchone()["id"]
            for sname, dur, buf, price in services:
                conn.execute("INSERT INTO services (provider_id, name, duration_min, buffer_after_min, price_inr) "
                             "VALUES (%s,%s,%s,%s,%s)", [pid, sname, dur, buf, price])
            for wd, s, e in rules:
                conn.execute("INSERT INTO availability_rules (provider_id, weekday, start_time, end_time) VALUES (%s,%s,%s,%s)",
                             [pid, wd, s, e])
    return True
