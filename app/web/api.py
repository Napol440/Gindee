"""Gindee web API: JSON endpoints for the browser app.

Shares the database, nutrition table, LLM helpers and safety rules with the
LINE bot. Authenticated web and LINE sessions map requests to a server-verified
user ID; clients cannot choose a user ID with a request header.
"""

import json
import re
import time
from datetime import date, datetime, timedelta, timezone
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Cookie, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field, field_validator
from rapidfuzz import fuzz, process

from app import db
from app.config import settings
from app.constants import (
    AGE_RANGE,
    HEIGHT_CM_RANGE,
    MAX_DAILY_DEFICIT,
    WEB_USER_PREFIX,
    WEIGHT_KG_RANGE,
)
from app import allergens, demo
from app.features import food_log, food_scan, meal_ai
from app.web import scoring

router = APIRouter(prefix="/api")

MAX_IMAGE_BYTES = 8 * 1024 * 1024
SLOTS = ("breakfast", "lunch", "dinner", "snack")
CONDITIONS = ("vegetarian", "halal", "no_pork", "low_sodium",
              "diabetes_friendly", "kidney_friendly", "allergies", "high_protein", "low_sugar")
GAIN_SURPLUS = 300
_USER_RE = re.compile(r"^[A-Za-z0-9-]{16,64}$")
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


# ---------------------------------------------------------------------------
# Identity / time helpers
# ---------------------------------------------------------------------------


def current_user(gindee_auth_session: Optional[str] = Cookie(default=None),
                 gindee_line_session: Optional[str] = Cookie(default=None)) -> str:
    if gindee_auth_session:
        from app.web.auth import session_user

        user_id = session_user(gindee_auth_session)
        if user_id:
            return user_id
    if gindee_line_session:
        from app.web.line_sync import session_user

        user_id = session_user(gindee_line_session)
        if user_id:
            return user_id
        raise HTTPException(401, "line_session_expired")
    raise HTTPException(401, "authentication_required")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _tz_name(user_id: str) -> str:
    profile = food_log._get_profile(user_id)
    return (profile or {}).get("timezone") or settings.default_timezone


def _local_today(user_id: str) -> date:
    return _now().astimezone(ZoneInfo(_tz_name(user_id))).date()


def _parse_utc(s: str) -> datetime:
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _prefs(user_id: str) -> dict:
    with db.db() as conn:
        row = conn.execute("SELECT * FROM user_prefs WHERE user_id = ?", (user_id,)).fetchone()
    p = db.row_to_dict(row) or {}
    return {
        "display_name": p.get("display_name") or "",
        "goal": p.get("goal") or "maintain",
        "goal_weight_kg": p.get("goal_weight_kg"),
        "display_mode": p.get("display_mode") or "detailed",
        "conditions": json.loads(p.get("conditions") or "[]"),
        "nationality": p.get("nationality"),
        "protein_goal_g": p.get("protein_goal_g"),
        "premium": bool(p.get("premium_since")),
        "allergies": allergens.clean(json.loads(p.get("allergies") or "[]")),
        "allergy_other": p.get("allergy_other") or "",
        "buddy_style": p.get("buddy_style") or "classic",
    }


def _save_prefs(user_id: str, **fields) -> None:
    cur = _prefs(user_id)
    cur.update({k: v for k, v in fields.items() if v is not None})
    with db.db() as conn:
        conn.execute(
            """INSERT INTO user_prefs (user_id, display_name, goal, goal_weight_kg,
                   display_mode, conditions, nationality, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(user_id) DO UPDATE SET
                 display_name=excluded.display_name, goal=excluded.goal,
                 goal_weight_kg=excluded.goal_weight_kg,
                 display_mode=excluded.display_mode,
                 conditions=excluded.conditions,
                 nationality=excluded.nationality, updated_at=excluded.updated_at""",
            (user_id, cur["display_name"], cur["goal"], cur["goal_weight_kg"],
             cur["display_mode"], json.dumps(cur["conditions"]), cur["nationality"],
             int(time.time())),
        )


def _save_allergies(user_id: str, items: Optional[list[str]], other: Optional[str]) -> None:
    if items is None and other is None:
        return
    with db.db() as conn:
        if items is not None:
            conn.execute("UPDATE user_prefs SET allergies = ? WHERE user_id = ?",
                         (json.dumps(allergens.clean(items)), user_id))
        if other is not None:
            conn.execute("UPDATE user_prefs SET allergy_other = ? WHERE user_id = ?",
                         (other.strip() or None, user_id))


def diet_filters(prefs: dict) -> list[str]:
    """Diet settings plus allergies, as used by the plan and food suggestions."""
    return list(prefs["conditions"]) + ["allergy:" + a for a in prefs["allergies"]]


def allergy_info(user_id: str, name_en: str, name_th: str = "", ai_allergens=None, prefs: Optional[dict] = None) -> dict:
    prefs = prefs or _prefs(user_id)
    found = allergens.detect(name_en, name_th, ai_allergens)
    return {"allergens": found,
            "allergy_alert": allergens.matches(found, prefs["allergies"], prefs["allergy_other"], f"{name_en} {name_th or ''}")}


def _target(user_id: str) -> float:
    profile = food_log._get_profile(user_id)
    return float(profile["daily_target_kcal"]) if profile else 2000.0


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------


class ProfileIn(BaseModel):
    display_name: str = Field(default="", max_length=40)
    sex: Literal["female", "male", "other"]
    age: int
    height_cm: float
    weight_kg: float
    activity_level: Literal["sedentary", "light", "moderate", "active"]
    goal: Literal["lose", "maintain", "gain"] = "maintain"
    goal_weight_kg: Optional[float] = None
    nationality: Optional[str] = Field(default=None, pattern=r"^[A-Z]{2}$")
    target_kcal: Optional[int] = None  # manual override, safety-checked
    allergies: Optional[list[str]] = None
    allergy_other: Optional[str] = Field(default=None, max_length=120)

    @field_validator("age")
    @classmethod
    def _age(cls, v):
        if not AGE_RANGE[0] <= v <= AGE_RANGE[1]:
            raise ValueError(f"age must be {AGE_RANGE[0]}-{AGE_RANGE[1]}")
        return v

    @field_validator("height_cm")
    @classmethod
    def _h(cls, v):
        if not HEIGHT_CM_RANGE[0] <= v <= HEIGHT_CM_RANGE[1]:
            raise ValueError("height out of range")
        return v

    @field_validator("weight_kg")
    @classmethod
    def _w(cls, v):
        if not WEIGHT_KG_RANGE[0] <= v <= WEIGHT_KG_RANGE[1]:
            raise ValueError("weight out of range")
        return v

    @field_validator("goal_weight_kg")
    @classmethod
    def _gw(cls, v):
        if v is not None and not WEIGHT_KG_RANGE[0] <= v <= WEIGHT_KG_RANGE[1]:
            raise ValueError("goal weight out of range")
        return v


class PrefsIn(BaseModel):
    display_name: Optional[str] = Field(default=None, max_length=40)
    display_mode: Optional[Literal["simple", "detailed"]] = None
    conditions: Optional[list[str]] = None
    goal_weight_kg: Optional[float] = None
    lang: Optional[Literal["th", "en"]] = None
    protein_goal_g: Optional[float] = Field(default=None, ge=0, le=300)  # 0 clears it
    allergies: Optional[list[str]] = None
    allergy_other: Optional[str] = Field(default=None, max_length=120)

    @field_validator("conditions")
    @classmethod
    def _conds(cls, v):
        if v is not None:
            v = [c for c in v if c in CONDITIONS]
        return v


def _targets_payload(profile: Optional[dict], prefs: Optional[dict] = None) -> dict:
    if not profile:
        out = {"kcal": 2000, "maintenance": None, "floor": None, **scoring.macro_targets(2000)}
    else:
        maint = food_log.maintenance_calories(
            profile["sex"], profile["age"], profile["height_cm"],
            profile["weight_kg"], profile["activity_level"])
        kcal = profile["daily_target_kcal"]
        out = {"kcal": kcal, "maintenance": round(maint),
               "floor": food_log.calorie_floor(profile["sex"]),
               **scoring.macro_targets(kcal)}
    custom = (prefs or {}).get("protein_goal_g") if (prefs or {}).get("premium") else None
    out["protein_custom"] = bool(custom)
    if custom:
        out["protein_g"] = round(custom)
    return out


def _me_payload(user_id: str) -> dict:
    profile = food_log._get_profile(user_id)
    return {
        "line_connected": not user_id.startswith(WEB_USER_PREFIX),
        "onboarded": profile is not None,
        "profile": profile and {k: profile[k] for k in (
            "sex", "age", "height_cm", "weight_kg", "activity_level",
            "timezone", "daily_target_kcal")},
        "prefs": _prefs(user_id),
        "targets": _targets_payload(profile, _prefs(user_id)),
        "lang": db.get_lang(user_id),
        "tz": _tz_name(user_id),
        "scan_available": demo.ai_available(),
        "ai": demo.ai_mode(), "demo": settings.demo_mode,
    }


@router.get("/me")
def get_me(user_id: str = Depends(current_user)) -> dict:
    return _me_payload(user_id)


@router.put("/me")
def put_me(body: ProfileIn, user_id: str = Depends(current_user)) -> dict:
    maint = food_log.maintenance_calories(
        body.sex, body.age, body.height_cm, body.weight_kg, body.activity_level)
    if body.target_kcal is not None:
        ok, reason = food_log.validate_target(body.target_kcal, body.sex, maint)
        if not ok:
            raise HTTPException(422, {"reason": reason,
                                      "min_allowed": round(food_log.clamp_target(0, body.sex, maint))})
        target = float(body.target_kcal)
    elif body.goal == "lose":
        target = food_log.clamp_target(maint - MAX_DAILY_DEFICIT, body.sex, maint)
    elif body.goal == "gain":
        target = maint + GAIN_SURPLUS
    else:
        target = max(maint, food_log.calorie_floor(body.sex))
    first_time = food_log._get_profile(user_id) is None
    food_log._save_profile(user_id, body.model_dump(), target)
    _save_prefs(user_id, display_name=body.display_name.strip(), goal=body.goal,
                goal_weight_kg=body.goal_weight_kg, nationality=body.nationality)
    _save_allergies(user_id, body.allergies, body.allergy_other)
    if first_time:
        with db.db() as conn:
            conn.execute(
                "INSERT INTO weight_log (user_id, weight_kg, logged_at) VALUES (?, ?, ?)",
                (user_id, body.weight_kg, _iso(_now())))
    return _me_payload(user_id)


@router.patch("/prefs")
def patch_prefs(body: PrefsIn, user_id: str = Depends(current_user)) -> dict:
    _save_prefs(user_id, display_name=body.display_name, display_mode=body.display_mode,
                conditions=body.conditions, goal_weight_kg=body.goal_weight_kg)
    if body.lang:
        db.set_lang(user_id, body.lang)
    _save_allergies(user_id, body.allergies, body.allergy_other)
    if body.protein_goal_g is not None:
        if 0 < body.protein_goal_g < 20:
            raise HTTPException(422, "protein_goal_out_of_range")
        if body.protein_goal_g and not _prefs(user_id)["premium"]:
            raise HTTPException(402, "premium_required")
        with db.db() as conn:
            conn.execute("UPDATE user_prefs SET protein_goal_g = ? WHERE user_id = ?",
                         (body.protein_goal_g or None, user_id))
    return _me_payload(user_id)


@router.get("/demo")
def demo_status() -> dict:
    return {"demo": settings.demo_mode, "ai": demo.ai_mode()}


@router.post("/demo/load")
def demo_load(user_id: str = Depends(current_user)) -> dict:
    """Demo mode only: replace this user's data with a rich two-week sample."""
    demo.load_demo(user_id)
    return _me_payload(user_id)


@router.delete("/me")
def delete_me(user_id: str = Depends(current_user)) -> dict:
    db.delete_all_user_data(user_id)
    return {"ok": True}


# ---------------------------------------------------------------------------
# Food: search, scan, log
# ---------------------------------------------------------------------------


def _dish_payload(entry: dict) -> dict:
    per = entry.get("per_100g") or {}
    return {
        "name_en": entry.get("dish_en"),
        "name_th": entry.get("dish_th"),
        "per_100g": {k: per.get(k) for k in ("kcal", "protein_g", "carbs_g", "fat_g")},
        "allergens": allergens.for_table_entry(entry),
    }


@router.get("/foods")
def search_foods(q: str = Query(default="", max_length=80),
                 limit: int = Query(default=20, ge=1, le=60),
                 user_id: str = Depends(current_user)) -> dict:
    table = [e for e in food_scan._load_table()
             if (e.get("per_100g") or {}).get("kcal") is not None]
    q = q.strip()
    if not q:
        return {"items": [_dish_payload(e) for e in table[:limit]]}
    choices = {}
    for i, entry in enumerate(table):
        for s in food_scan._candidate_strings(entry):
            choices.setdefault(s, i)
    hits = process.extract(q, list(choices.keys()), scorer=fuzz.WRatio, limit=limit * 3)
    # Names that literally contain the query rank above looser fuzzy matches.
    ql = q.lower()
    hits.sort(key=lambda h: (ql in h[0].lower(), h[1]), reverse=True)
    seen, out = set(), []
    for text, score, _ in hits:
        idx = choices[text]
        if score < 55 or idx in seen:
            continue
        seen.add(idx)
        out.append(_dish_payload(table[idx]))
        if len(out) >= limit:
            break
    return {"items": out}


async def _read_image(file: UploadFile) -> tuple[bytes, str]:
    mime = (file.content_type or "").lower()
    if not mime.startswith("image/"):
        raise HTTPException(415, "image_required")
    data = await file.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "image_too_large")
    if not data:
        raise HTTPException(400, "empty_image")
    return data, mime


@router.post("/scan")
async def scan_food(file: UploadFile = File(...), user_id: str = Depends(current_user)) -> dict:
    if not demo.ai_available():
        raise HTTPException(503, "scan_unavailable")
    data, mime = await _read_image(file)
    from starlette.concurrency import run_in_threadpool

    result = await run_in_threadpool(food_scan.call_vision_llm, data, mime)
    return _estimate_payload(result, user_id)


def _estimate_payload(result: Optional[dict], user_id: str) -> dict:
    """Ground model items on the Thai table and score them (photo scan and typed meal)."""
    if result is None:
        raise HTTPException(502, "scan_failed")
    if not result.get("is_food") or not result.get("items"):
        return {"is_food": False, "items": [], "confidence": result.get("confidence"),
                "notes": result.get("notes") or ""}
    target = _target(user_id)
    prefs = _prefs(user_id)
    items = []
    for it in food_scan.ground_items(result["items"])[:6]:
        kcal = float(it.get("calories_kcal") or 0)
        p, c, f = (float(it.get(k) or 0) for k in ("protein_g", "carbs_g", "fat_g"))
        items.append({
            "name_en": it.get("name_en") or it.get("matched_dish_en") or "",
            "name_th": it.get("name_th") or it.get("matched_dish_th") or "",
            "grams": int(it.get("estimated_grams") or 0),
            "kcal": round(kcal), "protein_g": round(p, 1), "carbs_g": round(c, 1),
            "fat_g": round(f, 1), "source": it.get("source"),
            "score": scoring.meal_score(kcal, p, c, f, target),
            "tags": scoring.meal_tags(kcal, p, c, f, target),
            **allergy_info(user_id, it.get("name_en") or it.get("matched_dish_en") or "",
                           it.get("name_th") or it.get("matched_dish_th") or "", it.get("allergens"), prefs),
        })
    return {"is_food": True, "items": items, "confidence": result.get("confidence"),
            "notes": result.get("notes") or ""}


class EstimateIn(BaseModel):
    text: str = Field(min_length=2, max_length=meal_ai.MAX_TEXT)


@router.post("/estimate")
async def estimate_text(body: EstimateIn, user_id: str = Depends(current_user)) -> dict:
    """Nutrition estimate from a typed meal description."""
    if not demo.ai_available():
        raise HTTPException(503, "scan_unavailable")
    from starlette.concurrency import run_in_threadpool

    result = await run_in_threadpool(meal_ai.estimate_from_text, body.text)
    return _estimate_payload(result, user_id)


class CoachItem(BaseModel):
    name_en: str = Field(default="", max_length=120)
    name_th: Optional[str] = Field(default=None, max_length=120)
    grams: Optional[float] = Field(default=None, ge=0, le=5000)
    kcal: float = Field(ge=0, le=6000)
    protein_g: float = Field(default=0, ge=0, le=500)
    carbs_g: float = Field(default=0, ge=0, le=1000)
    fat_g: float = Field(default=0, ge=0, le=500)


class CoachIn(BaseModel):
    items: list[CoachItem] = Field(min_length=1, max_length=8)
    lang: Literal["th", "en"] = "en"


@router.post("/coach")
async def coach(body: CoachIn, user_id: str = Depends(current_user)) -> dict:
    """Healthier swaps, next-meal idea, tip and sodium/fibre estimate for one meal."""
    if not demo.ai_available():
        raise HTTPException(503, "scan_unavailable")
    from starlette.concurrency import run_in_threadpool

    ctx = meal_ai.user_context(user_id)
    today = _local_today(user_id)
    eaten = _totals(_day_entries(user_id, today, _tz_name(user_id)))["kcal"]
    result = await run_in_threadpool(
        lambda: meal_ai.coach_meal([i.model_dump() for i in body.items], goal=ctx["goal"],
                                   conditions=ctx["conditions"], lang=body.lang,
                                   target_kcal=_target(user_id), eaten_kcal=eaten))
    if result is None:
        raise HTTPException(502, "coach_failed")
    return result


class LogItem(BaseModel):
    name_en: str = Field(min_length=1, max_length=120)
    name_th: Optional[str] = Field(default=None, max_length=120)
    grams: Optional[int] = Field(default=None, ge=0, le=5000)
    kcal: float = Field(ge=0, le=6000)
    protein_g: float = Field(default=0, ge=0, le=500)
    carbs_g: float = Field(default=0, ge=0, le=1000)
    fat_g: float = Field(default=0, ge=0, le=500)
    source: Literal["thai_table", "ai_estimate", "manual"] = "manual"


class LogIn(BaseModel):
    slot: Literal["breakfast", "lunch", "dinner", "snack"]
    items: list[LogItem] = Field(min_length=1, max_length=10)
    eaten_at: Optional[datetime] = None


def _entry_payload(row: dict, tz: ZoneInfo) -> dict:
    local = _parse_utc(row["eaten_at"]).astimezone(tz)
    return {
        "id": row["id"], "name_en": row["dish_name"], "name_th": row.get("name_th"),
        "grams": row.get("estimated_grams"), "kcal": round(row["kcal"] or 0),
        "protein_g": round(row.get("protein_g") or 0, 1),
        "carbs_g": round(row.get("carbs_g") or 0, 1),
        "fat_g": round(row.get("fat_g") or 0, 1),
        "slot": row.get("meal_slot") or _guess_slot(local.hour),
        "score": row.get("score") or 70, "source": row.get("source"),
        "time": local.strftime("%H:%M"), "eaten_at": row["eaten_at"],
        "photo_url": _photo_url(row.get("photo_file")),
        "photo_credit": row.get("photo_credit"),
    }


def _photo_url(file: Optional[str]) -> Optional[str]:
    if not file:
        return None
    from app.web import photos
    return photos.url(file)


def _guess_slot(hour: int) -> str:
    if 4 <= hour < 11:
        return "breakfast"
    if 11 <= hour < 15:
        return "lunch"
    if 17 <= hour < 22:
        return "dinner"
    return "snack"


@router.post("/log")
def add_log(body: LogIn, user_id: str = Depends(current_user)) -> dict:
    target = _target(user_id)
    with db.db() as conn:
        ids = _insert_meal(conn, body, user_id, target)
    return {"ids": ids}


def _insert_meal(conn, body: LogIn, user_id: str, target: float) -> list[int]:
    when = body.eaten_at or _now()
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    if when > _now() + timedelta(minutes=5):
        raise HTTPException(422, "eaten_at_in_future")
    ids = []
    for it in body.items:
        score = scoring.meal_score(it.kcal, it.protein_g, it.carbs_g, it.fat_g, target)
        cur = conn.execute(
            """INSERT INTO food_log (user_id, eaten_at, dish_name, name_th,
                   estimated_grams, kcal, protein_g, carbs_g, fat_g, source,
                   meal_slot, score, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (user_id, _iso(when), it.name_en.strip(), (it.name_th or "").strip() or None,
             it.grams, round(it.kcal, 1), round(it.protein_g, 1), round(it.carbs_g, 1),
             round(it.fat_g, 1), it.source, body.slot, score, _iso(_now())),
        )
        ids.append(cur.lastrowid)
    return ids


@router.delete("/log/{entry_id}")
def delete_log(entry_id: int, user_id: str = Depends(current_user)) -> dict:
    with db.db() as conn:
        cur = conn.execute("DELETE FROM food_log WHERE id = ? AND user_id = ?", (entry_id, user_id))
    if cur.rowcount == 0:
        raise HTTPException(404, "not_found")
    from app.web import photos
    photos.detach(entry_id)
    return {"ok": True}


@router.get("/allergens")
def check_allergens(name: str = Query(default="", max_length=120), name_th: str = Query(default="", max_length=120),
                    user_id: str = Depends(current_user)) -> dict:
    """Allergens a dish name may contain, and which of the user's allergies they trigger."""
    return allergy_info(user_id, name, name_th)


def _day_entries(user_id: str, day: date, tz_name: str) -> list[dict]:
    start, end = food_log._local_day_bounds(day, tz_name)
    with db.db() as conn:
        rows = conn.execute(
            "SELECT f.*, p.file AS photo_file, p.credit AS photo_credit FROM food_log f LEFT JOIN meal_photo p ON p.entry_id = f.id "
            "WHERE f.user_id = ? AND f.eaten_at >= ? AND f.eaten_at < ? "
            "ORDER BY f.eaten_at", (user_id, start, end)).fetchall()
    tz = ZoneInfo(tz_name)
    return [_entry_payload(dict(r), tz) for r in rows]


def _totals(entries: list[dict]) -> dict:
    return {k: round(sum(e[k] for e in entries), 1)
            for k in ("kcal", "protein_g", "carbs_g", "fat_g")}


@router.get("/day")
def get_day(day: Optional[date] = Query(default=None, alias="date"),
            user_id: str = Depends(current_user)) -> dict:
    from app.web import exercise, plan

    tz_name = _tz_name(user_id)
    today = _local_today(user_id)
    day = day or today
    from app.web import buddy, circle, nudges

    entries = _day_entries(user_id, day, tz_name)
    prefs = _prefs(user_id)
    targets = _targets_payload(food_log._get_profile(user_id), prefs)
    ex = exercise.day_summary(user_id, day, tz_name)
    budget = targets["kcal"] + ex["earned"]
    totals = _totals(entries)
    score = scoring.day_score(entries, budget)
    out = {
        "date": day.isoformat(), "is_today": day == today,
        "entries": entries, "totals": totals, "score": score,
        "targets": targets, "exercise": ex, "budget": budget,
        "plan": plan.plan_for_date(user_id, day) if day == today else [],
        "streak": _streak(user_id, today, tz_name),
    }
    if day == today:
        hour = _now().astimezone(ZoneInfo(tz_name)).hour
        out["buddy"] = {"mood": buddy.mood(len(entries), score, totals["kcal"], budget, hour, ex["minutes"])}
        from app.web import game
        out["gaps"] = nudges.gaps(totals, targets, hour, diet_filters(prefs)) if prefs["premium"] else None
        out["gaps_locked"] = not prefs["premium"]
        out["game"] = game.summary(user_id)
        out["cheers"] = circle.cheers_for(user_id)
    return out


def _logged_days(user_id: str, since: date, tz_name: str) -> dict[date, list[dict]]:
    start, _ = food_log._local_day_bounds(since, tz_name)
    tz = ZoneInfo(tz_name)
    with db.db() as conn:
        rows = conn.execute(
            "SELECT * FROM food_log WHERE user_id = ? AND eaten_at >= ? ORDER BY eaten_at",
            (user_id, start)).fetchall()
    out: dict[date, list[dict]] = {}
    for r in rows:
        e = _entry_payload(dict(r), tz)
        out.setdefault(_parse_utc(r["eaten_at"]).astimezone(tz).date(), []).append(e)
    return out


def _streak(user_id: str, today: date, tz_name: str) -> int:
    days = _logged_days(user_id, today - timedelta(days=365), tz_name)
    n, d = 0, today
    if d not in days:  # today not logged yet doesn't break the streak
        d -= timedelta(days=1)
    while d in days:
        n += 1
        d -= timedelta(days=1)
    return n


@router.get("/history")
def history(days: int = Query(default=7, ge=7, le=90),
            user_id: str = Depends(current_user)) -> dict:
    tz_name = _tz_name(user_id)
    today = _local_today(user_id)
    since = today - timedelta(days=days - 1)
    from app.web import exercise

    logged = _logged_days(user_id, since, tz_name)
    burned = exercise.daily_burned(user_id, since, today, tz_name)
    target = _target(user_id)
    series = []
    for i in range(days):
        d = since + timedelta(days=i)
        es = logged.get(d, [])
        b = burned.get(d, {"kcal": 0})["kcal"]
        series.append({"date": d.isoformat(), **_totals(es), "meals": len(es),
                       "burned": round(b),
                       "score": scoring.day_score(es, target + b * exercise.EAT_BACK_RATIO)})
    logged_series = [s for s in series if s["meals"]]
    avg = round(sum(s["kcal"] for s in logged_series) / len(logged_series)) if logged_series else 0
    scores = [s["score"] for s in logged_series if s["score"] is not None]
    return {"days": series, "target": target, "avg_kcal": avg,
            "avg_score": round(sum(scores) / len(scores)) if scores else None,
            "days_logged": len(logged_series)}


# ---------------------------------------------------------------------------
# Weight
# ---------------------------------------------------------------------------


class WeightIn(BaseModel):
    weight_kg: float

    @field_validator("weight_kg")
    @classmethod
    def _w(cls, v):
        if not WEIGHT_KG_RANGE[0] <= v <= WEIGHT_KG_RANGE[1]:
            raise ValueError("weight out of range")
        return round(v, 1)


class DailyIntakeIn(BaseModel):
    water_cups: Optional[float] = Field(default=None, ge=0, le=60)
    msg_mg: Optional[float] = Field(default=None, ge=0, le=10000)


class SupplementIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    dose: Optional[str] = Field(default=None, max_length=80)

    @field_validator("name")
    @classmethod
    def _supplement_name(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("supplement name required")
        return value

    @field_validator("dose")
    @classmethod
    def _supplement_dose(cls, value):
        value = value.strip() if value else None
        return value or None


@router.get("/weights")
def get_weights(user_id: str = Depends(current_user)) -> dict:
    tz = ZoneInfo(_tz_name(user_id))
    with db.db() as conn:
        rows = conn.execute(
            "SELECT id, weight_kg, logged_at FROM weight_log WHERE user_id = ? "
            "ORDER BY logged_at", (user_id,)).fetchall()
    return {"items": [{"id": r["id"], "weight_kg": r["weight_kg"],
                       "date": _parse_utc(r["logged_at"]).astimezone(tz).date().isoformat()}
                      for r in rows],
            "goal_weight_kg": _prefs(user_id)["goal_weight_kg"]}


@router.post("/weights")
def add_weight(body: WeightIn, user_id: str = Depends(current_user)) -> dict:
    with db.db() as conn:
        conn.execute("INSERT INTO weight_log (user_id, weight_kg, logged_at) VALUES (?, ?, ?)",
                     (user_id, body.weight_kg, _iso(_now())))
        conn.execute("UPDATE user_profile SET weight_kg = ?, updated_at = ? WHERE user_id = ?",
                     (body.weight_kg, int(time.time()), user_id))
    return get_weights(user_id)


@router.get("/intake")
def get_daily_intake(user_id: str = Depends(current_user)) -> dict:
    day = _local_today(user_id).isoformat()
    with db.db() as conn:
        row = conn.execute(
            "SELECT water_cups, msg_mg FROM daily_intake WHERE user_id = ? AND local_date = ?",
            (user_id, day)).fetchone()
        supplements = conn.execute(
            "SELECT id, name, dose, taken_at FROM supplement_log "
            "WHERE user_id = ? AND local_date = ? ORDER BY taken_at DESC",
            (user_id, day)).fetchall()
    cups = float(row["water_cups"]) if row else 0.0
    msg_mg = float(row["msg_mg"]) if row else 0.0
    return {"date": day, "water_cups": cups, "cup_ml": 240,
            "water_ml": round(cups * 240), "msg_mg": msg_mg,
            "supplements": [{"id": r["id"], "name": r["name"], "dose": r["dose"],
                             "taken_at": r["taken_at"]} for r in supplements]}


@router.put("/intake")
def update_daily_intake(body: DailyIntakeIn, user_id: str = Depends(current_user)) -> dict:
    values = body.model_dump(exclude_unset=True)
    if not values:
        raise HTTPException(422, "intake_value_required")
    day = _local_today(user_id).isoformat()
    with db.db() as conn:
        row = conn.execute(
            "SELECT water_cups, msg_mg FROM daily_intake WHERE user_id = ? AND local_date = ?",
            (user_id, day)).fetchone()
        cups = values.get("water_cups", row["water_cups"] if row else 0)
        msg_mg = values.get("msg_mg", row["msg_mg"] if row else 0)
        conn.execute(
            "INSERT INTO daily_intake (user_id, local_date, water_cups, msg_mg, updated_at) "
            "VALUES (?, ?, ?, ?, ?) ON CONFLICT(user_id, local_date) DO UPDATE SET "
            "water_cups=excluded.water_cups, msg_mg=excluded.msg_mg, updated_at=excluded.updated_at",
            (user_id, day, cups, msg_mg, _iso(_now())))
    return get_daily_intake(user_id)


@router.post("/supplements")
def add_supplement(body: SupplementIn, user_id: str = Depends(current_user)) -> dict:
    day = _local_today(user_id).isoformat()
    with db.db() as conn:
        cur = conn.execute(
            "INSERT INTO supplement_log (user_id, local_date, name, dose, taken_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, day, body.name, body.dose, _iso(_now())))
        entry_id = cur.lastrowid
    return {"id": entry_id}


@router.delete("/supplements/{entry_id}")
def delete_supplement(entry_id: int, user_id: str = Depends(current_user)) -> dict:
    with db.db() as conn:
        cur = conn.execute("DELETE FROM supplement_log WHERE id = ? AND user_id = ?", (entry_id, user_id))
    if not cur.rowcount:
        raise HTTPException(404, "not_found")
    return {"ok": True}


@router.delete("/weights/{weight_id}")
def delete_weight(weight_id: int, user_id: str = Depends(current_user)) -> dict:
    with db.db() as conn:
        cur = conn.execute("DELETE FROM weight_log WHERE id = ? AND user_id = ?", (weight_id, user_id))
    if cur.rowcount == 0:
        raise HTTPException(404, "not_found")
    return get_weights(user_id)
