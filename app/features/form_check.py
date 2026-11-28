"""Exercise form check over LINE video messages.

The computer-vision stack (MediaPipe/OpenCV) lives in the separate
movement-analysis project. We call its CLI in a subprocess and push the result
back, so the webhook returns immediately and this bot's venv stays light.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Optional

from linebot.v3.messaging import (
    PostbackAction,
    QuickReply,
    QuickReplyItem,
    TextMessage,
)

from app import db, line_client
from app.config import settings
from app.constants import FORM_STATE_TTL_SECONDS, STATE_AWAITING_FORM_VIDEO

logger = logging.getLogger(__name__)

_MOVEMENT_IDS = {
    "glute_bridge", "inverted_row", "overhead_reach", "plank", "pull_up",
    "push_up", "single_leg_stand", "sitting_posture", "sit_to_stand",
    "split_squat", "squat", "stairs_step_up", "standing_posture", "tug",
    "walking", "wall_handstand", "wall_sit",
}

_MOVEMENT_ALIASES = {
    "pushup": "push_up", "push-up": "push_up", "push up": "push_up",
    "push_up": "push_up", "ท่าดันพื้น": "push_up", "ดันพื้น": "push_up",
    "squat": "squat", "สควอท": "squat", "สควอต": "squat",
    "plank": "plank", "แพลงก์": "plank", "แพลงค์": "plank",
    "pullup": "pull_up", "pull-up": "pull_up", "pull up": "pull_up",
    "pull_up": "pull_up", "โหนบาร์": "pull_up",
    "lunge": "split_squat", "split squat": "split_squat",
    "split_squat": "split_squat", "ท่าแทงก์": "split_squat",
    "glute bridge": "glute_bridge", "glute_bridge": "glute_bridge",
    "wall sit": "wall_sit", "wall_sit": "wall_sit",
    "sit to stand": "sit_to_stand", "sit_to_stand": "sit_to_stand",
    "single leg stand": "single_leg_stand", "single_leg_stand": "single_leg_stand",
    "inverted row": "inverted_row", "inverted_row": "inverted_row",
    "overhead reach": "overhead_reach", "overhead_reach": "overhead_reach",
    "walking": "walking", "เดิน": "walking",
    "stairs": "stairs_step_up", "step up": "stairs_step_up",
    "stairs_step_up": "stairs_step_up",
    "standing posture": "standing_posture", "standing_posture": "standing_posture",
    "sitting posture": "sitting_posture", "sitting_posture": "sitting_posture",
    "tug": "tug", "wall handstand": "wall_handstand",
    "wall_handstand": "wall_handstand",
}

_MOVEMENT_LABELS = {
    "push_up": ("Push-Up", "ท่าดันพื้น"),
    "squat": ("Squat", "สควอท"),
    "plank": ("Plank", "แพลงก์"),
    "pull_up": ("Pull-Up", "โหนบาร์"),
    "split_squat": ("Split Squat", "สปลิตสควอท"),
    "glute_bridge": ("Glute Bridge", "กลูทบริดจ์"),
    "wall_sit": ("Wall Sit", "วอลซิท"),
    "sit_to_stand": ("Sit-to-Stand", "ลุกนั่ง"),
    "single_leg_stand": ("Single-Leg Stand", "ยืนขาเดียว"),
    "inverted_row": ("Inverted Row", "โน้มตัวดึง"),
    "overhead_reach": ("Overhead Reach", "ยกแขนเหนือศีรษะ"),
    "walking": ("Walking", "เดิน"),
    "stairs_step_up": ("Step-Up", "ก้าวขึ้นบันได"),
    "standing_posture": ("Standing Posture", "ท่ายืน"),
    "sitting_posture": ("Sitting Posture", "ท่านั่ง"),
    "tug": ("Tug Test", "ทดสอบดึง"),
    "wall_handstand": ("Wall Handstand", "แฮนด์สแตนด์ติดผนัง"),
}

_PREFIXES = sorted(
    (
        "form check", "video form", "movecheck", "form",
        "ตรวจฟอร์ม", "เช็คฟอร์ม", "วิเคราะห์ท่า", "ฟอร์ม",
        "ท่าออกกำลังกาย",
    ),
    key=len,
    reverse=True,
)

_CANCEL_WORDS = {"cancel", "stop", "quit", "ยกเลิก", "เลิก", "ออก"}

_CONF_TH = {"low": "ต่ำ", "medium": "ปานกลาง", "high": "สูง"}
_SEVERITY_TH = {"low": "เล็กน้อย", "medium": "ปานกลาง", "high": "มาก"}


def _norm(text: str) -> str:
    return " ".join((text or "").strip().lower().split())


def _match_movement(text: str) -> Optional[str]:
    key = _norm(text)
    if key in _MOVEMENT_ALIASES:
        return _MOVEMENT_ALIASES[key]
    if key in _MOVEMENT_IDS:
        return key
    return None


def parse_start(text: str) -> Optional[str]:
    """Return a movement id when the text is a form-check command."""
    t = _norm(text)
    if not t:
        return None
    for prefix in _PREFIXES:
        latin = all(ord(ch) < 128 for ch in prefix)
        if latin:
            if t == prefix:
                return "push_up"
            if not t.startswith(prefix + " "):
                continue
        elif not t.startswith(prefix):
            continue
        rest = t[len(prefix):].strip()
        if not rest:
            return "push_up"
        return _match_movement(rest) or "push_up"
    return _match_movement(t)


def is_cancel(text: str) -> bool:
    return _norm(text) in _CANCEL_WORDS


def is_command(text: str) -> bool:
    """True for form-check commands, so they don't switch the chat language."""
    return parse_start(text) is not None or is_cancel(text)


def _label(movement: str, th: bool) -> str:
    en, th_name = _MOVEMENT_LABELS.get(
        movement, (movement.replace("_", " ").title(), movement))
    return th_name if th else en


def _engine_root() -> Path:
    if settings.movecheck_dir:
        return Path(settings.movecheck_dir).expanduser().resolve()
    return Path(__file__).resolve().parents[3] / "movement-analysis"


def _engine_python(root: Path) -> Optional[Path]:
    if settings.movecheck_python:
        path = Path(settings.movecheck_python).expanduser()
        return path if path.is_file() else None
    candidates = (
        root / ".venv" / "Scripts" / "python.exe",
        root / ".venv" / "bin" / "python",
    )
    for path in candidates:
        if path.is_file():
            return path
    return None


def engine_problem() -> Optional[str]:
    """Return a short reason the engine can't run, or None when ready."""
    root = _engine_root()
    if not (root / "scripts" / "analyze_video.py").is_file():
        logger.warning("movecheck scripts not found under %s", root)
        return "missing"
    if _engine_python(root) is None:
        logger.warning("movecheck virtualenv not found under %s", root)
        return "missing python"
    return None


def _get_profile(user_id: str) -> dict:
    with db.db() as conn:
        row = conn.execute(
            "SELECT * FROM user_profile WHERE user_id = ?", (user_id,)
        ).fetchone()
    return db.row_to_dict(row) or {}


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------


def start(event, user_id: str, text: str) -> bool:
    """Handle a 'form' text command. Returns True when it was a command."""
    movement = parse_start(text)
    if movement is None:
        return False
    lang = db.get_lang(user_id)
    th = lang == "th"
    if engine_problem():
        line_client.safe_reply(
            event.reply_token, [TextMessage(text=_unavailable_text(th))])
        return True
    db.set_state(user_id, STATE_AWAITING_FORM_VIDEO, {"movement": movement},
                 ttl_seconds=FORM_STATE_TTL_SECONDS)
    line_client.safe_reply(
        event.reply_token,
        [TextMessage(text=_instructions_text(movement, th),
                     quick_reply=_cancel_quick_reply(th))],
    )
    return True


def cancel(event, params: dict) -> None:
    user_id = event.source.user_id
    db.clear_state(user_id)
    th = db.get_lang(user_id) == "th"
    line_client.safe_reply(
        event.reply_token,
        [TextMessage(text="ยกเลิกการตรวจฟอร์มแล้ว" if th
                     else "Form check cancelled.")],
    )


def handle_video(event, user_id: str, movement: str) -> None:
    th = db.get_lang(user_id) == "th"
    duration_ms = getattr(event.message, "duration", None)
    if duration_ms and duration_ms > settings.movecheck_max_seconds * 1000:
        line_client.safe_reply(event.reply_token, [TextMessage(
            text=_too_long_text(th))])
        return
    if engine_problem():
        line_client.safe_reply(
            event.reply_token, [TextMessage(text=_unavailable_text(th))])
        return

    video_bytes = line_client.get_message_content(event.message.id)
    if not video_bytes:
        line_client.safe_reply(event.reply_token, [TextMessage(
            text="ดาวน์โหลดวิดีโอไม่สำเร็จ กรุณาส่งใหม่" if th
            else "Couldn't download that video. Please send it again.")])
        return
    if len(video_bytes) > settings.movecheck_max_mb * 1024 * 1024:
        line_client.safe_reply(event.reply_token, [TextMessage(
            text=_too_big_text(th))])
        return

    logger.info("form check video id=%s movement=%s bytes=%s",
                event.message.id, movement, len(video_bytes))
    db.clear_state(user_id)
    profile = _get_profile(user_id)
    line_client.show_loading(user_id, seconds=30)
    line_client.safe_reply(
        event.reply_token, [TextMessage(text=_analyzing_text(th))])
    threading.Thread(
        target=_analyze_and_push,
        args=(user_id, movement, video_bytes, profile, th),
        daemon=True,
    ).start()


# ---------------------------------------------------------------------------
# Background analysis
# ---------------------------------------------------------------------------


def _analyze_and_push(user_id: str, movement: str, video_bytes: bytes,
                      profile: dict, th: bool) -> None:
    started = time.monotonic()
    tmp_dir = tempfile.mkdtemp(prefix="formcheck_")
    try:
        video_path = Path(tmp_dir) / "input.mp4"
        video_path.write_bytes(video_bytes)
        result = _run_analysis(video_path, movement, profile)
        if result is None:
            text = _failed_text(th)
        else:
            text = format_result(result, "th" if th else "en")
            logger.info(
                "form check movement=%s frames=%s/%s reps=%s confidence=%s "
                "metrics=%s derived=%s in %.1fs", movement,
                result.get("frames_with_pose"), result.get("frames_total"),
                result.get("reps"), result.get("confidence_label"),
                result.get("metrics"), result.get("derived"),
                time.monotonic() - started,
            )
        line_client.safe_push(user_id, [TextMessage(text=text)])
    except Exception:
        logger.exception("form check failed")
        line_client.safe_push(user_id, [TextMessage(text=_failed_text(th))])
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _run_analysis(video_path: Path, movement: str,
                  profile: dict) -> Optional[dict]:
    root = _engine_root()
    python = _engine_python(root)
    if python is None:
        return None
    out_path = video_path.with_suffix(".json")
    cmd = [
        str(python), str(root / "scripts" / "analyze_video.py"),
        "--movement", movement,
        "--video", str(video_path),
        "--json", str(out_path),
        "--max-seconds", str(settings.movecheck_max_seconds),
    ]
    sex = profile.get("sex")
    if sex in ("male", "female", "other"):
        cmd += ["--sex", sex]
    age = profile.get("age")
    if isinstance(age, int) and 10 <= age <= 110:
        cmd += ["--age", str(age)]
    weight = profile.get("weight_kg")
    if isinstance(weight, (int, float)) and weight > 0:
        cmd += ["--bodyweight", str(weight)]

    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    try:
        proc = subprocess.run(
            cmd, cwd=str(root), capture_output=True, text=True,
            encoding="utf-8", errors="replace",
            timeout=settings.movecheck_timeout_seconds, env=env,
        )
    except subprocess.TimeoutExpired:
        logger.warning("movecheck timed out after %ss",
                       settings.movecheck_timeout_seconds)
        return None
    except OSError as e:
        logger.warning("movecheck launch failed: %s", type(e).__name__)
        return None

    if proc.returncode != 0 or not out_path.is_file():
        logger.warning("movecheck failed rc=%s stderr=%s",
                       proc.returncode, (proc.stderr or "")[-1200:])
        return None
    try:
        return json.loads(out_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.warning("movecheck produced invalid JSON")
        return None


# ---------------------------------------------------------------------------
# Message formatting (pure, unit-tested)
# ---------------------------------------------------------------------------


def format_result(result: dict, lang: str = "en") -> str:
    th = lang == "th"
    name = str(result.get("movement_name")
               or result.get("movement_id") or "Movement")
    frames_pose = int(result.get("frames_with_pose") or 0)
    conf = str(result.get("confidence_label") or "low")
    if frames_pose == 0:
        return _no_pose_text(th)

    reps = int(result.get("reps") or 0)
    hold = float(result.get("hold_seconds") or 0)
    lines = [f"📹 {name}"]
    if hold > 0:
        lines.append(f"{'ถือได้' if th else 'Hold'}: {hold:.1f}s")
    else:
        lines.append(f"{'จำนวน' if th else 'Reps'}: {reps}")
    lines.append(
        f"{'ความมั่นใจ' if th else 'Confidence'}: "
        f"{_CONF_TH.get(conf, conf) if th else conf}")

    metrics = result.get("metrics") or {}
    if result.get("movement_id") == "push_up":
        elbows = [metrics.get("left_elbow"), metrics.get("right_elbow")]
        elbows = [float(v) for v in elbows if isinstance(v, (int, float))]
        if elbows:
            depth = min(elbows)
            lines.append(
                f"{'ความลึกข้อศอก' if th else 'Elbow depth'}: {depth:.0f}° "
                f"(target 70-95°)")

    p = result.get("percentile")
    lo = result.get("percentile_low")
    hi = result.get("percentile_high")
    if p is not None and conf != "low" and lo is not None and hi is not None:
        if th:
            lines.append(
                f"เทียบกับคนทั่วไป: ประมาณเปอร์เซ็นไทล์ {p:.0f} "
                f"(ช่วง {lo:.0f}-{hi:.0f})")
        else:
            lines.append(
                f"vs adults: about percentile {p:.0f} "
                f"(range {lo:.0f}-{hi:.0f})")
    elif p is not None and conf == "low":
        lines.append("ยังไม่ให้คะแนนเปอร์เซ็นไทล์ เพราะความมั่นใจต่ำ" if th
                     else "No percentile: confidence is too low.")

    faults = result.get("faults") or []
    top = result.get("top_faults") or []
    shown = [f for f in faults if f.get("id") in top][:3] or faults[:3]
    if shown:
        lines.append("")
        lines.append("⚠️ จุดที่ควรปรับ:" if th else "⚠️ What to fix:")
        for fault in shown:
            fid = str(fault.get("id") or "").replace("_", " ")
            severity = str(fault.get("severity") or "")
            cue = str(fault.get("cue") or fault.get("cause") or "").strip()
            if th:
                label = f"{fid} ({_SEVERITY_TH.get(severity, severity)})"
            else:
                label = f"{fid} ({severity})" if severity else fid
            lines.append(f"- {label}" + (f": {cue}" if cue else ""))
        drills = []
        for fault in shown:
            for drill in fault.get("drills") or []:
                if drill not in drills:
                    drills.append(str(drill))
        if drills:
            lines.append(("ลองฝึก: " if th else "Drills: ")
                         + ", ".join(drills[:4]))
    else:
        lines.append("✅ ไม่พบข้อผิดพลาดหลักในท่าที่วัดได้" if th
                     else "✅ No major faults in the judged metrics.")

    if reps == 0 and hold == 0:
        lines.append("")
        lines.append(
            "ตรวจไม่พบรอบการเคลื่อนไหวที่ครบถ้วน — "
            "ลองถ่ายจากด้านข้าง ให้เห็นแขนและลำตัวชัด ๆ" if th else
            "No complete rep was detected. Film from the side so the elbow "
            "and body line are clearly visible.")
    if conf == "low":
        lines.append("")
        lines.append("ถ่ายด้านข้างให้เห็นทั้งตัว จะช่วยให้ผลแม่นขึ้น" if th
                     else "Re-film from the side with your whole body in "
                          "frame for a better read.")

    lines.append("")
    lines.append(
        "เป็นการคัดกรองจากกล้อง 2D ไม่ใช่การวินิจฉัย — "
        "เจ็บให้หยุดและปรึกษาผู้เชี่ยวชาญ" if th else
        "Screening from a single 2D camera, not a diagnosis. "
        "Stop if it hurts and ask a professional.")
    return "\n".join(lines)[:4900]


def _instructions_text(movement: str, th: bool) -> str:
    name = _label(movement, th)
    seconds = settings.movecheck_max_seconds
    if th:
        return (
            f"📹 ตรวจฟอร์ม {name}\n\n"
            f"ส่งวิดีโอสั้น ไม่เกิน {seconds} วินาที\n"
            "• ถ่ายด้านข้าง ให้เห็นทั้งตัว\n"
            "• ทำ 5-10 ครั้งต่อเนื่อง\n"
            "• วางกล้องให้นิ่ง แสงพอ\n\n"
            "วิดีโอจะถูกลบหลังวิเคราะห์ และผลเป็นการคัดกรองเบื้องต้น "
            "ไม่ใช่การวินิจฉัย\n"
            "พิมพ์ 'ยกเลิก' เพื่อออก"
        )
    return (
        f"📹 Form check: {name}\n\n"
        f"Send a short video (under {seconds}s)\n"
        "• Side view, full body in frame\n"
        "• Do 5-10 continuous reps\n"
        "• Keep the camera still and well lit\n\n"
        "The video is deleted after analysis. This is screening, "
        "not a diagnosis.\n"
        "Type 'cancel' to exit."
    )


def _no_pose_text(th: bool) -> str:
    if th:
        return (
            "📹 ตรวจไม่พบคนในวิดีโอ\n\n"
            "ถ่ายด้านข้าง ให้เห็นทั้งตัว แสงสว่าง กล้องนิ่ง "
            f"แล้วส่งมาใหม่ (ไม่เกิน {settings.movecheck_max_seconds} วินาที)"
        )
    return (
        "📹 I couldn't find a person in that video.\n\n"
        "Re-film from the side with your whole body visible, good light, "
        f"and a still camera (under {settings.movecheck_max_seconds}s)."
    )


def _analyzing_text(th: bool) -> str:
    return ("⏳ กำลังวิเคราะห์วิดีโอ... จะส่งผลให้เร็ว ๆ นี้" if th
            else "⏳ Analyzing your video... I'll send the result shortly.")


def _failed_text(th: bool) -> str:
    return ("วิเคราะห์วิดีโอไม่สำเร็จ ลองส่งใหม่ให้เห็นทั้งตัว" if th
            else "Couldn't analyze that video. Try again with your full "
                 "body in frame.")


def _too_long_text(th: bool) -> str:
    seconds = settings.movecheck_max_seconds
    return (f"วิดีโอยาวเกิน {seconds} วินาที กรุณาถ่ายให้สั้นลง" if th
            else f"Video is longer than {seconds}s. Please send a shorter one.")


def _too_big_text(th: bool) -> str:
    return (f"ไฟล์ใหญ่เกิน {settings.movecheck_max_mb} MB" if th
            else f"File is larger than {settings.movecheck_max_mb} MB.")


def _unavailable_text(th: bool) -> str:
    return ("ฟีเจอร์ตรวจฟอร์มยังไม่พร้อมบนเซิร์ฟเวอร์นี้" if th
            else "Form check isn't available on this server yet.")


def _cancel_quick_reply(th: bool) -> QuickReply:
    return QuickReply(items=[QuickReplyItem(action=PostbackAction(
        label="ยกเลิก" if th else "Cancel",
        data="action=form_cancel"))])
