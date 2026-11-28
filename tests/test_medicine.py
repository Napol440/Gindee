"""Unit tests for medicine JSON normalization and dose-event generation."""

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from app.features.scan_medicine import (
    _normalize_med,
    default_times,
    generate_dose_events,
    iter_dose_datetimes,
)


class TestNormalizeMed:
    def test_strips_and_validates(self):
        m = _normalize_med({
            "name": "  Aspirin  ",
            "dose_text": "100 mg",
            "instructions_text": None,
            "times_per_day": 2,
            "schedule": ["morning", "evening", "bogus"],
            "meal_timing": "after_meal",
            "duration_days": 7,
            "confidence": "high",
        })
        assert m["name"] == "Aspirin"
        assert m["dose_text"] == "100 mg"
        assert m["instructions_text"] is None
        assert m["schedule"] == ["morning", "evening"]  # bogus dropped
        assert m["meal_timing"] == "after_meal"
        assert m["duration_days"] == 7
        assert m["confidence"] == "high"

    def test_invalid_fields_fall_back(self):
        m = _normalize_med({
            "name": "X",
            "meal_timing": "whenever",
            "duration_days": "seven",
            "times_per_day": "two",
            "confidence": "certain",
            "schedule": "morning",
        })
        assert m["meal_timing"] == "unknown"
        assert m["duration_days"] is None
        assert m["times_per_day"] == 0
        assert m["confidence"] == "low"
        assert m["schedule"] == []

    def test_bool_duration_rejected(self):
        m = _normalize_med({"name": "X", "duration_days": True})
        assert m["duration_days"] is None

    def test_defaults_from_schedule(self):
        m = _normalize_med({"name": "X", "schedule": ["noon"]})
        assert m["times"] == ["12:00"]

    def test_defaults_from_times_per_day_when_no_schedule(self):
        m = _normalize_med({"name": "X", "times_per_day": 3})
        assert m["times"] == ["08:00", "12:00", "18:00"]


class TestDefaultTimes:
    def test_schedule_wins(self):
        assert default_times(["morning", "bedtime"], 2) == ["08:00", "21:00"]

    def test_fills_from_times_per_day(self):
        assert default_times([], 4) == ["08:00", "12:00", "18:00", "21:00"]

    def test_dedupes(self):
        assert default_times(["morning", "morning"], 0) == ["08:00"]

    def test_empty(self):
        assert default_times([], 0) == []


class TestIterDoseDatetimes:
    def test_seven_day_horizon(self):
        start = date(2026, 1, 1)
        out = iter_dose_datetimes(["08:00"], start, None, "Asia/Bangkok")
        assert len(out) == 7
        assert out[0].hour == 8
        assert out[0].tzinfo is not None
        assert out[0].date() == start
        assert out[-1].date() == date(2026, 1, 7)

    def test_end_date_caps(self):
        start = date(2026, 1, 1)
        out = iter_dose_datetimes(["08:00"], start, date(2026, 1, 3),
                                  "Asia/Bangkok")
        assert len(out) == 3

    def test_bad_time_skipped(self):
        start = date(2026, 1, 1)
        out = iter_dose_datetimes(["bad", "08:00"], start, start,
                                  "Asia/Bangkok")
        assert len(out) == 1

    def test_local_midnight_is_correct_utc(self):
        start = date(2026, 1, 1)
        out = iter_dose_datetimes(["00:00"], start, start, "Asia/Bangkok")
        # Bangkok is UTC+7 -> local midnight = 17:00 previous day UTC
        utc = out[0].astimezone(timezone.utc)
        assert utc == datetime(2025, 12, 31, 17, 0, tzinfo=timezone.utc)

    def test_not_before_skips_past_slots(self):
        # Confirming at 23:00 Bangkok for an 08:00 schedule must not create
        # today's already-past 08:00 slot (it would be pre-marked missed).
        start = date(2026, 1, 1)
        not_before = datetime(2026, 1, 1, 23, 0,
                              tzinfo=ZoneInfo("Asia/Bangkok"))
        out = iter_dose_datetimes(["08:00"], start, None, "Asia/Bangkok",
                                  not_before=not_before)
        assert len(out) == 6  # day 1 skipped, days 2-7 kept
        assert out[0].date() == date(2026, 1, 2)

    def test_not_before_keeps_future_slots_same_day(self):
        start = date(2026, 1, 1)
        not_before = datetime(2026, 1, 1, 7, 0,
                              tzinfo=ZoneInfo("Asia/Bangkok"))
        out = iter_dose_datetimes(["08:00"], start, None, "Asia/Bangkok",
                                  not_before=not_before)
        assert len(out) == 7  # 08:00 is still after 07:00 cutoff


class TestGenerateDoseEvents:
    def _conn(self):
        import sqlite3
        from app import db as dbmod
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute(
            """CREATE TABLE dose_event (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                medication_id INTEGER NOT NULL,
                scheduled_for TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                confirmed_at TEXT,
                confirmation_method TEXT,
                reminder_sent_at TEXT,
                missed_followup_sent INTEGER NOT NULL DEFAULT 0,
                contact_nudged INTEGER NOT NULL DEFAULT 0
            )"""
        )
        conn.execute(
            "CREATE UNIQUE INDEX uq ON dose_event(medication_id, scheduled_for)"
        )
        return conn

    def test_generates_and_is_idempotent(self):
        conn = self._conn()
        start = date(2026, 1, 1)
        n1 = generate_dose_events(conn, 1, ["08:00"], start, None,
                                  "Asia/Bangkok")
        assert n1 == 7
        n2 = generate_dose_events(conn, 1, ["08:00"], start, None,
                                  "Asia/Bangkok")
        assert n2 == 0  # unique index blocks duplicates
        count = conn.execute("SELECT COUNT(*) c FROM dose_event").fetchone()["c"]
        assert count == 7
        conn.close()

    def test_multiple_times_per_day(self):
        conn = self._conn()
        n = generate_dose_events(conn, 1, ["08:00", "20:00"],
                                 date(2026, 1, 1), None, "Asia/Bangkok")
        assert n == 14
        conn.close()
