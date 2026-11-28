"""Exercise logging: manual entries now, fitness-app sync later.

Every activity, whatever its origin, goes through ``save_activity``. Manual
entries use source="manual" and no external id. A future Strava or Apple
Health connector calls the same function with its own source and the
provider's activity id; the unique (user_id, source, external_id) index makes
re-syncing idempotent, so an import can run as often as it likes.

Calories: if the caller doesn't supply them (manual entries usually don't),
they're estimated as MET x body weight (kg) x hours, using approximate values
from the Compendium of Physical Activities. Only part of what you burn is
added back to the food budget (EAT_BACK_RATIO), because both wearables and
MET estimates tend to overstate it.
"""

from datetime import date, datetime, timedelta, timezone
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app import db
from app.features import food_log

router = APIRouter(prefix="/api")

EAT_BACK_RATIO = 0.5
DEFAULT_WEIGHT_KG = 65.0

ActivityType = Literal["walk", "run", "cycle", "swim", "strength", "yoga", "hiit",
                       "football", "badminton", "muay_thai", "other"]
Intensity = Literal["light", "moderate", "hard"]
Source = Literal["manual", "strava", "apple_health", "health_connect"]

# MET by activity and intensity (light, moderate, hard).
METS: dict[str, tuple[float, float, float]] = {
    "walk": (2.8, 3.5, 5.0),
    "run": (7.0, 9.8, 11.5),
    "cycle": (4.0, 6.8, 10.0),
    "swim": (5.0, 7.0, 9.8),
    "strength": (3.5, 5.0, 6.0),
    "yoga": (2.5, 3.0, 4.0),
    "hiit": (6.0, 8.0, 10.0),
    "football": (5.0, 7.0, 10.0),
    "badminton": (4.5, 5.5, 7.0),
    "muay_thai": (5.3, 7.8, 10.3),
    "other": (3.0, 4.5, 6.0),
}
_INTENSITY_IDX = {"light": 0, "moderate": 1, "hard": 2}

# Integrations shown in the app. "available" flips to True once a connector
# is implemented; the client renders the rest as "coming soon".
CONNECTIONS = [
    {"id": "strava", "available": False},
    {"id": "apple_health", "available": False},
    {"id": "health_connect", "available": False},
]


def estimate_kcal(activity_type: str, intensity: str, minutes: float,
                  weight_kg: float) -> int:
    met = METS.get(activity_type, METS["other"])[_INTENSITY_IDX.get(intensity, 1)]
    return round(met * weight_kg * minutes / 60)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _parse_utc(s: str) -> datetime:
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def save_activity(user_id: str, *, activity_type: str, duration_min: float,
                  started_at: datetime, intensity: str = "moderate",
                  distance_km: Optional[float] = None, kcal: Optional[float] = None,
                  name: Optional[str] = None, source: str = "manual",
                  external_id: Optional[str] = None) -> int:
    """Insert (or, for synced activities, update) one activity. Returns its id."""
    estimated = kcal is None
    if estimated:
        profile = food_log._get_profile(user_id)
        weight = float(profile["weight_kg"]) if profile else DEFAULT_WEIGHT_KG
        kcal = estimate_kcal(activity_type, intensity, duration_min, weight)
    with db.db() as conn:
        cur = conn.execute(
            """INSERT INTO exercise_log (user_id, started_at, activity_type, name,
                   intensity, duration_min, distance_km, kcal, kcal_estimated,
                   source, external_id, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(user_id, source, external_id) DO UPDATE SET
                 started_at=excluded.started_at, activity_type=excluded.activity_type,
                 name=excluded.name, intensity=excluded.intensity,
                 duration_min=excluded.duration_min, distance_km=excluded.distance_km,
                 kcal=excluded.kcal, kcal_estimated=excluded.kcal_estimated""",
            (user_id, _iso(started_at), activity_type, name, intensity,
             round(duration_min, 1), distance_km, round(kcal), 1 if estimated else 0,
             source, external_id, _iso(_now())),
        )
        if cur.lastrowid:
            return cur.lastrowid
        row = conn.execute(
            "SELECT id FROM exercise_log WHERE user_id = ? AND source = ? AND external_id = ?",
            (user_id, source, external_id)).fetchone()
        return row["id"]


def _payload(row: dict, tz: ZoneInfo) -> dict:
    local = _parse_utc(row["started_at"]).astimezone(tz)
    return {
        "id": row["id"], "activity_type": row["activity_type"], "name": row["name"],
        "intensity": row["intensity"], "duration_min": row["duration_min"],
        "distance_km": row["distance_km"], "kcal": row["kcal"],
        "kcal_estimated": bool(row["kcal_estimated"]), "source": row["source"],
        "time": local.strftime("%H:%M"), "date": local.date().isoformat(),
    }


def activities_between(user_id: str, start_iso: str, end_iso: str, tz_name: str) -> list[dict]:
    with db.db() as conn:
        rows = conn.execute(
            "SELECT * FROM exercise_log WHERE user_id = ? AND started_at >= ? "
            "AND started_at < ? ORDER BY started_at",
            (user_id, start_iso, end_iso)).fetchall()
    tz = ZoneInfo(tz_name)
    return [_payload(dict(r), tz) for r in rows]


def day_summary(user_id: str, day: date, tz_name: str) -> dict:
    start, end = food_log._local_day_bounds(day, tz_name)
    items = activities_between(user_id, start, end, tz_name)
    burned = sum(a["kcal"] for a in items)
    return {
        "items": items,
        "kcal": round(burned),
        "minutes": round(sum(a["duration_min"] for a in items)),
        "earned": round(burned * EAT_BACK_RATIO),
    }


def daily_burned(user_id: str, since: date, until: date, tz_name: str) -> dict[date, dict]:
    start, _ = food_log._local_day_bounds(since, tz_name)
    _, end = food_log._local_day_bounds(until, tz_name)
    out: dict[date, dict] = {}
    for a in activities_between(user_id, start, end, tz_name):
        d = out.setdefault(date.fromisoformat(a["date"]), {"kcal": 0, "minutes": 0})
        d["kcal"] += a["kcal"]
        d["minutes"] += a["duration_min"]
    return out


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

from app.web.api import _local_today, _tz_name, current_user  # noqa: E402


class ExerciseIn(BaseModel):
    activity_type: ActivityType
    intensity: Intensity = "moderate"
    duration_min: float = Field(gt=0, le=600)
    distance_km: Optional[float] = Field(default=None, ge=0, le=500)
    kcal: Optional[float] = Field(default=None, ge=0, le=5000)
    name: Optional[str] = Field(default=None, max_length=80)
    started_at: Optional[datetime] = None


@router.get("/exercise/estimate")
def estimate(activity_type: ActivityType, duration_min: float = Query(gt=0, le=600),
             intensity: Intensity = "moderate",
             user_id: str = Depends(current_user)) -> dict:
    profile = food_log._get_profile(user_id)
    weight = float(profile["weight_kg"]) if profile else DEFAULT_WEIGHT_KG
    kcal = estimate_kcal(activity_type, intensity, duration_min, weight)
    return {"kcal": kcal, "earned": round(kcal * EAT_BACK_RATIO)}


@router.get("/exercise")
def get_exercise(days: int = Query(default=7, ge=1, le=90),
                 user_id: str = Depends(current_user)) -> dict:
    tz_name = _tz_name(user_id)
    today = _local_today(user_id)
    since = today - timedelta(days=days - 1)
    per_day = daily_burned(user_id, since, today, tz_name)
    series = []
    for i in range(days):
        d = since + timedelta(days=i)
        v = per_day.get(d, {"kcal": 0, "minutes": 0})
        series.append({"date": d.isoformat(), "kcal": round(v["kcal"]),
                       "minutes": round(v["minutes"])})
    start, _ = food_log._local_day_bounds(since, tz_name)
    _, end = food_log._local_day_bounds(today, tz_name)
    recent = activities_between(user_id, start, end, tz_name)
    recent.reverse()
    return {
        "today": day_summary(user_id, today, tz_name),
        "days": series,
        "recent": recent[:30],
        "week_minutes": sum(s["minutes"] for s in series[-7:]),
        "eat_back_ratio": EAT_BACK_RATIO,
        "connections": CONNECTIONS,
    }


@router.post("/exercise")
def add_exercise(body: ExerciseIn, user_id: str = Depends(current_user)) -> dict:
    when = body.started_at or _now()
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    if when > _now() + timedelta(minutes=5):
        raise HTTPException(422, "started_at_in_future")
    new_id = save_activity(
        user_id, activity_type=body.activity_type, intensity=body.intensity,
        duration_min=body.duration_min, distance_km=body.distance_km, kcal=body.kcal,
        name=(body.name or "").strip() or None, started_at=when)
    return {"id": new_id}


@router.delete("/exercise/{exercise_id}")
def delete_exercise(exercise_id: int, user_id: str = Depends(current_user)) -> dict:
    with db.db() as conn:
        cur = conn.execute("DELETE FROM exercise_log WHERE id = ? AND user_id = ?",
                           (exercise_id, user_id))
    if cur.rowcount == 0:
        raise HTTPException(404, "not_found")
    return {"ok": True}
