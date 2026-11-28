"""Gamification: XP, levels, daily quests, badges and buddy styles.

Everything is derived from what the user actually logged (meals, exercise,
weigh-ins, circle activity), so there is no separate score to fall out of sync
and old data counts straight away. Rewards favour showing up and balance,
never eating less: there is no XP for a low calorie total.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app import db
from app.web import api
from app.web.api import current_user

router = APIRouter(prefix="/api/game")

# --- XP rules -----------------------------------------------------------------
XP_MEAL, MEALS_COUNTED = 10, 4          # per logged meal, up to 4 a day
XP_BALANCED = 5                          # meal score >= 70
XP_EXERCISE, XP_EXERCISE_MAX = 10, 20    # +1 per 10 min, capped
XP_WEIGH = 5                             # once a day
XP_CONSISTENT = 10                       # day with 2+ meals


def level_for(xp: int) -> int:
    return int(math.sqrt(max(xp, 0) / 50)) + 1


def xp_for_level(level: int) -> int:
    return 50 * (level - 1) ** 2


# --- Quests -------------------------------------------------------------------
_VEG = re.compile(r"som tum|papaya|pak boong|morning glory|kaeng liang|vegetable|salad|ส้มตำ|ผัก|แกงเลียง", re.I)

QUESTS = {
    "breakfast": 15,      # log a breakfast
    "veggie": 15,         # log a vegetable-forward dish
    "protein": 20,        # reach 80% of the protein goal
    "move": 20,           # 20+ active minutes
    "balanced": 15,       # one meal scoring 75+
    "three_meals": 15,    # log 3 meals
    "new_dish": 15,       # a dish not logged in the previous 14 days
    "weigh": 10,          # log your weight
}


def quests_for(day: date) -> list[str]:
    """Three quests per day, the same for everyone that day (fun to compare)."""
    keys = sorted(QUESTS)
    h = int(hashlib.sha256(day.isoformat().encode()).hexdigest(), 16)
    picked = []
    while len(picked) < 3:
        k = keys[h % len(keys)]
        h //= len(keys)
        if k not in picked:
            picked.append(k)
        if h == 0:
            h = int(hashlib.sha256((day.isoformat() + str(len(picked))).encode()).hexdigest(), 16)
    return picked


def _quest_done(key: str, day_data: dict, protein_goal: float, recent_dishes: set[str]) -> bool:
    meals = day_data["meals"]
    if key == "breakfast":
        return any(m["slot"] == "breakfast" for m in meals)
    if key == "veggie":
        return any(_VEG.search(f"{m['name']} {m['name_th'] or ''}") for m in meals)
    if key == "protein":
        return protein_goal > 0 and sum(m["protein_g"] for m in meals) >= 0.8 * protein_goal
    if key == "move":
        return day_data["active_min"] >= 20
    if key == "balanced":
        return any((m["score"] or 0) >= 75 for m in meals)
    if key == "three_meals":
        return len(meals) >= 3
    if key == "new_dish":
        return any(m["name"].lower() not in recent_dishes for m in meals)
    if key == "weigh":
        return day_data["weighed"]
    return False


# --- Badges -------------------------------------------------------------------
BADGES = [  # id, goal; progress is computed below
    ("first_meal", 1), ("streak_3", 3), ("streak_7", 7), ("streak_30", 30),
    ("explorer_10", 10), ("balanced_10", 10), ("mover_5", 5), ("early_bird_5", 5),
    ("circle", 1), ("cheerleader_5", 5), ("level_5", 5),
]

# --- Buddy styles (cosmetics) ------------------------------------------------
STYLES = [  # id, how it unlocks
    ("classic", None), ("bowl", None), ("chef", ("level", 3)), ("shades", ("level", 5)),
    ("crown", ("badge", "streak_7")), ("gold", ("premium", None)), ("sakura", ("premium", None)),
]


def _local_day(iso: str, tz: ZoneInfo) -> date:
    dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(tz).date()


def _days(user_id: str, tz: ZoneInfo) -> dict[date, dict]:
    days: dict[date, dict] = defaultdict(lambda: {"meals": [], "active_min": 0.0, "sessions": 0, "weighed": False})
    with db.db() as conn:
        for r in conn.execute("SELECT eaten_at, dish_name, name_th, meal_slot, score, protein_g FROM food_log "
                              "WHERE user_id = ? ORDER BY eaten_at", (user_id,)):
            days[_local_day(r["eaten_at"], tz)]["meals"].append(
                {"name": r["dish_name"] or "", "name_th": r["name_th"], "slot": r["meal_slot"],
                 "score": r["score"], "protein_g": r["protein_g"] or 0})
        for r in conn.execute("SELECT started_at, duration_min FROM exercise_log WHERE user_id = ?", (user_id,)):
            d = days[_local_day(r["started_at"], tz)]
            d["active_min"] += r["duration_min"] or 0
            d["sessions"] += 1
        for r in conn.execute("SELECT logged_at FROM weight_log WHERE user_id = ?", (user_id,)):
            days[_local_day(r["logged_at"], tz)]["weighed"] = True
    return days


def summary(user_id: str) -> dict:
    tz_name = api._tz_name(user_id)
    tz = ZoneInfo(tz_name)
    today = api._local_today(user_id)
    prefs = api._prefs(user_id)
    protein_goal = api._targets_payload(api.food_log._get_profile(user_id), prefs)["protein_g"]
    days = _days(user_id, tz)

    xp, seen_dishes = 0, set()
    today_quests = []
    for day in sorted(days):
        d = days[day]
        meals = d["meals"]
        recent = {m["name"].lower() for past, pd in days.items()
                  if day - timedelta(days=14) <= past < day for m in pd["meals"]}
        dxp = XP_MEAL * min(len(meals), MEALS_COUNTED)
        dxp += XP_BALANCED * sum(1 for m in meals if (m["score"] or 0) >= 70)
        if d["sessions"]:
            dxp += min(XP_EXERCISE_MAX, XP_EXERCISE * d["sessions"] + int(d["active_min"] // 10))
        dxp += XP_WEIGH if d["weighed"] else 0
        dxp += XP_CONSISTENT if len(meals) >= 2 else 0
        for q in quests_for(day):
            done = _quest_done(q, d, protein_goal, recent)
            if done:
                dxp += QUESTS[q]
            if day == today:
                today_quests.append({"id": q, "xp": QUESTS[q], "done": done})
        xp += dxp
        seen_dishes |= {m["name"].lower() for m in meals}
    if not today_quests:  # nothing logged today yet
        today_quests = [{"id": q, "xp": QUESTS[q], "done": False} for q in quests_for(today)]

    # Best streak ever (for badges) and the current streak.
    logged = sorted(d for d, v in days.items() if v["meals"])
    best = run = 0
    prev = None
    for d in logged:
        run = run + 1 if prev and (d - prev).days == 1 else 1
        best = max(best, run)
        prev = d
    current = api._streak(user_id, today, tz_name)

    with db.db() as conn:
        in_circle = bool(conn.execute("SELECT 1 FROM circle_member WHERE user_id = ?", (user_id,)).fetchone())
        cheers = conn.execute("SELECT COUNT(*) AS n FROM circle_cheer WHERE from_user = ?", (user_id,)).fetchone()["n"]
    all_meals = [m for v in days.values() for m in v["meals"]]
    level = level_for(xp)
    progress = {
        "first_meal": len(all_meals), "streak_3": best, "streak_7": best, "streak_30": best,
        "explorer_10": len(seen_dishes), "balanced_10": sum(1 for m in all_meals if (m["score"] or 0) >= 75),
        "mover_5": sum(v["sessions"] for v in days.values()),
        "early_bird_5": sum(1 for m in all_meals if m["slot"] == "breakfast"),
        "circle": int(in_circle), "cheerleader_5": cheers, "level_5": level,
    }
    badges = [{"id": b, "goal": goal, "progress": min(progress[b], goal), "earned": progress[b] >= goal}
              for b, goal in BADGES]
    earned = {b["id"] for b in badges if b["earned"]}
    premium = prefs["premium"]
    styles = []
    for sid, rule in STYLES:
        if rule is None:
            ok, need = True, None
        elif rule[0] == "level":
            ok, need = level >= rule[1], {"level": rule[1]}
        elif rule[0] == "badge":
            ok, need = rule[1] in earned, {"badge": rule[1]}
        else:
            ok, need = premium, {"premium": True}
        styles.append({"id": sid, "unlocked": ok, "needs": need})
    style = prefs["buddy_style"]
    if not any(s["id"] == style and s["unlocked"] for s in styles):
        style = "classic"
    return {
        "xp": xp, "level": level, "level_xp": xp_for_level(level), "next_xp": xp_for_level(level + 1),
        "quests": today_quests, "badges": badges, "styles": styles, "style": style,
        "streak": current, "best_streak": best,
    }


@router.get("")
def get_game(user_id: str = Depends(current_user)) -> dict:
    return summary(user_id)


class StyleIn(BaseModel):
    style: str


@router.put("/style")
def set_style(body: StyleIn, user_id: str = Depends(current_user)) -> dict:
    g = summary(user_id)
    if not any(s["id"] == body.style and s["unlocked"] for s in g["styles"]):
        raise HTTPException(403, "style_locked")
    api._save_prefs(user_id)  # make sure the row exists
    with db.db() as conn:
        conn.execute("UPDATE user_prefs SET buddy_style = ? WHERE user_id = ?", (body.style, user_id))
    return summary(user_id)
