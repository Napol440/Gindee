"""My Food Log: onboarding, daily/weekly/monthly views, target safety, entry deletion."""

import logging
import time
from datetime import date, datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from linebot.v3.messaging import (
    FlexBubble,
    FlexBox,
    FlexButton,
    FlexCarousel,
    FlexMessage,
    FlexSeparator,
    FlexText,
    Message,
    PostbackAction,
    QuickReply,
    QuickReplyItem,
    TextMessage,
)

from app import db
from app.config import settings
from app.constants import (
    ACTIVITY_MULTIPLIERS,
    AGE_RANGE,
    DETAILS_STATE_TTL_SECONDS,
    KCAL_FLOOR,
    MAX_DAILY_DEFICIT,
    ONBOARDING_STATE_TTL_SECONDS,
    STATE_LOG_ONBOARDING,
    STATE_LOG_TARGET_EDIT,
    STATE_DETAILS_TEXT_EDIT,
    TARGET_KCAL_RANGE,
    WEIGHT_KG_RANGE,
    HEIGHT_CM_RANGE,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Pure calculations (unit-tested)
# ---------------------------------------------------------------------------


def mifflin_st_jeor(sex: str, age: int, height_cm: float, weight_kg: float) -> float:
    """BMR in kcal/day. sex: male|female|other (other uses the male formula)."""
    base = 10 * weight_kg + 6.25 * height_cm - 5 * age
    if sex == "female":
        return base - 161
    return base + 5


def maintenance_calories(sex: str, age: int, height_cm: float, weight_kg: float,
                         activity_level: str) -> float:
    bmr = mifflin_st_jeor(sex, age, height_cm, weight_kg)
    multiplier = ACTIVITY_MULTIPLIERS.get(activity_level, 1.2)
    return bmr * multiplier


def calorie_floor(sex: str) -> int:
    return KCAL_FLOOR.get(sex, KCAL_FLOOR["other"])


def validate_target(target_kcal: float, sex: str, maintenance: float) -> tuple[bool, Optional[str]]:
    """Apply the safety floor and max-deficit cap.

    Returns (ok, reason). reason is a translation key when not ok:
    'below_floor', 'deficit_too_large', 'out_of_range'.
    """
    if target_kcal < TARGET_KCAL_RANGE[0] or target_kcal > TARGET_KCAL_RANGE[1]:
        return False, "out_of_range"
    floor = calorie_floor(sex)
    if target_kcal < floor:
        return False, "below_floor"
    if maintenance - target_kcal > MAX_DAILY_DEFICIT:
        return False, "deficit_too_large"
    return True, None


def clamp_target(target_kcal: float, sex: str, maintenance: float) -> float:
    """Largest safe target <= requested (never below floor, never >500 below maintenance)."""
    floor = calorie_floor(sex)
    min_allowed = max(floor, maintenance - MAX_DAILY_DEFICIT)
    return max(target_kcal, min_allowed)


def group_by_local_day(rows: list[dict], tz_name: str) -> dict[date, float]:
    """Group food_log rows (eaten_at as UTC ISO strings) into local-day kcal totals."""
    tz = ZoneInfo(tz_name)
    totals: dict[date, float] = {}
    for row in rows:
        dt = datetime.fromisoformat(row["eaten_at"].replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        local_day = dt.astimezone(tz).date()
        totals[local_day] = totals.get(local_day, 0.0) + float(row["kcal"] or 0)
    return totals


def week_summary(day_totals: dict[date, float], today: date,
                 target: float) -> list[dict]:
    """7 days ending today (local): [{day, kcal, bar}], plus avg/balance keys."""
    days = [today - timedelta(days=i) for i in range(6, -1, -1)]
    entries = [{"day": d, "kcal": round(day_totals.get(d, 0.0), 1)} for d in days]
    peak = max([e["kcal"] for e in entries] + [1])
    for e in entries:
        filled = int(round(e["kcal"] / peak * 10)) if peak > 0 else 0
        e["bar"] = "█" * filled + "░" * (10 - filled)
    return entries


def average_surplus_deficit(entries: list[dict], target: float) -> float:
    """Average daily (intake - target). Positive = surplus, negative = deficit."""
    if not entries:
        return 0.0
    avg_intake = sum(e["kcal"] for e in entries) / len(entries)
    return avg_intake - target


def weekly_averages(day_totals: dict[date, float], today: date,
                    weeks: int = 4) -> list[dict]:
    """Bucket daily totals into ISO weeks (Mon-Sun) for the trend line."""
    out = []
    for w in range(weeks - 1, -1, -1):
        week_end = today - timedelta(weeks=w)
        week_start = week_end - timedelta(days=6)
        vals = [day_totals.get(week_start + timedelta(days=i), 0.0) for i in range(7)]
        days_with_data = sum(1 for v in vals if v > 0)
        avg = sum(vals) / 7
        out.append({
            "label": f"{week_start:%m/%d}-{week_end:%m/%d}",
            "avg": round(avg),
            "days_with_data": days_with_data,
        })
    return out


def week_window(today: date) -> list[date]:
    """7-day card window: 4 past + today + 2 upcoming (always shows both)."""
    return [today + timedelta(days=i) for i in range(-4, 3)]


def group_doses_by_local_day(rows: list[dict],
                             tz_name: str) -> dict[date, list[dict]]:
    """Group dose_event rows (scheduled_for as UTC ISO) into local-day lists."""
    tz = ZoneInfo(tz_name)
    out: dict[date, list[dict]] = {}
    for row in rows:
        dt = datetime.fromisoformat(row["scheduled_for"].replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        local_day = dt.astimezone(tz).date()
        out.setdefault(local_day, []).append(row)
    return out


def med_day_counts(doses: list[dict], now: Optional[datetime] = None) -> dict:
    """Count dose statuses for card display.

    pending/reminded with scheduled_for in the future → upcoming;
    pending/reminded already due → not_done (awaiting confirmation).
    """
    now = now or datetime.now(timezone.utc)
    counts = {"taken": 0, "missed": 0, "not_done": 0, "upcoming": 0,
              "total": len(doses)}
    for d in doses:
        status = d.get("status") or ""
        if status == "taken":
            counts["taken"] += 1
        elif status == "missed":
            counts["missed"] += 1
        else:
            sched = datetime.fromisoformat(
                (d.get("scheduled_for") or "").replace("Z", "+00:00"))
            if sched.tzinfo is None:
                sched = sched.replace(tzinfo=timezone.utc)
            if sched > now:
                counts["upcoming"] += 1
            else:
                counts["not_done"] += 1
    return counts


def med_status_text(counts: dict, th: bool) -> str:
    """Compact med line for a day card, e.g. '✓2 ✗1 …1 ↑3'."""
    if counts["total"] == 0:
        return "—"
    parts: list[str] = []
    if counts["taken"]:
        parts.append(f"✓{counts['taken']}")
    if counts["missed"]:
        parts.append(f"✗{counts['missed']}")
    if counts["not_done"]:
        parts.append(f"…{counts['not_done']}")
    if counts["upcoming"]:
        parts.append(f"↑{counts['upcoming']}")
    label = "ยานับวันนี้" if th else "Meds"
    return f"{label}: " + " ".join(parts)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _get_profile(user_id: str) -> Optional[dict]:
    with db.db() as conn:
        row = conn.execute(
            "SELECT * FROM user_profile WHERE user_id = ?", (user_id,)
        ).fetchone()
    return db.row_to_dict(row)


def _local_today(tz_name: str) -> date:
    return datetime.now(timezone.utc).astimezone(ZoneInfo(tz_name)).date()


def _profile_or_default(user_id: str) -> tuple[Optional[dict], str]:
    profile = _get_profile(user_id)
    tz = (profile or {}).get("timezone") or settings.default_timezone
    return profile, tz


def _parse_number(text: str) -> Optional[float]:
    cleaned = text.strip().replace(",", "").replace("กิโลกรัม", "").replace("kg", "")
    cleaned = cleaned.replace("ซม.", "").replace("cm", "").strip()
    try:
        return float(cleaned)
    except ValueError:
        return None


def _target_reason_text(reason: Optional[str], lang: str) -> str:
    th = lang == "th"
    if reason == "below_floor":
        return ("เป้าหมายต่ำกว่าเกณฑ์ขั้นต่ำเพื่อความปลอดภัย "
                "(ผู้หญิง 1,200 / ผู้ชาย 1,500 กิโลแคลอรีต่อวัน) "
                "หากต้องการลดน้ำหนักจริง ๆ ควรปรึกษาแพทย์หรือนักโภชนาการนะคะ"
                if th else
                "That target is below the safety floor (1,200 kcal/day for women, "
                "1,500 for men). For weight loss please speak to a doctor or dietitian.")
    if reason == "deficit_too_large":
        return ("เป้าหมายต่ำกว่าแคลอรีที่ร่างกายต้องการมากกว่า 500 แคลอรีต่อวัน "
                "กรุณาเลือกเป้าหมายที่สูงขึ้น หรือปรึกษาแพทย์/นักโภชนาการ"
                if th else
                "That target is more than 500 kcal/day below maintenance. "
                "Please pick a higher target, or speak to a doctor or dietitian.")
    return ("กรุณาใส่ตัวเลขที่ถูกต้อง" if th else "Please enter a valid number.")


# ---------------------------------------------------------------------------
# Save a scan to the log
# ---------------------------------------------------------------------------


def save_meal(event, params: dict) -> None:
    user_id = event.source.user_id
    lang = db.get_lang(user_id)
    message_id = params.get("mid", "")
    payload = db.pop_pending_scan(user_id, message_id)
    if payload is None:
        text = ("ไม่พบผลการสแกนที่จะบันทึก (หมดอายุ 30 นาที) "
                "กรุณาสแกนใหม่อีกครั้งนะคะ" if lang == "th"
                else "No recent scan to save (it expires after 30 min). Please scan again.")
        line_client_reply(event, text)
        return

    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    saved = []
    with db.db() as conn:
        for item in payload.get("items", []):
            name = item.get("name_th") or item.get("name_en") or "meal"
            conn.execute(
                """INSERT INTO food_log
                   (user_id, eaten_at, dish_name, estimated_grams, kcal,
                    protein_g, carbs_g, fat_g, source, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (user_id, now_iso, name, item.get("estimated_grams"),
                 float(item.get("calories_kcal") or 0),
                 item.get("protein_g"), item.get("carbs_g"), item.get("fat_g"),
                 item.get("source", "ai_estimate"), now_iso),
            )
            saved.append(name)
    if lang == "th":
        text = f"บันทึกแล้วค่ะ ✅ ({', '.join(saved)})\nดูสรุปรายวันได้ที่ปุ่ม My Food Log"
    else:
        text = f"Saved ✅ ({', '.join(saved)})\nSee your daily summary in My Food Log."
    line_client_reply(event, text)


def line_client_reply(event, text: str) -> None:
    from app.line_client import safe_reply
    safe_reply(event.reply_token, [TextMessage(text=text)])


# ---------------------------------------------------------------------------
# Onboarding
# ---------------------------------------------------------------------------


def open_log(event, params: dict) -> None:
    user_id = event.source.user_id
    profile = _get_profile(user_id)
    if profile is None:
        _start_onboarding(event, user_id)
        return
    _reply_today(event, user_id, profile)


def change_details(event, params: dict) -> None:
    """Let the user pick one profile field to change."""
    user_id = event.source.user_id
    if _get_profile(user_id) is None:
        _start_onboarding(event, user_id)
        return
    db.clear_state(user_id)
    th = db.get_lang(user_id) == "th"
    text = "ต้องการแก้ไขข้อมูลส่วนไหนคะ?" if th else "Which detail would you like to change?"
    categories = ([
        ("ส่วนสูง", "height"), ("น้ำหนัก", "weight"),
        ("ระดับกิจกรรม", "activity"), ("เป้าหมาย", "goal"),
        ("เพศ", "sex"), ("ชื่อ", "name"),
    ] if th else [
        ("Height", "height"), ("Weight", "weight"),
        ("Activity level", "activity"), ("Goal", "goal"),
        ("Sex", "sex"), ("Name", "name"),
    ])
    quick = QuickReply(items=[
        QuickReplyItem(action=PostbackAction(
            label=label,
            data=f"action=details_edit_field&field={field}"))
        for label, field in categories
    ])
    from app.line_client import safe_reply
    safe_reply(event.reply_token, [TextMessage(text=text, quick_reply=quick)])


def details_edit_field(event, params: dict) -> None:
    """Open only the selected profile category's editor."""
    user_id = event.source.user_id
    if _get_profile(user_id) is None:
        _start_onboarding(event, user_id)
        return
    field = params.get("field", "")
    if field == "activity":
        details_activity_options(event, {})
        return
    if field == "goal":
        th = db.get_lang(user_id) == "th"
        text = "ต้องการตั้งเป้าหมายแบบไหนคะ?" if th else "What is your goal?"
        choices = ([ ("ลดน้ำหนัก", "lose"), ("รักษาน้ำหนัก", "maintain"), ("เพิ่มน้ำหนัก", "gain") ] if th else
                   [("Lose weight", "lose"), ("Maintain weight", "maintain"), ("Gain weight", "gain")])
        quick = QuickReply(items=[QuickReplyItem(action=PostbackAction(
            label=label, data=f"action=details_set_value&field=goal&v={value}"))
            for label, value in choices])
        from app.line_client import safe_reply
        safe_reply(event.reply_token, [TextMessage(text=text, quick_reply=quick)])
        return
    if field not in {"sex", "height", "weight", "name"}:
        return
    if field == "name":
        th = db.get_lang(user_id) == "th"
        db.set_state(user_id, STATE_DETAILS_TEXT_EDIT, {"field": "name"},
                     ttl_seconds=DETAILS_STATE_TTL_SECONDS)
        line_client_reply(event, "ส่งชื่อใหม่ได้เลยค่ะ" if th else "Send your new name.")
        return
    if field == "sex":
        th = db.get_lang(user_id) == "th"
        text = "ต้องการระบุเพศเป็นอะไรคะ?" if th else "Which sex should I use for your profile?"
        choices = ([ ("หญิง", "female"), ("ชาย", "male"), ("อื่นๆ", "other") ] if th else
                   [("Female", "female"), ("Male", "male"), ("Other", "other")])
        quick = QuickReply(items=[QuickReplyItem(action=PostbackAction(
            label=label, data=f"action=details_set_value&field=sex&v={value}"))
            for label, value in choices])
        from app.line_client import safe_reply
        safe_reply(event.reply_token, [TextMessage(text=text, quick_reply=quick)])
        return

    limits = {"height": HEIGHT_CM_RANGE, "weight": WEIGHT_KG_RANGE}
    lo, hi = limits[field]
    th = db.get_lang(user_id) == "th"
    if field == "height":
        prompt = (f"ส่งส่วนสูงใหม่ ({lo:.0f}-{hi:.0f} ซม.)" if th else
                  f"Send your new height ({lo:.0f}-{hi:.0f} cm).")
    else:
        prompt = (f"ส่งน้ำหนักใหม่ ({lo:.0f}-{hi:.0f} กก.)" if th else
                  f"Send your new weight ({lo:.0f}-{hi:.0f} kg).")
    db.set_state(user_id, STATE_DETAILS_TEXT_EDIT, {"field": field},
                 ttl_seconds=DETAILS_STATE_TTL_SECONDS)
    line_client_reply(event, prompt)


def details_set_value(event, params: dict) -> None:
    """Save one button-selected profile value (currently sex)."""
    user_id = event.source.user_id
    field, value = params.get("field", ""), params.get("v", "")
    if field == "sex" and value in {"female", "male", "other"}:
        _save_profile_detail(event, field, value)
    elif field == "goal" and value in {"lose", "maintain", "gain"}:
        from app.web.api import _save_prefs
        _save_prefs(user_id, goal=value)
        db.clear_state(user_id)
        th = db.get_lang(user_id) == "th"
        label = ({"lose": "ลดน้ำหนัก", "maintain": "รักษาน้ำหนัก", "gain": "เพิ่มน้ำหนัก"}[value]
                 if th else {"lose": "Lose weight", "maintain": "Maintain weight", "gain": "Gain weight"}[value])
        line_client_reply(event, (f"อัปเดตเป้าหมายแล้ว ✅ {label}" if th else f"Goal updated ✅ {label}"))
    else:
        return


def details_text_edit(event, text: str) -> None:
    """Validate and save a single numeric profile field."""
    user_id = event.source.user_id
    state, data = db.get_state(user_id)
    if state != STATE_DETAILS_TEXT_EDIT or not data:
        return
    field = data.get("field")
    if field == "name":
        name = text.strip()
        if not name or len(name) > 60:
            line_client_reply(event, "กรุณาใส่ชื่อ 1-60 ตัวอักษร" if db.get_lang(user_id) == "th"
                              else "Please enter a name between 1 and 60 characters.")
            return
        from app.web.api import _save_prefs
        _save_prefs(user_id, display_name=name)
        db.clear_state(user_id)
        line_client_reply(event, (f"อัปเดตชื่อแล้ว ✅ {name}" if db.get_lang(user_id) == "th"
                                  else f"Name updated ✅ {name}"))
        return
    limits = {"height": HEIGHT_CM_RANGE, "weight": WEIGHT_KG_RANGE}
    if field not in limits:
        db.clear_state(user_id)
        return
    value = _parse_number(text)
    lo, hi = limits[field]
    if value is None or not lo <= value <= hi:
        th = db.get_lang(user_id) == "th"
        unit = {"height": " ซม." if th else " cm",
                "weight": " กก." if th else " kg"}[field]
        line_client_reply(event, (f"กรุณาใส่ค่าระหว่าง {lo:g}-{hi:g}{unit}" if th else
                                  f"Please enter a value between {lo:g} and {hi:g}{unit}."))
        return
    _save_profile_detail(event, field, value)


def _save_profile_detail(event, field: str, value) -> None:
    user_id = event.source.user_id
    profile = _get_profile(user_id)
    if profile is None:
        db.clear_state(user_id)
        return
    columns = {"sex", "age", "height_cm", "weight_kg", "activity_level"}
    column = {"height": "height_cm", "weight": "weight_kg"}.get(field, field)
    if column not in columns:
        return
    values = {"sex": profile["sex"], "age": profile["age"],
              "height_cm": profile["height_cm"], "weight_kg": profile["weight_kg"],
              "activity_level": profile["activity_level"]}
    values[column] = value
    maintenance = maintenance_calories(values["sex"], values["age"],
                                       values["height_cm"], values["weight_kg"],
                                       values["activity_level"])
    target = clamp_target(float(profile["daily_target_kcal"]), values["sex"], maintenance)
    with db.db() as conn:
        conn.execute(
            f"UPDATE user_profile SET {column} = ?, daily_target_kcal = ?, updated_at = ? "
            "WHERE user_id = ?",
            (value, round(target), int(time.time()), user_id),
        )
    db.clear_state(user_id)
    th = db.get_lang(user_id) == "th"
    names = ({"sex": "เพศ", "age": "อายุ", "height_cm": "ส่วนสูง",
              "weight_kg": "น้ำหนัก"} if th else
             {"sex": "Sex", "age": "Age", "height_cm": "Height", "weight_kg": "Weight"})
    display_value = ("หญิง" if th and value == "female" else
                     "ชาย" if th and value == "male" else
                     "อื่นๆ" if th and value == "other" else str(value))
    message = (f"อัปเดต{names[column]}แล้ว ✅ {display_value}\nเป้าหมายแคลอรี: {round(target):,} kcal/วัน"
               if th else
               f"{names[column]} updated ✅ {display_value}\nDaily calorie target: {round(target):,} kcal")
    line_client_reply(event, message)


def details_activity_options(event, params: dict) -> None:
    """Show the same activity choices used during profile setup."""
    if _get_profile(event.source.user_id) is None:
        _start_onboarding(event, event.source.user_id)
        return
    th = db.get_lang(event.source.user_id) == "th"
    text = ("กิจกรรมในแต่ละวันของคุณเป็นแบบไหนคะ?" if th else
            "How active are you day-to-day?")
    labels = ([ ("นั่งทำงานเป็นส่วนใหญ่", "sedentary"),
                ("ออกกำลังกายเบาๆ", "light"),
                ("ออกกำลังกายปานกลาง", "moderate"),
                ("ออกกำลังกายหนัก", "active") ] if th else
              [("Mostly sitting", "sedentary"),
               ("Light exercise", "light"),
               ("Moderate exercise", "moderate"),
               ("Very active", "active")])
    quick = QuickReply(items=[QuickReplyItem(action=PostbackAction(
        label=label, data=f"action=details_set_activity&v={value}"))
        for label, value in labels])
    from app.line_client import safe_reply
    safe_reply(event.reply_token, [TextMessage(text=text, quick_reply=quick)])


def details_set_activity(event, params: dict) -> None:
    """Save the selected activity level and recheck the existing calorie target."""
    user_id = event.source.user_id
    profile = _get_profile(user_id)
    if profile is None:
        _start_onboarding(event, user_id)
        return
    activity = params.get("v", "")
    if activity not in ACTIVITY_MULTIPLIERS:
        return
    maintenance = maintenance_calories(
        profile["sex"], profile["age"], profile["height_cm"],
        profile["weight_kg"], activity)
    target = clamp_target(profile["daily_target_kcal"], profile["sex"], maintenance)
    with db.db() as conn:
        conn.execute(
            "UPDATE user_profile SET activity_level = ?, daily_target_kcal = ?, updated_at = ? "
            "WHERE user_id = ?",
            (activity, round(target), int(time.time()), user_id),
        )
    th = db.get_lang(user_id) == "th"
    names = ({"sedentary": "นั่งทำงานเป็นส่วนใหญ่", "light": "ออกกำลังกายเบาๆ",
              "moderate": "ออกกำลังกายปานกลาง", "active": "ออกกำลังกายหนัก"}
             if th else
             {"sedentary": "Mostly sitting", "light": "Light exercise",
              "moderate": "Moderate exercise", "active": "Very active"})
    text = (f"อัปเดตกิจกรรมแล้ว ✅ {names[activity]}\nเป้าหมายแคลอรี: {round(target):,} kcal/วัน"
            if th else
            f"Activity updated ✅ {names[activity]}\nDaily calorie target: {round(target):,} kcal")
    line_client_reply(event, text)


def _start_onboarding(event, user_id: str) -> None:
    lang = db.get_lang(user_id)
    db.set_state(user_id, STATE_LOG_ONBOARDING,
                 {"step": "sex"}, ttl_seconds=ONBOARDING_STATE_TTL_SECONDS)
    question = ("ตั้งค่าโปรไฟล์ก่อนนะคะ — คุณระบุเพศอะไร?"
                if lang == "th" else "Let's set up your profile — what's your sex?")
    quick = QuickReply(items=[
        QuickReplyItem(action=PostbackAction(label="Female" if lang != "th" else "หญิง",
                                             data="action=log_onboard_sex&v=female")),
        QuickReplyItem(action=PostbackAction(label="Male" if lang != "th" else "ชาย",
                                             data="action=log_onboard_sex&v=male")),
        QuickReplyItem(action=PostbackAction(label="Other" if lang != "th" else "อื่นๆ",
                                             data="action=log_onboard_sex&v=other")),
    ])
    from app.line_client import safe_reply
    safe_reply(event.reply_token, [TextMessage(text=question, quick_reply=quick)])


def onboard_sex(event, params: dict) -> None:
    user_id = event.source.user_id
    state, data = db.get_state(user_id)
    if state != STATE_LOG_ONBOARDING:
        return
    data = data or {}
    data["sex"] = params.get("v", "other")
    data["step"] = "age"
    db.set_state_data(user_id, data)
    lang = db.get_lang(user_id)
    lo, hi = AGE_RANGE
    text = (f"อายุเท่าไรคะ? ({lo}-{hi} ปี) ส่งเป็นตัวเลขได้เลย"
            if lang == "th" else f"How old are you? ({lo}-{hi}) — send a number")
    line_client_reply(event, text)


def onboard_text(event, text: str) -> None:
    """Text input while in onboarding: age -> height -> weight."""
    user_id = event.source.user_id
    state, data = db.get_state(user_id)
    if state != STATE_LOG_ONBOARDING or not data:
        return
    lang = db.get_lang(user_id)
    step = data.get("step")
    value = _parse_number(text)
    th = lang == "th"

    if step == "age":
        lo, hi = AGE_RANGE
        if value is None or not (lo <= value <= hi):
            line_client_reply(event, f"กรุณาใส่อายุ {lo}-{hi} ปี" if th
                              else f"Please enter an age between {lo} and {hi}.")
            return
        data["age"] = int(value)
        data["step"] = "height"
        db.set_state_data(user_id, data)
        lo, hi = HEIGHT_CM_RANGE
        line_client_reply(event, f"สูงเท่าไรคะ? ({lo:.0f}-{hi:.0f} ซม.)" if th
                          else f"How tall are you? ({lo:.0f}-{hi:.0f} cm)")
        return

    if step == "height":
        lo, hi = HEIGHT_CM_RANGE
        if value is None or not (lo <= value <= hi):
            line_client_reply(event, f"กรุณาใส่ส่วนสูง {lo:.0f}-{hi:.0f} ซม." if th
                              else f"Please enter a height between {lo:.0f} and {hi:.0f} cm.")
            return
        data["height_cm"] = value
        data["step"] = "weight"
        db.set_state_data(user_id, data)
        lo, hi = WEIGHT_KG_RANGE
        line_client_reply(event, f"น้ำหนักเท่าไรคะ? ({lo:.0f}-{hi:.0f} กก.)" if th
                          else f"How much do you weigh? ({lo:.0f}-{hi:.0f} kg)")
        return

    if step == "weight":
        lo, hi = WEIGHT_KG_RANGE
        if value is None or not (lo <= value <= hi):
            line_client_reply(event, f"กรุณาใส่น้ำหนัก {lo:.0f}-{hi:.0f} กก." if th
                              else f"Please enter a weight between {lo:.0f} and {hi:.0f} kg.")
            return
        data["weight_kg"] = value
        data["step"] = "activity"
        db.set_state_data(user_id, data)
        question = ("ออกกำลังกายระดับไหนคะ?" if th
                    else "How active are you day-to-day?")
        labels = [("นั่งทำงานเป็นส่วนใหญ่", "sedentary"),
                  ("ออกกำลังกายเบาๆ", "light"),
                  ("ออกกำลังกายปานกลาง", "moderate"),
                  ("ออกกำลังกายหนัก", "active")]
        en_labels = [("Mostly sitting", "sedentary"),
                     ("Light exercise", "light"),
                     ("Moderate exercise", "moderate"),
                     ("Very active", "active")]
        items = [QuickReplyItem(action=PostbackAction(
            label=lab, data=f"action=log_onboard_activity&v={val}"))
            for lab, val in (labels if th else en_labels)]
        from app.line_client import safe_reply
        safe_reply(event.reply_token,
                   [TextMessage(text=question, quick_reply=QuickReply(items=items))])
        return


def onboard_activity(event, params: dict) -> None:
    user_id = event.source.user_id
    state, data = db.get_state(user_id)
    if state != STATE_LOG_ONBOARDING or not data:
        return
    lang = db.get_lang(user_id)
    activity = params.get("v", "sedentary")
    if activity not in ACTIVITY_MULTIPLIERS:
        activity = "sedentary"
    data["activity_level"] = activity
    data["step"] = "confirm"
    db.set_state_data(user_id, data)

    maintenance = maintenance_calories(
        data["sex"], data["age"], data["height_cm"], data["weight_kg"], activity)
    floor = calorie_floor(data["sex"])
    proposed = max(round(maintenance), floor)
    data["proposed_target"] = proposed
    db.set_state_data(user_id, data)

    th = lang == "th"
    text = (
        f"แคลอรีที่ร่างกายต้องการต่อวัน ≈ {round(maintenance)} kcal\n"
        f"เป้าหมายที่แนะนำ: {proposed} kcal/วัน\n\n"
        "ทั่วไปนี้เป็นข้อมูลเบื้องต้น ไม่ใช่คำแนะนำทางการแพทย์หรือโภชนาการ"
        if th else
        f"Your maintenance is ≈ {round(maintenance)} kcal/day\n"
        f"Proposed target: {proposed} kcal/day\n\n"
        "This is general information, not medical or dietary advice."
    )
    quick = QuickReply(items=[
        QuickReplyItem(action=PostbackAction(
            label="ใช้เป้าหมายนี้" if th else "Use this target",
            data="action=log_onboard_confirm&v=use")),
        QuickReplyItem(action=PostbackAction(
            label="ตั้งเอง" if th else "Set my own",
            data="action=log_onboard_confirm&v=manual")),
    ])
    from app.line_client import safe_reply
    safe_reply(event.reply_token, [TextMessage(text=text, quick_reply=quick)])


def onboard_confirm(event, params: dict) -> None:
    user_id = event.source.user_id
    state, data = db.get_state(user_id)
    if state != STATE_LOG_ONBOARDING or not data:
        return
    lang = db.get_lang(user_id)
    th = lang == "th"

    if params.get("v") == "manual":
        data["step"] = "target"
        db.set_state_data(user_id, data)
        floor = calorie_floor(data["sex"])
        line_client_reply(
            event,
            f"พิมพ์เป้าหมายแคลอรีต่อวันของคุณ (ต่ำสุด {floor:,})" if th
            else f"Type your daily calorie target (minimum {floor:,}).")
        return

    # Use the proposed target.
    maintenance = maintenance_calories(
        data["sex"], data["age"], data["height_cm"], data["weight_kg"],
        data["activity_level"])
    target = clamp_target(data.get("proposed_target", maintenance),
                          data["sex"], maintenance)
    _save_profile(user_id, data, target)
    db.clear_state(user_id)
    line_client_reply(
        event,
        f"บันทึกโปรไฟล์แล้ว ✅ เป้าหมาย {round(target):,} kcal/วัน" if th
        else f"Profile saved ✅ Target: {round(target):,} kcal/day")


def edit_target_start(event, params: dict) -> None:
    user_id = event.source.user_id
    profile = _get_profile(user_id)
    if profile is None:
        _start_onboarding(event, user_id)
        return
    lang = db.get_lang(user_id)
    db.set_state(user_id, STATE_LOG_TARGET_EDIT, None,
                 ttl_seconds=ONBOARDING_STATE_TTL_SECONDS)
    floor = calorie_floor(profile["sex"])
    text = (f"พิมพ์เป้าหมายแคลอรีต่อวันใหม่ (ต่ำสุด {floor:,})" if lang == "th"
            else f"Type a new daily calorie target (minimum {floor:,}).")
    line_client_reply(event, text)


def set_target_text(event, text: str) -> None:
    user_id = event.source.user_id
    state, _ = db.get_state(user_id)
    if state != STATE_LOG_TARGET_EDIT:
        return
    set_target_manual(event, {"v": text})


def set_target_manual(event, params: dict) -> None:
    user_id = event.source.user_id
    profile = _get_profile(user_id)
    if profile is None:
        return
    lang = db.get_lang(user_id)
    th = lang == "th"
    value = _parse_number(params.get("v", ""))
    if value is None:
        line_client_reply(event, _target_reason_text("out_of_range", lang))
        return
    maintenance = maintenance_calories(
        profile["sex"], profile["age"], profile["height_cm"],
        profile["weight_kg"], profile["activity_level"])
    ok, reason = validate_target(value, profile["sex"], maintenance)
    if not ok:
        line_client_reply(event, _target_reason_text(reason, lang))
        return
    now = int(time.time())
    with db.db() as conn:
        conn.execute(
            "UPDATE user_profile SET daily_target_kcal = ?, updated_at = ? "
            "WHERE user_id = ?",
            (round(value), now, user_id),
        )
    db.clear_state(user_id)
    line_client_reply(
        event,
        f"อัปเดตเป้าหมายแล้ว ✅ {round(value):,} kcal/วัน" if th
        else f"Target updated ✅ {round(value):,} kcal/day")


def _save_profile(user_id: str, data: dict, target: float) -> None:
    now = int(time.time())
    with db.db() as conn:
        conn.execute(
            """INSERT INTO user_profile
               (user_id, sex, age, height_cm, weight_kg, activity_level,
                timezone, daily_target_kcal, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(user_id) DO UPDATE SET
                 sex=excluded.sex, age=excluded.age, height_cm=excluded.height_cm,
                 weight_kg=excluded.weight_kg, activity_level=excluded.activity_level,
                 daily_target_kcal=excluded.daily_target_kcal,
                 updated_at=excluded.updated_at""",
            (user_id, data["sex"], data["age"], data["height_cm"],
             data["weight_kg"], data["activity_level"], settings.default_timezone,
             round(target), now, now),
        )


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------


def _fetch_entries(user_id: str, since_iso: str) -> list[dict]:
    with db.db() as conn:
        rows = conn.execute(
            "SELECT * FROM food_log WHERE user_id = ? AND eaten_at >= ? "
            "ORDER BY eaten_at",
            (user_id, since_iso),
        ).fetchall()
    return [db.row_to_dict(r) for r in rows]


def _fetch_doses(user_id: str, since_iso: str, until_iso: str) -> list[dict]:
    with db.db() as conn:
        rows = conn.execute(
            """SELECT de.id, de.scheduled_for, de.status, de.confirmed_at,
                      de.confirmation_method, m.name AS med_name,
                      m.requires_video_confirmation
               FROM dose_event de
               JOIN medication m ON m.id = de.medication_id
               WHERE m.user_id = ?
                 AND de.scheduled_for >= ? AND de.scheduled_for < ?
               ORDER BY de.scheduled_for""",
            (user_id, since_iso, until_iso),
        ).fetchall()
    return [db.row_to_dict(r) for r in rows]


def _local_day_bounds(day: date, tz_name: str) -> tuple[str, str]:
    """UTC ISO [start, end) covering one local calendar day."""
    tz = ZoneInfo(tz_name)
    start = datetime(day.year, day.month, day.day,
                     tzinfo=tz).astimezone(timezone.utc)
    end = start + timedelta(days=1)
    return (start.isoformat(timespec="seconds"),
            end.isoformat(timespec="seconds"))


def _utc_iso_days_ago(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days + 1)).isoformat(
        timespec="seconds")


def _balance_text(balance: float, lang: str) -> str:
    th = lang == "th"
    amount = f"{abs(round(balance)):,} kcal"
    if balance >= 0:
        return (f"เหลือ {amount}" if th else f"{amount} remaining")
    return (f"เกิน {amount}" if th else f"{amount} over")


def _gap(margin: str = "md") -> FlexSeparator:
    """Visual blank line. LINE rejects empty *and* whitespace-only text nodes,
    so blank lines must not be FlexText — use a separator instead."""
    return FlexSeparator(margin=margin)


def _bubble(alt: str, title: str, body_lines: list[str],
            buttons: list[tuple[str, str]]) -> FlexMessage:
    contents: list = []
    for line in body_lines:
        if not (line or "").strip():
            contents.append(_gap())
            continue
        contents.append(FlexText(text=line, size="sm", wrap=True, margin="sm"))
    button_contents = []
    for label, data in buttons:
        button_contents.append(FlexButton(
            style="secondary", height="sm",
            action=PostbackAction(label=label, data=data)))
    # Two buttons per row.
    rows = [button_contents[i:i + 2] for i in range(0, len(button_contents), 2)]
    if rows:
        contents.append(FlexBox(layout="vertical", spacing="sm", margin="md",
                                contents=[FlexBox(
                                    layout="horizontal", spacing="sm",
                                    contents=row) for row in rows]))
    bubble = FlexBubble(
        body=FlexBox(layout="vertical", contents=[
            FlexText(text=title, weight="bold", size="lg", wrap=True),
            *contents,
        ]),
    )
    return FlexMessage(alt_text=alt, contents=bubble)


def _reply(event, message: Message) -> None:
    from app.line_client import safe_reply
    safe_reply(event.reply_token, [message])


def _reply_today(event, user_id: str, profile: dict) -> None:
    lang = db.get_lang(user_id)
    th = lang == "th"
    tz = profile.get("timezone") or settings.default_timezone
    today = _local_today(tz)
    # Fetch from start of local day in UTC.
    local_start = datetime(today.year, today.month, today.day,
                           tzinfo=ZoneInfo(tz)).astimezone(timezone.utc)
    entries = _fetch_entries(user_id, local_start.isoformat(timespec="seconds"))
    day_totals = group_by_local_day(entries, tz)
    total = day_totals.get(today, 0.0)
    target = float(profile["daily_target_kcal"])
    balance = target - total

    body = [
        f"📅 {today:%Y-%m-%d}",
        "",
    ]
    if entries:
        for row in entries:
            name = row["dish_name"]
            kcal = round(row["kcal"])
            grams = f" (~{row['estimated_grams']} g)" if row["estimated_grams"] else ""
            body.append(f"• {name}{grams} — {kcal:,} kcal")
    else:
        body.append("—" if th else "No meals logged yet.")
    body += [
        "",
        f"รวม / Total: {round(total):,} kcal",
        f"เป้าหมาย / Target: {round(target):,} kcal",
        f"{_balance_text(balance, lang)}",
        "",
        "ตัวเลขเป็นการประมาณการ ไม่ใช่คำแนะนำทางการแพทย์"
        if th else "Estimates only — not medical or dietary advice.",
    ]
    buttons = [
        ("สัปดาห์นี้" if th else "This week", "action=log_week"),
        ("30 วัน" if th else "Last 30 days", "action=log_month"),
        ("แก้เป้าหมาย" if th else "Edit target", "action=log_edit_target"),
        ("ลบรายการ" if th else "Delete an entry", "action=log_delete_entry"),
    ]
    _reply(event, _bubble(
        "My Food Log" if not th else "บันทึกอาหารของฉัน",
        "My Food Log" if not th else "📖 บันทึกอาหารของฉัน",
        body, buttons))


def week_view(event, params: dict) -> None:
    """Card carousel: weekly food, movement and medicine summary by day."""
    user_id = event.source.user_id
    profile, tz = _profile_or_default(user_id)
    if profile is None:
        _start_onboarding(event, user_id)
        return
    lang = db.get_lang(user_id)
    th = lang == "th"
    today = _local_today(tz)
    days = week_window(today)
    start_iso, _ = _local_day_bounds(days[0], tz)
    _, end_iso = _local_day_bounds(days[-1], tz)

    entries = _fetch_entries(user_id, start_iso)
    day_totals = group_by_local_day(entries, tz)
    doses = _fetch_doses(user_id, start_iso, end_iso)
    doses_by_day = group_doses_by_local_day(doses, tz)
    from app.web.exercise import daily_burned
    exercise_by_day = daily_burned(user_id, days[0], min(days[-1], today), tz)
    target = float(profile["daily_target_kcal"])

    # Weekly summary stats (food over past+today only; meds over full window).
    past_and_today = [d for d in days if d <= today]
    food_kcals = [day_totals.get(d, 0.0) for d in past_and_today]
    avg_food = sum(food_kcals) / len(past_and_today) if past_and_today else 0.0
    exercise_minutes = sum(v["minutes"] for v in exercise_by_day.values())
    exercise_kcal = sum(v["kcal"] for v in exercise_by_day.values())
    balance = avg_food - target
    med_counts = med_day_counts(doses)
    taken, missed = med_counts["taken"], med_counts["missed"]
    upcoming = med_counts["upcoming"]

    # Day-name labels.
    if th:
        day_names = ["จ.", "อ.", "พ.", "พฤ.", "ศ.", "ส.", "อา."]
    else:
        day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

    def _day_card(d: date) -> FlexBubble:
        kcal = day_totals.get(d, 0.0)
        d_doses = doses_by_day.get(d, [])
        counts = med_day_counts(d_doses)
        is_today = d == today
        is_future = d > today
        name = day_names[d.weekday()]
        title = (f"{'📌 ' if is_today else ''}{name} {d:%d/%m}"
                 + (" · วันนี้" if is_today and th else
                    " · today" if is_today else ""))
        if is_future:
            food_line = ("🍚 —" if th else "🍚 — (future)")
        elif kcal:
            food_line = f"🍚 {round(kcal):,} kcal"
        else:
            food_line = ("🍚 ยังไม่บันทึก" if th else "🍚 no meals yet")
        med_line = "💊 " + med_status_text(counts, th)
        movement = exercise_by_day.get(d, {"minutes": 0, "kcal": 0})
        move_line = (f"🏃 {round(movement['minutes'])} นาที · {round(movement['kcal'])} kcal"
                     if th else
                     f"🏃 {round(movement['minutes'])} min · {round(movement['kcal'])} kcal")
        med_kwargs: dict = {"text": med_line, "size": "sm", "margin": "sm"}
        if counts["total"] == 0:
            med_kwargs["color"] = "#888888"
        body = [
            FlexText(text=title, weight="bold", size="md", wrap=True),
            FlexText(text=food_line, size="sm", margin="sm"),
            FlexText(text=move_line, size="sm", margin="sm",
                     color="#0C9348" if movement["minutes"] else "#86918A"),
            FlexText(**med_kwargs),
        ]
        if not is_future and target:
            filled = int(round(min(kcal / target, 1.5) / 1.5 * 10))
            body.append(FlexText(text="█" * filled + "░" * (10 - filled),
                                 size="sm", color="#00B900", margin="sm"))
        body.append(FlexButton(
            style="secondary", height="sm", margin="md",
            action=PostbackAction(
                label=("ดูวันนั้น →" if th else "View day →"),
                data=f"action=log_day&d={d.isoformat()}")))
        return FlexBubble(body=FlexBox(layout="vertical", contents=body),
                          styles={"body": {"backgroundColor": "#E2F7E8" if is_today else "#FFFFFF"}})

    summary_body = [
        FlexText(text=("📊 สรุปสัปดาห์" if th else "📊 Weekly summary"),
                 weight="bold", size="lg", wrap=True),
        FlexText(text=(f"เฉลี่ยอาหาร: {round(avg_food):,} kcal"
                       if th else f"Avg food: {round(avg_food):,} kcal"),
                 size="sm", margin="sm"),
        FlexText(text=(f"เป้าหมาย: {round(target):,} kcal"
                       if th else f"Target: {round(target):,} kcal"),
                 size="sm", margin="sm"),
        FlexText(text=(f"🏃 ออกกำลังกาย {exercise_minutes} นาที · {exercise_kcal:,} kcal"
                       if th else
                       f"🏃 Exercise: {exercise_minutes} min · {exercise_kcal:,} kcal"),
                 size="sm", margin="sm", color="#0C9348"),
        FlexText(text=_balance_text(balance, lang), size="sm", margin="sm"),
        _gap(),
        FlexText(text=(f"💊 กินแล้ว {taken} · พลาด {missed} · รอ {upcoming}"
                       if th else
                       f"💊 Taken {taken} · Missed {missed} · Upcoming {upcoming}"),
                 size="sm", margin="sm"),
        _gap(),
        FlexText(text=("ตัวเลขเป็นการประมาณการ ไม่ใช่คำแนะนำทางการแพทย์"
                       if th else
                       "Estimates only — not medical or dietary advice."),
                 size="xs", color="#888888", wrap=True),
        FlexBox(layout="horizontal", spacing="sm", margin="md", contents=[
            FlexButton(style="primary", height="sm",
                       action=PostbackAction(
                           label=("วันนี้" if th else "Today"),
                           data="action=log_open")),
            FlexButton(style="secondary", height="sm",
                       action=PostbackAction(
                           label=("30 วัน" if th else "30 days"),
                           data="action=log_month")),
        ]),
    ]
    summary_bubble = FlexBubble(
        body=FlexBox(layout="vertical", contents=summary_body))

    bubbles = [summary_bubble] + [_day_card(d) for d in days]
    _reply(event, FlexMessage(
        alt_text="This week" if not th else "สัปดาห์นี้",
        contents=FlexCarousel(contents=bubbles)))


def day_view(event, params: dict) -> None:
    """Day detail: food entries + dose statuses for one calendar day."""
    user_id = event.source.user_id
    profile, tz = _profile_or_default(user_id)
    if profile is None:
        _start_onboarding(event, user_id)
        return
    lang = db.get_lang(user_id)
    th = lang == "th"
    today = _local_today(tz)
    raw = params.get("d", "")
    try:
        day = date.fromisoformat(raw)
    except ValueError:
        day = today
    start_iso, end_iso = _local_day_bounds(day, tz)

    entries = _fetch_entries(user_id, start_iso)
    # Filter to this local day (eaten_at >= start is enough with until via dose;
    # food has no upper bound here — slice by local day).
    day_entries = []
    tz_zone = ZoneInfo(tz)
    for row in entries:
        dt = datetime.fromisoformat(row["eaten_at"].replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if dt.astimezone(tz_zone).date() == day:
            day_entries.append(row)
    total = sum(float(r["kcal"] or 0) for r in day_entries)
    target = float(profile["daily_target_kcal"])

    doses = _fetch_doses(user_id, start_iso, end_iso)
    counts = med_day_counts(doses)

    day_names_th = ["จันทร์", "อังคาร", "พุธ", "พฤหัสบดี", "ศุกร์",
                    "เสาร์", "อาทิตย์"]
    day_names_en = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
                    "Saturday", "Sunday"]
    day_label = (day_names_th[day.weekday()] if th
                 else day_names_en[day.weekday()])

    body: list = [
        FlexText(text=f"📅 {day_label} {day:%d/%m/%Y}",
                 weight="bold", size="lg", wrap=True),
        _gap(),
        FlexText(text=("🍚 อาหาร" if th else "🍚 Food"),
                 weight="bold", size="md"),
    ]
    if day_entries:
        for row in day_entries:
            grams = (f" (~{row['estimated_grams']} g)"
                     if row.get("estimated_grams") else "")
            body.append(FlexText(
                text=f"• {row['dish_name']}{grams} — "
                     f"{round(row['kcal']):,} kcal",
                size="sm", wrap=True, margin="sm"))
        body.append(FlexText(
            text=(f"รวม: {round(total):,} / {round(target):,} kcal"
                  if th else
                  f"Total: {round(total):,} / {round(target):,} kcal"),
            size="sm", weight="bold", margin="sm"))
    else:
        body.append(FlexText(
            text=("— ยังไม่มีมื้ออาหาร" if th else "— no meals logged"),
            size="sm", margin="sm", color="#888888"))

    body += [
        _gap(),
        FlexText(text=("💊 ยา" if th else "💊 Medicine"),
                 weight="bold", size="md"),
    ]
    if doses:
        for d in doses:
            st = d.get("status") or ""
            t = d.get("scheduled_for") or ""
            try:
                hhmm = datetime.fromisoformat(
                    t.replace("Z", "+00:00")).astimezone(
                    tz_zone).strftime("%H:%M")
            except ValueError:
                hhmm = "??:??"
            if st == "taken":
                icon = "✅"
            elif st == "missed":
                icon = "❌"
            elif st in ("pending", "reminded"):
                sched = datetime.fromisoformat(t.replace("Z", "+00:00"))
                if sched.tzinfo is None:
                    sched = sched.replace(tzinfo=timezone.utc)
                icon = "⏳" if sched > datetime.now(timezone.utc) else "⚠️"
            else:
                icon = "•"
            body.append(FlexText(
                text=f"{icon} {d['med_name']} ({hhmm})",
                size="sm", wrap=True, margin="sm"))
        body.append(FlexText(
            text=(f"กินแล้ว {counts['taken']} · "
                  f"พลาด {counts['missed']} · "
                  f"รอ {counts['upcoming'] + counts['not_done']}"
                  if th else
                  f"Taken {counts['taken']} · Missed {counts['missed']} · "
                  f"Open {counts['upcoming'] + counts['not_done']}"),
            size="sm", weight="bold", margin="sm"))
    else:
        body.append(FlexText(
            text=("— ไม่มียา" if th else "— no medicines"),
            size="sm", margin="sm", color="#888888"))

    body.append(FlexBox(
        layout="horizontal", spacing="sm", margin="md", contents=[
            FlexButton(style="primary", height="sm",
                       action=PostbackAction(
                           label=("← สัปดาห์" if th else "← Week"),
                           data="action=log_week")),
            FlexButton(style="secondary", height="sm",
                       action=PostbackAction(
                           label=("วันนี้" if th else "Today"),
                           data="action=log_open")),
        ]))

    _reply(event, FlexMessage(
        alt_text=f"Day {day.isoformat()}",
        contents=FlexBubble(body=FlexBox(layout="vertical", contents=body))))


def month_view(event, params: dict) -> None:
    user_id = event.source.user_id
    profile, tz = _profile_or_default(user_id)
    if profile is None:
        _start_onboarding(event, user_id)
        return
    lang = db.get_lang(user_id)
    th = lang == "th"
    today = _local_today(tz)
    entries = _fetch_entries(user_id, _utc_iso_days_ago(30))
    day_totals = group_by_local_day(entries, tz)
    target = float(profile["daily_target_kcal"])
    weeks = weekly_averages(day_totals, today, weeks=4)
    entries30 = [{"kcal": v} for v in day_totals.values()]
    balance = average_surplus_deficit(entries30, target) if entries30 else 0.0

    body = [""]
    for w in weeks:
        body.append(f"{w['label']}: {w['avg']:,} kcal/วัน"
                    if th else f"{w['label']}: {w['avg']:,} kcal/day")
    body += [
        "",
        (f"เฉลี่ย 30 วัน: {round(sum(w['avg'] for w in weeks) / len(weeks)):,} kcal/วัน"
         if th else
         f"30-day weekly trend avg: "
         f"{round(sum(w['avg'] for w in weeks) / len(weeks)):,} kcal/day"),
        f"เฉลี่ยส่วนต่าง / Avg balance: "
        f"{round(balance):+,} kcal "
        f"({'surplus' if balance >= 0 else 'deficit'})",
        "",
        "ตัวเลขเป็นการประมาณการ ไม่ใช่คำแนะนำทางการแพทย์"
        if th else "Estimates only — not medical or dietary advice.",
    ]
    _reply(event, _bubble(
        "Last 30 days" if not th else "30 วันล่าสุด",
        "📈 " + ("30 วันล่าสุด" if th else "Last 30 days"),
        body,
        [("วันนี้" if th else "Today", "action=log_open"),
         ("สัปดาห์นี้" if th else "This week", "action=log_week")]))


# ---------------------------------------------------------------------------
# Entry deletion
# ---------------------------------------------------------------------------


def delete_entry_list(event, params: dict) -> None:
    user_id = event.source.user_id
    profile, tz = _profile_or_default(user_id)
    if profile is None:
        return
    lang = db.get_lang(user_id)
    th = lang == "th"
    entries = _fetch_entries(user_id, _utc_iso_days_ago(7))
    entries = [e for e in entries][::-1][:10]  # newest first, max 10
    if not entries:
        line_client_reply(event, "ไม่มีรายการให้ลบ" if th else "No entries to delete.")
        return
    body = [""]
    buttons = []
    for e in entries:
        body.append(f"• {e['dish_name']} — {round(e['kcal']):,} kcal "
                    f"({e['eaten_at'][5:10]})")
        buttons.append((f"ลบ: {e['dish_name'][:14]}" if th else
                        f"Delete: {e['dish_name'][:14]}",
                        f"action=log_delete_do&id={e['id']}"))
    _reply(event, _bubble(
        "Delete an entry" if not th else "ลบรายการ",
        "🗑 " + ("ลบรายการ" if th else "Delete an entry"),
        body, buttons))


def delete_entry_do(event, params: dict) -> None:
    user_id = event.source.user_id
    lang = db.get_lang(user_id)
    entry_id = params.get("id", "")
    with db.db() as conn:
        row = conn.execute(
            "SELECT dish_name FROM food_log WHERE id = ? AND user_id = ?",
            (entry_id, user_id),
        ).fetchone()
        if row:
            conn.execute("DELETE FROM food_log WHERE id = ? AND user_id = ?",
                         (entry_id, user_id))
    if row:
        text = (f"ลบแล้ว: {row['dish_name']}" if lang == "th"
                else f"Deleted: {row['dish_name']}")
    else:
        text = "ไม่พบรายการ" if lang == "th" else "Entry not found."
    line_client_reply(event, text)


# ---------------------------------------------------------------------------
# Delete all my data
# ---------------------------------------------------------------------------


def delete_all_ask(event, params: dict) -> None:
    user_id = event.source.user_id
    lang = db.get_lang(user_id)
    th = lang == "th"
    text = ("ลบข้อมูลทั้งหมดของคุณ (โปรไฟล์ บันทึกอาหาร ยา เหตุการณ์) "
            "การดำเนินการนี้ย้อนกลับไม่ได้ ยืนยัน?" if th else
            "Delete ALL your data (profile, food log, medicines, dose events)? "
            "This cannot be undone. Confirm?")
    quick = QuickReply(items=[
        QuickReplyItem(action=PostbackAction(label="ยืนยัน" if th else "Yes, delete",
                                             data="action=delete_all_yes")),
        QuickReplyItem(action=PostbackAction(label="ยกเลิก" if th else "Cancel",
                                             data="action=log_open")),
    ])
    _reply(event, TextMessage(text=text, quick_reply=quick))


def delete_all_yes(event, params: dict) -> None:
    user_id = event.source.user_id
    lang = db.get_lang(user_id)
    db.delete_all_user_data(user_id)
    text = ("ลบข้อมูลทั้งหมดแล้วค่ะ" if lang == "th"
            else "All your data has been deleted.")
    line_client_reply(event, text)
