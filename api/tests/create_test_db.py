"""Recreate the test database (used by `docker compose run tests`)."""
import os

import psycopg

admin = os.environ.get("ADMIN_DATABASE_URL", "postgresql://booking:booking@db:5432/booking")
with psycopg.connect(admin, autocommit=True) as c:
    c.execute("DROP DATABASE IF EXISTS booking_test")
    c.execute("CREATE DATABASE booking_test")
print("booking_test ready")
