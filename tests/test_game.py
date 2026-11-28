"""Gamification: XP, levels, daily quests, badges and buddy looks."""

import uuid
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import config, db
from app.main import app
from app.web import game


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config.settings, "db_path", str(tmp_path / "game.db"))
    db.init_db()
    with TestClient(app) as c:
        yield c


def user(c):
    h = {"X-Gindee-User": str(uuid.uuid4())}
    assert c.put("/api/me", headers=h, json={"display_name": "Nan", "sex": "female", "age": 30, "height_cm": 160,
                                             "weight_kg": 58, "activity_level": "light", "goal": "maintain"}).status_code == 200
    return h


def log(c, h, name, slot="lunch", kcal=500, p=30, carbs=55, fat=14):
    assert c.post("/api/log", headers=h, json={"slot": slot, "items": [
        {"name_en": name, "kcal": kcal, "protein_g": p, "carbs_g": carbs, "fat_g": fat}]}).status_code == 200


def test_levels_and_daily_quests():
    assert [game.level_for(x) for x in (0, 49, 50, 199, 200, 450)] == [1, 1, 2, 2, 3, 4]
    assert game.xp_for_level(3) == 200
    q = game.quests_for(date(2026, 11, 25))
    assert len(q) == 3 == len(set(q)) and set(q) <= set(game.QUESTS)
    assert q == game.quests_for(date(2026, 11, 25))  # same quests for everyone that day


def test_xp_quests_badges_and_looks(client, monkeypatch):
    monkeypatch.setattr(game, "quests_for", lambda d: ["breakfast", "three_meals", "move"])
    h = user(client)
    g = client.get("/api/game", headers=h).json()
    # Signing up records your weight, which counts as today's weigh-in (+5 XP).
    assert g["xp"] == game.XP_WEIGH and g["level"] == 1 and [q["done"] for q in g["quests"]] == [False] * 3

    log(client, h, "Khao Man Gai", "breakfast")
    log(client, h, "Tom Yum Goong", "lunch", kcal=300, p=25, carbs=20, fat=8)
    g = client.get("/api/game", headers=h).json()
    assert {q["id"]: q["done"] for q in g["quests"]} == {"breakfast": True, "three_meals": False, "move": False}
    assert g["xp"] >= 50
    badges = {b["id"]: b for b in g["badges"]}
    assert badges["first_meal"]["earned"] and badges["explorer_10"]["progress"] == 2
    assert client.get("/api/day", headers=h).json()["game"]["level"] == g["level"]

    styles = {s["id"]: s for s in g["styles"]}
    assert styles["classic"]["unlocked"] and not styles["gold"]["unlocked"]
    assert client.put("/api/game/style", json={"style": "gold"}, headers=h).status_code == 403
    # Premium unlocks the exclusive looks; cancelling takes them off again.
    client.post("/api/premium/activate", json={}, headers=h)
    assert client.put("/api/game/style", json={"style": "gold"}, headers=h).json()["style"] == "gold"
    assert client.get("/api/day", headers=h).json()["game"]["style"] == "gold"
    client.post("/api/premium/cancel", headers=h)
    assert client.get("/api/game", headers=h).json()["style"] == "classic"
