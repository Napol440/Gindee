"""Interactive-style simulation: runs the real handlers with mocked LINE/LLM
APIs and prints the conversation as a chat transcript.

Usage:
    python scripts/simulate.py
"""

import base64
import hashlib
import hmac
import json
import logging
import os
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

logging.disable(logging.INFO)  # keep the transcript clean

os.environ["LINE_CHANNEL_SECRET"] = "sim-secret"
os.environ["DB_PATH"] = "data/simulate.db"
os.environ["OPENAI_API_KEY"] = "sim-key"  # never sent; LLM is mocked

# Fresh DB each run.
for suffix in ("", "-shm", "-wal"):
    p = Path(f"data/simulate.db{suffix}")
    if p.exists():
        p.unlink()

from app import db, llm, line_client  # noqa: E402

# ---------------------------------------------------------------------------
# Mock LINE transport: capture replies/pushes, print as chat bubbles
# ---------------------------------------------------------------------------

_actor = {"who": "user"}


def _render(msg) -> str:
    """Convert an SDK message object into printable text."""
    t = type(msg).__name__
    text = getattr(msg, "text", None)
    qr = getattr(msg, "quick_reply", None)
    flex = getattr(msg, "contents", None)
    out = []
    if text:
        out.append(text)
    if qr and getattr(qr, "items", None):
        labels = [i.action.label for i in qr.items]
        out.append("  [quick reply: " + " | ".join(labels) + "]")
    if flex is not None:
        alt = getattr(msg, "alt_text", "")
        # Drill into flex buttons for the transcript.
        buttons = []

        def walk(node):
            if node is None:
                return
            action = getattr(node, "action", None)
            if action is not None and hasattr(action, "label"):
                buttons.append(action.label)
            for child in getattr(node, "contents", None) or []:
                walk(child)
            for attr in ("body", "footer", "header"):
                walk(getattr(node, attr, None))

        walk(flex)
        if alt:
            out.append(f"  [flex] {alt}")
        if buttons:
            out.append("  [buttons: " + " | ".join(buttons) + "]")
    return "\n".join(out) if out else f"<{t}>"


def mock_reply(reply_token, messages):
    print("\033[36m🤖 bot:\033[0m")
    for m in messages:
        print("   " + _render(m).replace("\n", "\n   "))
    return True


def mock_push(user_id, messages):
    who = "CONTACT" if user_id == "U_CONTACT" else "bot (push)"
    print(f"\n\033[35m🔔 {who}:\033[0m")
    for m in messages:
        print("   " + _render(m).replace("\n", "\n   "))
    return True


def mock_loading(user_id, seconds=20):
    print("\033[90m   ⏳ (loading animation) ...\033[0m")


line_client.safe_reply = mock_reply
line_client.safe_push = mock_push
line_client.show_loading = mock_loading

# Content downloads return tiny fake payloads; LLM is canned below.
line_client.get_message_content = lambda mid: b"FAKE_MEDIA_BYTES"


# ---------------------------------------------------------------------------
# Mock vision LLM: return canned JSON per prompt type
# ---------------------------------------------------------------------------

FOOD_RESULT = {
    "is_food": True,
    "items": [{
        "name_en": "Pad Thai with shrimp",
        "name_th": "ผัดไทยกุ้ง",
        "estimated_grams": 300,
        "calories_kcal": 525,
        "protein_g": 21,
        "carbs_g": 72,
        "fat_g": 16.5,
    }],
    "confidence": "medium",
    "notes": "portion ~1 plate with shrimp",
}

MED_RESULT = {
    "medicines": [{
        "name": "Amlodipine 5 mg",
        "dose_text": "1 tablet",
        "instructions_text": "Take once daily after breakfast",
        "times_per_day": 1,
        "schedule": ["morning"],
        "meal_timing": "after_meal",
        "duration_days": None,
        "confidence": "high",
    }],
    "patient_name": None,
    "notes": "label clear",
}

VIDEO_RESULT = {
    "shows_medicine_or_pills": True,
    "shows_putting_in_mouth": True,
    "shows_drinking_or_swallowing_cue": True,
    "face_visible": True,
    "confidence": "high",
    "notes": "pill visible, hand to mouth, water glass",
}


def mock_vision_json(system_prompt, user_text, image_bytes=None,
                     image_mime="image/jpeg", **kw):
    if "medicine labels" in system_prompt:
        return MED_RESULT
    if "short user videos" in system_prompt:
        return VIDEO_RESULT
    return FOOD_RESULT


llm.call_vision_json = mock_vision_json
llm.call_medicine_vision_json = mock_vision_json


def mock_text_json(system_prompt, user_text, **kw):
    """Typed-meal estimates and coaching; greetings are not food."""
    if "describes what they ate" in system_prompt:
        if "ข้าว" in user_text or "rice" in user_text.lower():
            return FOOD_RESULT
        return {"is_food": False, "items": [], "confidence": "high", "notes": ""}
    return {"feedback": "ok", "swaps": [], "next_meal": "", "tip": "Drink water.",
            "sodium_mg": None, "fibre_g": None}


llm.call_text_json = mock_text_json


def no_network(*a, **kw):
    raise AssertionError("simulation must not call the real LLM")


llm.call_vision_llm = no_network

# Mock the video analyzer (ffmpeg not installed on this machine; the real
# degrade path was already shown — here we demo the happy path instead).
from app.features import video_verify  # noqa: E402
video_verify.ffmpeg_available = lambda: True
video_verify._analyze_video = lambda vb, ds: dict(VIDEO_RESULT)

# ---------------------------------------------------------------------------
# Feed events through the real webhook parser + handlers
# ---------------------------------------------------------------------------

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402

db.init_db()
client = TestClient(app)


def post(events):
    body = json.dumps({"events": events, "destination": "sim"}).encode()
    sig = base64.b64encode(
        hmac.new(b"sim-secret", body, hashlib.sha256).digest()).decode()
    r = client.post("/webhook", content=body,
                    headers={"X-Line-Signature": sig})
    assert r.status_code == 200, (r.status_code, r.text)
    return r


def base(ev_type="message", uid="U_USER"):
    return {
        "type": ev_type, "replyToken": "sim-token", "timestamp": 1,
        "mode": "active", "webhookEventId": "sim-w",
        "deliveryContext": {"isRedelivery": False},
        "source": {"type": "user", "userId": uid},
    }


def say(text):
    print(f"\n\033[32m👤 user:\033[0m {text}")
    post([{**base(), "message": {"type": "text", "id": f"m{text[:6]}",
                                 "text": text, "quoteToken": "q"}}])


def tap(label, data):
    print(f"\n\033[32m👤 user taps:\033[0m [{label}]")
    post([{**base(), "type": "postback", "postback": {"data": data}}])


def send_image(kind="food"):
    mid = {"food": "IMG_FOOD", "med": "IMG_MED"}[kind]
    print(f"\n\033[32m👤 user sends:\033[0m 📷 {kind} photo")
    post([{**base(), "message": {
        "type": "image", "id": mid, "quoteToken": "q",
        "contentProvider": {"type": "line"}}}])


def send_video():
    print("\n\033[32m👤 user sends:\033[0m 🎥 5-second video")
    post([{**base(), "message": {
        "type": "video", "id": "VID1", "quoteToken": "q", "duration": 5000,
        "contentProvider": {"type": "line"}}}])


def banner(title):
    print("\n" + "\033[1;33m" + "═" * 60)
    print(f"  {title}")
    print("═" * 60 + "\033[0m")


# ===========================================================================

banner("1 · Welcome (follow event)")
post([{**base("follow"), "follow": {"isUnblocked": False}}])

banner("2 · Food Scan → estimate → save to log")
tap("Food Scan", "action=food_scan")
send_image("food")
tap("บันทึกลงบันทึก", "action=save_meal&mid=IMG_FOOD")

banner("3 · My Food Log — onboarding")
tap("My Food Log", "action=log_open")
tap("หญิง", "action=log_onboard_sex&v=female")
say("30")
say("165")
say("60")
tap("ออกกำลังกายเบาๆ", "action=log_onboard_activity&v=light")
tap("ใช้เป้าหมายนี้", "action=log_onboard_confirm&v=use")
tap("My Food Log", "action=log_open")   # now shows the daily view
tap("สัปดาห์นี้", "action=log_week")

banner("4 · Scan Medicine → confirm → reminders")
tap("Scan Medicine", "action=med_scan")
send_image("med")
tap("แก้เวลา", "action=med_edit_times")
# Pick slot 0, set to 07:30 via DatetimePicker postback params.
print("\n\033[32m👤 user picks:\033[0m time 07:30 in picker")
post([{**base(), "type": "postback",
      "postback": {"data": "action=med_set_time&i=0&j=0",
                   "params": {"time": "07:30"}}}])
tap("ยืนยัน", "action=med_confirm")

banner("5 · Scheduler sends the reminder (push)")
from datetime import datetime, timedelta, timezone  # noqa: E402
from app import scheduler  # noqa: E402
# Backdate the dose so it is due now.
with db.db() as conn:
    row = conn.execute(
        "SELECT id FROM dose_event ORDER BY id LIMIT 1").fetchone()
    due = (datetime.now(timezone.utc) - timedelta(minutes=5)
           ).isoformat(timespec="seconds")
    conn.execute(
        "UPDATE dose_event SET scheduled_for = ? WHERE id = ?",
        (due, row["id"]))
    dose_id = row["id"]
print("\033[90m   (running one scheduler tick…)\033[0m")
scheduler.tick()

banner("6 · User confirms with the Taken button")
tap("✓ กินแล้ว", f"action=med_taken&de={dose_id}")

banner("7 · My Medicines list")
tap("My Medicines", "action=med_list")

banner("8 · Video verification (second dose)")
# Backdate next dose (distinct timestamp — unique index on med+scheduled_for)
# and require video on the medication.
due2 = (datetime.now(timezone.utc) - timedelta(minutes=4)
        ).isoformat(timespec="seconds")
with db.db() as conn:
    row = conn.execute(
        """SELECT de.id FROM dose_event de
           WHERE de.status = 'pending' AND de.id != ? ORDER BY de.id""",
        (dose_id,)).fetchone()
    if row:
        conn.execute(
            "UPDATE medication SET requires_video_confirmation = 1")
        conn.execute(
            "UPDATE dose_event SET scheduled_for = ? WHERE id = ?",
            (due2, row["id"]))
        vid_dose = row["id"]
    else:
        vid_dose = None
scheduler.tick()   # reminder with video prompt
# Consent (first video of the session).
print("\033[90m   (user would tap the video check toggle first → consent)\033[0m")
with db.db() as conn:
    conn.execute(
        "INSERT OR IGNORE INTO video_consent (user_id, consented_at) "
        "VALUES ('U_USER', 1)")
send_video()
if vid_dose:
    # If analysis passed, dose already marked; else show fallback.
    with db.db() as conn:
        st = conn.execute(
            "SELECT status, confirmation_method FROM dose_event "
            "WHERE id = ?", (vid_dose,)).fetchone()
    print(f"\033[90m   (dose {vid_dose} -> {st['status']}, "
          f"method={st['confirmation_method']})\033[0m")

banner("9 · Missed-dose follow-up + caregiver nudge (quota allows)")
two_hours_ago = (datetime.now(timezone.utc) - timedelta(hours=2)
                 ).isoformat(timespec="seconds")
with db.db() as conn:
    # Force one dose into the missed window (user never tapped Taken).
    conn.execute(
        """UPDATE dose_event SET status = 'reminded',
           reminder_sent_at = '2020-01-01T00:00:00+00:00',
           missed_followup_sent = 0, confirmed_at = NULL,
           scheduled_for = ?,
           contact_nudged = 0
           WHERE id = (
               SELECT de.id FROM dose_event de
               JOIN medication m ON m.id = de.medication_id
               WHERE m.requires_video_confirmation = 1
                 AND de.status != 'taken'
               ORDER BY de.id LIMIT 1)""",
        (two_hours_ago,))
    # Wire a consented contact for caregiver nudges.
    conn.execute(
        "INSERT OR IGNORE INTO contact_link "
        "(user_id, contact_user_id, created_at, consented) "
        "VALUES ('U_USER', 'U_CONTACT', 1, 1)")
print("\033[90m   (running one scheduler tick…)\033[0m")
scheduler.tick()

banner("10 · Language switch + delete all data")
say("สวัสดีอีกครั้ง")   # switches lang back to Thai
tap("My Food Log", "action=log_delete_all_ask")
tap("ยืนยัน", "action=delete_all_yes")

print("\n\033[1;32m" + "═" * 60)
print("  simulation complete — all handlers ran through the real webhook")
print("═" * 60 + "\033[0m")
