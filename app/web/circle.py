"""Friends & family circle: share streaks, today's score, buddy mood and meals.

One circle per user, joined with a 6-character invite code. Members see each
other's display name, streak, today's Gindee score, buddy mood, active minutes
and (if that member allows it) the names of today's meals, and can send one
cheer per person per day. Calories, weight and health settings are never shared.

Identity is the web app's device-level id (no login yet), so treat the invite
code like a password: anyone with it can join.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timezone
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import db
from app.web import api, buddy, exercise, scoring
from app.web.api import current_user

router = APIRouter(prefix="/api/circle")

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I
MAX_MEMBERS = 20
CHEERS = ("👏", "🔥", "💪", "🥗", "❤️")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _public_id(user_id: str, code: str) -> str:
    """Stable per-circle member id that doesn't reveal the device id."""
    return hashlib.sha256(f"{code}:{user_id}".encode()).hexdigest()[:12]


def _membership(conn, user_id: str) -> Optional[dict]:
    row = conn.execute(
        "SELECT m.circle_id, m.share_meals, c.name, c.code, c.created_by FROM circle_member m "
        "JOIN circle c ON c.id = m.circle_id WHERE m.user_id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def _new_code(conn) -> str:
    while True:
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
        if not conn.execute("SELECT 1 FROM circle WHERE code = ?", (code,)).fetchone():
            return code


def member_summary(user_id: str) -> dict:
    """Today's shareable snapshot for one user (also used by the Today buddy)."""
    tz_name = api._tz_name(user_id)
    today = api._local_today(user_id)
    entries = api._day_entries(user_id, today, tz_name)
    totals = api._totals(entries)
    target = api._target(user_id)
    ex = exercise.day_summary(user_id, today, tz_name)
    budget = target + ex["earned"]
    score = scoring.day_score(entries, budget)
    hour = datetime.now(ZoneInfo(tz_name)).hour
    from app.web import game
    game_summary = game.summary(user_id)
    return {
        "streak": api._streak(user_id, today, tz_name),
        "score": score,
        "meals_logged": len(entries),
        "meals": [{"name_en": e.get("name_en"), "name_th": e.get("name_th"), "slot": e.get("slot"),
                   "time": e.get("time"), "photo_url": e.get("photo_url"),
                   "photo_credit": e.get("photo_credit")} for e in entries],
        "active_min": round(ex["minutes"]),
        "mood": buddy.mood(len(entries), score, totals["kcal"], budget, hour, ex["minutes"]),
        "level": game_summary["level"], "style": game_summary["style"],
        "today": today.isoformat(),
    }


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("")
def get_circle(user_id: str = Depends(current_user)) -> dict:
    with db.db() as conn:
        me = _membership(conn, user_id)
        if not me:
            return {"circle": None}
        rows = conn.execute("SELECT user_id, share_meals, joined_at FROM circle_member "
                            "WHERE circle_id = ? ORDER BY joined_at", (me["circle_id"],)).fetchall()
        today = api._local_today(user_id).isoformat()
        cheers = conn.execute(
            "SELECT from_user, to_user, emoji FROM circle_cheer WHERE cheer_date = ? AND "
            "(from_user IN (SELECT user_id FROM circle_member WHERE circle_id = ?))",
            (today, me["circle_id"])).fetchall()
    code = me["code"]
    names = {r["user_id"]: (api._prefs(r["user_id"])["display_name"] or "Member") for r in rows}
    members = []
    for r in rows:
        uid = r["user_id"]
        s = member_summary(uid)
        got = [{"emoji": c["emoji"], "from": names.get(c["from_user"], "Member")}
               for c in cheers if c["to_user"] == uid]
        members.append({
            "id": _public_id(uid, code), "name": names[uid], "is_me": uid == user_id,
            "streak": s["streak"], "score": s["score"], "mood": s["mood"],
            "level": s["level"], "style": s["style"],
            "meals_logged": s["meals_logged"], "active_min": s["active_min"],
            "meals": s["meals"] if r["share_meals"] else None,
            "cheers": got,
            "cheered_by_me": next((c["emoji"] for c in cheers
                                   if c["from_user"] == user_id and c["to_user"] == uid), None),
        })
    members.sort(key=lambda m: (-m["streak"], -(m["score"] or 0)))
    return {"circle": {"name": me["name"], "code": code, "share_meals": bool(me["share_meals"]),
                       "is_owner": me["created_by"] == user_id, "max_members": MAX_MEMBERS},
            "members": members, "cheer_options": list(CHEERS)}


class CreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)


class JoinIn(BaseModel):
    code: str = Field(min_length=4, max_length=12)


class ShareIn(BaseModel):
    share_meals: bool


class CheerIn(BaseModel):
    member: str = Field(min_length=6, max_length=24)
    emoji: Literal["👏", "🔥", "💪", "🥗", "❤️"] = "👏"


@router.post("")
def create_circle(body: CreateIn, user_id: str = Depends(current_user)) -> dict:
    with db.db() as conn:
        if _membership(conn, user_id):
            raise HTTPException(409, "already_in_circle")
        code = _new_code(conn)
        cur = conn.execute("INSERT INTO circle (name, code, created_by, created_at) VALUES (?, ?, ?, ?)",
                           (body.name.strip(), code, user_id, _now_iso()))
        conn.execute("INSERT INTO circle_member (user_id, circle_id, joined_at) VALUES (?, ?, ?)",
                     (user_id, cur.lastrowid, _now_iso()))
    return get_circle(user_id)


@router.post("/join")
def join_circle(body: JoinIn, user_id: str = Depends(current_user)) -> dict:
    code = body.code.strip().upper().replace(" ", "").replace("-", "")
    with db.db() as conn:
        if _membership(conn, user_id):
            raise HTTPException(409, "already_in_circle")
        c = conn.execute("SELECT id FROM circle WHERE code = ?", (code,)).fetchone()
        if not c:
            raise HTTPException(404, "code_not_found")
        n = conn.execute("SELECT COUNT(*) AS n FROM circle_member WHERE circle_id = ?", (c["id"],)).fetchone()["n"]
        if n >= MAX_MEMBERS:
            raise HTTPException(409, "circle_full")
        conn.execute("INSERT INTO circle_member (user_id, circle_id, joined_at) VALUES (?, ?, ?)",
                     (user_id, c["id"], _now_iso()))
    return get_circle(user_id)


@router.post("/leave")
def leave_circle(user_id: str = Depends(current_user)) -> dict:
    with db.db() as conn:
        conn.execute("DELETE FROM circle_member WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM circle_cheer WHERE from_user = ? OR to_user = ?", (user_id, user_id))
        conn.execute("DELETE FROM circle WHERE id NOT IN (SELECT circle_id FROM circle_member)")
    return {"circle": None}


@router.patch("/me")
def set_sharing(body: ShareIn, user_id: str = Depends(current_user)) -> dict:
    with db.db() as conn:
        cur = conn.execute("UPDATE circle_member SET share_meals = ? WHERE user_id = ?",
                           (int(body.share_meals), user_id))
    if cur.rowcount == 0:
        raise HTTPException(404, "not_in_circle")
    return get_circle(user_id)


@router.post("/cheer")
def cheer(body: CheerIn, user_id: str = Depends(current_user)) -> dict:
    with db.db() as conn:
        me = _membership(conn, user_id)
        if not me:
            raise HTTPException(404, "not_in_circle")
        target = None
        for r in conn.execute("SELECT user_id FROM circle_member WHERE circle_id = ?", (me["circle_id"],)):
            if _public_id(r["user_id"], me["code"]) == body.member:
                target = r["user_id"]
        if target is None:
            raise HTTPException(404, "member_not_found")
        if target == user_id:
            raise HTTPException(400, "cannot_cheer_self")
        conn.execute(
            "INSERT INTO circle_cheer (from_user, to_user, cheer_date, emoji, created_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(from_user, to_user, cheer_date) DO UPDATE SET emoji = excluded.emoji",
            (user_id, target, api._local_today(user_id).isoformat(), body.emoji, _now_iso()))
    return get_circle(user_id)


def cheers_for(user_id: str) -> list[dict]:
    """Cheers this user received today (shown on Today)."""
    today = api._local_today(user_id).isoformat()
    with db.db() as conn:
        rows = conn.execute("SELECT from_user, emoji FROM circle_cheer WHERE to_user = ? AND cheer_date = ? "
                            "ORDER BY created_at", (user_id, today)).fetchall()
    return [{"emoji": r["emoji"], "from": api._prefs(r["from_user"])["display_name"] or "Member"} for r in rows]
