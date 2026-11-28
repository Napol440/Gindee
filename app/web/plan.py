"""Meal planning: plan upcoming days, set per-day calorie targets, see the deficit.

A plan is a set of items per local date and meal slot. Each day uses the
profile's daily target unless the user sets a day-specific one; day targets
obey the same safety rules as the profile target (never under the calorie
floor, never more than MAX_DAILY_DEFICIT below maintenance).

The projection compares planned intake with maintenance and converts the
difference to body weight at ~7,700 kcal per kg. It's a rough guide, and the
client says so.
"""

import random
from datetime import date, datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app import db
from app.constants import MAX_DAILY_DEFICIT
from app.features import food_log, food_scan
from app.web import scoring
from app.web.api import LogItem, _iso, _local_today, _now, _prefs, current_user

router = APIRouter(prefix="/api/plan")

KCAL_PER_KG = 7700
MAX_DAYS_AHEAD = 60
MAX_TARGET_ABOVE_MAINT = 1000
SLOTS = ("breakfast", "lunch", "dinner", "snack")
SLOT_SHARE = {"breakfast": 0.25, "lunch": 0.35, "dinner": 0.30, "snack": 0.10}

# Steamed jasmine rice (per 100 g, cooked) served with curries, soups and salads.
RICE = {"dish_en": "Steamed jasmine rice", "dish_th": "ข้าวสวย",
        "per_100g": {"kcal": 130, "protein_g": 2.7, "carbs_g": 28.0, "fat_g": 0.3}}
NEEDS_RICE_BELOW = 120  # kcal/100g: lighter dishes are eaten with rice

# Dishes the generator offers per slot (matched on the table's dish_en).
SLOT_POOLS = {
    "breakfast": ["Thai omelette with rice", "Stir-fried egg with tomato and rice",
                  "Khao Niew Moo Ping (grilled pork sticky rice)", "Guay Tiew Reua (boat noodles)",
                  "Kuay Teow Tom Yum (noodle tom yum)", "Tom Kha Gai"],
    "main": ["Pad Thai with shrimp", "Pad Thai", "Thai fried rice", "Pineapple fried rice",
             "Green curry with chicken", "Red curry with chicken", "Massaman curry with chicken",
             "Tom Yum Goong", "Tom Kha Gai", "Som Tum Thai with peanuts",
             "Larb Moo (minced pork salad)", "Nam Tok Moo (grilled pork salad)",
             "Pad Kra Pao with minced pork and fried egg", "Pad Kra Pao with minced chicken",
             "Pad Pak Boong (stir-fried morning glory)", "Pad Thai with chicken",
             "Khao Man Gai (chicken rice)", "Gai Yang (grilled chicken)", "Moo Yang (grilled pork)",
             "Guay Tiew Reua (boat noodles)", "Pad See Ew", "Khao Kha Moo (stewed pork leg rice)",
             "Khao Mok Gai (Thai biryani chicken)"],
    "snack": ["Mango sticky rice", "Satay chicken with peanut sauce", "Som Tum (green papaya salad)"],
}
_MEAT = ("pork", "moo", "chicken", "gai", "shrimp", "goong", "seafood", "fish", "satay", "ขา")
_PORK = ("pork", "moo", "หมู")


def _allowed(entry: dict, conditions: list[str]) -> bool:
    from app import allergens
    avoid = {c.split(":", 1)[1] for c in conditions if c.startswith("allergy:")}
    if avoid & set(allergens.for_table_entry(entry)):
        return False
    text = (entry.get("dish_en", "") + " " + entry.get("dish_th", "")).lower()
    if ("no_pork" in conditions or "halal" in conditions) and any(k in text for k in _PORK):
        return False
    if "vegetarian" in conditions and any(k in text for k in _MEAT):
        return False
    return True


def _item_from(entry: dict, grams: int, target: float) -> dict:
    per = entry["per_100g"]
    f = grams / 100
    kcal, p, c, fat = (round(per[k] * f, 1) for k in ("kcal", "protein_g", "carbs_g", "fat_g"))
    return {"name_en": entry["dish_en"], "name_th": entry.get("dish_th"), "grams": grams,
            "kcal": kcal, "protein_g": p, "carbs_g": c, "fat_g": fat, "source": "thai_table",
            "score": scoring.meal_score(kcal, p, c, fat, target)}


def build_slot(entry: dict, slot_kcal: float, with_rice: bool = True) -> list[tuple[dict, int]]:
    """Portion one dish (plus rice if it's a light main) to roughly slot_kcal."""
    per = entry["per_100g"]["kcal"]
    if with_rice and per < NEEDS_RICE_BELOW:
        dish_g = 250
        rest = slot_kcal - per * dish_g / 100
        rice_g = max(100, min(250, rest / RICE["per_100g"]["kcal"] * 100))
        return [(entry, dish_g), (RICE, rice_g)]
    return [(entry, max(100, min(450, slot_kcal / per * 100)))]


def generate_day(target: float, conditions: list[str], avoid: set[str],
                 rng: random.Random) -> list[tuple[str, dict]]:
    table = {e["dish_en"]: e for e in food_scan._load_table()
             if (e.get("per_100g") or {}).get("kcal") is not None}
    portions: list[tuple[str, dict, float]] = []
    used: set[str] = set()
    for slot in SLOTS:
        pool_key = slot if slot in ("breakfast", "snack") else "main"
        pool = [table[n] for n in SLOT_POOLS[pool_key] if n in table and _allowed(table[n], conditions)]
        fresh = [e for e in pool if e["dish_en"] not in used and e["dish_en"] not in avoid]
        choices = fresh or [e for e in pool if e["dish_en"] not in used] or pool
        if not choices:
            continue
        entry = rng.choice(choices)
        used.add(entry["dish_en"])
        for e, g in build_slot(entry, target * SLOT_SHARE[slot], with_rice=slot != "snack"):
            portions.append((slot, e, g))
    # Scale every portion together so the day lands on target.
    total = sum(e["per_100g"]["kcal"] * g / 100 for _, e, g in portions)
    factor = target / total if total else 1
    out = []
    for slot, e, g in portions:
        grams = int(round(max(60, min(500, g * factor)) / 10) * 10)
        out.append((slot, _item_from(e, grams, target)))
    return out


# ---------------------------------------------------------------------------
# Data access
# ---------------------------------------------------------------------------


def _profile_or_409(user_id: str) -> dict:
    profile = food_log._get_profile(user_id)
    if not profile:
        raise HTTPException(409, "profile_required")
    return profile


def _limits(profile: dict) -> dict:
    maint = food_log.maintenance_calories(
        profile["sex"], profile["age"], profile["height_cm"], profile["weight_kg"],
        profile["activity_level"])
    floor = food_log.calorie_floor(profile["sex"])
    return {"maintenance": round(maint), "floor": floor,
            "min_target": round(max(floor, maint - MAX_DAILY_DEFICIT)),
            "max_target": round(maint + MAX_TARGET_ABOVE_MAINT),
            "default_target": profile["daily_target_kcal"]}


def _check_date(user_id: str, d: date) -> None:
    today = _local_today(user_id)
    if d < today or d > today + timedelta(days=MAX_DAYS_AHEAD):
        raise HTTPException(422, "date_out_of_range")


def _items_between(user_id: str, start: date, end: date) -> list[dict]:
    with db.db() as conn:
        rows = conn.execute(
            "SELECT * FROM meal_plan WHERE user_id = ? AND plan_date >= ? AND plan_date <= ? "
            "ORDER BY plan_date, id", (user_id, start.isoformat(), end.isoformat())).fetchall()
    return [dict(r) for r in rows]


def _day_targets(user_id: str, start: date, end: date) -> dict[str, int]:
    with db.db() as conn:
        rows = conn.execute(
            "SELECT plan_date, target_kcal FROM plan_day WHERE user_id = ? "
            "AND plan_date >= ? AND plan_date <= ?",
            (user_id, start.isoformat(), end.isoformat())).fetchall()
    return {r["plan_date"]: r["target_kcal"] for r in rows}


def _item_payload(r: dict, target: float) -> dict:
    return {"id": r["id"], "slot": r["slot"], "name_en": r["name_en"], "name_th": r["name_th"],
            "grams": r["grams"], "kcal": round(r["kcal"]), "protein_g": r["protein_g"],
            "carbs_g": r["carbs_g"], "fat_g": r["fat_g"], "source": r["source"],
            "logged": r["logged_entry_id"] is not None,
            "score": scoring.meal_score(r["kcal"], r["protein_g"], r["carbs_g"], r["fat_g"], target)}


def plan_for_date(user_id: str, d: date) -> list[dict]:
    """Unlogged planned items for one date (used by the Today screen)."""
    profile = food_log._get_profile(user_id)
    if not profile:
        return []
    target = _day_targets(user_id, d, d).get(d.isoformat(), profile["daily_target_kcal"])
    return [_item_payload(r, target) for r in _items_between(user_id, d, d)
            if r["logged_entry_id"] is None]


def _insert_items(conn, user_id: str, d: date, slot: str, items: list[dict]) -> None:
    for it in items:
        conn.execute(
            """INSERT INTO meal_plan (user_id, plan_date, slot, name_en, name_th, grams, kcal,
                   protein_g, carbs_g, fat_g, source, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (user_id, d.isoformat(), slot, it["name_en"], it.get("name_th"), it.get("grams"),
             round(it["kcal"], 1), round(it.get("protein_g") or 0, 1),
             round(it.get("carbs_g") or 0, 1), round(it.get("fat_g") or 0, 1),
             it.get("source") or "manual", _iso(_now())))


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get("")
def get_plan(start: Optional[date] = None, days: int = Query(default=7, ge=1, le=14),
             user_id: str = Depends(current_user)) -> dict:
    profile = _profile_or_409(user_id)
    lim = _limits(profile)
    today = _local_today(user_id)
    start = max(start or today, today)
    end = start + timedelta(days=days - 1)
    rows = _items_between(user_id, start, end)
    custom = _day_targets(user_id, start, end)
    out_days = []
    for i in range(days):
        d = start + timedelta(days=i)
        key = d.isoformat()
        target = custom.get(key, lim["default_target"])
        items = [_item_payload(r, target) for r in rows if r["plan_date"] == key]
        kcal = round(sum(it["kcal"] for it in items))
        if not items:
            status = "empty"
        elif kcal < lim["floor"]:
            status = "below_floor"
        elif kcal > target * 1.10:
            status = "over"
        elif kcal < target * 0.85:
            status = "under"
        else:
            status = "on_target"
        out_days.append({
            "date": key, "is_today": d == today, "target": target,
            "target_custom": key in custom, "items": items, "kcal": kcal,
            "protein_g": round(sum(it["protein_g"] for it in items)),
            "deficit": lim["maintenance"] - kcal if items else None,
            "status": status,
        })
    planned = [d for d in out_days if d["items"]]
    total_deficit = sum(d["deficit"] for d in planned)
    return {
        "start": start.isoformat(), "days": out_days, **lim,
        "summary": {
            "planned_days": len(planned),
            "avg_kcal": round(sum(d["kcal"] for d in planned) / len(planned)) if planned else None,
            "avg_target": round(sum(d["target"] for d in out_days) / len(out_days)),
            "total_deficit": total_deficit,
            "projected_kg": round(-total_deficit / KCAL_PER_KG, 2),
        },
    }


class PlanItemsIn(BaseModel):
    date: date
    slot: Literal["breakfast", "lunch", "dinner", "snack"]
    items: list[LogItem] = Field(min_length=1, max_length=10)


@router.post("/items")
def add_items(body: PlanItemsIn, user_id: str = Depends(current_user)) -> dict:
    _profile_or_409(user_id)
    _check_date(user_id, body.date)
    with db.db() as conn:
        _insert_items(conn, user_id, body.date, body.slot, [i.model_dump() for i in body.items])
    return {"ok": True}


@router.delete("/items/{item_id}")
def delete_item(item_id: int, user_id: str = Depends(current_user)) -> dict:
    with db.db() as conn:
        cur = conn.execute("DELETE FROM meal_plan WHERE id = ? AND user_id = ?", (item_id, user_id))
    if cur.rowcount == 0:
        raise HTTPException(404, "not_found")
    return {"ok": True}


@router.post("/items/{item_id}/log")
def log_item(item_id: int, user_id: str = Depends(current_user)) -> dict:
    """Copy a planned item for today into the food log ("I ate this")."""
    with db.db() as conn:
        row = conn.execute("SELECT * FROM meal_plan WHERE id = ? AND user_id = ?",
                           (item_id, user_id)).fetchone()
        if not row:
            raise HTTPException(404, "not_found")
        profile = _profile_or_409(user_id)
        if row["plan_date"] != _local_today(user_id).isoformat():
            raise HTTPException(422, "only_today")
        if row["logged_entry_id"] is not None:
            return {"entry_id": row["logged_entry_id"]}
        score = scoring.meal_score(row["kcal"], row["protein_g"], row["carbs_g"], row["fat_g"],
                                   profile["daily_target_kcal"])
        cur = conn.execute(
            """INSERT INTO food_log (user_id, eaten_at, dish_name, name_th, estimated_grams,
                   kcal, protein_g, carbs_g, fat_g, source, meal_slot, score, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (user_id, _iso(_now()), row["name_en"], row["name_th"], row["grams"], row["kcal"],
             row["protein_g"], row["carbs_g"], row["fat_g"],
             row["source"] if row["source"] in ("thai_table", "ai_estimate") else "manual",
             row["slot"], score, _iso(_now())))
        conn.execute("UPDATE meal_plan SET logged_entry_id = ? WHERE id = ?", (cur.lastrowid, item_id))
    return {"entry_id": cur.lastrowid}


class TargetIn(BaseModel):
    target_kcal: Optional[int] = None  # None resets to the profile target


@router.put("/days/{day}/target")
def set_day_target(day: date, body: TargetIn, user_id: str = Depends(current_user)) -> dict:
    lim = _limits(_profile_or_409(user_id))
    _check_date(user_id, day)
    with db.db() as conn:
        if body.target_kcal is None:
            conn.execute("DELETE FROM plan_day WHERE user_id = ? AND plan_date = ?",
                         (user_id, day.isoformat()))
            return {"ok": True}
        if body.target_kcal < lim["min_target"]:
            raise HTTPException(422, {"reason": "below_safe_minimum", "min_target": lim["min_target"]})
        if body.target_kcal > lim["max_target"]:
            raise HTTPException(422, {"reason": "too_high", "max_target": lim["max_target"]})
        conn.execute(
            """INSERT INTO plan_day (user_id, plan_date, target_kcal) VALUES (?, ?, ?)
               ON CONFLICT(user_id, plan_date) DO UPDATE SET target_kcal = excluded.target_kcal""",
            (user_id, day.isoformat(), body.target_kcal))
    return {"ok": True}


class GenerateIn(BaseModel):
    dates: list[date] = Field(min_length=1, max_length=14)
    replace: bool = False  # False: only fill days that have no items yet


@router.post("/generate")
def generate(body: GenerateIn, user_id: str = Depends(current_user)) -> dict:
    profile = _profile_or_409(user_id)
    for d in body.dates:
        _check_date(user_id, d)
    from app.web.api import diet_filters
    conditions = diet_filters(_prefs(user_id))
    lo, hi = min(body.dates), max(body.dates)
    existing = _items_between(user_id, lo - timedelta(days=2), hi)
    custom = _day_targets(user_id, lo, hi)
    rng = random.Random()
    filled = 0
    with db.db() as conn:
        for d in sorted(set(body.dates)):
            key = d.isoformat()
            has_items = any(r["plan_date"] == key for r in existing)
            if has_items and not body.replace:
                continue
            if body.replace:
                conn.execute("DELETE FROM meal_plan WHERE user_id = ? AND plan_date = ? "
                             "AND logged_entry_id IS NULL", (user_id, key))
            # Avoid repeating dishes from the previous two days.
            recent = {r["name_en"] for r in existing
                      if d - timedelta(days=2) <= date.fromisoformat(r["plan_date"]) < d}
            target = custom.get(key, profile["daily_target_kcal"])
            day_items = generate_day(target, conditions, recent, rng)
            for slot in SLOTS:
                _insert_items(conn, user_id, d, slot, [it for s, it in day_items if s == slot])
            existing.extend({"plan_date": key, "name_en": it["name_en"]} for _, it in day_items)
            filled += 1
    return {"filled": filled}
