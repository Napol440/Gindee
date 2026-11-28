"""Scheduled daily nutrition nudges and Sunday LINE weekly report cards."""

import json
import logging
import time
from datetime import date, datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from linebot.v3.messaging import (
    FlexBox,
    FlexBubble,
    FlexButton,
    FlexCarousel,
    FlexImage,
    FlexMessage,
    FlexText,
    PostbackAction,
    TextMessage,
)

from app import db, line_client
from app.config import settings
from app.constants import WEB_USER_PREFIX
from app.web import scoring

logger = logging.getLogger(__name__)


def run_due(now: datetime) -> None:
    """Send messages once a user's local clock has passed their scheduled time."""
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    users = _line_users()
    if not users:
        return

    due: list[tuple[str, str, date, str]] = []
    for user_id, tz_name in users:
        local = now.astimezone(_zone(tz_name))
        if local.hour >= 16:
            due.append((user_id, "daily", local.date(), tz_name))
        if local.weekday() == 6 and local.hour >= 20:
            due.append((user_id, "weekly", local.date(), tz_name))
    due = [item for item in due if _needs_delivery(
        item[0], item[1], item[2].isoformat() if item[1] == "daily"
        else (item[2] - timedelta(days=6)).isoformat())]
    if not due or _quota_is_full():
        return

    for user_id, kind, local_day, tz_name in due:
        period = local_day.isoformat() if kind == "daily" else (
            local_day - timedelta(days=6)).isoformat()
        if not _claim(user_id, kind, period):
            continue
        try:
            message = _daily_message(user_id, local_day, tz_name) if kind == "daily" else (
                _weekly_message(user_id, local_day, tz_name))
            if message is None:
                _finish(user_id, kind, period, delivered=False)
                continue
            ok = line_client.safe_push(user_id, [message])
            _finish(user_id, kind, period, delivered=ok)
        except Exception:
            logger.exception("scheduled %s report failed", kind)
            _finish(user_id, kind, period, delivered=False)


def _line_users() -> list[tuple[str, str]]:
    with db.db() as conn:
        rows = conn.execute(
            "SELECT user_id, timezone FROM user_profile WHERE user_id NOT LIKE ?",
            (WEB_USER_PREFIX + "%",),
        ).fetchall()
    return [(r["user_id"], r["timezone"] or settings.default_timezone) for r in rows]


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except Exception:
        return ZoneInfo(settings.default_timezone)


def _quota_is_full() -> bool:
    try:
        from app import quota
        return quota.should_skip_noncritical_push()
    except Exception:
        logger.exception("LINE quota check failed for scheduled report")
        return True


def _claim(user_id: str, kind: str, period: str) -> bool:
    now = int(time.time())
    with db.db() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO scheduled_report_delivery "
            "(user_id, report_type, period_key, status, claimed_at) "
            "VALUES (?, ?, ?, 'sending', ?)", (user_id, kind, period, now),
        )
        if conn.execute("SELECT changes()").fetchone()[0] == 1:
            return True
        # Recover a process crash while sending, and retry prior API failures.
        conn.execute(
            "UPDATE scheduled_report_delivery SET status='sending', claimed_at=? "
            "WHERE user_id=? AND report_type=? AND period_key=? "
            "AND (status='failed' OR (status='sending' AND claimed_at < ?))",
            (now, user_id, kind, period, now - 900),
        )
        return conn.execute("SELECT changes()").fetchone()[0] == 1


def _needs_delivery(user_id: str, kind: str, period: str) -> bool:
    with db.db() as conn:
        row = conn.execute(
            "SELECT status FROM scheduled_report_delivery "
            "WHERE user_id=? AND report_type=? AND period_key=?",
            (user_id, kind, period),
        ).fetchone()
    return not row or row["status"] != "sent"


def _finish(user_id: str, kind: str, period: str, delivered: bool) -> None:
    with db.db() as conn:
        conn.execute(
            "UPDATE scheduled_report_delivery SET status=?, delivered_at=? "
            "WHERE user_id=? AND report_type=? AND period_key=?",
            ("sent" if delivered else "failed", int(time.time()) if delivered else None,
             user_id, kind, period),
        )


def _profile(user_id: str) -> Optional[dict]:
    with db.db() as conn:
        row = conn.execute("SELECT * FROM user_profile WHERE user_id=?", (user_id,)).fetchone()
    return db.row_to_dict(row)


def _entries(user_id: str, start: str, end: str) -> list[dict]:
    with db.db() as conn:
        rows = conn.execute(
            "SELECT * FROM food_log WHERE user_id=? AND eaten_at>=? AND eaten_at<? ORDER BY eaten_at",
            (user_id, start, end),
        ).fetchall()
    return [db.row_to_dict(r) for r in rows]


def _bounds(day: date, tz_name: str) -> tuple[str, str]:
    tz = _zone(tz_name)
    start = datetime(day.year, day.month, day.day, tzinfo=tz).astimezone(timezone.utc)
    end = datetime.combine(day + timedelta(days=1), datetime.min.time(), tzinfo=tz).astimezone(timezone.utc)
    return start.isoformat(timespec="seconds"), end.isoformat(timespec="seconds")


def _daily_message(user_id: str, day: date, tz_name: str):
    profile = _profile(user_id)
    if not profile:
        return None
    start, end = _bounds(day, tz_name)
    rows = _entries(user_id, start, end)
    lang = db.get_lang(user_id)
    th = lang == "th"
    kcal = sum(float(r.get("kcal") or 0) for r in rows)
    protein = sum(float(r.get("protein_g") or 0) for r in rows)
    target = scoring.macro_targets(float(profile["daily_target_kcal"]))["protein_g"]
    prefs = _user_prefs(user_id)
    if prefs.get("protein_goal_g") and prefs.get("premium_since"):
        target = float(prefs["protein_goal_g"])
    gaps: list[str] = []
    if not rows:
        gaps.append("No meals are in today's log yet. Add your meals so Gindee can give you a more useful check." if not th else
                    "วันนี้ยังไม่มีรายการอาหาร ลองบันทึกมื้อที่กินเพื่อให้ Gindee ช่วยเช็กได้แม่นขึ้น")
    else:
        expected = target * 0.65
        if protein < expected:
            remaining = max(0, round(target - protein))
            gaps.append((f"Protein is about {round(protein)} g so far (daily goal {round(target)} g). "
                         f"A protein-rich dinner or snack could help; roughly {remaining} g remains.") if not th else
                        f"โปรตีนตอนนี้ประมาณ {round(protein)} กรัม (เป้าหมาย {round(target)} กรัม) ลองเพิ่มโปรตีนในมื้อเย็นหรือของว่าง อีกประมาณ {remaining} กรัม")
        else:
            gaps.append((f"Protein is on track: about {round(protein)} of {round(target)} g.") if not th else
                        f"โปรตีนเป็นไปตามเป้าแล้ว: ประมาณ {round(protein)} จาก {round(target)} กรัม")
        gaps.append(("For fibre and micronutrient variety, include vegetables, fruit, beans or whole grains if they haven't featured today.") if not th else
                    "เพื่อเพิ่มใยอาหารและความหลากหลาย ลองเพิ่มผัก ผลไม้ ถั่ว หรือธัญพืชไม่ขัดสี หากวันนี้ยังไม่ได้กิน")

    recent_lows = _recent_micro_gaps(user_id, day)
    if recent_lows:
        names = ", ".join(_nutrient_name(n, th) for n in recent_lows[:3])
        gaps.append((f"Your recent meal-based estimate flagged {names}. This is an estimate, not a diagnosis.") if not th else
                    f"ค่าประเมินจากอาหารช่วงล่าสุดพบว่า {names} อาจต่ำกว่าค่าอ้างอิง ทั้งหมดเป็นเพียงการประมาณ ไม่ใช่การวินิจฉัย")

    text = ("🌿 GINDEE · DAILY CHECK-IN\n" if not th else "🌿 GINDEE · เช็กอินประจำวัน\n")
    text += f"{day:%d %b %Y}\n\n" + "\n\n".join(gaps)
    if rows:
        text += (f"\n\nLogged so far: {round(kcal):,} kcal." if not th else
                 f"\n\nบันทึกแล้ว: {round(kcal):,} kcal")
    text += ("\n\nNutrition estimates are approximate and based only on foods you log." if not th else
             "\n\nค่าประมาณโภชนาการอ้างอิงจากอาหารที่คุณบันทึกเท่านั้น")
    return TextMessage(text=text)


def _user_prefs(user_id: str) -> dict:
    with db.db() as conn:
        row = conn.execute("SELECT protein_goal_g, premium_since FROM user_prefs WHERE user_id=?",
                           (user_id,)).fetchone()
    return dict(row) if row else {}


def _recent_micro_gaps(user_id: str, today: date) -> list[str]:
    with db.db() as conn:
        row = conn.execute(
            "SELECT payload FROM nutrient_report WHERE user_id=? ORDER BY created_at DESC LIMIT 1",
            (user_id,),
        ).fetchone()
    if not row:
        return []
    try:
        report = json.loads(row["payload"])
        end = date.fromisoformat(report["end"])
        if end < today - timedelta(days=8) or end > today:
            return []
        return [str(n["id"]) for n in report.get("nutrients", [])
                if n.get("kind") == "target" and n.get("status") == "low"]
    except (ValueError, TypeError, KeyError, json.JSONDecodeError):
        return []


def _nutrient_name(key: str, th: bool) -> str:
    names = {
        "fibre_g": ("fibre", "ใยอาหาร"), "iron_mg": ("iron", "ธาตุเหล็ก"),
        "magnesium_mg": ("magnesium", "แมกนีเซียม"), "calcium_mg": ("calcium", "แคลเซียม"),
        "potassium_mg": ("potassium", "โพแทสเซียม"), "vitamin_c_mg": ("vitamin C", "วิตามินซี"),
        "vitamin_a_ug": ("vitamin A", "วิตามินเอ"),
    }
    pair = names.get(key, (key.replace("_", " "), key.replace("_", " ")))
    return pair[1 if th else 0]


def _weekly_message(user_id: str, today: date, tz_name: str):
    profile = _profile(user_id)
    if not profile:
        return None
    lang = db.get_lang(user_id)
    th = lang == "th"
    days = [today - timedelta(days=i) for i in range(6, -1, -1)]
    start, _ = _bounds(days[0], tz_name)
    _, end = _bounds(today, tz_name)
    rows = _entries(user_id, start, end)
    totals: dict[date, dict] = {d: {"kcal": 0.0, "protein": 0.0} for d in days}
    zone = _zone(tz_name)
    for row in rows:
        eaten = datetime.fromisoformat(row["eaten_at"].replace("Z", "+00:00"))
        if eaten.tzinfo is None:
            eaten = eaten.replace(tzinfo=timezone.utc)
        d = eaten.astimezone(zone).date()
        if d in totals:
            totals[d]["kcal"] += float(row.get("kcal") or 0)
            totals[d]["protein"] += float(row.get("protein_g") or 0)
    from app.web.exercise import daily_burned
    movement = daily_burned(user_id, days[0], today, tz_name)
    _refresh_micro_report(user_id, days[0], today, rows, tz_name,
                          profile.get("sex"))
    low_micros = _recent_micro_gaps(user_id, today)
    target = float(profile["daily_target_kcal"])
    avg = sum(totals[d]["kcal"] for d in days) / 7
    minutes = sum(v["minutes"] for v in movement.values())
    burned = sum(v["kcal"] for v in movement.values())
    date_range = f"{days[0]:%d %b} – {today:%d %b}"
    summary_contents = [
        FlexText(text="GINDEE · WEEKLY REPORT" if not th else "GINDEE · รายงานประจำสัปดาห์",
                 weight="bold", size="xs", color="#10A452", wrap=True),
        FlexText(text="Your week" if not th else "สัปดาห์ของคุณ", weight="bold", size="xl",
                 color="#0D1A12", margin="sm", wrap=True),
        FlexText(text=date_range, size="sm", color="#56625B", margin="sm"),
        FlexText(text=(f"Average food: {round(avg):,} kcal/day" if not th else
                       f"อาหารเฉลี่ย: {round(avg):,} kcal/วัน"), size="md", weight="bold",
                 color="#0D1A12", margin="lg", wrap=True),
        FlexText(text=(f"Daily target: {round(target):,} kcal" if not th else
                       f"เป้าหมายต่อวัน: {round(target):,} kcal"), size="sm", color="#56625B", margin="sm"),
        FlexText(text=(f"🏃 Exercise: {round(minutes)} min · {round(burned):,} kcal" if not th else
                       f"🏃 ออกกำลังกาย: {round(minutes)} นาที · {round(burned):,} kcal"),
                 size="sm", color="#0C9348", margin="md", wrap=True),
    ]
    if low_micros:
        labels = ", ".join(_nutrient_name(n, th) for n in low_micros[:4])
        summary_contents.append(FlexText(
            text=(f"Recent estimated gaps: {labels}" if not th else
                  f"สารอาหารที่ประเมินว่าควรใส่ใจ: {labels}"),
            size="sm", color="#A65D00", margin="md", wrap=True))
    summary_contents.extend([
        FlexText(text=("Values are estimates based on logged meals." if not th else
                       "ตัวเลขเป็นค่าประมาณจากมื้ออาหารที่บันทึก"), size="xs", color="#86918A",
                 margin="md", wrap=True),
        FlexImage(url=_food_image_url(user_id), size="full", aspect_ratio="20:9",
                  aspect_mode="cover", margin="lg"),
    ])
    summary = FlexBubble(body=FlexBox(layout="vertical", contents=summary_contents),
                         styles={"body": {"backgroundColor": "#FFFFFF"}})
    cards = [summary]
    for d in days:
        t = totals[d]
        ex = movement.get(d, {"minutes": 0, "kcal": 0})
        label = d.strftime("%A %d %b")
        if th:
            label = f"{d:%d/%m} · " + ["จันทร์", "อังคาร", "พุธ", "พฤหัสบดี", "ศุกร์", "เสาร์", "อาทิตย์"][d.weekday()]
        meal_text = (f"🍚 {round(t['kcal']):,} kcal · {round(t['protein'])} g protein" if not th else
                     f"🍚 {round(t['kcal']):,} kcal · โปรตีน {round(t['protein'])} กรัม") if t["kcal"] else (
                     "No meals logged" if not th else "ยังไม่มีบันทึกอาหาร")
        exercise_text = (f"🏃 {round(ex['minutes'])} min · {round(ex['kcal'])} kcal" if not th else
                         f"🏃 {round(ex['minutes'])} นาที · {round(ex['kcal'])} kcal")
        cards.append(FlexBubble(body=FlexBox(layout="vertical", contents=[
            FlexText(text="GINDEE · WEEKLY REPORT" if not th else "GINDEE · รายงานประจำสัปดาห์",
                     size="xs", weight="bold", color="#10A452", wrap=True),
            FlexText(text=label, size="lg", weight="bold", color="#0D1A12", margin="md", wrap=True),
            FlexText(text=meal_text, size="sm", margin="lg", wrap=True),
            FlexText(text=exercise_text, size="sm", margin="sm", color="#0C9348", wrap=True),
            FlexButton(style="primary", height="sm", margin="lg",
                       action=PostbackAction(label="Open food log" if not th else "เปิดบันทึกอาหาร",
                                             data="action=log_open")),
        ]), styles={"body": {"backgroundColor": "#E2F7E8" if d == today else "#FFFFFF"}}))
    return FlexMessage(alt_text="Your weekly Gindee nutrition report" if not th else "รายงานโภชนาการประจำสัปดาห์",
                       contents=FlexCarousel(contents=cards))


def _refresh_micro_report(user_id: str, start_day: date, end_day: date,
                          rows: list[dict], tz_name: str,
                          sex: Optional[str]) -> None:
    """Estimate logged micronutrients once per report week for daily follow-ups."""
    period = f"scheduled:{start_day.isoformat()}..{end_day.isoformat()}"
    with db.db() as conn:
        cached = conn.execute(
            "SELECT 1 FROM nutrient_report WHERE user_id=? AND period_key=?",
            (user_id, period),
        ).fetchone()
    if cached or not rows:
        return
    try:
        from app import llm
        from app.web.premium import MICRO_PROMPT, REFS
        meal_counts: dict[str, dict] = {}
        logged_days: set[date] = set()
        zone = _zone(tz_name)
        for row in rows:
            dish = (row.get("dish_name") or "Meal")[:100]
            item = meal_counts.setdefault(dish, {"times": 0, "grams": 0})
            item["times"] += 1
            item["grams"] += row.get("estimated_grams") or 0
            eaten = datetime.fromisoformat(row["eaten_at"].replace("Z", "+00:00"))
            if eaten.tzinfo is None:
                eaten = eaten.replace(tzinfo=timezone.utc)
            logged_days.add(eaten.astimezone(zone).date())
        lines = [f"- {dish}: eaten {v['times']}x, ~{round(v['grams'] / v['times']) if v['grams'] else '?'} g each"
                 for dish, v in sorted(meal_counts.items(), key=lambda kv: -kv[1]["times"])[:40]]
        raw = llm.call_text_json(
            MICRO_PROMPT,
            f"Logged days: {len(logged_days)}\nMeals:\n" + "\n".join(lines),
        )
        if not isinstance(raw, dict) or not isinstance(raw.get("nutrients"), dict):
            return
        out = []
        for nutrient, (unit, kind, female_ref, male_ref) in REFS.items():
            value = (raw["nutrients"].get(nutrient) or {}).get("value")
            try:
                value = float(value) if value is not None else None
            except (TypeError, ValueError):
                value = None
            if value is not None and not 0 <= value <= 100000:
                value = None
            ref = male_ref if sex == "male" else female_ref
            percent = round(value / ref * 100) if value is not None else None
            status = None if percent is None else (
                ("high" if percent > 100 else "ok") if kind == "limit"
                else ("low" if percent < 70 else "ok"))
            out.append({"id": nutrient, "value": round(value, 1) if value is not None else None,
                        "unit": unit, "kind": kind, "ref": ref, "pct": percent,
                        "status": status})
        payload = {"start": start_day.isoformat(), "end": end_day.isoformat(),
                   "logged_days": len(logged_days), "nutrients": out,
                   "note": str(raw.get("note") or "")[:240]}
        with db.db() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO nutrient_report (user_id, period_key, payload, created_at) "
                "VALUES (?, ?, ?, ?)",
                (user_id, period, json.dumps(payload, ensure_ascii=False),
                 datetime.now(timezone.utc).isoformat(timespec="seconds")),
            )
    except Exception:
        logger.exception("weekly micronutrient estimate failed")


def _food_image_url(user_id: str) -> str:
    origin = (settings.gindee_base_url or "https://gindee.onrender.com").rstrip("/")
    with db.db() as conn:
        photo = conn.execute(
            "SELECT mp.file FROM meal_photo mp JOIN food_log f ON f.id=mp.entry_id "
            "WHERE mp.user_id=? ORDER BY f.eaten_at DESC LIMIT 1", (user_id,),
        ).fetchone()
    if photo:
        from app.web.photos import url as photo_url
        return origin + photo_url(photo["file"])
    return origin + "/static/pad_kra_pao.jpg"
