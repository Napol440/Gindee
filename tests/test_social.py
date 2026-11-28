"""Hackathon features: buddy mood, nutrient nudges, protein goal, friends & family circle."""

import uuid

import pytest
from fastapi.testclient import TestClient

from app import config, db
from app.main import app
from app.web import buddy, nudges


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config.settings, "db_path", str(tmp_path / "social.db"))
    db.init_db()
    with TestClient(app) as c:
        yield c


def user(c, name="Nan", **profile):
    h = {"X-Gindee-User": str(uuid.uuid4())}
    body = {"display_name": name, "sex": "female", "age": 30, "height_cm": 160, "weight_kg": 58,
            "activity_level": "light", "goal": "maintain", **profile}
    assert c.put("/api/me", json=body, headers=h).status_code == 200
    return h


def log(c, h, name="Pad Thai", kcal=500, p=20, carbs=60, fat=15):
    r = c.post("/api/log", headers=h, json={"slot": "lunch", "items": [
        {"name_en": name, "kcal": kcal, "protein_g": p, "carbs_g": carbs, "fat_g": fat}]})
    assert r.status_code == 200


# ---------------------------------------------------------------------------
# Buddy and nudges (pure functions)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("meals,score,kcal,hour,expected", [
    (0, None, 0, 8, "sleepy"), (0, None, 0, 13, "hungry"), (2, 80, 900, 13, "happy"),
    (2, 55, 900, 13, "okay"), (2, 20, 900, 13, "sluggish"), (3, 60, 2400, 20, "stuffed"),
])
def test_buddy_mood(meals, score, kcal, hour, expected):
    assert buddy.mood(meals, score, kcal, 2000, hour) == expected


def test_nudges_wait_for_the_day_and_flag_protein():
    targets = {"protein_g": 100, "fat_g": 60, "carbs_g": 250}
    # 08:00 with 10 g protein: only a quarter of the day expected, no nudge yet.
    assert nudges.gaps({"protein_g": 10, "fat_g": 10, "carbs_g": 50}, targets, 8, []) == []
    g = nudges.gaps({"protein_g": 30, "fat_g": 80, "carbs_g": 100}, targets, 18, [])
    assert [x["nutrient"] for x in g] == ["protein", "fat"]
    assert g[0]["need"] == 70 and len(g[0]["ideas"]) == 3


def test_protein_ideas_respect_diet():
    halal = nudges.protein_ideas(["halal"], n=40)
    assert halal and not any("moo" in i["name_en"].lower() or "pork" in i["name_en"].lower() for i in halal)
    veg = nudges.protein_ideas(["vegetarian"], n=40)
    assert not any(w in i["name_en"].lower() for i in veg for w in ("chicken", "pork", "shrimp", "moo", "gai"))


# ---------------------------------------------------------------------------
# Protein goal and /api/day additions
# ---------------------------------------------------------------------------

def test_protein_goal_and_day_payload(client):
    h = user(client)
    default = client.get("/api/me", headers=h).json()["targets"]["protein_g"]
    # Free users: no custom goal and nudges are locked.
    assert client.patch("/api/prefs", json={"protein_goal_g": 120}, headers=h).status_code == 402
    log(client, h, p=5)
    free_day = client.get("/api/day", headers=h).json()
    assert free_day["gaps"] is None and free_day["gaps_locked"] is True
    assert client.post("/api/premium/activate", json={}, headers=h).json()["premium"] is True
    me = client.patch("/api/prefs", json={"protein_goal_g": 120}, headers=h).json()
    assert me["targets"]["protein_g"] == 120 and me["targets"]["protein_custom"] is True
    assert client.patch("/api/prefs", json={"protein_goal_g": 10}, headers=h).status_code == 422
    day = client.get("/api/day", headers=h).json()
    assert day["targets"]["protein_g"] == 120
    assert day["buddy"]["mood"] in buddy.MOODS and isinstance(day["gaps"], list) and day["cheers"] == []
    me = client.patch("/api/prefs", json={"protein_goal_g": 0}, headers=h).json()
    assert me["targets"]["protein_g"] == default and me["targets"]["protein_custom"] is False
    past = client.get("/api/day?date=2020-01-01", headers=h).json()
    assert "buddy" not in past


# ---------------------------------------------------------------------------
# Circle
# ---------------------------------------------------------------------------

def test_circle_flow_and_privacy(client):
    mum, dad, stranger = user(client, "Mum"), user(client, "Dad"), user(client, "Stranger")
    assert client.get("/api/circle", headers=mum).json() == {"circle": None}
    c = client.post("/api/circle", json={"name": "Family"}, headers=mum).json()
    code = c["circle"]["code"]
    assert len(code) == 6 and c["circle"]["is_owner"]
    assert client.post("/api/circle", json={"name": "Again"}, headers=mum).status_code == 409
    assert client.post("/api/circle/join", json={"code": "NOPE99"}, headers=dad).status_code == 404
    r = client.post("/api/circle/join", json={"code": code.lower()[:3] + "-" + code.lower()[3:]}, headers=dad)
    assert r.status_code == 200 and len(r.json()["members"]) == 2

    log(client, dad, name="Khao Man Gai", kcal=600)
    view = client.get("/api/circle", headers=mum).json()
    dad_card = next(m for m in view["members"] if m["name"] == "Dad")
    assert dad_card["meals"][0]["name_en"] == "Khao Man Gai" and dad_card["meals_logged"] == 1
    assert "kcal" not in dad_card and "user_id" not in dad_card  # calories and device ids never shared
    assert dad["X-Gindee-User"] not in str(view)

    # Cheers: one per pair per day (latest emoji wins), not to yourself, not from outside.
    assert client.post("/api/circle/cheer", json={"member": dad_card["id"], "emoji": "👏"}, headers=mum).status_code == 200
    assert client.post("/api/circle/cheer", json={"member": dad_card["id"], "emoji": "🔥"}, headers=mum).status_code == 200
    me_card = next(m for m in view["members"] if m["is_me"])
    assert client.post("/api/circle/cheer", json={"member": me_card["id"], "emoji": "👏"}, headers=mum).status_code == 400
    assert client.post("/api/circle/cheer", json={"member": dad_card["id"], "emoji": "👏"}, headers=stranger).status_code == 404
    assert client.get("/api/day", headers=dad).json()["cheers"] == [{"emoji": "🔥", "from": "Mum"}]

    # Dad hides meal names.
    client.patch("/api/circle/me", json={"share_meals": False}, headers=dad)
    dad_card = next(m for m in client.get("/api/circle", headers=mum).json()["members"] if m["name"] == "Dad")
    assert dad_card["meals"] is None

    # Leaving, then deleting all data, cleans up; an empty circle disappears.
    assert client.post("/api/circle/leave", headers=dad).json() == {"circle": None}
    assert client.delete("/api/me", headers=mum).status_code == 200
    with db.db() as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM circle").fetchone()["n"] == 0
        assert conn.execute("SELECT COUNT(*) AS n FROM circle_cheer").fetchone()["n"] == 0
