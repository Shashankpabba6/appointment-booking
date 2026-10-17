import os
from datetime import date, timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient

TEST_DB = os.environ.get("TEST_DATABASE_URL", "postgresql://booking:booking@localhost:5432/booking_test")


@pytest.fixture(scope="session")
def client():
    os.environ["DATABASE_URL"] = TEST_DB
    os.environ["SEED_DEMO"] = "true"
    from app.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def clean(client):
    with psycopg.connect(TEST_DB, autocommit=True) as c:
        c.execute("TRUNCATE bookings, time_off")
    yield


def next_weekday(wd: int, weeks_ahead: int = 1) -> date:
    d = date.today() + timedelta(days=7 * weeks_ahead)
    return d + timedelta(days=(wd - d.weekday()) % 7)
