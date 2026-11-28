"""Scan Medicine: label photo -> LLM JSON -> mandatory confirmation -> reminders."""

import logging
import time
from datetime import date, datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from linebot.v3.messaging import (
    DatetimePickerAction,
    FlexBubble,
    FlexBox,
    FlexButton,
    FlexMessage,
    FlexText,
    PostbackAction,
    QuickReply,
    QuickReplyItem,
    TextMessage,
)

from app import constants, db, line_client, llm
from app.config import settings
from app.constants import (
    DRAFT_STATE_TTL_SECONDS,
    PHOTO_STATE_TTL_SECONDS,
    SCHEDULE_DEFAULT_TIMES,
    SCHEDULE_LABEL_ORDER,
    STATE_AWAITING_MEDICINE_PHOTO,
    STATE_MED_DRAFT,
)

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You read medicine labels from photos. Labels may be in Thai, English or both.
Copy text exactly rather than guessing; use null or "unknown" for anything not clearly legible.
NEVER invent a dose, frequency or duration.
If the image is not a medicine label, return an empty medicines list.

Return ONLY valid JSON with no markdown fences, exactly this shape:
{
  "medicines": [
    {
      "name": "...",
      "dose_text": "...",
      "instructions_text": "... (verbatim from label where possible)",
      "times_per_day": 0,
      "schedule": ["morning","noon","evening","bedtime"],
      "meal_timing": "before_meal|after_meal|with_meal|none|unknown",
      "duration_days": null,
      "confidence": "low|medium|high"
    }
  ],
  "patient_name": null,
  "notes": "anything unclear or unreadable"
}"""

_DISCLAIMER_TH = "⚠️ โปรดปฏิบัติตามคำแนะนำของเภสัชกรหรือแพทย์เสมอ — การอ่านนี้อาจผิดพลาดได้"
_DISCLAIMER_EN = ("⚠️ Always follow your pharmacist's or doctor's instructions. "
                  "This reading may contain mistakes.")


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------


def start(event, params: dict) -> None:
    user_id = event.source.user_id
    db.set_state(user_id, STATE_AWAITING_MEDICINE_PHOTO,
                 ttl_seconds=PHOTO_STATE_TTL_SECONDS)
    lang = db.get_lang(user_id)
    text = ("ส่งรูปถุงยาหรือฉลากยาที่ชัดเจนมาได้เลยค่ะ 💊\n"
            "ฉันจะช่วยอ่านตารางการกินยาให้ แล้วคุณค่อยยืนยันก่อนบันทึก"
            if lang == "th" else
            "Send a clear photo of the medicine bag or label 💊\n"
            "I'll read the schedule, then you confirm before anything is saved.")
    line_client.safe_reply(event.reply_token, [TextMessage(text=text)])


def handle_image(event, user_id: str) -> None:
    state, _ = db.get_state(user_id)
    lang = db.get_lang(user_id)
    if state != STATE_AWAITING_MEDICINE_PHOTO:
        text = ("กรุณาแตะปุ่ม Scan Medicine ก่อนแล้วส่งรูปนะคะ"
                if lang == "th" else
                "Please tap Scan Medicine first, then send the photo.")
        line_client.safe_reply(event.reply_token, [TextMessage(text=text)])
        return

    db.clear_state(user_id)
    line_client.show_loading(user_id)

    image_bytes = line_client.get_message_content(event.message.id)
    if not image_bytes:
        text = ("อ่านรูปไม่สำเร็จ กรุณาลองใหม่อีกครั้ง"
                if lang == "th" else "Couldn't read that photo. Please try again.")
        line_client.safe_reply(event.reply_token, [TextMessage(text=text)])
        return

    result = call_vision_llm(image_bytes)
    if result is None:
        text = ("อ่านฉลากไม่สำเร็จ กรุณาลองถ่ายใหม่ให้ชัดขึ้น"
                if lang == "th" else
                "Couldn't read the label. Please try a sharper photo.")
        line_client.safe_reply(event.reply_token, [TextMessage(text=text)])
        return

    medicines = result.get("medicines") or []
    if not medicines:
        notes = (result.get("notes") or "").strip()
        text = ("ไม่พบข้อมูลยาในรูปนี้" if lang == "th" else "I couldn't find any medicine in that photo.")
        if notes:
            text += f"\n\n{notes}"
        line_client.safe_reply(event.reply_token, [TextMessage(text=text)])
        return

    draft = build_draft(result)
    db.set_state(user_id, STATE_MED_DRAFT, draft,
                 ttl_seconds=DRAFT_STATE_TTL_SECONDS)
    msg = confirmation_flex(draft, lang)
    line_client.safe_reply(event.reply_token, [msg])


def call_vision_llm(image_bytes: bytes) -> Optional[dict]:
    result = llm.call_medicine_vision_json(SYSTEM_PROMPT, "Read this medicine label.",
                                  image_bytes)
    if result is None:
        return None
    if not isinstance(result.get("medicines"), list):
        return None
    result.setdefault("notes", "")
    result.setdefault("patient_name", None)
    # Drop malformed medicine entries defensively.
    cleaned = []
    for m in result["medicines"]:
        if isinstance(m, dict) and m.get("name"):
            cleaned.append(_normalize_med(m))
    result["medicines"] = cleaned
    return result


def _normalize_med(m: dict) -> dict:
    schedule = m.get("schedule")
    if not isinstance(schedule, list):
        schedule = []
    schedule = [s for s in schedule if s in SCHEDULE_LABEL_ORDER]
    meal = m.get("meal_timing")
    if meal not in ("before_meal", "after_meal", "with_meal", "none"):
        meal = "unknown"
    duration = m.get("duration_days")
    if not isinstance(duration, (int, float)) or isinstance(duration, bool):
        duration = None
    times_per_day = m.get("times_per_day")
    if not isinstance(times_per_day, int) or isinstance(times_per_day, bool):
        times_per_day = 0
    confidence = m.get("confidence")
    if confidence not in ("low", "medium", "high"):
        confidence = "low"
    return {
        "name": str(m.get("name") or "").strip(),
        "dose_text": _opt_str(m.get("dose_text")),
        "instructions_text": _opt_str(m.get("instructions_text")),
        "times_per_day": times_per_day,
        "schedule": schedule,
        "meal_timing": meal,
        "duration_days": int(duration) if duration else None,
        "confidence": confidence,
        "times": default_times(schedule, times_per_day),
    }


def _opt_str(v) -> Optional[str]:
    if v is None:
        return None
    s = str(v).strip()
    return s or None


def default_times(schedule: list[str], times_per_day: int) -> list[str]:
    """Map schedule labels to default local times; fill from times_per_day."""
    times = [SCHEDULE_DEFAULT_TIMES[l] for l in schedule
             if l in SCHEDULE_DEFAULT_TIMES]
    if not times and times_per_day > 0:
        for label in SCHEDULE_LABEL_ORDER[:times_per_day]:
            times.append(SCHEDULE_DEFAULT_TIMES[label])
    # Dedupe preserving order.
    seen = set()
    out = []
    for t in times:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def build_draft(result: dict) -> dict:
    return {
        "medicines": result.get("medicines", []),
        "patient_name": result.get("patient_name"),
        "notes": result.get("notes", ""),
    }


# ---------------------------------------------------------------------------
# Confirmation flex (mandatory before anything is saved)
# ---------------------------------------------------------------------------


def _meal_label(meal: str, th: bool) -> str:
    table = {
        "before_meal": ("ก่อนอาหาร", "before meals"),
        "after_meal": ("หลังอาหาร", "after meals"),
        "with_meal": ("พร้อมอาหาร", "with meals"),
        "none": ("ไม่ระบุ", "no meal timing"),
        "unknown": ("ไม่ชัดเจน", "unknown"),
    }
    pair = table.get(meal, table["unknown"])
    return pair[0] if th else pair[1]


def confirmation_flex(draft: dict, lang: str) -> FlexMessage:
    th = lang == "th"
    contents: list = [FlexText(
        text=("อ่านจากฉลากนี้ — กรุณาตรวจสอบอย่างละเอียด" if th
              else "I read this from your label — please check it carefully"),
        weight="bold", size="md", wrap=True)]
    for i, m in enumerate(draft["medicines"]):
        flag = " ⚠️" if m.get("confidence") == "low" else ""
        lines = [
            f"{i + 1}. {m['name']}{flag}",
            ("ขนาด/วิธีกิน: " if th else "Dose: ") + (m.get("dose_text") or ("ไม่ชัดเจน ⚠️" if th else "not legible ⚠️")),
        ]
        if m.get("instructions_text"):
            lines.append(("วิธีใช้: " if th else "Instructions: ") + m["instructions_text"])
        times_str = ", ".join(m.get("times") or []) or ("ไม่พบเวลา" if th else "no times found")
        lines.append(("เวลาเตือน: " if th else "Times: ") + times_str)
        lines.append(("มื้ออาหาร: " if th else "Meal timing: ") + _meal_label(m.get("meal_timing", "unknown"), th))
        if m.get("duration_days"):
            lines.append((f"ระยะเวลา: {m['duration_days']} วัน" if th
                          else f"Duration: {m['duration_days']} days"))
        if m.get("confidence") == "low":
            lines.append("⚠️ " + ("ความมั่นใจต่ำ — ข้อมูลบางส่วนอาจคลาดเคลื่อน" if th
                                  else "Low confidence — some fields may be wrong"))
        contents.append(FlexBox(
            layout="vertical", margin="md", spacing="xs",
            contents=[FlexText(text=l, size="sm", wrap=True) for l in lines]))
    contents.append(FlexText(text=_DISCLAIMER_TH if th else _DISCLAIMER_EN,
                             size="xs", color="#888888", wrap=True, margin="md"))
    buttons = [
        ("ยืนยัน" if th else "Confirm", "action=med_confirm"),
        ("แก้เวลา" if th else "Edit times", "action=med_edit_times"),
        ("ยกเลิก" if th else "Cancel", "action=med_cancel"),
    ]
    btn_row = FlexBox(layout="horizontal", spacing="sm", margin="md", contents=[
        FlexButton(style="primary", height="sm",
                   action=PostbackAction(label=l, data=d))
        for l, d in buttons])
    contents.append(btn_row)
    bubble = FlexBubble(body=FlexBox(layout="vertical", contents=contents))
    return FlexMessage(alt_text="Check medicine schedule" if not th
                       else "ตรวจสอบตารางกินยา", contents=bubble)


# ---------------------------------------------------------------------------
# Confirm / cancel / edit
# ---------------------------------------------------------------------------


def confirm(event, params: dict) -> None:
    user_id = event.source.user_id
    state, draft = db.get_state(user_id)
    if state != STATE_MED_DRAFT or not draft:
        return
    lang = db.get_lang(user_id)
    th = lang == "th"
    tz_name = _user_timezone(user_id)
    tz = ZoneInfo(tz_name)
    now_local = datetime.now(tz)
    now_utc = datetime.now(timezone.utc)
    # Slots older than the confirm window would be marked missed on the next
    # tick without ever being reminded — skip them at generation time.
    not_before = now_utc - timedelta(
        minutes=settings.reminder_confirm_window_minutes)
    start_date = now_local.date().isoformat()

    saved_names = []
    with db.db() as conn:
        for m in draft["medicines"]:
            end_date = None
            if m.get("duration_days"):
                end_date = (now_local.date()
                            + timedelta(days=m["duration_days"])).isoformat()
            cur = conn.execute(
                """INSERT INTO medication
                   (user_id, name, dose_text, instructions_text, meal_timing,
                    start_date, end_date, active, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)""",
                (user_id, m["name"], m.get("dose_text"),
                 m.get("instructions_text"),
                 "none" if m.get("meal_timing") == "unknown" else m["meal_timing"],
                 start_date, end_date, int(time.time())),
            )
            med_id = cur.lastrowid
            for t in m.get("times") or []:
                label = _time_label(t)
                conn.execute(
                    "INSERT INTO medication_time (medication_id, time_of_day, label) "
                    "VALUES (?, ?, ?)",
                    (med_id, t, label),
                )
            saved_names.append(m["name"])
            # Generate the first 7 days of dose events.
            generate_dose_events(conn, med_id, m.get("times") or [],
                                 now_local.date(), end_date, tz_name,
                                 not_before=not_before)

    db.clear_state(user_id)
    text = (f"บันทึกแล้ว ✅ {', '.join(saved_names)}\n"
            f"จะเตือนตามเวลาที่กำหนด" if th else
            f"Saved ✅ {', '.join(saved_names)}\nReminders scheduled as listed.")
    line_client.safe_reply(event.reply_token, [TextMessage(text=text)])


def _time_label(t: str) -> str:
    for label, default in SCHEDULE_DEFAULT_TIMES.items():
        if default == t:
            return label
    return "custom"


def cancel(event, params: dict) -> None:
    user_id = event.source.user_id
    db.clear_state(user_id)
    lang = db.get_lang(user_id)
    text = "ยกเลิกแล้ว ไม่มีการบันทึกข้อมูล" if lang == "th" else "Cancelled. Nothing was saved."
    line_client.safe_reply(event.reply_token, [TextMessage(text=text)])


def edit_times(event, params: dict) -> None:
    user_id = event.source.user_id
    state, draft = db.get_state(user_id)
    if state != STATE_MED_DRAFT or not draft:
        return
    lang = db.get_lang(user_id)
    th = lang == "th"
    if params.get("back") == "1":
        line_client.safe_reply(event.reply_token, [confirmation_flex(draft, lang)])
        return
    med_index = int(params.get("i", 0))
    if med_index >= len(draft["medicines"]):
        med_index = 0
    med = draft["medicines"][med_index]
    times = med.get("times") or []

    contents: list = [FlexText(
        text=(f"แก้เวลาเตือน: {med['name']}" if th
              else f"Edit reminder times: {med['name']}"),
        weight="bold", size="md", wrap=True)]
    # When multiple medicines, offer a selector first.
    if len(draft["medicines"]) > 1 and "i" not in params:
        contents = [FlexText(
            text=("เลือกยาที่ต้องการแก้เวลา" if th
                  else "Choose the medicine to edit"),
            weight="bold", size="md", wrap=True)]
        for idx, dm in enumerate(draft["medicines"]):
            contents.append(FlexButton(
                style="secondary", height="sm", margin="sm",
                action=PostbackAction(
                    label=f"{idx + 1}. {dm['name']}",
                    data=f"action=med_edit_times&i={idx}")))
        bubble = FlexBubble(body=FlexBox(layout="vertical", contents=contents))
        from app.line_client import safe_reply
        safe_reply(event.reply_token, [FlexMessage(
            alt_text="Edit times" if not th else "แก้เวลาเตือน",
            contents=bubble)])
        return
    for j, t in enumerate(times):
        contents.append(FlexButton(
            style="secondary", height="sm", margin="sm",
            action=DatetimePickerAction(
                label=f"{j + 1}. {t}",
                data=f"action=med_set_time&i={med_index}&j={j}",
                mode="time", initial=t)))
    # Add-slot button.
    contents.append(FlexButton(
        style="secondary", height="sm", margin="sm",
        action=DatetimePickerAction(
            label="➕ " + ("เพิ่มเวลา" if th else "Add time"),
            data=f"action=med_set_time&i={med_index}&j={len(times)}",
            mode="time")))
    # Meal timing options (quick replies are not available on Flex; use buttons).
    contents.append(FlexText(text=("มื้ออาหาร" if th else "Meal timing"),
                             weight="bold", size="sm", margin="md"))
    meal_options = [("before_meal", "ก่อนอาหาร" if th else "Before meal"),
                    ("after_meal", "หลังอาหาร" if th else "After meal"),
                    ("with_meal", "พร้อมอาหาร" if th else "With meal"),
                    ("none", "ไม่ระบุ" if th else "None")]
    for value, label in meal_options:
        contents.append(FlexButton(
            style="link", height="sm",
            action=PostbackAction(label="🍽 " + label,
                                  data=f"action=med_set_meal&i={med_index}&v={value}")))
    contents.append(FlexButton(
        style="primary", height="sm", margin="md",
        action=PostbackAction(label="✓ " + ("กลับไปยืนยัน" if th else "Back to confirm"),
                              data="action=med_edit_times&back=1")))
    bubble = FlexBubble(body=FlexBox(layout="vertical", contents=contents))
    from app.line_client import safe_reply
    safe_reply(event.reply_token, [FlexMessage(
        alt_text="Edit times" if not th else "แก้เวลาเตือน", contents=bubble)])


def set_time(event, params: dict) -> None:
    user_id = event.source.user_id
    state, draft = db.get_state(user_id)
    if state != STATE_MED_DRAFT or not draft:
        return
    lang = db.get_lang(user_id)
    th = lang == "th"
    med_index = int(params.get("i", 0))
    slot = int(params.get("j", 0))
    picked = (event.postback.params or {}).get("time", "")
    if not picked or ":" not in picked:
        line_client.safe_reply(event.reply_token, [TextMessage(
            text="เวลาไม่ถูกต้อง" if th else "Invalid time.")])
        return
    if 0 <= med_index < len(draft["medicines"]):
        med = draft["medicines"][med_index]
        times = list(med.get("times") or [])
        if 0 <= slot < len(times):
            times[slot] = picked
        else:
            times.append(picked)
        med["times"] = times
        db.set_state_data(user_id, draft)
    # Re-show confirmation.
    msg = confirmation_flex(draft, lang)
    line_client.safe_reply(event.reply_token, [msg])


def set_meal_timing(event, params: dict) -> None:
    user_id = event.source.user_id
    state, draft = db.get_state(user_id)
    if state != STATE_MED_DRAFT or not draft:
        return
    lang = db.get_lang(user_id)
    med_index = int(params.get("i", 0))
    value = params.get("v", "none")
    if value in ("before_meal", "after_meal", "with_meal", "none"):
        if 0 <= med_index < len(draft["medicines"]):
            draft["medicines"][med_index]["meal_timing"] = value
            db.set_state_data(user_id, draft)
    msg = confirmation_flex(draft, lang)
    line_client.safe_reply(event.reply_token, [msg])


# ---------------------------------------------------------------------------
# Dose event generation (pure-ish; unit tested)
# ---------------------------------------------------------------------------


def iter_dose_datetimes(times: list[str], start: date, end_date: Optional[date],
                        tz_name: str, horizon_days: int = 7,
                        not_before: Optional[datetime] = None) -> list[datetime]:
    """Local datetimes for each time slot over the window, tz-aware.

    Window: start .. min(start + horizon_days - 1, end_date), never past
    (today + horizon_days - 1) when start is today.

    not_before: if set, skip slots whose UTC time is already older than this
    (so confirming at 23:00 for an 08:00 schedule does not create a
    pre-missed dose for this morning).
    """
    tz = ZoneInfo(tz_name)
    last = start + timedelta(days=horizon_days - 1)
    if end_date is not None:
        last = min(last, end_date)
    out: list[datetime] = []
    day = start
    while day <= last:
        for t in times:
            try:
                hh, mm = t.split(":")
                local_dt = datetime(day.year, day.month, day.day,
                                    int(hh), int(mm), tzinfo=tz)
            except (ValueError, AttributeError):
                continue
            if not_before is not None and local_dt.astimezone(timezone.utc) < not_before:
                continue
            out.append(local_dt)
        day += timedelta(days=1)
    return out


def generate_dose_events(conn, medication_id: int, times: list[str],
                         start: date, end_date: Optional[date],
                         tz_name: str, horizon_days: int = 7,
                         not_before: Optional[datetime] = None) -> int:
    """Insert pending dose_events (idempotent via unique index). Returns count."""
    count = 0
    for local_dt in iter_dose_datetimes(times, start, end_date, tz_name,
                                        horizon_days, not_before=not_before):
        utc_iso = local_dt.astimezone(timezone.utc).isoformat(timespec="seconds")
        try:
            conn.execute(
                """INSERT INTO dose_event (medication_id, scheduled_for, status)
                   VALUES (?, ?, 'pending')""",
                (medication_id, utc_iso),
            )
            count += 1
        except Exception:
            pass  # duplicate (unique index) — idempotent top-up
    return count


def top_up_dose_events(conn, horizon_days: int = 7) -> int:
    """Extend dose_events for all active meds to cover the next horizon_days."""
    tz_default = settings.default_timezone
    now_utc = datetime.now(timezone.utc)
    today = now_utc.date()
    not_before = now_utc - timedelta(
        minutes=settings.reminder_confirm_window_minutes)
    total = 0
    meds = conn.execute(
        "SELECT id, start_date, end_date FROM medication WHERE active = 1"
    ).fetchall()
    for med in meds:
        times = [r["time_of_day"] for r in conn.execute(
            "SELECT time_of_day FROM medication_time WHERE medication_id = ? "
            "ORDER BY time_of_day", (med["id"],))]
        if not times:
            continue
        start = max(date.fromisoformat(med["start_date"]), today)
        end = date.fromisoformat(med["end_date"]) if med["end_date"] else None
        if end is not None and end < today:
            continue
        total += generate_dose_events(conn, med["id"], times, start, end,
                                      tz_default, horizon_days,
                                      not_before=not_before)
    return total


def _user_timezone(user_id: str) -> str:
    with db.db() as conn:
        row = conn.execute(
            "SELECT timezone FROM user_profile WHERE user_id = ?", (user_id,)
        ).fetchone()
    return (row["timezone"] if row and row["timezone"]
            else settings.default_timezone)


# ---------------------------------------------------------------------------
# My Medicines view
# ---------------------------------------------------------------------------


def list_medicines(event, params: dict) -> None:
    user_id = event.source.user_id
    lang = db.get_lang(user_id)
    th = lang == "th"
    with db.db() as conn:
        meds = conn.execute(
            "SELECT * FROM medication WHERE user_id = ? ORDER BY active DESC, name",
            (user_id,),
        ).fetchall()
        med_rows = [db.row_to_dict(m) for m in meds]
        for m in med_rows:
            m["times"] = [r["time_of_day"] for r in conn.execute(
                "SELECT time_of_day FROM medication_time WHERE medication_id = ? "
                "ORDER BY time_of_day", (m["id"],))]
            m["requires_video_confirmation"] = bool(
                m.get("requires_video_confirmation"))

    if not med_rows:
        text = ("ยังไม่มียาในรายการ — ใช้ปุ่ม Scan Medicine เพื่อเพิ่มนะคะ"
                if th else "No medicines yet — use Scan Medicine to add one.")
        line_client.safe_reply(event.reply_token, [TextMessage(text=text)])
        return

    contents: list = [FlexText(
        text="💊 " + ("ยาของฉัน" if th else "My Medicines"),
        weight="bold", size="lg")]
    for m in med_rows:
        status = "" if m["active"] else ("⏸ หยุดชั่วคราว" if th else "⏸ paused")
        times_str = ", ".join(m["times"]) or "—"
        lines = [
            f"{m['name']} {status}",
            (m.get("dose_text") or ""),
            f"⏰ {times_str}",
            _meal_label(m.get("meal_timing", "none"), th),
        ]
        box_contents = [FlexText(text=l, size="sm", wrap=True)
                        for l in lines if l]
        if m["requires_video_confirmation"]:
            box_contents.append(FlexText(
                text=("🎬 ยืนยันด้วยวิดีโอ: เปิด" if th
                      else "🎬 Video confirmation: on"),
                size="xs", color="#0066cc", wrap=True))
        buttons = []
        if m["active"]:
            buttons.append(("⏸ " + ("หยุด" if th else "Pause"),
                            f"action=med_pause&id={m['id']}"))
        buttons.append(("🗑 " + ("ลบ" if th else "Delete"),
                        f"action=med_delete&id={m['id']}"))
        video_label = ("🎬 " + ("ปิดยืนยันวิดีโอ" if th else "Video check: off")
                       if m["requires_video_confirmation"] else
                       "🎬 " + ("เปิดยืนยันวิดีโอ" if th else "Video check: on"))
        buttons.append((video_label, f"action=med_video_toggle&id={m['id']}"))
        box_contents.append(FlexBox(
            layout="horizontal", spacing="sm", margin="sm",
            contents=[FlexButton(style="secondary", height="sm",
                                 action=PostbackAction(label=l, data=d))
                      for l, d in buttons]))
        contents.append(FlexBox(
            layout="vertical", margin="md", spacing="xs",
            contents=[FlexBox(
                layout="vertical", spacing="xs",
                contents=box_contents,
                border_color="#dddddd", border_width="sm",
                corner_radius="sm", padding_all="8px")]))
    bubble = FlexBubble(body=FlexBox(layout="vertical", contents=contents))
    from app.line_client import safe_reply
    safe_reply(event.reply_token, [FlexMessage(
        alt_text="My Medicines" if not th else "ยาของฉัน", contents=bubble)])


def pause_med(event, params: dict) -> None:
    user_id = event.source.user_id
    lang = db.get_lang(user_id)
    med_id = params.get("id", "")
    with db.db() as conn:
        row = conn.execute(
            "SELECT name, active FROM medication WHERE id = ? AND user_id = ?",
            (med_id, user_id),
        ).fetchone()
        if row:
            conn.execute(
                "UPDATE medication SET active = 0 WHERE id = ? AND user_id = ?",
                (med_id, user_id),
            )
    if row:
        text = (f"หยุด {row['name']} ชั่วคราวแล้ว (ไม่มีการเตือนใหม่)" if lang == "th"
                else f"Paused {row['name']} (no new reminders).")
    else:
        text = "ไม่พบยา" if lang == "th" else "Medicine not found."
    line_client.safe_reply(event.reply_token, [TextMessage(text=text)])


def delete_med(event, params: dict) -> None:
    user_id = event.source.user_id
    lang = db.get_lang(user_id)
    med_id = params.get("id", "")
    with db.db() as conn:
        row = conn.execute(
            "SELECT name FROM medication WHERE id = ? AND user_id = ?",
            (med_id, user_id),
        ).fetchone()
        if row:
            conn.execute("DELETE FROM dose_event WHERE medication_id = ?", (med_id,))
            conn.execute("DELETE FROM medication_time WHERE medication_id = ?", (med_id,))
            conn.execute("DELETE FROM medication WHERE id = ? AND user_id = ?",
                         (med_id, user_id))
    if row:
        text = (f"ลบ {row['name']} แล้ว" if lang == "th"
                else f"Deleted {row['name']}.")
    else:
        text = "ไม่พบยา" if lang == "th" else "Medicine not found."
    line_client.safe_reply(event.reply_token, [TextMessage(text=text)])


def toggle_video_confirmation(event, params: dict) -> None:
    user_id = event.source.user_id
    lang = db.get_lang(user_id)
    th = lang == "th"
    med_id = params.get("id", "")
    with db.db() as conn:
        row = conn.execute(
            "SELECT name, requires_video_confirmation FROM medication "
            "WHERE id = ? AND user_id = ?",
            (med_id, user_id),
        ).fetchone()
        if row:
            new_val = 0 if row["requires_video_confirmation"] else 1
            conn.execute(
                "UPDATE medication SET requires_video_confirmation = ? "
                "WHERE id = ? AND user_id = ?",
                (new_val, med_id, user_id),
            )
    if not row:
        line_client.safe_reply(event.reply_token, [TextMessage(
            text="ไม่พบยา" if th else "Medicine not found.")])
        return
    turning_on = bool(new_val)
    if turning_on and not video_verify_consent_exists(user_id):
        # Ask for consent before the first video request.
        _reply_consent(event, user_id, th)
        return
    text = (f"{'เปิด' if turning_on else 'ปิด'}การยืนยันด้วยวิดีโอสำหรับ {row['name']} แล้ว"
            if th else
            f"Video confirmation {'on' if turning_on else 'off'} for {row['name']}.")
    line_client.safe_reply(event.reply_token, [TextMessage(text=text)])


def video_verify_consent_exists(user_id: str) -> bool:
    with db.db() as conn:
        row = conn.execute(
            "SELECT 1 FROM video_consent WHERE user_id = ?", (user_id,)
        ).fetchone()
    return row is not None


def _reply_consent(event, user_id: str, th: bool) -> None:
    text = (
        "ก่อนส่งวิดีโอครั้งแรก: วิดีโอจะถูกใช้ตรวจสอบว่าคุณหยิบยานี้จริงหรือไม่ "
        "และจะถูกลบหลังตรวจสอบทันที เฉพาะผู้ดูแลที่คุณมอบหมายเท่านั้นที่จะเห็น "
        "(หากเปิดฟีเจอร์นี้) คุณยินยอมหรือไม่?"
        if th else
        "Before your first video: it is used only to check that you handled the "
        "medicine, and is deleted right after checking. Only your nominated contact "
        "can see it (if that feature is on). Do you agree?"
    )
    quick = QuickReply(items=[
        QuickReplyItem(action=PostbackAction(
            label="ยินยอม" if th else "I agree",
            data="action=video_consent_yes")),
        QuickReplyItem(action=PostbackAction(
            label="ใช้ปุ่มแทน" if th else "Use button instead",
            data="action=video_consent_no")),
    ])
    from app.line_client import safe_reply
    safe_reply(event.reply_token, [TextMessage(text=text, quick_reply=quick)])


# ---------------------------------------------------------------------------
# Mark a dose taken (from the reminder's Taken button)
# ---------------------------------------------------------------------------


def mark_taken(event, params: dict) -> None:
    user_id = event.source.user_id
    lang = db.get_lang(user_id)
    de_id = params.get("de", "")
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with db.db() as conn:
        row = conn.execute(
            """SELECT de.id FROM dose_event de
               JOIN medication m ON m.id = de.medication_id
               WHERE de.id = ? AND m.user_id = ?""",
            (de_id, user_id),
        ).fetchone()
        if row:
            conn.execute(
                """UPDATE dose_event
                   SET status = 'taken', confirmed_at = ?,
                       confirmation_method = 'button'
                   WHERE id = ?""",
                (now_iso, de_id),
            )
    text = ("ขอบคุณค่ะ บันทึกการกินยาแล้ว ✅" if lang == "th"
            else "Thanks — dose recorded ✅")
    line_client.safe_reply(event.reply_token, [TextMessage(text=text)])
