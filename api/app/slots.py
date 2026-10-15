"""Slot generation - pure functions, no database.

Given a provider's weekly rules (local wall-clock time), time off, already-booked intervals and a
service (duration + buffer), list the start times a patient can pick.

Times are generated in the provider's timezone and converted to UTC, so a rule like "Mon 09:00-13:00"
keeps meaning 9am local even across a DST change (tested with America/New_York).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Rule:
    weekday: int          # 0 = Monday
    start: time
    end: time


@dataclass(frozen=True)
class Interval:
    start: datetime       # aware
    end: datetime

    def overlaps(self, other: "Interval") -> bool:
        return self.start < other.end and other.start < self.end


def working_windows(rules: list[Rule], day: date, tz: ZoneInfo) -> list[Interval]:
    out = []
    for r in rules:
        if r.weekday != day.weekday():
            continue
        s = datetime.combine(day, r.start, tzinfo=tz)
        e = datetime.combine(day, r.end, tzinfo=tz)
        out.append(Interval(s.astimezone(timezone.utc), e.astimezone(timezone.utc)))
    return sorted(out, key=lambda i: i.start)


def available_slots(
    rules: list[Rule],
    tz_name: str,
    day: date,
    duration: timedelta,
    buffer: timedelta,
    busy: list[Interval],
    now: datetime,
    step: timedelta = timedelta(minutes=15),
    min_notice: timedelta = timedelta(hours=2),
) -> list[datetime]:
    """Start times (UTC) on `day` (provider-local date) where [start, start+duration+buffer) fits
    inside working hours and doesn't touch any busy interval. The buffer may not spill past the end
    of the working window (the provider needs it for notes/cleaning, not after they've left)."""
    tz = ZoneInfo(tz_name)
    earliest = now + min_notice
    slots = []
    for w in working_windows(rules, day, tz):
        # align the first slot to the step grid in *local* time (09:00, 09:15...) not UTC
        t = w.start
        while t + duration + buffer <= w.end:
            block = Interval(t, t + duration + buffer)
            if t >= earliest and not any(block.overlaps(b) for b in busy):
                slots.append(t)
            t += step
    return slots


def blocked_interval(start: datetime, duration: timedelta, buffer: timedelta) -> Interval:
    return Interval(start, start + duration + buffer)
