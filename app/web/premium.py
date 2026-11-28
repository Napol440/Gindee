"""Gindee Premium: deep reports, AI micronutrient estimates and nutrient nudges.

Upgrading is a demo switch for now (no payment provider is connected): the
"activate" endpoint just records premium_since. Swap it for a real checkout
(e.g. Omise/Stripe webhook) before charging anyone.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app import db, llm
from app.config import settings
from app.features import food_log
from app.web import api
from app.web.api import current_user

router = APIRouter(prefix="/api")

PRICE_THB = 79  # shown on the paywall; demo only

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def is_premium(user_id: str) -> bool:
    return api._prefs(user_id)["premium"]


def require_premium(user_id: str = Depends(current_user)) -> str:
    if not is_premium(user_id):
        raise HTTPException(402, "premium_required")
    return user_id


# ---------------------------------------------------------------------------
# Status / demo upgrade
# ---------------------------------------------------------------------------

@router.get("/premium")
def premium_status(user_id: str = Depends(current_user)) -> dict:
    with db.db() as conn:
        row = conn.execute("SELECT premium_since FROM user_prefs WHERE user_id = ?", (user_id,)).fetchone()
    since = row["premium_since"] if row else None
    return {"premium": bool(since), "since": since, "price_thb": PRICE_THB, "demo": True}


class ActivateIn(BaseModel):
    plan: Literal["monthly", "yearly"] = "monthly"


@router.post("/premium/activate")
def activate(body: ActivateIn, user_id: str = Depends(current_user)) -> dict:
    api._save_prefs(user_id)  # ensure the prefs row exists
    with db.db() as conn:
        conn.execute("UPDATE user_prefs SET premium_since = COALESCE(premium_since, ?) WHERE user_id = ?",
                     (datetime.now(timezone.utc).isoformat(timespec="seconds"), user_id))
    return premium_status(user_id)


@router.post("/premium/cancel")
def cancel(user_id: str = Depends(current_user)) -> dict:
    with db.db() as conn:
        conn.execute("UPDATE user_prefs SET premium_since = NULL, protein_goal_g = NULL, "
                     "buddy_style = CASE WHEN buddy_style IN ('gold', 'sakura') THEN 'classic' ELSE buddy_style END "
                     "WHERE user_id = ?", (user_id,))
    return premium_status(user_id)


# ---------------------------------------------------------------------------
# Deep report
# ---------------------------------------------------------------------------

def _period(user_id: str, days: int):
    tz_name = api._tz_name(user_id)
    end = api._local_today(user_id)
    start = end - timedelta(days=days - 1)
    per_day = []
    for i in range(days):
        d = start + timedelta(days=i)
        per_day.append((d, api._day_entries(user_id, d, tz_name)))
    return start, end, per_day


@router.get("/report")
def report(days: int = Query(default=7, ge=7, le=30), user_id: str = Depends(require_premium)) -> dict:
    prefs = api._prefs(user_id)
    targets = api._targets_payload(food_log._get_profile(user_id), prefs)
    start, end, per_day = _period(user_id, days)

    rows, meals = [], []
    for d, entries in per_day:
        t = api._totals(entries)
        from app.web import scoring
        rows.append({"date": d.isoformat(), "weekday": WEEKDAYS[d.weekday()], "meals": len(entries),
                     "kcal": round(t["kcal"]), "protein_g": round(t["protein_g"]), "carbs_g": round(t["carbs_g"]),
                     "fat_g": round(t["fat_g"]),
                     "score": scoring.day_score(entries, targets["kcal"]) if entries else None})
        meals += [{**e, "date": d.isoformat()} for e in entries]
    logged = [r for r in rows if r["meals"]]
    n = len(logged) or 1

    def avg(k):
        return round(sum(r[k] for r in logged) / n) if logged else None

    energy = sum(r["protein_g"] * 4 + r["carbs_g"] * 4 + r["fat_g"] * 9 for r in logged) or 1
    split = {k: round(sum(r[g] * f for r in logged) / energy * 100)
             for k, g, f in (("protein", "protein_g", 4), ("carbs", "carbs_g", 4), ("fat", "fat_g", 9))}
    weekday = []
    for wd in WEEKDAYS:
        ds = [r for r in logged if r["weekday"] == wd]
        weekday.append({"weekday": wd, "kcal": round(sum(r["kcal"] for r in ds) / len(ds)) if ds else None})
    counts = Counter(m["name_en"] for m in meals)
    scored = [m for m in meals if m.get("score") is not None]
    in_range = [r for r in logged if 0.85 * targets["kcal"] <= r["kcal"] <= 1.1 * targets["kcal"]]
    protein_met = [r for r in logged if r["protein_g"] >= 0.9 * targets["protein_g"]]

    # Plain-language findings, only when the data supports them.
    findings = []
    wk = [r["kcal"] for r in logged if r["weekday"] in ("Sat", "Sun")]
    wd = [r["kcal"] for r in logged if r["weekday"] not in ("Sat", "Sun")]
    if wk and wd:
        diff = round(sum(wk) / len(wk) - sum(wd) / len(wd))
        if abs(diff) >= 150:
            findings.append({"key": "weekend_more" if diff > 0 else "weekend_less", "n": abs(diff)})
    if logged:
        findings.append({"key": "protein_days", "a": len(protein_met), "b": len(logged)})
        findings.append({"key": "target_days", "a": len(in_range), "b": len(logged)})
    if split["fat"] > 35:
        findings.append({"key": "fat_high", "n": split["fat"]})
    if counts:
        top, c = counts.most_common(1)[0]
        if c >= 2:
            findings.append({"key": "top_dish", "name": top, "n": c})

    return {
        "start": start.isoformat(), "end": end.isoformat(), "days": rows, "targets": targets,
        "days_logged": len(logged), "avg": {k: avg(k) for k in ("kcal", "protein_g", "carbs_g", "fat_g")},
        "avg_score": round(sum(r["score"] for r in logged if r["score"] is not None) / n) if logged else None,
        "split": split, "weekday": weekday,
        "top_dishes": [{"name": k, "count": v} for k, v in counts.most_common(5)],
        "best_meals": [{"name": m["name_en"], "score": m["score"], "date": m["date"]}
                       for m in sorted(scored, key=lambda m: -m["score"])[:3]],
        "toughest_meals": [{"name": m["name_en"], "score": m["score"], "date": m["date"]}
                           for m in sorted(scored, key=lambda m: m["score"])[:3]],
        "findings": findings,
    }


# ---------------------------------------------------------------------------
# AI micronutrient estimate
# ---------------------------------------------------------------------------

# General adult reference values (per day). "limit" = stay under, "target" = aim to reach.
REFS = {  # id: (unit, kind, female, male)
    "sodium_mg": ("mg", "limit", 2000, 2000),       # WHO
    "sugar_g": ("g", "limit", 50, 50),              # WHO: <10% of energy
    "fibre_g": ("g", "target", 25, 30),
    "iron_mg": ("mg", "target", 18, 8),
    "magnesium_mg": ("mg", "target", 320, 420),
    "calcium_mg": ("mg", "target", 1000, 1000),
    "potassium_mg": ("mg", "target", 2600, 3400),
    "vitamin_c_mg": ("mg", "target", 75, 90),
    "vitamin_a_ug": ("µg", "target", 700, 900),
}

MICRO_PROMPT = """You are a nutrition analyst for Thai food. You get the meals a person logged over a period (dish, grams, times eaten).
Estimate the AVERAGE DAILY intake over the logged days for: sodium_mg, sugar_g, fibre_g, iron_mg, magnesium_mg, calcium_mg, potassium_mg, vitamin_c_mg, vitamin_a_ug.
Use typical Thai recipes (fish sauce, soy sauce, coconut milk, palm sugar) when estimating. Be realistic; use null if you truly cannot estimate.
For each nutrient also name up to 2 dishes from the list that contribute most.
Never diagnose or give medical advice.

Return ONLY valid JSON with no markdown fences, exactly this shape:
{"nutrients": {"sodium_mg": {"value": 0, "sources": ["..."]}, "...": {"value": 0, "sources": []}},
 "note": "one short sentence on the biggest pattern"}"""


class MicrosIn(BaseModel):
    days: int = 7


@router.post("/report/micros")
def micros(body: MicrosIn, user_id: str = Depends(require_premium)) -> dict:
    from app import demo
    if not demo.ai_available():
        raise HTTPException(503, "ai_unavailable")
    days = max(7, min(30, body.days))
    start, end, per_day = _period(user_id, days)
    logged_days = sum(1 for _, e in per_day if e)
    if not logged_days:
        raise HTTPException(409, "no_meals")
    dishes: dict[str, dict] = {}
    for _, entries in per_day:
        for e in entries:
            k = e["name_en"]
            x = dishes.setdefault(k, {"times": 0, "grams": 0})
            x["times"] += 1
            x["grams"] += e.get("grams") or 0
    lines = [f"- {k}: eaten {v['times']}x, ~{round(v['grams'] / v['times']) if v['grams'] else '?'} g each"
             for k, v in sorted(dishes.items(), key=lambda kv: -kv[1]["times"])[:40]]
    key = f"openai-micros:{demo.ai_mode()}:{start}..{end}:" + hashlib.sha256("\n".join(lines).encode()).hexdigest()[:16]
    with db.db() as conn:
        row = conn.execute("SELECT payload FROM nutrient_report WHERE user_id = ? AND period_key = ?",
                           (user_id, key)).fetchone()
    if row:
        return json.loads(row["payload"])

    raw = llm.call_text_json(MICRO_PROMPT, f"Logged days: {logged_days}\nMeals:\n" + "\n".join(lines))
    if not isinstance(raw, dict) or not isinstance(raw.get("nutrients"), dict):
        raise HTTPException(502, "micros_failed")
    profile = food_log._get_profile(user_id) or {}
    male = profile.get("sex") == "male"
    out = []
    for nid, (unit, kind, f_ref, m_ref) in REFS.items():
        item = raw["nutrients"].get(nid) or {}
        try:
            val = float(item.get("value")) if item.get("value") is not None else None
        except (TypeError, ValueError):
            val = None
        if val is not None and not (0 <= val <= 100000):
            val = None
        ref = m_ref if male else f_ref
        pct = round(val / ref * 100) if val is not None else None
        status = None
        if pct is not None:
            status = ("high" if pct > 100 else "ok") if kind == "limit" else ("low" if pct < 70 else "ok")
        sources = [str(s)[:60] for s in (item.get("sources") or []) if s][:2]
        out.append({"id": nid, "value": round(val, 1) if val is not None else None, "unit": unit, "kind": kind,
                    "ref": ref, "pct": pct, "status": status, "sources": sources})
    result = {"start": start.isoformat(), "end": end.isoformat(), "logged_days": logged_days,
              "nutrients": out, "note": str(raw.get("note") or "")[:240]}
    with db.db() as conn:
        conn.execute("INSERT OR REPLACE INTO nutrient_report (user_id, period_key, payload, created_at) "
                     "VALUES (?, ?, ?, ?)", (user_id, key, json.dumps(result, ensure_ascii=False),
                                             datetime.now(timezone.utc).isoformat(timespec="seconds")))
    return result
