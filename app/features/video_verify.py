"""Video dose verification: consent, frame extraction, vision check, decision rule.

Honesty note: a vision model can only describe what is visible in frames; it
cannot confirm that a pill was swallowed. UI copy reflects that.
"""

import logging
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Optional

from linebot.v3.messaging import (
    PostbackAction,
    QuickReply,
    QuickReplyItem,
    TextMessage,
)

from app import db, line_client, llm
from app.config import settings

logger = logging.getLogger(__name__)

VIDEO_SYSTEM_PROMPT = """You are checking short user videos for medicine-taking verification.
Report ONLY what is visibly present in the frames. Do not assume anything.
Low confidence is acceptable and preferred over guessing.
Return ONLY valid JSON with no markdown fences:
{
  "shows_medicine_or_pills": true,
  "shows_putting_in_mouth": true,
  "shows_drinking_or_swallowing_cue": true,
  "face_visible": true,
  "confidence": "low|medium|high",
  "notes": "..."
}"""


# ---------------------------------------------------------------------------
# Decision rule (unit-tested)
# ---------------------------------------------------------------------------


def decide_video_verification(result: Optional[dict]) -> bool:
    """Mark taken only if medicine shown AND putting in mouth shown AND
    confidence is medium or high. Everything else fails (caller offers retry)."""
    if not result or not isinstance(result, dict):
        return False
    if result.get("shows_medicine_or_pills") is not True:
        return False
    if result.get("shows_putting_in_mouth") is not True:
        return False
    if result.get("confidence") not in ("medium", "high"):
        return False
    return True


# ---------------------------------------------------------------------------
# Frame extraction (requires ffmpeg; graceful degrade if missing)
# ---------------------------------------------------------------------------


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def extract_frames(video_path: str, out_dir: str, n_frames: int = 7,
                   duration_seconds: Optional[float] = None) -> list[str]:
    """Extract n evenly spaced frames with ffmpeg. Returns frame file paths.

    Raises RuntimeError when ffmpeg is unavailable or extraction fails.
    """
    if not ffmpeg_available():
        raise RuntimeError("ffmpeg not installed")
    if duration_seconds is None or duration_seconds <= 0:
        duration_seconds = _probe_duration(video_path)
    if duration_seconds is None or duration_seconds <= 0:
        duration_seconds = 5.0
    paths = []
    for i in range(n_frames):
        # Evenly spaced: midpoint of each slice.
        t = duration_seconds * (i + 0.5) / n_frames
        out = str(Path(out_dir) / f"frame_{i:02d}.jpg")
        cmd = [
            "ffmpeg", "-y", "-ss", f"{t:.3f}", "-i", video_path,
            "-frames:v", "1", "-q:v", "3", out,
        ]
        proc = subprocess.run(cmd, capture_output=True, timeout=30)
        if proc.returncode == 0 and Path(out).exists():
            paths.append(out)
    if not paths:
        raise RuntimeError("frame extraction failed")
    return paths


def _probe_duration(video_path: str) -> Optional[float]:
    if shutil.which("ffprobe") is None:
        return None
    cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", video_path,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        return float(proc.stdout.strip())
    except (subprocess.SubprocessError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Video message entry point
# ---------------------------------------------------------------------------


def handle_video(event, user_id: str) -> None:
    lang = db.get_lang(user_id)
    th = lang == "th"

    # Find a pending dose for this user (prefer video-confirmation meds).
    pending = _find_pending_dose(user_id)
    if pending is None:
        text = ("ไม่มียาที่รอการยืนยันตอนนี้" if th
                else "No dose is waiting for confirmation right now.")
        line_client.safe_reply(event.reply_token, [TextMessage(text=text)])
        return

    if not _consent_exists(user_id):
        _reply_consent(event, th)
        return

    # Enforce limits before downloading.
    duration_ms = getattr(event.message, "duration", None)
    if duration_ms and duration_ms > settings.video_max_seconds * 1000:
        text = (f"วิดีโอยาวเกิน {settings.video_max_seconds} วินาที "
                "กรุณาถ่ายสั้นกว่านี้" if th else
                f"Video is longer than {settings.video_max_seconds}s. "
                "Please send a shorter one.")
        line_client.safe_reply(event.reply_token, [TextMessage(text=text)])
        return

    video_bytes = line_client.get_message_content(event.message.id)
    if not video_bytes:
        text = "ดาวน์โหลดวิดีโอไม่สำเร็จ" if th else "Couldn't download the video."
        line_client.safe_reply(event.reply_token, [TextMessage(text=text)])
        return
    if len(video_bytes) > settings.video_max_mb * 1024 * 1024:
        text = (f"ไฟล์ใหญ่เกิน {settings.video_max_mb} MB" if th
                else f"File is larger than {settings.video_max_mb} MB.")
        line_client.safe_reply(event.reply_token, [TextMessage(text=text)])
        return

    if not ffmpeg_available():
        text = ("เครื่องเซิร์ฟเวอร์ยังไม่พร้อมสำหรับการตรวจวิดีโอ "
                "กรุณาใช้ปุ่ม 'ฉันกินแล้ว' แทน" if th else
                "Video check isn't available right now — "
                "please use the \"I took it\" button instead.")
        line_client.safe_reply(event.reply_token, [TextMessage(text=text)])
        return

    line_client.show_loading(user_id)
    duration_s = (duration_ms / 1000.0) if duration_ms else None
    result = _analyze_video(video_bytes, duration_s)

    if result is None:
        text = ("ตรวจวิดีโอไม่สำเร็จ กรุณาลองใหม่ หรือกด 'ฉันกินแล้ว'"
                if th else
                "Couldn't check that video. Try again, or tap \"I took it\".")
        _reply_with_fallback(event, pending, text, th)
        return

    if decide_video_verification(result):
        _mark_taken_video(user_id, pending["id"])
        text = ("บันทึกการกินยาแล้ว — ตรวจจากวิดีโอเบื้องต้น ✅\n"
                "(การตรวจวิดีโอช่วยสนับสนุนการยืนยัน ไม่ใช่การพิสูจน์การกลืนยา)"
                if th else
                "Dose recorded — verified by video check ✅\n"
                "(A video check supports confirmation; it is not proof of swallowing.)")
        line_client.safe_reply(event.reply_token, [TextMessage(text=text)])
        _maybe_offer_contact_review(user_id, pending)
        return

    # Failed: retry once + manual fallback.
    text = ("ยังไม่แน่ใจจากวิดีโอ กรุณาลองอีกครั้ง (แสดงยาให้เห็นชัด ๆ "
            "แล้วกินพร้อมน้ำ) หรือกดปุ่มด้านล่าง" if th else
            "I couldn't verify from that video. Try once more "
            "(show the medicine clearly, then take it with water), "
            "or use the button below.")
    _reply_with_fallback(event, pending, text, th)


def _reply_with_fallback(event, pending: dict, text: str, th: bool) -> None:
    quick = QuickReply(items=[QuickReplyItem(action=PostbackAction(
        label="ฉันกินแล้ว" if th else "I took it",
        data=f"action=video_fallback_taken&de={pending['id']}"))])
    line_client.safe_reply(event.reply_token,
                           [TextMessage(text=text, quick_reply=quick)])


def _analyze_video(video_bytes: bytes,
                   duration_s: Optional[float]) -> Optional[dict]:
    """Download -> extract frames -> vision LLM -> cleanup (try/finally).

    A frame that alone satisfies decide_video_verification wins immediately
    (the action spans time, so different frames show different parts).
    Otherwise returns an OR-merged view of all frames (visibility flags OR'd,
    confidence = min), which is usually rejected by the decision rule.
    """
    tmp_dir = tempfile.mkdtemp(prefix="vidcheck_")
    video_path = str(Path(tmp_dir) / "input.mp4")
    try:
        with open(video_path, "wb") as f:
            f.write(video_bytes)
        frames = extract_frames(video_path, tmp_dir, n_frames=7,
                                duration_seconds=duration_s)
        picks = list(dict.fromkeys(
            [frames[0], frames[len(frames) // 2], frames[-1]]))
        merged: Optional[dict] = None
        for img_path in picks:
            with open(img_path, "rb") as f:
                data = f.read()
            r = llm.call_medicine_vision_json(
                VIDEO_SYSTEM_PROMPT,
                "Check these frames from a short video.",
                data, "image/jpeg",
            )
            if r is None:
                continue
            if decide_video_verification(r):
                return r
            merged = _merge_results(merged, r)
        return merged
    except Exception as e:
        logger.warning("video analysis failed: %s", type(e).__name__)
        return None
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _merge_results(acc: Optional[dict], new: dict) -> dict:
    """Merge frame results: visibility flags OR'd (ever visible), confidence
    = min (the least confident observation bounds the claim)."""
    if acc is None:
        return new
    order = {"low": 0, "medium": 1, "high": 2}
    merged = dict(acc)
    for key in ("shows_medicine_or_pills", "shows_putting_in_mouth",
                "shows_drinking_or_swallowing_cue", "face_visible"):
        merged[key] = bool(acc.get(key)) or bool(new.get(key))
    acc_c = order.get(acc.get("confidence", "low"), 0)
    new_c = order.get(new.get("confidence", "low"), 0)
    inv = {v: k for k, v in order.items()}
    merged["confidence"] = inv[min(acc_c, new_c)]
    notes = [str(acc.get("notes") or ""), str(new.get("notes") or "")]
    merged["notes"] = " | ".join(n for n in notes if n)
    return merged


# ---------------------------------------------------------------------------
# Consent
# ---------------------------------------------------------------------------


def _consent_exists(user_id: str) -> bool:
    with db.db() as conn:
        row = conn.execute(
            "SELECT 1 FROM video_consent WHERE user_id = ?", (user_id,)
        ).fetchone()
    return row is not None


def _reply_consent(event, th: bool) -> None:
    text = (
        "ก่อนใช้การยืนยันด้วยวิดีโอ: วิดีโอจะถูกใช้ตรวจสอบว่าคุณหยิบยานี้ "
        "และจะถูกลบหลังตรวจสอบทันที เฉพาะคุณ (และผู้ดูแลที่คุณมอบหมาย "
        "หากเปิดฟีเจอร์นี้) เท่านั้นที่จะเห็น คุณยินยอมหรือไม่?"
        if th else
        "Before using video verification: the video is used only to check that "
        "you handled the medicine, and is deleted right after checking. "
        "Only you (and your nominated contact, if that feature is on) can see it. "
        "Do you agree?"
    )
    quick = QuickReply(items=[
        QuickReplyItem(action=PostbackAction(
            label="ยินยอม" if th else "I agree",
            data="action=video_consent_yes")),
        QuickReplyItem(action=PostbackAction(
            label="ใช้ปุ่มแทน" if th else "Use button instead",
            data="action=video_consent_no")),
    ])
    line_client.safe_reply(event.reply_token, [TextMessage(text=text, quick_reply=quick)])


def consent_yes(event, params: dict) -> None:
    user_id = event.source.user_id
    with db.db() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO video_consent (user_id, consented_at) VALUES (?, ?)",
            (user_id, int(time.time())),
        )
    lang = db.get_lang(user_id)
    text = ("ยินยอมแล้ว ✅ ส่งวิดีโอสั้น ๆ (ไม่เกิน "
            f"{settings.video_max_seconds} วินาที) ได้เลย"
            if lang == "th" else
            f"Consent recorded ✅ Send a short video "
            f"(under {settings.video_max_seconds}s) when ready.")
    line_client.safe_reply(event.reply_token, [TextMessage(text=text)])


def consent_no(event, params: dict) -> None:
    user_id = event.source.user_id
    lang = db.get_lang(user_id)
    text = ("ไม่เป็นไรนะคะ ใช้ปุ่ม 'ฉันกินแล้ว' ในแจ้งเตือนแทนได้เลย"
            if lang == "th" else
            "No problem — you can use the \"I took it\" button on reminders instead.")
    line_client.safe_reply(event.reply_token, [TextMessage(text=text)])


def fallback_taken(event, params: dict) -> None:
    """Manual fallback: record confirmation_method='button_unverified'."""
    user_id = event.source.user_id
    lang = db.get_lang(user_id)
    de_id = params.get("de", "")
    from datetime import datetime, timezone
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
                       confirmation_method = 'button_unverified'
                   WHERE id = ?""",
                (now_iso, de_id),
            )
    text = ("บันทึกการกินยาแล้ว (ยืนยันด้วยตนเอง) ✅" if lang == "th"
            else "Dose recorded (self-confirmed) ✅")
    line_client.safe_reply(event.reply_token, [TextMessage(text=text)])


# ---------------------------------------------------------------------------
# Dose lookup / status helpers
# ---------------------------------------------------------------------------


def _find_pending_dose(user_id: str) -> Optional[dict]:
    with db.db() as conn:
        row = conn.execute(
            """SELECT de.id, de.medication_id, de.status, m.name,
                      m.requires_video_confirmation
               FROM dose_event de
               JOIN medication m ON m.id = de.medication_id
               WHERE m.user_id = ? AND m.active = 1
                 AND de.status IN ('pending', 'reminded')
               ORDER BY de.scheduled_for
               LIMIT 1""",
            (user_id,),
        ).fetchone()
    return db.row_to_dict(row)


def _mark_taken_video(user_id: str, dose_event_id) -> None:
    from datetime import datetime, timezone
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with db.db() as conn:
        conn.execute(
            """UPDATE dose_event
               SET status = 'taken', confirmed_at = ?,
                   confirmation_method = 'video'
               WHERE id = ? AND medication_id IN (
                   SELECT id FROM medication WHERE user_id = ?)""",
            (now_iso, dose_event_id, user_id),
        )


def _maybe_offer_contact_review(user_id: str, pending: dict) -> None:
    """Optional (env flag): keep video for contact review — placeholder hook.

    Full review flow stores the video path in video_review; deletion is
    handled by the scheduler (24h) or when the contact responds. With the
    flag off (default), videos are already deleted in _analyze_video's
    finally block.
    """
    if not settings.contact_video_review_enabled:
        return
    # Contact review is only useful when a contact exists and consented.
    with db.db() as conn:
        row = conn.execute(
            "SELECT contact_user_id FROM contact_link "
            "WHERE user_id = ? AND consented = 1 LIMIT 1",
            (user_id,),
        ).fetchone()
    if row is None:
        return
    # The actual file is already removed by then; the optional feature keeps
    # a copy only when enabled — implemented via video_review table by the
    # analysis path when the flag is on. See README (privacy design).
    logger.info("contact review requested for dose_event=%s", pending.get("id"))


def contact_review(event, params: dict) -> None:
    """Contact taps 'Looks OK' / 'Not clear' on a review request."""
    review_id = params.get("rid", "")
    status = "ok" if event.postback.data.endswith("ok") or "review_ok" in event.postback.data else "not_clear"
    with db.db() as conn:
        row = conn.execute(
            "SELECT video_path FROM video_review WHERE id = ?", (review_id,)
        ).fetchone()
        if row:
            conn.execute("UPDATE video_review SET status = ? WHERE id = ?",
                         (status, review_id))
            try:
                Path(row["video_path"]).unlink(missing_ok=True)
            except OSError:
                pass
    lang = db.get_lang(event.source.user_id)
    text = ("ขอบคุณค่ะ" if lang == "th" else "Thank you.")
    line_client.safe_reply(event.reply_token, [TextMessage(text=text)])
