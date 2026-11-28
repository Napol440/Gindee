"""Food Search (Premium): foods to buy or cook today that fit what you still need.

With an OpenAI API key, the model uses OpenAI web search for real dishes and
products available in Thailand, with estimated nutrition and a source link. Gindee itself then sorts every result into
nutrition categories from its numbers (it doesn't trust the model's labels),
checks allergens, and hides foods that clash with the user's allergies or diet.
Without a key (or if the web search fails) it falls back to the Thai food table.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app import allergens, db, llm
from app.features import food_log, food_scan
from app.web import api, exercise, premium

router = APIRouter(prefix="/api")

CATEGORIES = ("high_protein", "light", "low_carb", "low_sodium", "balanced")

PROMPT = """You help someone in Thailand find food for the rest of today that fits their needs.
Search the web for real, specific options they can get in Thailand today: Thai street food and restaurant
dishes, ready meals and snacks from 7-Eleven / FamilyMart / Lotus's / Tops, or simple Thai home recipes.
At least 6 of the 8 should be Thai dishes or products sold in Thailand; avoid generic Western recipe sites.
Each food must be one meal or snack of at most {max_kcal} kcal.
Prefer items with published nutrition (convenience-store labels, chain menus, recipe sites); otherwise estimate
from typical recipes. Never include anything containing the listed allergens, and respect the diet settings.
Search with general food terms. Do not send the user's personal dietary details as search queries.

Return ONLY valid JSON with no markdown fences, exactly this shape:
{"foods": [{"name_en": "...", "name_th": "...", "where": "e.g. 7-Eleven, street food, recipe",
 "serving": "e.g. 1 plate (350 g)", "grams": 0, "kcal": 0, "protein_g": 0, "carbs_g": 0, "fat_g": 0,
 "sodium_mg": 0, "allergens": ["only from: peanut, tree_nut, shellfish, fish, egg, milk, soy, wheat, sesame"],
 "why": "one short sentence on why it fits", "source_url": "https://..."}]}
Give 8 varied foods, mostly Thai or available in Thailand. Keep "why" under 15 words.
Write name_en, where, serving and why in {lang}."""


class SearchIn(BaseModel):
    query: str = Field(default="", max_length=80)
    lang: str = "en"


def categorize(f: dict) -> list[str]:
    """Nutrition categories from the numbers, not from the model's own labels."""
    macro_kcal = f["protein_g"] * 4 + f["carbs_g"] * 4 + f["fat_g"] * 9
    cats = ["light"] if f["kcal"] <= 400 else []
    if f.get("sodium_mg") is not None and f["sodium_mg"] <= 600:
        cats.append("low_sodium")
    # Macro-based categories only when the macros roughly add up to the calories.
    if not (0.75 * f["kcal"] <= macro_kcal <= 1.3 * f["kcal"]) or macro_kcal <= 0:
        return cats
    p, c, fat = f["protein_g"] * 4 / macro_kcal, f["carbs_g"] * 4 / macro_kcal, f["fat_g"] * 9 / macro_kcal
    if p >= 0.30 and f["protein_g"] >= 20:
        cats.insert(0, "high_protein")
    if c <= 0.25:
        cats.append("low_carb")
    if 0.15 <= p <= 0.40 and fat <= 0.35 and 0.35 <= c <= 0.60:
        cats.append("balanced")
    return cats


def _num(v, hi: float) -> Optional[float]:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if 0 <= x <= hi else None


def _needs(user_id: str) -> dict:
    prefs = api._prefs(user_id)
    tz = api._tz_name(user_id)
    today = api._local_today(user_id)
    targets = api._targets_payload(food_log._get_profile(user_id), prefs)
    eaten = api._totals(api._day_entries(user_id, today, tz))
    budget = targets["kcal"] + exercise.day_summary(user_id, today, tz)["earned"]
    return {
        "kcal_left": round(budget - eaten["kcal"]), "protein_left": round(max(0, targets["protein_g"] - eaten["protein_g"])),
        "goal": prefs["goal"], "conditions": prefs["conditions"], "allergies": prefs["allergies"],
        "allergy_other": prefs["allergy_other"], "prefs": prefs, "today": today.isoformat(),
    }


def _table_foods(query: str, needs: dict) -> list[dict]:
    from app.demo import _grams
    from app.web.plan import _allowed
    filters = list(needs["conditions"])  # diet only; allergy clashes are hidden (and counted) by the caller
    out = []
    for e in food_scan._load_table():
        per = e.get("per_100g") or {}
        if per.get("kcal") is None or not _allowed(e, filters):
            continue
        if query and not food_scan.match_dish(query, query) is e and query.lower() not in \
                f"{e['dish_en']} {e.get('dish_th', '')} {' '.join(e.get('aliases') or [])}".lower():
            continue
        g = _grams(e["dish_en"])
        f = g / 100
        out.append({"name_en": e["dish_en"], "name_th": e.get("dish_th"), "where": "Thai food table",
                    "serving": f"{g} g", "grams": g, "kcal": round(per["kcal"] * f), "protein_g": round(per["protein_g"] * f, 1),
                    "carbs_g": round(per["carbs_g"] * f, 1), "fat_g": round(per["fat_g"] * f, 1), "sodium_mg": None,
                    "allergens": allergens.for_table_entry(e), "why": "", "source_url": None})
    return out


def _online_foods(query: str, needs: dict, lang: str) -> Optional[list[dict]]:
    req = [f"Calories left today: about {needs['kcal_left']} kcal (one food should usually be well under this).",
           f"Protein still needed today: about {needs['protein_left']} g.",
           f"Goal: {needs['goal']}.",
           f"Diet settings: {', '.join(needs['conditions']) or 'none'}.",
           f"Allergies (must avoid): {', '.join(a.replace('_', ' ') for a in needs['allergies']) or 'none'}"
           + (f"; also avoid: {needs['allergy_other']}" if needs["allergy_other"] else "") + "."]
    if query:
        req.append(f"They are looking for: {query}")
    max_kcal = int(min(max(needs["kcal_left"], 300), 750))
    prompt = PROMPT.replace("{lang}", "Thai" if lang == "th" else "English").replace("{max_kcal}", str(max_kcal))
    raw = llm.search_food_json(prompt, "\n".join(req))
    if not isinstance(raw, dict) or not isinstance(raw.get("foods"), list):
        return None
    out = []
    for f in raw["foods"][:12]:
        if not isinstance(f, dict) or not f.get("name_en"):
            continue
        kcal = _num(f.get("kcal"), 3000)
        if not kcal:
            continue
        url = str(f.get("source_url") or "")
        out.append({"name_en": str(f["name_en"])[:100], "name_th": str(f.get("name_th") or "")[:100],
                    "where": str(f.get("where") or "")[:60], "serving": str(f.get("serving") or "")[:60],
                    "grams": int(_num(f.get("grams"), 3000) or 0), "kcal": round(kcal),
                    "protein_g": round(_num(f.get("protein_g"), 300) or 0, 1), "carbs_g": round(_num(f.get("carbs_g"), 600) or 0, 1),
                    "fat_g": round(_num(f.get("fat_g"), 300) or 0, 1), "sodium_mg": _num(f.get("sodium_mg"), 20000),
                    "allergens": allergens.clean(f.get("allergens")), "why": str(f.get("why") or "")[:200],
                    "source_url": url if re.match(r"^https?://", url) else None})
    return out or None


@router.post("/foodsearch")
def food_search(body: SearchIn, user_id: str = Depends(premium.require_premium)) -> dict:
    from app import demo
    needs = _needs(user_id)
    query = body.query.strip()
    key = f"openai-search:{needs['today']}:{body.lang}:" + hashlib.sha256(
        json.dumps([query, needs["kcal_left"] // 50, needs["protein_left"] // 5, needs["conditions"],
                    needs["allergies"], needs["allergy_other"]]).encode()).hexdigest()[:16]
    with db.db() as conn:
        row = conn.execute("SELECT payload FROM nutrient_report WHERE user_id = ? AND period_key = ?", (user_id, key)).fetchone()
    if row:
        return json.loads(row["payload"])

    foods, mode = None, "table"
    # Only OpenRouter provides the :online web-search model used by this feature.
    if settings.openrouter_api_key:
        foods = _online_foods(query, needs, body.lang)
        mode = "online" if foods else "table"
    if not foods:
        foods = _table_foods(query, needs)

    hidden = 0
    items = []
    for f in foods:
        found = allergens.detect(f["name_en"], f.get("name_th") or "", f["allergens"])
        if allergens.matches(found, needs["allergies"], needs["allergy_other"], f"{f['name_en']} {f.get('name_th') or ''}"):
            hidden += 1
            continue
        f["allergens"] = found
        f["categories"] = categorize(f)
        f["fits"] = f["kcal"] <= max(needs["kcal_left"], 0)
        items.append(f)
    items.sort(key=lambda f: (not f["fits"], -f["protein_g"] / max(f["kcal"], 1)))
    result = {"mode": mode, "kcal_left": needs["kcal_left"], "protein_left": needs["protein_left"],
              "query": query, "items": items[:20], "hidden_for_allergies": hidden,
              "categories": [c for c in CATEGORIES if any(c in f["categories"] for f in items)]}
    if mode == "online":  # cache real web searches for the day (they cost more)
        with db.db() as conn:
            conn.execute("INSERT OR REPLACE INTO nutrient_report (user_id, period_key, payload, created_at) VALUES (?, ?, ?, ?)",
                         (user_id, key, json.dumps(result, ensure_ascii=False), datetime.now(timezone.utc).isoformat()))
    return result
