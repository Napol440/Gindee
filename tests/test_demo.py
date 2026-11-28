"""Demo mode: stand-in AI for every feature and the one-tap demo data loader."""

import io
import uuid
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import config, db
from app.main import app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config.settings, "db_path", str(tmp_path / "demo.db"))
    monkeypatch.setattr(config.settings, "openai_api_key", "")
    monkeypatch.setattr(config.settings, "demo_mode", True)
    db.init_db()
    with TestClient(app) as c:
        c.post("/api/auth/register", json={
            "username": "demo-test-user",
            "password": "DemoTestPassword9",
            "device_id": str(uuid.uuid4()),
        }).raise_for_status()
        yield c


def H():
    # The TestClient fixture registers a web account; its session cookie
    # authenticates requests, and client-supplied user IDs are intentionally ignored.
    return {}


def jpeg():
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), (180, 120, 60)).save(buf, "JPEG")
    return buf.getvalue()


def test_off_by_default(client, monkeypatch):
    monkeypatch.setattr(config.settings, "demo_mode", False)
    h = H()
    assert client.get("/api/demo").json() == {"demo": False, "ai": "off"}
    assert client.post("/api/demo/load", headers=h).status_code == 404
    assert client.post("/api/estimate", json={"text": "pad thai"}, headers=h).status_code == 503


def test_real_key_wins_over_demo(client, monkeypatch):
    monkeypatch.setattr(config.settings, "openai_api_key", "real-key")
    assert client.get("/api/demo").json()["ai"] == "real"


def test_stand_in_ai_covers_every_feature(client):
    h = H()
    client.put("/api/me", headers=h, json={"display_name": "A", "sex": "female", "age": 30, "height_cm": 160,
                                           "weight_kg": 60, "activity_level": "light", "goal": "lose"})
    me = client.get("/api/me", headers=h).json()
    assert me["scan_available"] is True and me["ai"] == "demo" and me["demo"] is True

    # Typed meal: matched to real dishes in the Thai table.
    est = client.post("/api/estimate", json={"text": "ส้มตำ กับ khao man gai and Thai iced tea"}, headers=h).json()
    names = [i["name_en"] for i in est["items"]]
    assert names == ["Som Tum (green papaya salad)", "Khao Man Gai (chicken rice)", "Thai iced tea"]
    assert all(i["source"] == "thai_table" for i in est["items"])
    assert client.post("/api/estimate", json={"text": "hello there"}, headers=h).json()["is_food"] is False

    # Photo: a sample plate, clearly labelled as demo.
    scan = client.post("/api/scan", headers=h, files={"file": ("m.jpg", jpeg(), "image/jpeg")}).json()
    assert scan["is_food"] and scan["items"] and "Demo mode" in scan["notes"]

    # Tips: rule-based swaps in the user's language.
    tips = client.post("/api/coach", headers=h, json={"lang": "en", "items": [
        {"name_en": "Pad Kra Pao with minced pork and fried egg", "grams": 350, "kcal": 600},
        {"name_en": "Thai iced tea", "grams": 250, "kcal": 150}]}).json()
    assert [s["alternative"] for s in tips["swaps"]][:2] == ["Boiled egg", "Unsweetened iced tea"]
    assert tips["sodium_mg"] > 0 and tips["kcal_after_swaps"] < tips["meal_kcal"]
    th = client.post("/api/coach", headers=h, json={"lang": "th", "items": [{"name_en": "Green curry", "kcal": 400}]}).json()
    assert th["swaps"][0]["alternative"] == "แกงจืด"


def test_load_demo_fills_every_screen(client):
    h = H()
    me = client.post("/api/demo/load", headers=h).json()
    assert me["onboarded"] and me["prefs"]["display_name"] == "Ploy" and me["prefs"]["premium"] is True

    day = client.get("/api/day", headers=h).json()
    assert len(day["entries"]) == 2 and day["exercise"]["minutes"] == 30 and day["plan"]
    assert day["streak"] >= 14 and day["gaps"] is not None and day["cheers"] == [{"emoji": "🔥", "from": "Mum"}]
    hist = client.get("/api/history?days=30", headers=h).json()
    assert hist["days_logged"] == 15
    assert len(client.get("/api/weights", headers=h).json()["items"]) >= 7
    weights = client.get("/api/weights", headers=h).json()["items"]
    assert weights[-1]["weight_kg"] == me["profile"]["weight_kg"]
    workouts = client.get("/api/exercise?days=30", headers=h).json()["recent"]
    assert len(workouts) >= 8
    two_days_ago = date.fromisoformat(day["date"]) - timedelta(days=2)
    assert len(client.get("/api/day", headers=h, params={"date": two_days_ago.isoformat()}).json()["entries"]) > 2
    intake = client.get("/api/intake", headers=h).json()
    assert intake["water_cups"] == 6 and intake["water_ml"] == 1440
    assert intake["msg_mg"] == 180 and len(intake["supplements"]) == 1
    circle = client.get("/api/circle", headers=h).json()
    assert circle["circle"]["name"] == "Family" and len(circle["members"]) == 4
    report = client.get("/api/report?days=30", headers=h).json()
    assert report["days_logged"] == 15 and report["findings"]
    micros = client.post("/api/report/micros", json={"days": 7}, headers=h).json()
    assert all(n["value"] is not None for n in micros["nutrients"]) and "Demo mode" in micros["note"]

    # Loading again replaces the data instead of doubling it.
    client.post("/api/demo/load", headers=h)
    assert len(client.get("/api/day", headers=h).json()["entries"]) == 2
    assert len(client.get("/api/intake", headers=h).json()["supplements"]) == 1
