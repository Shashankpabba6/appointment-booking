from __future__ import annotations

import os
from pathlib import Path

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"


def make_pool(dsn: str | None = None) -> ConnectionPool:
    dsn = dsn or os.environ.get("DATABASE_URL", "postgresql://booking:booking@localhost:5432/booking")
    pool = ConnectionPool(dsn, min_size=1, max_size=10, kwargs={"row_factory": dict_row}, open=True)
    with pool.connection() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS _migrations (name text PRIMARY KEY, applied_at timestamptz DEFAULT now())")
        done = {r["name"] for r in conn.execute("SELECT name FROM _migrations").fetchall()}
        for f in sorted(MIGRATIONS.glob("*.sql")):
            if f.name not in done:
                conn.execute(f.read_text())
                conn.execute("INSERT INTO _migrations (name) VALUES (%s)", [f.name])
    return pool
