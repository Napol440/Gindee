"""Unit tests for food log math: floors, caps, local-day grouping, weekly."""

import json
from datetime import date, datetime, timedelta, timezone

import pytest

from app import config, db
from app.constants import KCAL_FLOOR, MAX_DAILY_DEFICIT
from app.features import food_log
from app.features.food_log import (
    average_surplus_deficit,
    calorie_floor,
    clamp_target,
    group_by_local_day,
    group_doses_by_local_day,
    maintenance_calories,
    med_day_counts,
    med_status_text,
    mifflin_st_jeor,
    validate_target,
    week_summary,
    week_window,
    weekly_averages,
)


def _iter_texts(node):
    if isinstance(node, dict):
        if node.get("type") == "text":
            yield node
        for value in node.values():
            yield from _iter_texts(value)
    elif isinstance(node, list):
        for value in node:
            yield from _iter_texts(value)


def _assert_no_empty_text(flex_message, label: str) -> None:
    data = json.loads(flex_message.to_json())
    for text_node in _iter_texts(data.get("contents", {})):
        assert (text_node.get("text") or "").strip() != "", (
            f"{label}: empty Flex text would make LINE reject the whole reply")


class _Event:
    def __init__(self, user_id: str):
        self.reply_token = "test-token"

        class _Source:
            pass

        src = _Source()
        src.user_id = user_id
        self.source = src


class TestMifflinStJeor:
    def test_male(self):
        # 70kg, 175cm, 30yo male: 10*70 + 6.25*175 - 5*30 + 5 = 1648.75
        assert abs(mifflin_st_jeor("male", 30, 175, 70) - 1648.75) < 0.01

    def test_female(self):
        # 70kg, 175cm, 30yo female: 1743.75 - 161 - 5? base+5 is for male;
        # female = base - 161 where base = 10*70+6.25*175-5*30 = 1738.75
        expected = 10 * 70 + 6.25 * 175 - 5 * 30 - 161
        assert abs(mifflin_st_jeor("female", 30, 175, 70) - expected) < 0.01

    def test_other_uses_male_formula(self):
        assert mifflin_st_jeor("other", 30, 175, 70) == mifflin_st_jeor(
            "male", 30, 175, 70)


class TestMaintenance:
    def test_sedentary_multiplier(self):
        bmr = mifflin_st_jeor("male", 30, 175, 70)
        assert maintenance_calories(
            "male", 30, 175, 70, "sedentary") == bmr * 1.2

    def test_unknown_activity_defaults_to_sedentary(self):
        bmr = mifflin_st_jeor("male", 30, 175, 70)
        assert maintenance_calories(
            "male", 30, 175, 70, "bogus") == bmr * 1.2


class TestFloorsAndCaps:
    def test_floors(self):
        assert calorie_floor("female") == KCAL_FLOOR["female"] == 1200
        assert calorie_floor("male") == KCAL_FLOOR["male"] == 1500
        assert calorie_floor("other") == KCAL_FLOOR["other"] == 1500

    def test_unknown_sex_uses_higher_floor(self):
        assert calorie_floor("unspecified") == 1500

    def test_below_floor_rejected(self):
        ok, reason = validate_target(1000, "female", 2000)
        assert not ok and reason == "below_floor"

    def test_deficit_too_large_rejected(self):
        # maintenance 2500, target 1800 -> deficit 700 > 500
        ok, reason = validate_target(1800, "male", 2500)
        assert not ok and reason == "deficit_too_large"

    def test_out_of_range_rejected(self):
        ok, reason = validate_target(500, "male", 2500)
        assert not ok and reason == "out_of_range"

    def test_valid_target_accepted(self):
        ok, reason = validate_target(2000, "male", 2500)
        assert ok and reason is None

    def test_female_at_floor_accepted(self):
        # Floor 1200 only passes the deficit cap when maintenance <= 1700
        # (1700 - 1200 = 500, the max allowed deficit).
        ok, _ = validate_target(1200, "female", 1700)
        assert ok


class TestClamp:
    def test_clamp_raises_past_floor_and_deficit(self):
        # 800 requested, female floor 1200, maintenance 2000 ->
        # min_allowed = max(1200, 2000-500) = 1500
        assert clamp_target(800, "female", 2000) == 1500

    def test_clamp_limits_deficit(self):
        # maintenance 3000, requested 2000 -> deficit 1000 capped to 500 -> 2500
        assert clamp_target(2000, "male", 3000) == 3000 - MAX_DAILY_DEFICIT

    def test_clamp_keeps_valid(self):
        # maintenance 3000, requested 2600 (within 500 of maintenance)
        assert clamp_target(2600, "male", 3000) == 2600


class TestLocalDayGrouping:
    def test_groups_by_tz_not_utc(self):
        # 2026-01-01 18:00 UTC = 2026-01-02 01:00 Bangkok (UTC+7)
        rows = [
            {"eaten_at": "2026-01-01T18:00:00+00:00", "kcal": 500},
            {"eaten_at": "2026-01-01T10:00:00+00:00", "kcal": 300},
            {"eaten_at": "2026-01-02T03:00:00+00:00", "kcal": 200},
        ]
        totals = group_by_local_day(rows, "Asia/Bangkok")
        # 18:00 UTC -> Jan 2 BKK; 10:00 UTC -> Jan 1 BKK; 03:00 UTC -> Jan 2 BKK
        assert totals[date(2026, 1, 1)] == 300
        assert totals[date(2026, 1, 2)] == 700

    def test_naive_timestamp_treated_as_utc(self):
        rows = [{"eaten_at": "2026-01-01T18:00:00", "kcal": 100}]
        totals = group_by_local_day(rows, "Asia/Bangkok")
        assert totals[date(2026, 1, 2)] == 100

    def test_sums_duplicate_days(self):
        rows = [
            {"eaten_at": "2026-01-01T03:00:00+00:00", "kcal": 100},
            {"eaten_at": "2026-01-01T04:00:00+00:00", "kcal": 250},
        ]
        totals = group_by_local_day(rows, "Asia/Bangkok")
        assert totals[date(2026, 1, 1)] == 350


class TestWeekly:
    def test_week_summary_seven_days(self):
        today = date(2026, 1, 7)
        totals = {today: 2000, today - timedelta(days=6): 1500}
        entries = week_summary(totals, today, 1800)
        assert len(entries) == 7
        assert entries[0]["day"] == today - timedelta(days=6)
        assert entries[-1]["day"] == today
        assert entries[-1]["kcal"] == 2000

    def test_bar_length(self):
        today = date(2026, 1, 7)
        entries = week_summary({today: 1000}, today, 1800)
        peak_row = [e for e in entries if e["day"] == today][0]
        empty_row = [e for e in entries if e["day"] != today][0]
        assert len(peak_row["bar"]) == 10
        assert peak_row["bar"] == "█" * 10  # peak day is fully filled
        assert empty_row["bar"] == "░" * 10  # zero days are empty

    def test_average_surplus_deficit(self):
        entries = [{"kcal": 2000}, {"kcal": 1600}]
        # avg 1800 - target 1800 = 0
        assert average_surplus_deficit(entries, 1800) == 0
        assert average_surplus_deficit([], 1800) == 0

    def test_weekly_averages_buckets(self):
        today = date(2026, 1, 7)
        totals = {today: 1400}
        weeks = weekly_averages(totals, today, weeks=4)
        assert len(weeks) == 4
        assert weeks[-1]["days_with_data"] >= 1


class TestWeekWindow:
    def test_seven_days_centered(self):
        today = date(2026, 11, 19)
        days = week_window(today)
        assert len(days) == 7
        assert days[0] == today - timedelta(days=4)
        assert days[4] == today
        assert days[-1] == today + timedelta(days=2)

    def test_includes_past_and_future(self):
        today = date(2026, 11, 19)
        days = week_window(today)
        assert any(d < today for d in days)
        assert any(d > today for d in days)
        assert today in days


class TestDoseGrouping:
    def test_group_by_local_day(self):
        rows = [
            {"scheduled_for": "2026-01-01T03:00:00+00:00", "status": "taken"},
            {"scheduled_for": "2026-01-01T04:00:00+00:00", "status": "missed"},
            {"scheduled_for": "2026-01-01T17:30:00+00:00", "status": "pending"},
        ]
        # Bangkok is UTC+7: 03:00 & 04:00 → Jan 1; 17:30 → Jan 2 local
        grouped = group_doses_by_local_day(rows, "Asia/Bangkok")
        assert len(grouped[date(2026, 1, 1)]) == 2
        assert len(grouped[date(2026, 1, 2)]) == 1


class TestMedDayCounts:
    def _now(self):
        return datetime(2026, 11, 19, 12, 0, tzinfo=timezone.utc)

    def test_empty(self):
        counts = med_day_counts([], now=self._now())
        assert counts == {"taken": 0, "missed": 0, "not_done": 0,
                          "upcoming": 0, "total": 0}

    def test_status_split(self):
        now = self._now()
        doses = [
            {"status": "taken", "scheduled_for": "2026-11-19T01:00:00+00:00"},
            {"status": "missed", "scheduled_for": "2026-11-18T01:00:00+00:00"},
            {"status": "pending", "scheduled_for": "2026-11-19T10:00:00+00:00"},
            {"status": "reminded", "scheduled_for": "2026-11-20T01:00:00+00:00"},
        ]
        counts = med_day_counts(doses, now=now)
        assert counts["taken"] == 1
        assert counts["missed"] == 1
        assert counts["not_done"] == 1   # pending, already due
        assert counts["upcoming"] == 1   # reminded, future
        assert counts["total"] == 4

    def test_status_text_empty(self):
        assert med_status_text({"total": 0, "taken": 0, "missed": 0,
                                "not_done": 0, "upcoming": 0}, True) == "—"

    def test_status_text_mix(self):
        text = med_status_text({"total": 4, "taken": 2, "missed": 1,
                                "not_done": 0, "upcoming": 1}, False)
        assert "✓2" in text
        assert "✗1" in text
        assert "↑1" in text


def _empty_or_whitespace(text: str) -> bool:
    return not (text or "").strip()


class TestFoodLogFlexValidation:
    """LINE rejects the whole reply if any Flex text is empty or whitespace-only."""

    @pytest.fixture
    def profile_db(self, tmp_path, monkeypatch):
        monkeypatch.setattr(config.settings, "db_path", str(tmp_path / "t.db"))
        db.init_db()
        now = int(datetime.now(timezone.utc).timestamp())
        with db.db() as conn:
            conn.execute(
                "INSERT INTO user_profile (user_id, sex, age, height_cm,"
                " weight_kg, activity_level, timezone, daily_target_kcal,"
                " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                ("U_TEST", "male", 30, 175.0, 70.0, "light",
                 "Asia/Bangkok", 2200, now, now),
            )
        captured: list = []
        monkeypatch.setattr(food_log, "_reply",
                            lambda event, msg: captured.append(msg))
        monkeypatch.setattr(food_log, "line_client_reply",
                            lambda event, text: captured.append(("text", text)))
        return captured

    def test_views_have_no_empty_text(self, profile_db):
        event = _Event("U_TEST")
        cases = [
            ("open_log", food_log.open_log, {}),
            ("week_view", food_log.week_view, {}),
            ("day_view", food_log.day_view, {"d": "2026-11-19"}),
            ("month_view", food_log.month_view, {}),
        ]
        for name, fn, params in cases:
            profile_db.clear()
            fn(event, params)
            assert profile_db, f"{name} produced no reply"
            msg = profile_db[0]
            if hasattr(msg, "to_json"):
                _assert_no_empty_text(msg, name)

    def test_bubble_converts_blank_lines(self):
        msg = food_log._bubble("alt", "title", ["a", "", "   ", "b"], [])
        _assert_no_empty_text(msg, "bubble")

    def test_gap_is_not_text(self):
        gap = food_log._gap()
        assert gap.type == "separator"

