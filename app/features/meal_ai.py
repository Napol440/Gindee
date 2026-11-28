"""AI meal helpers shared by the web app and the LINE bot.

- estimate_from_text: nutrition estimate from a typed meal description
  ("ข้าวมันไก่ 1 จาน", "2 eggs and toast"), same JSON shape as the photo scan so
  it goes through the same Thai-table grounding.
- coach_meal: per-meal coaching: short feedback, up to 3 healthier swaps with
  the calorie change, a suggested next meal, one tip, and rough sodium / fibre
  estimates. Personalised with the user's goal and dietary settings.

All outputs are estimates and are validated/clamped before use.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Optional

from app import db, llm

logger = logging.getLogger(__name__)

MAX_TEXT = 300

TEXT_PROMPT = """You are a nutrition estimation assistant for Thai food.
The user describes what they ate in words (Thai or English). Identify each dish or item, assume a typical Thai serving when no amount is given, and use the common Thai dish name where applicable.
Estimates only: be honest about uncertainty, set confidence accordingly.
If the text is not a description of food or drink (a greeting, a question, random text), return is_food=false with an empty items array.

Return ONLY valid JSON with no markdown fences, exactly this shape:
{
  "is_food": true,
  "items": [
    {"name_en": "...", "name_th": "...", "estimated_grams": 0,
     "calories_kcal": 0, "protein_g": 0, "carbs_g": 0, "fat_g": 0,
     "allergens": ["only from: peanut, tree_nut, shellfish, fish, egg, milk, soy, wheat, sesame; include those in usual sauces"]}
  ],
  "confidence": "low|medium|high",
  "notes": "short note about assumptions, e.g. serving size, sauces, oil"
}"""

COACH_PROMPT = """You are Gindee, a friendly Thai nutrition coach. You get one meal (items with estimated grams and nutrition) and the user's goal and dietary settings.
Rules:
- Be practical and culturally Thai: affordable, locally available swaps (e.g. brown or less rice, clear soup instead of coconut curry, less sauce or oil, grilled instead of fried, more vegetables).
- Respect dietary settings strictly: never suggest pork for halal or no-pork users, nor meat or fish for vegetarians.
- At most 3 swaps, each concrete for THIS meal. kcal_change is the estimated calorie change of the swap (negative = fewer calories).
- Sodium and fibre are rough estimates for the whole meal; use null if you cannot estimate.
- Never diagnose, prescribe or give medical instructions. Keep each text field to one or two short sentences.
- Write every text field in {lang_name}.

Return ONLY valid JSON with no markdown fences, exactly this shape:
{
  "feedback": "how this meal fits the goal",
  "swaps": [{"current": "...", "alternative": "...", "benefit": "...", "kcal_change": -120}],
  "next_meal": "a suggestion for the next meal today",
  "tip": "one actionable improvement",
  "sodium_mg": 0,
  "fibre_g": 0
}"""

GOAL_TEXT = {"lose": "lose weight (gentle calorie deficit)", "maintain": "maintain weight",
             "gain": "gain weight (gentle surplus)"}
CONDITION_TEXT = {
    "vegetarian": "vegetarian", "halal": "halal", "no_pork": "no pork",
    "low_sodium": "low sodium", "diabetes_friendly": "diabetes-friendly (low sugar, steady carbs)",
    "kidney_friendly": "kidney-friendly (watch sodium and protein load)", "allergies": "has food allergies",
    "high_protein": "high protein", "low_sugar": "low sugar",
}
# Daily sodium guide (WHO: < 2,000 mg/day); used only to label a meal's share.
SODIUM_DAY_MG = 2000


def _num(v: Any, lo: float, hi: float) -> Optional[float]:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if lo <= x <= hi else None


def _txt(v: Any, limit: int = 240) -> str:
    return str(v or "").strip()[:limit]


# ---------------------------------------------------------------------------
# Typed meal -> estimate
# ---------------------------------------------------------------------------

def estimate_from_text(text: str) -> Optional[dict]:
    """Return {is_food, items, confidence, notes} like the photo scan, or None on failure."""
    text = (text or "").strip()[:MAX_TEXT]
    if not text:
        return None
    result = llm.call_text_json(TEXT_PROMPT, "Meal description: " + text)
    if not isinstance(result, dict) or "is_food" not in result:
        return None
    if not isinstance(result.get("items", []), list):
        return None
    result.setdefault("items", [])
    result.setdefault("confidence", "low")
    result.setdefault("notes", "")
    return result


# ---------------------------------------------------------------------------
# Coaching
# ---------------------------------------------------------------------------

def user_context(user_id: str) -> dict:
    """Goal and dietary settings for any user (web or LINE); safe defaults."""
    with db.db() as conn:
        row = conn.execute("SELECT goal, conditions, allergies FROM user_prefs WHERE user_id = ?",
                           (user_id,)).fetchone()
        prof = conn.execute("SELECT daily_target_kcal FROM user_profile WHERE user_id = ?",
                            (user_id,)).fetchone()
    goal, conds = "maintain", []
    if row:
        goal = row["goal"] or "maintain"
        try:
            conds = [c for c in json.loads(row["conditions"] or "[]") if c in CONDITION_TEXT]
            conds += ["allergy:" + a for a in json.loads(row["allergies"] or "[]")]
        except (TypeError, ValueError):
            conds = []
    target = prof["daily_target_kcal"] if prof else None
    return {"goal": goal, "conditions": conds, "target_kcal": target}


def _meal_lines(items: list[dict]) -> str:
    out = []
    for it in items[:8]:
        name = it.get("name_en") or it.get("name_th") or "item"
        if it.get("name_th") and it.get("name_en"):
            name = f"{it['name_en']} ({it['name_th']})"
        out.append(f"- {name}: ~{round(float(it.get('grams') or it.get('estimated_grams') or 0))} g, "
                   f"{round(float(it.get('kcal', it.get('calories_kcal')) or 0))} kcal, "
                   f"P {it.get('protein_g') or 0} g, C {it.get('carbs_g') or 0} g, F {it.get('fat_g') or 0} g")
    return "\n".join(out)


def coach_meal(items: list[dict], *, goal: str = "maintain", conditions: Optional[list[str]] = None,
               lang: str = "en", target_kcal: Optional[float] = None,
               eaten_kcal: Optional[float] = None) -> Optional[dict]:
    """Validated coaching dict, or None if the model failed."""
    if not items:
        return None
    conds = [CONDITION_TEXT[c] for c in (conditions or []) if c in CONDITION_TEXT]
    conds += ["allergic to " + c.split(":", 1)[1].replace("_", " ") + " (never suggest it)"
              for c in (conditions or []) if c.startswith("allergy:")]
    meal_kcal = sum(float(it.get("kcal", it.get("calories_kcal")) or 0) for it in items)
    ctx = [f"Goal: {GOAL_TEXT.get(goal, GOAL_TEXT['maintain'])}",
           f"Dietary settings: {', '.join(conds) if conds else 'none'}"]
    if target_kcal:
        ctx.append(f"Daily calorie target: {round(target_kcal)} kcal")
    if eaten_kcal is not None:
        ctx.append(f"Already eaten today before this meal: {round(eaten_kcal)} kcal")
    user_text = "\n".join(ctx) + f"\nThis meal ({round(meal_kcal)} kcal):\n" + _meal_lines(items)
    prompt = COACH_PROMPT.replace("{lang_name}", "Thai" if lang == "th" else "English")
    raw = llm.call_coach_json(prompt, user_text)
    if not isinstance(raw, dict):
        return None

    swaps = []
    for s in raw.get("swaps") or []:
        if not isinstance(s, dict) or not s.get("current") or not s.get("alternative"):
            continue
        change = _num(s.get("kcal_change"), -2000, 2000)
        swaps.append({"current": _txt(s["current"], 80), "alternative": _txt(s["alternative"], 80),
                      "benefit": _txt(s.get("benefit"), 160),
                      "kcal_change": round(change) if change is not None else None})
        if len(swaps) == 3:
            break
    saved = sum(s["kcal_change"] for s in swaps if s["kcal_change"] and s["kcal_change"] < 0)
    sodium = _num(raw.get("sodium_mg"), 0, 20000)
    fibre = _num(raw.get("fibre_g"), 0, 150)
    out = {
        "feedback": _txt(raw.get("feedback")),
        "swaps": swaps,
        "next_meal": _txt(raw.get("next_meal")),
        "tip": _txt(raw.get("tip")),
        "sodium_mg": round(sodium) if sodium is not None else None,
        "fibre_g": round(fibre, 1) if fibre is not None else None,
        "sodium_level": None,
        "meal_kcal": round(meal_kcal),
        "kcal_after_swaps": round(max(0, meal_kcal + saved)) if saved else None,
    }
    if out["sodium_mg"] is not None:
        share = out["sodium_mg"] / SODIUM_DAY_MG
        out["sodium_level"] = "high" if share >= 0.5 else "moderate" if share >= 0.25 else "low"
    if not (out["feedback"] or out["swaps"] or out["tip"]):
        return None
    return out


# ---------------------------------------------------------------------------
# LINE text formatting
# ---------------------------------------------------------------------------

def format_coach_text(c: dict, lang: str) -> str:
    th = lang == "th"
    lines = ["💡 " + ("เคล็ดลับสำหรับมื้อนี้" if th else "Tips for this meal")]
    if c.get("feedback"):
        lines += ["", c["feedback"]]
    if c.get("swaps"):
        lines += ["", "🔄 " + ("ทางเลือกที่ดีต่อสุขภาพกว่า" if th else "Healthier swaps")]
        for s in c["swaps"]:
            ch = s.get("kcal_change")
            kc = f" ({'+' if ch > 0 else ''}{ch} kcal)" if ch else ""
            lines.append(f"• {s['current']} → {s['alternative']}{kc}")
            if s.get("benefit"):
                lines.append(f"  {s['benefit']}")
        if c.get("kcal_after_swaps") is not None:
            lines.append(("  รวมหลังเปลี่ยน: ~{a} kcal (จาก {b})" if th else "  With swaps: ~{a} kcal (was {b})")
                         .format(a=c["kcal_after_swaps"], b=c["meal_kcal"]))
    est = []
    if c.get("sodium_mg") is not None:
        lvl = {"high": "สูง" if th else "high", "moderate": "ปานกลาง" if th else "moderate",
               "low": "ต่ำ" if th else "low"}.get(c.get("sodium_level") or "", "")
        est.append(("โซเดียม ~{n} มก." if th else "Sodium ~{n} mg").format(n=c["sodium_mg"]) + (f" ({lvl})" if lvl else ""))
    if c.get("fibre_g") is not None:
        est.append(("ใยอาหาร ~{n} ก." if th else "Fibre ~{n} g").format(n=c["fibre_g"]))
    if est:
        lines += ["", "🧂 " + " · ".join(est)]
    if c.get("next_meal"):
        lines += ["", "🍽 " + ("มื้อต่อไป: " if th else "Next meal: ") + c["next_meal"]]
    if c.get("tip"):
        lines += ["✅ " + c["tip"]]
    lines += ["", "ข้อมูลเป็นการประมาณการ ไม่ใช่คำแนะนำทางการแพทย์" if th
              else "Estimates only, not medical advice."]
    return "\n".join(lines)[:4900]
