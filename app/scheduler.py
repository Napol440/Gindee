"""Asyncio background scheduler: dose reminders, follow-ups, contact nudges, cleanup.

Runs a 60s tick as a background task. Pushes are used ONLY here (reminders and
caregiver nudges); everything else in the bot is reply-API driven.
"""

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

from linebot.v3.messaging import PostbackAction, QuickReply, QuickReplyItem, TextMessage

from app import db, line_client, quota
from app.config import settings
from app.features import scan_medicine
from app import scheduled_reports

logger = logging.getLogger(__name__)

TICK_SECONDS = 60
# A missed dose is only worth a follow-up / contact nudge within this window.
FOLLOWUP_WINDOW = timedelta(hours=24)
MAX_MESSAGES_PER_PUSH = 5  # LINE push limit


async def scheduler_loop() -> None:
    logger.info("scheduler started (tick=%ss)", TICK_SECONDS)
    while True:
        try:
            await asyncio.to_thread(tick)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("scheduler tick failed")
        await asyncio.sleep(TICK_SECONDS)


def tick() -> None:
    now = datetime.now(timezone.utc)
    db.cleanup_expired_states()
    _maybe_topup(now)
    _maybe_cleanup_food_log(now)
    _purge_video_reviews(now)
    _send_due_reminders(now)
    scheduled_reports.run_due(now)
    _mark_missed_and_followup(now)
    _contact_nudges(now)


# ---------------------------------------------------------------------------
# Top-up / retention / purge
# ---------------------------------------------------------------------------

_last_topup_key: Optional[str] = None
_last_cleanup_key: Optional[str] = None


def _maybe_topup(now: datetime) -> None:
    """Extend dose_events horizon once per local calendar day (idempotent)."""
    global _last_topup_key
    key = now.astimezone(ZoneInfo(settings.default_timezone)).date().isoformat()
    if key == _last_topup_key:
        return
    _last_topup_key = key
    try:
        with db.db() as conn:
            created = scan_medicine.top_up_dose_events(conn)
        if created:
            logger.info("topped up %d dose events", created)
    except Exception:
        logger.exception("dose event top-up failed")


def _maybe_cleanup_food_log(now: datetime) -> None:
    global _last_cleanup_key
    if settings.food_log_retention_days <= 0:
        return
    key = now.astimezone(ZoneInfo(settings.default_timezone)).date().isoformat()
    if key == _last_cleanup_key:
        return
    _last_cleanup_key = key
    try:
        removed = db.cleanup_food_log(settings.food_log_retention_days)
        if removed:
            logger.info("purged %d expired food_log rows", removed)
    except Exception:
        logger.exception("food log cleanup failed")


def _purge_video_reviews(now: datetime) -> None:
    """Delete contact-review videos older than 24h (files + rows)."""
    cutoff = int(now.timestamp()) - 24 * 3600
    try:
        with db.db() as conn:
            rows = conn.execute(
                "SELECT id, video_path FROM video_review WHERE created_at < ?",
                (cutoff,),
            ).fetchall()
            for row in rows:
                try:
                    Path(row["video_path"]).unlink(missing_ok=True)
                except OSError:
                    pass
                conn.execute("DELETE FROM video_review WHERE id = ?", (row["id"],))
    except Exception:
        logger.exception("video review purge failed")


# ---------------------------------------------------------------------------
# Reminders (critical — always sent)
# ---------------------------------------------------------------------------


def _user_tz(user_id: str) -> ZoneInfo:
    with db.db() as conn:
        row = conn.execute(
            "SELECT timezone FROM user_profile WHERE user_id = ?", (user_id,)
        ).fetchone()
    name = row["timezone"] if row and row["timezone"] else settings.default_timezone
    try:
        return ZoneInfo(name)
    except Exception:
        return ZoneInfo(settings.default_timezone)


def _fmt_local(iso_utc: str, tz: ZoneInfo) -> str:
    try:
        dt = datetime.fromisoformat(iso_utc)
    except ValueError:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(tz).strftime("%H:%M")


def _reminder_message(dose: dict, lang: str, tz: ZoneInfo) -> TextMessage:
    th = lang == "th"
    t = _fmt_local(dose["scheduled_for"], tz)
    if dose.get("requires_video_confirmation"):
        body = (
            f"🎬 ถึงเวลายืนยันการกินยา: {dose['name']} ({t})\n"
            "ส่งวิดีโอสั้น ๆ เพื่อยืนยัน หรือกดปุ่มด้านล่าง"
            if th else
            f"🎬 Time to confirm your dose: {dose['name']} ({t})\n"
            "Send a short video to confirm, or use the button below."
        )
    else:
        body = (
            f"💊 ถึงเวลากินยา: {dose['name']} ({t})"
            if th else
            f"💊 Time for your medicine: {dose['name']} ({t})"
        )
    quick = QuickReply(items=[QuickReplyItem(action=PostbackAction(
        label="✓ กินแล้ว" if th else "✓ Taken",
        data=f"action=med_taken&de={dose['id']}",
    ))])
    return TextMessage(text=body, quick_reply=quick)


def _send_due_reminders(now: datetime) -> None:
    now_iso = now.isoformat(timespec="seconds")
    window_end = (now - timedelta(
        minutes=settings.reminder_confirm_window_minutes)).isoformat(timespec="seconds")
    with db.db() as conn:
        rows = conn.execute(
            """SELECT de.id, de.scheduled_for, m.user_id, m.name,
                      m.requires_video_confirmation
               FROM dose_event de
               JOIN medication m ON m.id = de.medication_id
               WHERE de.status = 'pending' AND de.scheduled_for <= ?
                 AND m.active = 1
               ORDER BY de.scheduled_for""",
            (now_iso,),
        ).fetchall()
        fresh = [dict(r) for r in rows if r["scheduled_for"] > window_end]
        stale_ids = [r["id"] for r in rows if r["scheduled_for"] <= window_end]
        for de_id in stale_ids:
            conn.execute(
                "UPDATE dose_event SET status = 'missed' WHERE id = ?", (de_id,)
            )
    if not fresh:
        return
    by_user: dict[str, list] = {}
    for r in fresh:
        by_user.setdefault(r["user_id"], []).append(r)
    for user_id, doses in by_user.items():
        doses.sort(key=lambda d: d["scheduled_for"])
        doses = doses[:MAX_MESSAGES_PER_PUSH]
        lang = db.get_lang(user_id)
        tz = _user_tz(user_id)
        msgs = [_reminder_message(d, lang, tz) for d in doses]
        ok = line_client.safe_push(user_id, msgs)
        de_ids = [d["id"] for d in doses]
        # Mark after attempt: retrying a blocked/failed push every tick
        # would spam the API without helping the user.
        stamp = now.isoformat(timespec="seconds")
        with db.db() as conn2:
            for de_id in de_ids:
                conn2.execute(
                    "UPDATE dose_event SET status = 'reminded', "
                    "reminder_sent_at = ? WHERE id = ? AND status = 'pending'",
                    (stamp, de_id),
                )
        if not ok:
            logger.warning("reminder push failed for user (ids=%s)", de_ids)


def _mark_missed_and_followup(now: datetime) -> None:
    window_end = (now - timedelta(
        minutes=settings.reminder_confirm_window_minutes)).isoformat(timespec="seconds")
    with db.db() as conn:
        conn.execute(
            """UPDATE dose_event SET status = 'missed'
               WHERE status = 'reminded' AND confirmed_at IS NULL
                 AND scheduled_for <= ?""",
            (window_end,),
        )
    if not settings.reminder_missed_followup_enabled:
        return
    cutoff = (now - FOLLOWUP_WINDOW).isoformat(timespec="seconds")
    with db.db() as conn:
        rows = conn.execute(
            """SELECT de.id, de.scheduled_for, m.user_id, m.name
               FROM dose_event de
               JOIN medication m ON m.id = de.medication_id
               WHERE de.status = 'missed' AND de.missed_followup_sent = 0
                 AND de.confirmed_at IS NULL
                 AND de.scheduled_for >= ? AND m.active = 1
               ORDER BY de.scheduled_for""",
            (cutoff,),
        ).fetchall()
    if not rows:
        return
    if quota.should_skip_noncritical_push():
        return  # leave unsent — retried next tick while inside the window
    by_user: dict[str, list] = {}
    for r in rows:
        by_user.setdefault(r["user_id"], []).append(dict(r))
    for user_id, doses in by_user.items():
        doses = doses[:MAX_MESSAGES_PER_PUSH]
        lang = db.get_lang(user_id)
        tz = _user_tz(user_id)
        th = lang == "th"
        lines = ["⚠️ " + ("ยังไม่ได้ยืนยันการกินยา" if th
                          else "Dose not confirmed yet")]
        for d in doses:
            lines.append(f"• {d['name']} ({_fmt_local(d['scheduled_for'], tz)})")
        lines.append("")
        lines.append("หากกินแล้วกดปุ่มด้านล่างได้เลย" if th
                     else "If you already took it, use the button below.")
        quick = QuickReply(items=[QuickReplyItem(action=PostbackAction(
            label="✓ กินแล้ว" if th else "✓ Taken",
            data=f"action=med_taken&de={doses[0]['id']}",
        ))])
        line_client.safe_push(user_id, [TextMessage(
            text="\n".join(lines), quick_reply=quick)])
        with db.db() as conn2:
            for d in doses:
                conn2.execute(
                    "UPDATE dose_event SET missed_followup_sent = 1 WHERE id = ?",
                    (d["id"],),
                )


# ---------------------------------------------------------------------------
# Contact (caregiver) nudges — video-confirmation doses only, quota-gated
# ---------------------------------------------------------------------------


def _contact_nudges(now: datetime) -> None:
    if not settings.contact_missed_dose_push_enabled:
        return
    cutoff = (now - FOLLOWUP_WINDOW).isoformat(timespec="seconds")
    with db.db() as conn:
        rows = conn.execute(
            """SELECT de.id, de.scheduled_for, m.name, m.user_id,
                      cl.contact_user_id
               FROM dose_event de
               JOIN medication m ON m.id = de.medication_id
               JOIN contact_link cl ON cl.user_id = m.user_id AND cl.consented = 1
               WHERE de.status = 'missed' AND de.contact_nudged = 0
                 AND de.scheduled_for >= ?
                 AND m.requires_video_confirmation = 1
                 AND m.active = 1
               ORDER BY de.scheduled_for""",
            (cutoff,),
        ).fetchall()
    if not rows:
        return
    if quota.should_skip_noncritical_push():
        return
    by_contact: dict[str, list] = {}
    for r in rows:
        by_contact.setdefault(r["contact_user_id"], []).append(dict(r))
    for contact_id, doses in by_contact.items():
        doses = doses[:MAX_MESSAGES_PER_PUSH]
        lang = db.get_lang(contact_id)
        th = lang == "th"
        lines = ["🔔 " + ("การกินยายังไม่ได้รับการยืนยัน" if th
                          else "A medicine dose is still unconfirmed")]
        for d in doses:
            t = _fmt_local(d["scheduled_for"], _user_tz(d["user_id"]))
            lines.append(f"• {d['name']} ({t})")
        lines.append("")
        lines.append("ผู้ใช้ที่คุณดูแลอาจลืมยืนยันการกินยา" if th
                     else "The person you care for may have missed confirming.")
        line_client.safe_push(contact_id, [TextMessage(text="\n".join(lines))])
        with db.db() as conn2:
            for d in doses:
                conn2.execute(
                    "UPDATE dose_event SET contact_nudged = 1 WHERE id = ?",
                    (d["id"],),
                )
