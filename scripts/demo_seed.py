"""Fill a running Gindee server with a demo family circle (for a live demo).

Creates three demo members with a few days of meals, so the Circle page shows
different streaks and buddy moods, then prints the invite code. Open the web
app, go to Circle -> Join a circle, and enter the code.

    .venv/bin/python scripts/demo_seed.py                 # server on :8000
    .venv/bin/python scripts/demo_seed.py --url http://localhost:8001

Demo members are ordinary users with random device ids; delete them by
deleting the database file, or leave them (they only affect this circle).
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

TABLE = json.loads((Path(__file__).resolve().parents[1] / "data" / "thai_foods.json").read_text("utf-8"))["dishes"]


def dish(name_en: str, grams: int) -> dict:
    e = next(d for d in TABLE if d["dish_en"] == name_en)
    f = grams / 100
    per = e["per_100g"]
    return {"name_en": e["dish_en"], "name_th": e["dish_th"], "grams": grams, "source": "thai_table",
            "kcal": round(per["kcal"] * f, 1), "protein_g": round(per["protein_g"] * f, 1),
            "carbs_g": round(per["carbs_g"] * f, 1), "fat_g": round(per["fat_g"] * f, 1)}


# name, profile, streak days (before today), today's meals (dish, grams, slot), active minutes today
MEMBERS = [
    {"name": "Mum", "profile": {"sex": "female", "age": 52, "height_cm": 158, "weight_kg": 60, "activity_level": "light", "goal": "maintain"},
     "streak": 12, "today": [("Tom Yum Goong", 300, "breakfast"), ("Khao Man Gai (chicken rice)", 250, "lunch")],
     "exercise_min": 35},
    {"name": "Dad", "profile": {"sex": "male", "age": 55, "height_cm": 170, "weight_kg": 82, "activity_level": "sedentary", "goal": "lose"},
     "streak": 5, "today": [("Khao Kha Moo (stewed pork leg rice)", 450, "lunch"), ("Moo Yang (grilled pork)", 350, "dinner"),
               ("Mango sticky rice", 400, "snack")],
     "exercise_min": 0},
    {"name": "Nong", "profile": {"sex": "female", "age": 19, "height_cm": 160, "weight_kg": 50, "activity_level": "moderate", "goal": "maintain"},
     "streak": 2, "today": [], "exercise_min": 0},
]
PAST_MEALS = ["Pad Thai with shrimp", "Green curry with chicken", "Som Tum (green papaya salad)", "Khao Man Gai (chicken rice)"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Seed a demo family circle into a running Gindee server.")
    ap.add_argument("--url", default="http://localhost:8000", help="Gindee base URL (default http://localhost:8000)")
    ap.add_argument("--name", default="Family", help="circle name (default Family)")
    args = ap.parse_args(argv)

    now = datetime.now(timezone.utc)
    with httpx.Client(base_url=args.url.rstrip("/") + "/api", timeout=15) as c:
        try:
            c.get("/foods?limit=1", headers={"X-Gindee-User": str(uuid.uuid4())})
        except httpx.HTTPError:
            print(f"✗ No Gindee server at {args.url}. Start it first.")
            return 1
        ids = []
        for m in MEMBERS:
            h = {"X-Gindee-User": str(uuid.uuid4())}
            ids.append(h)
            c.put("/me", headers=h, json={"display_name": m["name"], **m["profile"]}).raise_for_status()
            for k in range(m["streak"], 0, -1):  # one lunch per past day builds the streak
                c.post("/log", headers=h, json={"slot": "lunch", "eaten_at": (now - timedelta(days=k)).isoformat(),
                                                 "items": [dish(PAST_MEALS[k % len(PAST_MEALS)], 300)]}).raise_for_status()
            # Today's items go in minutes ago, so they land on "today" whatever the hour.
            for i, (name, grams, slot) in enumerate(m["today"]):
                c.post("/log", headers=h, json={"slot": slot, "eaten_at": (now - timedelta(minutes=20 - 5 * i)).isoformat(),
                                                 "items": [dish(name, grams)]}).raise_for_status()
            if m["exercise_min"]:
                c.post("/exercise", headers=h, json={"activity_type": "walk", "intensity": "moderate",
                                                      "duration_min": m["exercise_min"],
                                                      "started_at": (now - timedelta(minutes=2)).isoformat()}).raise_for_status()
        circle = c.post("/circle", headers=ids[0], json={"name": args.name}).json()
        code = circle["circle"]["code"]
        for h in ids[1:]:
            c.post("/circle/join", headers=h, json={"code": code}).raise_for_status()
        members = c.get("/circle", headers=ids[0]).json()["members"]
        by_name = {m["name"]: m["id"] for m in members}
        c.post("/circle/cheer", headers=ids[0], json={"member": by_name["Dad"], "emoji": "💪"})
        c.post("/circle/cheer", headers=ids[1], json={"member": by_name["Mum"], "emoji": "🔥"})
        c.post("/circle/cheer", headers=ids[2], json={"member": by_name["Mum"], "emoji": "❤️"})

    print(f"✓ Demo circle \"{args.name}\": Mum (13-day streak, happy), Dad (6, stuffed), Nong (2, no meals yet).")
    print(f"  Invite code: {code}")
    print("  In the app: Circle -> Join a circle -> enter the code.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
