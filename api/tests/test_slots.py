from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from app.slots import Interval, Rule, available_slots

IST = ZoneInfo("Asia/Kolkata")
MON = date(2026, 10, 5)           # a Monday
LONG_AGO = datetime(2026, 1, 1, tzinfo=timezone.utc)


def local(d, h, m=0, tz=IST):
    return datetime.combine(d, time(h, m), tzinfo=tz).astimezone(timezone.utc)


def test_basic_grid_and_window_end():
    s = available_slots([Rule(0, time(9), time(10))], "Asia/Kolkata", MON, timedelta(minutes=15), timedelta(0), [], LONG_AGO)
    assert [x.astimezone(IST).strftime("%H:%M") for x in s] == ["09:00", "09:15", "09:30", "09:45"]


def test_buffer_must_fit_inside_working_hours():
    s = available_slots([Rule(0, time(9), time(10))], "Asia/Kolkata", MON, timedelta(minutes=30), timedelta(minutes=15), [], LONG_AGO)
    assert s[-1].astimezone(IST).strftime("%H:%M") == "09:15"   # 09:15 + 30 + 15 = 10:00


def test_busy_interval_blocks_overlapping_slots_only():
    busy = [Interval(local(MON, 9, 30), local(MON, 9, 45))]
    s = available_slots([Rule(0, time(9), time(10))], "Asia/Kolkata", MON, timedelta(minutes=15), timedelta(0), busy, LONG_AGO)
    assert [x.astimezone(IST).strftime("%H:%M") for x in s] == ["09:00", "09:15", "09:45"]


def test_buffer_of_previous_slot_counts_as_busy():
    # a 9:00 booking with 15 min buffer blocks until 9:30
    busy = [Interval(local(MON, 9), local(MON, 9, 30))]
    s = available_slots([Rule(0, time(9), time(11))], "Asia/Kolkata", MON, timedelta(minutes=30), timedelta(minutes=15), busy, LONG_AGO)
    assert s[0].astimezone(IST).strftime("%H:%M") == "09:30"


def test_min_notice():
    now = local(MON, 9, 50)
    s = available_slots([Rule(0, time(9), time(13))], "Asia/Kolkata", MON, timedelta(minutes=15), timedelta(0), [], now)
    assert s[0] >= now + timedelta(hours=2)


def test_wrong_weekday_has_no_slots():
    assert available_slots([Rule(1, time(9), time(10))], "Asia/Kolkata", MON, timedelta(minutes=15), timedelta(0), [], LONG_AGO) == []


def test_dst_keeps_local_wall_clock():
    ny = ZoneInfo("America/New_York")
    before, after = date(2026, 10, 26), date(2026, 11, 2)   # Mondays around the 1 Nov 2026 DST change
    rules = [Rule(0, time(9), time(10))]
    a = available_slots(rules, "America/New_York", before, timedelta(minutes=30), timedelta(0), [], LONG_AGO)[0]
    b = available_slots(rules, "America/New_York", after, timedelta(minutes=30), timedelta(0), [], LONG_AGO)[0]
    assert a.astimezone(ny).hour == b.astimezone(ny).hour == 9
    assert a.hour != b.hour            # ...which is a different UTC hour
