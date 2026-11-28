"""Daily nutrient nudges: what today still needs, with Thai dish ideas.

Progress is judged against the share of the day that has passed (07:00 to
21:00), and protein is only flagged from 11:00, so a light breakfast never
triggers "protein is low".
Suggestions come from the Thai food table, ranked by protein per calorie and
filtered by the user's diet settings.
"""

from __future__ import annotations

import re

from app.features import food_scan

DAY_START, DAY_END = 7, 21
PROTEIN_NUDGE_FROM = 11
PORTION_G = 250

_PORK = re.compile(r"\b(pork|moo|ham|bacon)\b|หมู", re.I)
_MEAT = re.compile(r"\b(pork|moo|chicken|gai|beef|neua|duck|shrimp|goong|prawn|fish|pla|seafood|talay|crab|squid)\b"
                   r"|หมู|ไก่|เนื้อ|เป็ด|กุ้ง|ปลา|ทะเล|ปู|หมึก", re.I)


def day_fraction(local_hour: int) -> float:
    """Share of the eating day passed, 0..1."""
    return min(1.0, max(0.0, (local_hour - DAY_START + 1) / (DAY_END - DAY_START)))


def _allowed(entry: dict, conditions: list[str]) -> bool:
    from app import allergens
    avoid = {c.split(":", 1)[1] for c in conditions if c.startswith("allergy:")}
    if avoid & set(allergens.for_table_entry(entry)):
        return False
    text = f"{entry.get('dish_en', '')} {entry.get('dish_th', '')} {' '.join(entry.get('aliases') or [])}"
    if "vegetarian" in conditions and _MEAT.search(text):
        return False
    if ("halal" in conditions or "no_pork" in conditions) and _PORK.search(text):
        return False
    return True


def protein_ideas(conditions: list[str], n: int = 3) -> list[dict]:
    rows = []
    for e in food_scan._load_table():
        per = e.get("per_100g") or {}
        if not per.get("kcal") or per.get("protein_g") is None or not _allowed(e, conditions):
            continue
        rows.append((per["protein_g"] / per["kcal"], e, per))
    rows.sort(key=lambda r: -r[0])
    f = PORTION_G / 100
    return [{"name_en": e["dish_en"], "name_th": e.get("dish_th"), "grams": PORTION_G,
             "protein_g": round(per["protein_g"] * f), "kcal": round(per["kcal"] * f)}
            for _, e, per in rows[:n]]


def gaps(totals: dict, targets: dict, local_hour: int, conditions: list[str]) -> list[dict]:
    """Nudges for today, most important first. Empty list = on track."""
    frac = day_fraction(local_hour)
    out = []
    p_goal = targets.get("protein_g") or 0
    p_have = totals.get("protein_g", 0)
    p_expect = p_goal * frac
    if p_goal and local_hour >= PROTEIN_NUDGE_FROM and p_have < p_expect - 10:
        out.append({"nutrient": "protein", "status": "low", "have": round(p_have), "goal": round(p_goal),
                    "need": round(p_goal - p_have), "ideas": protein_ideas(conditions)})
    for key in ("fat_g", "carbs_g"):
        goal = targets.get(key) or 0
        have = totals.get(key, 0)
        if goal and have > goal * 1.1:
            out.append({"nutrient": key.replace("_g", ""), "status": "high", "have": round(have),
                        "goal": round(goal), "need": 0, "ideas": []})
    return out
