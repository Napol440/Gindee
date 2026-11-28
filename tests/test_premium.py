"""Premium: paywall, deep report and AI micronutrient estimate."""

import json
import uuid

import pytest
from fastapi.testclient import TestClient

from app import config, db, llm
from app.main import app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config.settings, "db_path", str(tmp_path / "gp.db"))
    db.init_db()
    with TestClient(app) as c:
        yield c


def user(c, **profile):
    h = {"X-Gindee-User": str(uuid.uuid4())}
    body = {"display_name": "Nan", "sex": "female", "age": 30, "height_cm": 160, "weight_kg": 58,
            "activity_level": "light", "goal": "maintain", **profile}
    assert c.put("/api/me", json=body, headers=h).status_code == 200
    return h


def log(c, h, name="Pad Thai", slot="lunch", kcal=500, p=30, carbs=55, fat=14):
    assert c.post("/api/log", headers=h, json={"slot": slot, "items": [
        {"name_en": name, "kcal": kcal, "protein_g": p, "carbs_g": carbs, "fat_g": fat}]}).status_code == 200


# ---------------------------------------------------------------------------
# Premium
# ---------------------------------------------------------------------------

def test_paywall_and_report(client):
    h = user(client)
    assert client.get("/api/premium", headers=h).json() == {"premium": False, "since": None, "price_thb": 79, "demo": True}
    assert client.get("/api/report", headers=h).status_code == 402
    assert client.post("/api/report/micros", json={"days": 7}, headers=h).status_code == 402

    client.post("/api/premium/activate", json={"plan": "monthly"}, headers=h)
    assert client.get("/api/me", headers=h).json()["prefs"]["premium"] is True
    r = client.get("/api/report", headers=h).json()
    assert r["days_logged"] == 0 and len(r["days"]) == 7

    log(client, h, "Pad Thai")
    log(client, h, "Pad Thai", "dinner")
    r = client.get("/api/report?days=30", headers=h).json()
    assert len(r["days"]) == 30 and r["days_logged"] == 1 and r["avg"]["kcal"] == 1000
    assert r["top_dishes"] == [{"name": "Pad Thai", "count": 2}]
    keys = [f["key"] for f in r["findings"]]
    assert "protein_days" in keys and "top_dish" in keys
    assert sum(r["split"].values()) in (99, 100, 101)


def test_micronutrients_estimate_is_validated_and_cached(client, monkeypatch):
    h = user(client, sex="male")
    client.post("/api/premium/activate", json={}, headers=h)
    monkeypatch.setattr(config.settings, "openrouter_api_key", "")
    assert client.post("/api/report/micros", json={"days": 7}, headers=h).status_code == 503
    monkeypatch.setattr(config.settings, "openrouter_api_key", "test-key")
    assert client.post("/api/report/micros", json={"days": 7}, headers=h).status_code == 409  # nothing logged

    calls = []

    def fake(system_prompt, user_text, image_bytes=None, image_mime="image/jpeg", timeout=0, **kw):
        calls.append(user_text)
        return json.dumps({"nutrients": {
            "sodium_mg": {"value": 3100, "sources": ["Pad Thai", "fish sauce"]},
            "iron_mg": {"value": 5, "sources": []}, "fibre_g": {"value": "21"},
            "calcium_mg": {"value": -4}}, "note": "Sodium is high."})

    monkeypatch.setattr(llm, "call_vision_llm", fake)
    log(client, h, "Pad Thai")
    m = client.post("/api/report/micros", json={"days": 7}, headers=h).json()
    by = {n["id"]: n for n in m["nutrients"]}
    assert by["sodium_mg"]["status"] == "high" and by["sodium_mg"]["pct"] == 155
    assert by["iron_mg"]["ref"] == 8 and by["iron_mg"]["status"] == "low"  # male reference
    assert by["fibre_g"]["value"] == 21 and by["calcium_mg"]["value"] is None  # bad value dropped
    assert m["note"] == "Sodium is high." and "Pad Thai" in calls[0]
    client.post("/api/report/micros", json={"days": 7}, headers=h)
    assert len(calls) == 1  # same meals -> cached, no second AI call
