"""Food Scan: postback entry, image handling, vision LLM, dish matching, reply text."""

import json
import logging
import re
from pathlib import Path
from typing import Any, Optional

from linebot.v3.messaging import Message, PostbackAction, QuickReply, QuickReplyItem, TextMessage
from rapidfuzz import fuzz, process

from app import constants, db, llm, line_client
from app.constants import PHOTO_STATE_TTL_SECONDS, STATE_AWAITING_FOOD_PHOTO

logger = logging.getLogger(__name__)

THAI_FOODS_PATH = Path(__file__).resolve().parents[2] / "data" / "thai_foods.json"

SYSTEM_PROMPT = """You are a nutrition estimation assistant for Thai food.
The photo is most likely Thai food (street food, rice dishes, curries, noodle soups, salads, desserts). Use the common Thai dish name where applicable.
Estimate portion size from visible cues such as plate, bowl, cutlery.
Estimates only: be honest about uncertainty, set confidence accordingly.
If the image is not food, return is_food=false with an empty items array.

Return ONLY valid JSON with no markdown fences, exactly this shape:
{
  "is_food": true,
  "items": [
    {
      "name_en": "...",
      "name_th": "...",
      "matched_dish_en": "exact English table name, or null when uncertain",
      "estimated_grams": 0,
      "calories_kcal": 0,
      "protein_g": 0,
      "carbs_g": 0,
      "fat_g": 0,
      "allergens": ["peanut|tree_nut|shellfish|fish|egg|milk|soy|wheat|sesame, as usually present in this dish incl. sauces (fish sauce, shrimp paste, oyster sauce, soy sauce)"]
    }
  ],
  "confidence": "low|medium|high",
  "notes": "short note about assumptions, e.g. portion size, sauces, oil"
}"""

_ERROR_TH = "ขออภัย อ่านรูปไม่สำเร็จ กรุณาลองส่งรูปใหม่อีกครั้งนะคะ"
_ERROR_EN = "Sorry, I couldn't read that photo. Please try sending it again."
_NOT_FOOD_TH = "รูปนี้ดูเหมือนไม่ใช่อาหารนะคะ ส่งรูปอาหารจานโปรดมาได้เลย!"
_NOT_FOOD_EN = "That doesn't look like food. Send a photo of your meal instead!"
_PROMPT_TH = "กรุณาแตะปุ่ม Food Scan แล้วส่งรูปอาหารมาได้เลยนะคะ"
_PROMPT_EN = "Please tap the Food Scan button first, then send a photo of your meal."
_PENDING_TH = "หมดเวลาการส่งรูปแล้ว กรุณาแตะปุ่ม Food Scan ใหม่อีกครั้งนะคะ"
_PENDING_EN = "That photo session expired. Please tap Food Scan again."

SOURCE_TABLE_TH = "ข้อมูล: ตารางอาหารไทยโดยประมาณ (รออ้างอิง INMU)"
SOURCE_TABLE_EN = "Source: approximate Thai food table (INMU reference pending)"
SOURCE_AI_TH = "ข้อมูล: ประมาณการจาก AI"
SOURCE_AI_EN = "Source: AI estimate"
DISCLAIMER_TH = "⚠️ ตัวเลขเป็นการประมาณการเบื้องต้นเท่านั้น ไม่ใช่คำแนะนำทางการแพทย์หรือโภชนาการ"
DISCLAIMER_EN = "⚠️ These are rough estimates only, not medical or dietary advice."

_table_cache: Optional[list[dict]] = None


def _load_table() -> list[dict]:
    global _table_cache
    if _table_cache is None:
        try:
            with open(THAI_FOODS_PATH, encoding="utf-8") as f:
                data = json.load(f)
            # Accept either a bare list or {"dishes": [...]}.
            if isinstance(data, dict):
                data = data.get("dishes", [])
            _table_cache = data if isinstance(data, list) else []
        except (OSError, json.JSONDecodeError) as e:
            logger.warning("thai_foods.json unavailable: %s", type(e).__name__)
            _table_cache = []
    return _table_cache


def _vision_system_prompt() -> str:
    """Give the vision model the exact catalog names used by nutrition grounding."""
    candidates = []
    for entry in _load_table():
        aliases = ", ".join(entry.get("aliases") or [])
        line = f"- {entry.get('dish_en')} | {entry.get('dish_th')}"
        if aliases:
            line += f" | aliases: {aliases}"
        candidates.append(line)
    if not candidates:
        return SYSTEM_PROMPT
    return (
        SYSTEM_PROMPT
        + "\n\nThai dish catalog (canonical English | Thai | aliases):\n"
        + "\n".join(candidates)
        + "\n\nRecognition notes: Khao Kha Moo is rice with braised pork leg, often with dark gravy, egg, and greens; distinguish it from roast-pork rice when the image supports that distinction. Moo Yang is Thai grilled pork. A composed plate with rice, a main dish, egg, and greens is usually one meal item; do not count small sauces, condiments, or side broth as separate items unless they are substantial servings."
        + "\nFor each item, set matched_dish_en to exactly one canonical English name from this catalog only when the photo visibly supports that match. Set it to null if the dish is absent or if visually similar dishes cannot be distinguished. Never choose a close catalog match just to fill the field. When matched, use that entry's canonical English and Thai names in name_en and name_th. Keep confidence about dish identification, and state uncertainty in notes."
    )


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------


def start(event, params: dict) -> None:
    """Postback: user tapped Food Scan."""
    user_id = event.source.user_id
    db.set_state(user_id, STATE_AWAITING_FOOD_PHOTO, ttl_seconds=PHOTO_STATE_TTL_SECONDS)
    lang = db.get_lang(user_id)
    text = (
        "ส่งรูปอาหารของคุณมาได้เลยค่ะ 📸\n"
        "หรือพิมพ์บอกว่ากินอะไร เช่น \"ข้าวมันไก่ 1 จาน\"\n"
        "ฉันจะประมาณแคลอรี่และสารอาหารให้"
        if lang == "th"
        else "Send a photo of your meal 📸\n"
        "or type what you ate, e.g. \"chicken rice and iced tea\".\n"
        "I'll estimate the calories and nutrition."
    )
    line_client.safe_reply(event.reply_token, [TextMessage(text=text)])


def handle_image(event, user_id: str) -> None:
    """Image message while possibly awaiting a food photo."""
    state, _ = db.get_state(user_id)
    lang = db.get_lang(user_id)
    if state != STATE_AWAITING_FOOD_PHOTO:
        text = _PENDING_TH if lang == "th" else _PENDING_EN
        line_client.safe_reply(event.reply_token, [TextMessage(text=text)])
        return

    db.clear_state(user_id)  # consume the one-shot state before long work
    line_client.show_loading(user_id)

    image_bytes = line_client.get_message_content(event.message.id)
    if not image_bytes:
        text = _ERROR_TH if lang == "th" else _ERROR_EN
        line_client.safe_reply(event.reply_token, [TextMessage(text=text)])
        return

    result = call_vision_llm(image_bytes)
    reply_msg = build_reply(result, lang, event, user_id)
    # Persist grounded items so the "Save to my log" postback can find them
    # (keyed by this image's message id, 30 min TTL).
    if result and result.get("is_food") and result.get("items"):
        message_id = getattr(getattr(event, "message", None), "id", "") or ""
        if message_id:
            items = ground_items(result["items"])[:6]
            db.save_pending_scan(user_id, message_id, {"items": items})
    line_client.safe_reply(event.reply_token, [reply_msg])


def handle_text(event, user_id: str, text: str, *, free_text: bool = False) -> bool:
    """Typed meal description -> estimate reply. Returns False if it wasn't food
    and free_text is set (caller then shows its usual hint instead)."""
    from app.features import meal_ai

    lang = db.get_lang(user_id)
    line_client.show_loading(user_id)
    result = meal_ai.estimate_from_text(text)
    if result is not None and not (result.get("is_food") and result.get("items")):
        if free_text:
            return False
        text_out = ("ไม่พบชื่ออาหารในข้อความนี้ ลองพิมพ์ เช่น \"ข้าวมันไก่ 1 จาน กับชาเย็น\" หรือส่งรูปอาหารมาได้เลยค่ะ"
                    if lang == "th" else
                    "I couldn't find a food in that. Try e.g. \"chicken rice and iced tea\", or send a photo.")
        line_client.safe_reply(event.reply_token, [TextMessage(text=text_out)])
        return True
    if result is not None and not free_text:
        db.clear_state(user_id)  # done with Food Scan; a non-food reply above keeps it open
    reply_msg = build_reply(result, lang, event, user_id)
    if result and result.get("is_food") and result.get("items"):
        message_id = getattr(getattr(event, "message", None), "id", "") or ""
        if message_id:
            db.save_pending_scan(user_id, message_id, {"items": ground_items(result["items"])[:6]})
    line_client.safe_reply(event.reply_token, [reply_msg])
    return True


def tips(event, params: dict) -> None:
    """Postback: healthier swaps and coaching for a recent scan/estimate."""
    from app.features import meal_ai

    user_id = event.source.user_id
    lang = db.get_lang(user_id)
    message_id = params.get("mid", "")
    payload = db.get_pending_scan(user_id, message_id)
    if payload is None:
        text = ("ไม่พบผลการสแกนล่าสุด (หมดอายุ 30 นาที) กรุณาสแกนใหม่อีกครั้งนะคะ" if lang == "th"
                else "No recent scan found (it expires after 30 min). Please scan again.")
        line_client.safe_reply(event.reply_token, [TextMessage(text=text)])
        return
    line_client.show_loading(user_id)
    ctx = meal_ai.user_context(user_id)
    coach = meal_ai.coach_meal(payload.get("items") or [], goal=ctx["goal"],
                               conditions=ctx["conditions"], lang=lang,
                               target_kcal=ctx["target_kcal"])
    if coach is None:
        text = ("ขออภัย ตอนนี้ยังให้คำแนะนำไม่ได้ ลองใหม่อีกครั้งนะคะ" if lang == "th"
                else "Sorry, I couldn't get tips right now. Please try again.")
        line_client.safe_reply(event.reply_token, [TextMessage(text=text)])
        return
    quick = QuickReply(items=[QuickReplyItem(action=PostbackAction(
        label="บันทึกลงบันทึก" if lang == "th" else "Save to my log",
        data="action=save_meal&mid=" + message_id))])
    line_client.safe_reply(event.reply_token, [
        TextMessage(text=meal_ai.format_coach_text(coach, lang), quick_reply=quick)])


# ---------------------------------------------------------------------------
# Vision LLM
# ---------------------------------------------------------------------------


def call_vision_llm(image_bytes: bytes, mime: str = "image/jpeg") -> Optional[dict[str, Any]]:
    result = llm.call_vision_json(_vision_system_prompt(), "Estimate this meal.", image_bytes, mime)
    if result is None:
        return None
    # Basic shape validation.
    if "is_food" not in result:
        return None
    if not isinstance(result.get("items", []), list):
        return None
    result.setdefault("items", [])
    result.setdefault("confidence", "low")
    result.setdefault("notes", "")
    return result


# ---------------------------------------------------------------------------
# Dish matching against Thai food table
# ---------------------------------------------------------------------------


def _candidate_strings(entry: dict) -> list[str]:
    out = [entry.get("dish_en", ""), entry.get("dish_th", "")]
    out.extend(entry.get("aliases") or [])
    return [s for s in out if s]


def match_dish(name_en: str, name_th: str = "",
               table: Optional[list[dict]] = None) -> Optional[dict]:
    """Fuzzy-match an LLM dish name against the Thai food table.

    Returns the matched table entry or None. Matching uses rapidfuzz over
    dish_en, dish_th and aliases (threshold 80).
    """
    table = table if table is not None else _load_table()
    if not table:
        return None
    queries = [q.strip().lower() for q in (name_en or "", name_th or "") if q and q.strip()]
    if not queries:
        return None
    best_key, best_entry = None, None
    for entry in table:
        cands = []
        for cand in _candidate_strings(entry):
            # "Khao Soi (northern curry noodles)" -> also try "Khao Soi" and the description.
            cands += [cand] + [p for p in re.split(r"[()]", cand) if p.strip() and p != cand]
        for cand in cands:
            c = cand.strip().lower()
            for q in queries:
                key = _match_key(q, c)
                if key[0] >= MATCH_THRESHOLD and (best_key is None or key > best_key):
                    best_key, best_entry = key, entry
    return best_entry


MATCH_THRESHOLD = 85
_STOP = {"with", "and", "the", "a", "an", "of", "in", "on", "style"}


def _toks(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", s) if w not in _STOP}


def _match_key(q: str, c: str) -> tuple:
    """Score one query/candidate pair; returns a sortable (score, coverage, closeness).

    Every word of the table name must appear in the model's name (typos allowed),
    so "pad thai" matches "shrimp pad thai with egg" but the model's "mango" does
    not match "mango sticky rice", nor "fried chicken" match "grilled chicken".
    The table name must also cover at least half of the model's name, and ties
    go to the table name that covers more of it.
    """
    qt, ct = _toks(q), _toks(c)
    if qt and ct:
        hits = [t for t in ct if any(fuzz.ratio(t, w) >= 80 for w in qt)]
        coverage = len(hits) / len(qt)
        if len(hits) < len(ct) or coverage < 0.5:
            return (0, 0, 0)
        return (100, coverage, fuzz.token_sort_ratio(q, c))
    if qt or ct:  # one side Latin, the other Thai: not comparable
        return (0, 0, 0)
    # Thai script has no word breaks: containment, or near-identical spelling.
    close = fuzz.ratio(q, c)
    if c in q and len(c) / len(q) >= 0.5:
        return (100, len(c) / len(q), close)
    return (close, close / 100, close) if close >= 90 else (0, 0, 0)


def compute_from_table(entry: dict, grams: float) -> Optional[dict]:
    """per_100g * grams / 100. Returns None if any value is null (TODO table)."""
    per = entry.get("per_100g") or {}
    values = [per.get("kcal"), per.get("protein_g"), per.get("carbs_g"), per.get("fat_g")]
    if any(v is None for v in values):
        return None
    factor = grams / 100.0
    return {
        "calories_kcal": round(values[0] * factor, 1),
        "protein_g": round(values[1] * factor, 1),
        "carbs_g": round(values[2] * factor, 1),
        "fat_g": round(values[3] * factor, 1),
        "matched_dish_en": entry.get("dish_en"),
        "matched_dish_th": entry.get("dish_th"),
        "source": "thai_table",
    }


def ground_items(items: list[dict]) -> list[dict]:
    """Attach table-grounded nutrition where possible; mark source label."""
    grounded = []
    for item in items:
        grams = item.get("estimated_grams") or 0
        if "matched_dish_en" in item:
            requested = (item.get("matched_dish_en") or "").strip().casefold()
            entry = next((row for row in _load_table()
                          if requested and (row.get("dish_en") or "").strip().casefold() == requested), None)
        else:
            # Legacy model replies and typed meals do not include the catalog field.
            entry = match_dish(item.get("name_en", ""), item.get("name_th", ""))
        computed = compute_from_table(entry, grams) if entry and grams else None
        if computed:
            row = {**item, **computed}
            row["name_en"] = entry.get("dish_en") or item.get("name_en", "")
            row["name_th"] = entry.get("dish_th") or item.get("name_th", "")
        elif entry:
            row = {**item, "matched_dish_en": entry.get("dish_en"),
                   "matched_dish_th": entry.get("dish_th"), "source": "ai_estimate"}
        else:
            row = {**item, "source": "ai_estimate"}
        grounded.append(row)
    return grounded


# ---------------------------------------------------------------------------
# Reply building
# ---------------------------------------------------------------------------


def _fmt_range(kcal: float) -> str:
    lo = int(round(kcal * 0.9, -1))
    hi = int(round(kcal * 1.1, -1))
    if lo == hi:
        return f"~{lo} kcal"
    return f"{lo}-{hi} kcal"


def build_reply(result: Optional[dict], lang: str, event, user_id: str) -> Message:
    th = lang == "th"
    if result is None:
        return TextMessage(text=_ERROR_TH if th else _ERROR_EN)
    if not result.get("is_food", True) or not result.get("items"):
        return TextMessage(text=_NOT_FOOD_TH if th else _NOT_FOOD_EN)

    items = ground_items(result["items"])[:6]
    notes = (result.get("notes") or "").strip()
    confidence = result.get("confidence", "low")

    lines: list[str] = []
    if th:
        lines.append("🍚 ประมาณการของมื้อนี้")
    else:
        lines.append("🍚 Estimate for this meal")

    any_table = False
    for it in items:
        name_th = it.get("name_th") or ""
        name_en = it.get("name_en") or ""
        if th:
            name = name_th or name_en or "?"
            display = f"{name} / {name_en}" if name_en and name_en != name else name
        else:
            name = name_en or name_th or "?"
            display = f"{name} ({name_th})" if name_th and name_th != name else name
        grams = it.get("estimated_grams") or 0
        kcal = float(it.get("calories_kcal") or 0)
        lines.append("")
        lines.append(f"• {display}" + (f" (~{grams} g)" if grams else ""))
        lines.append(f"  {_fmt_range(kcal)}")
        macros = " · ".join(
            f"{label} {it.get(key) or 0} g"
            for label, key in (
                ("P" if not th else "โปรตีน", "protein_g"),
                ("C" if not th else "คาร์บ", "carbs_g"),
                ("F" if not th else "ไขมัน", "fat_g"),
            )
        )
        lines.append(f"  {macros}")
        if it.get("source") == "thai_table":
            any_table = True

    if notes:
        lines.append("")
        lines.append(f"📝 {notes}")
    lines.append("")
    lines.append(SOURCE_TABLE_TH if (th and any_table) else
                 SOURCE_TABLE_EN if (not th and any_table) else
                 SOURCE_AI_TH if th else SOURCE_AI_EN)
    if confidence == "low":
        lines.append("confidence: low" if not th else "ความมั่นใจ: ต่ำ")
    lines.append("")
    lines.append(DISCLAIMER_TH if th else DISCLAIMER_EN)

    text = "\n".join(lines)
    if len(text) > 4900:  # stay well under LINE's 5000-char limit
        text = text[:4890] + "…"

    # Quick reply to save this scan into the food log.
    message_id = getattr(getattr(event, "message", None), "id", "") or ""
    quick = None
    if message_id:
        quick = QuickReply(items=[
            QuickReplyItem(action=PostbackAction(
                label="Save to my log" if not th else "บันทึกลงบันทึก",
                data="action=save_meal&mid=" + message_id,
            )),
            QuickReplyItem(action=PostbackAction(
                label="💡 Healthier swaps" if not th else "💡 ทางเลือกที่ดีกว่า",
                data="action=meal_tips&mid=" + message_id,
            )),
        ])
    return TextMessage(text=text, quick_reply=quick)
