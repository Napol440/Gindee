"""LINE exercise logging: collect a short activity description and save it."""

import re
from datetime import datetime, timezone

from linebot.v3.messaging import FlexBubble, FlexBox, FlexMessage, FlexText, TextMessage

from app import db, line_client
from app.constants import EXERCISE_STATE_TTL_SECONDS, STATE_AWAITING_EXERCISE_LOG
from app.web.exercise import save_activity

_ACTIVITIES = {
    "walk": ("walk", "walking", "เดิน", "เดินเล่น"),
    "run": ("run", "running", "jog", "jogging", "วิ่ง"),
    "cycle": ("cycle", "cycling", "bike", "biking", "ปั่นจักรยาน", "จักรยาน"),
    "swim": ("swim", "swimming", "ว่ายน้ำ"),
    "strength": ("strength", "weights", "weight training", "gym", "เวท", "ยกน้ำหนัก"),
    "yoga": ("yoga", "โยคะ"),
    "hiit": ("hiit", "interval", "คาร์ดิโอ", "ฮิต"),
    "football": ("football", "soccer", "ฟุตบอล"),
    "badminton": ("badminton", "แบดมินตัน", "แบด"),
    "muay_thai": ("muay thai", "มวยไทย", "มวย"),
}


def start(event, params: dict) -> None:
    user_id = event.source.user_id
    db.set_state(user_id, STATE_AWAITING_EXERCISE_LOG,
                 ttl_seconds=EXERCISE_STATE_TTL_SECONDS)
    th = db.get_lang(user_id) == "th"
    prompt = ("พิมพ์กิจกรรมและระยะเวลาได้เลย เช่น “วิ่ง 30 นาที” หรือ “เดิน 45 นาที” 🏃"
              if th else
              "What activity did you do, and for how long?\n\n"
              "Send a message like “run 30 minutes” or “walk 45 minutes”. 🏃")
    line_client.safe_reply(event.reply_token, [TextMessage(text=prompt)])


def handle_text(event, user_id: str, text: str) -> bool:
    """Save an activity from `run 30 minutes`; return False for invalid input."""
    lowered = text.lower()
    activity = next((key for key, labels in _ACTIVITIES.items()
                     if any(label in lowered for label in labels)), None)
    match = re.search(r"(\d+(?:\.\d+)?)\s*(minutes?|mins?|min|นาที|ชั่วโมง|ชม\.?|hours?|hrs?|hr)", lowered)
    if not activity or not match:
        th = db.get_lang(user_id) == "th"
        hint = ("ยังอ่านกิจกรรมหรือเวลาไม่เจอค่ะ ลองพิมพ์ เช่น “วิ่ง 30 นาที” หรือ “เดิน 45 นาที”"
                if th else
                "I couldn't find the activity and duration. Try “run 30 minutes” or “walk 45 minutes”.")
        line_client.safe_reply(event.reply_token, [TextMessage(text=hint)])
        return True

    duration = float(match.group(1))
    unit = match.group(2)
    if unit.startswith(("hour", "hr", "ชม")) or unit == "ชั่วโมง":
        duration *= 60
    if duration <= 0 or duration > 600:
        th = db.get_lang(user_id) == "th"
        line_client.safe_reply(event.reply_token, [TextMessage(
            text="ระยะเวลาต้องไม่เกิน 600 นาทีค่ะ" if th else
            "Please enter a duration between 1 and 600 minutes.")])
        return True

    intensity = "hard" if any(w in lowered for w in ("hard", "intense", "หนัก", "หนักมาก")) else "moderate"
    name = next((label for label in _ACTIVITIES[activity] if label in lowered), activity.replace("_", " "))
    kcal = save_activity(user_id, activity_type=activity, name=name,
                         duration_min=duration, started_at=datetime.now(timezone.utc),
                         intensity=intensity)
    db.clear_state(user_id)
    th = db.get_lang(user_id) == "th"
    title = "บันทึกการออกกำลังกายแล้ว 💪" if th else "Exercise logged 💪"
    details = (f"{name} · {round(duration)} นาที · ประมาณ {kcal} kcal" if th else
               f"{name.title()} · {round(duration)} min · about {kcal} kcal")
    bubble = FlexBubble(
        body=FlexBox(layout="vertical", contents=[
            FlexText(text=title, weight="bold", size="lg", color="#0D1A12", wrap=True),
            FlexText(text=details, size="sm", color="#56625B", margin="md", wrap=True),
            FlexText(text=("แคลอรี่ที่เผาผลาญเป็นค่าประมาณ" if th else
                           "Calories burned are an estimate."),
                     size="xs", color="#86918A", margin="lg", wrap=True),
        ]),
        styles={"body": {"backgroundColor": "#E2F7E8"}},
    )
    line_client.safe_reply(event.reply_token, [FlexMessage(
        alt_text=title, contents=bubble)])
    return True
