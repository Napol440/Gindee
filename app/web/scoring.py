"""Gindee score: a 0-100 meal/day quality heuristic, plus macro targets.

The score is deliberately simple and explainable. It rewards protein,
penalises energy-dense fat-heavy or carb-heavy plates, and penalises a single
meal that eats a large share of the day's budget. It is an estimate for
motivation only, not medical or dietary advice.
"""

from typing import Iterable

# Share of daily kcal for each macro (protein / carbs / fat).
MACRO_SPLIT = {"protein": 0.25, "carbs": 0.50, "fat": 0.25}
KCAL_PER_G = {"protein": 4, "carbs": 4, "fat": 9}


def macro_targets(daily_kcal: float) -> dict:
    return {
        "protein_g": round(daily_kcal * MACRO_SPLIT["protein"] / KCAL_PER_G["protein"]),
        "carbs_g": round(daily_kcal * MACRO_SPLIT["carbs"] / KCAL_PER_G["carbs"]),
        "fat_g": round(daily_kcal * MACRO_SPLIT["fat"] / KCAL_PER_G["fat"]),
    }


def _ratios(kcal: float, protein: float, carbs: float, fat: float) -> tuple[float, float, float]:
    energy = max(kcal, protein * 4 + carbs * 4 + fat * 9, 1.0)
    return protein * 4 / energy, carbs * 4 / energy, fat * 9 / energy


def meal_score(kcal: float, protein: float, carbs: float, fat: float,
               daily_target: float) -> int:
    if kcal <= 0:
        return 70
    pk, ck, fk = _ratios(kcal, protein or 0, carbs or 0, fat or 0)
    s = 72.0
    if pk >= 0.15:
        s += min(16.0, (pk - 0.15) * 110)
    else:
        s -= (0.15 - pk) * 90
    if fk > 0.35:
        s -= (fk - 0.35) * 130
    if ck > 0.60:
        s -= (ck - 0.60) * 90
    share = kcal / max(daily_target, 1)
    if share > 0.40:
        s -= (share - 0.40) * 90
    elif share < 0.25:
        s += 4
    return int(max(5, min(98, round(s))))


def meal_tags(kcal: float, protein: float, carbs: float, fat: float,
              daily_target: float) -> list[str]:
    """Stable tag keys; the client translates them."""
    if kcal <= 0:
        return []
    pk, ck, fk = _ratios(kcal, protein or 0, carbs or 0, fat or 0)
    tags = []
    if pk >= 0.25:
        tags.append("high_protein")
    if fk > 0.40:
        tags.append("high_fat")
    if ck > 0.62:
        tags.append("carb_heavy")
    if kcal / max(daily_target, 1) > 0.45:
        tags.append("large_portion")
    elif kcal < 300:
        tags.append("light")
    return tags


def day_score(entries: Iterable[dict], daily_target: float) -> int | None:
    """kcal-weighted mean of meal scores, with a penalty for overshooting."""
    entries = list(entries)
    total = sum(float(e.get("kcal") or 0) for e in entries)
    if total <= 0:
        return None
    weighted = sum(float(e.get("score") or 70) * float(e.get("kcal") or 0) for e in entries)
    s = weighted / total
    over = total / max(daily_target, 1)
    if over > 1.10:
        s -= min(30, (over - 1.10) * 100)
    return int(max(5, min(98, round(s))))
