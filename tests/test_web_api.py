"""Gindee web API: profile safety rules, food log, weights, exercise, isolation."""

import os
import uuid

import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app
from app.web import scoring


@pytest.fixture()
def client():
    if os.path.exists("data/test_e2e.db"):
        os.remove("data/test_e2e.db")
    db.init_db()
    with TestClient(app) as c:
        yield c


def H():
    return {"X-Gindee-User": str(uuid.uuid4())}


PROFILE = {"display_name": "Nan", "sex": "female", "age": 29, "height_cm": 165,
           "weight_kg": 66.4, "activity_level": "light", "goal": "lose"}


def test_requires_user_header(client):
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me", headers={"X-Gindee-User": "short"}).status_code == 401


def test_onboarding_target_respects_safety_rules(client):
    h = H()
    assert client.get("/api/me", headers=h).json()["onboarded"] is False
    me = client.put("/api/me", json=PROFILE, headers=h).json()
    t = me["targets"]
    assert me["onboarded"] and t["kcal"] >= t["floor"]
    assert t["maintenance"] - t["kcal"] <= 500
    # Manual target below the floor is refused.
    r = client.put("/api/me", json={**PROFILE, "target_kcal": 900}, headers=h)
    assert r.status_code == 422
    # Onboarding seeds the weight history.
    assert len(client.get("/api/weights", headers=h).json()["items"]) == 1


def test_log_day_and_delete(client):
    h = H()
    client.put("/api/me", json=PROFILE, headers=h)
    r = client.post("/api/log", headers=h, json={"slot": "lunch", "items": [
        {"name_en": "Pad Thai", "name_th": "ผัดไทย", "grams": 300, "kcal": 525,
         "protein_g": 21, "carbs_g": 72, "fat_g": 16.5, "source": "thai_table"}]})
    assert r.status_code == 200
    day = client.get("/api/day", headers=h).json()
    assert day["totals"]["kcal"] == 525 and day["entries"][0]["slot"] == "lunch"
    assert day["score"] is not None and day["streak"] == 1
    hist = client.get("/api/history?days=7", headers=h).json()
    assert hist["days_logged"] == 1 and len(hist["days"]) == 7
    # Another user cannot delete it.
    eid = day["entries"][0]["id"]
    assert client.delete(f"/api/log/{eid}", headers=H()).status_code == 404
    assert client.delete(f"/api/log/{eid}", headers=h).status_code == 200


def test_food_search(client):
    items = client.get("/api/foods?q=pad thai", headers=H()).json()["items"]
    assert items and "Pad Thai" in items[0]["name_en"]


def test_exercise_log_estimate_and_budget(client):
    h = H()
    client.put("/api/me", json={**PROFILE, "nationality": "TH"}, headers=h)
    assert client.get("/api/me", headers=h).json()["prefs"]["nationality"] == "TH"
    base = client.get("/api/day", headers=h).json()["budget"]
    # 30 min moderate run at 66.4 kg: 9.8 MET x 66.4 x 0.5 h = 325 kcal.
    est = client.get("/api/exercise/estimate?activity_type=run&duration_min=30", headers=h).json()
    assert est["kcal"] == 325
    r = client.post("/api/exercise", headers=h, json={"activity_type": "run", "duration_min": 30, "distance_km": 5})
    assert r.status_code == 200
    day = client.get("/api/day", headers=h).json()
    assert day["exercise"]["kcal"] == 325 and day["exercise"]["earned"] == 162
    assert day["budget"] == base + 162
    # Watch-reported calories override the estimate.
    client.post("/api/exercise", headers=h, json={"activity_type": "walk", "duration_min": 20, "kcal": 90})
    ex = client.get("/api/exercise", headers=h).json()
    assert ex["today"]["kcal"] == 415 and ex["week_minutes"] == 50
    assert {c["id"] for c in ex["connections"]} == {"strava", "apple_health", "health_connect"}
    assert client.get("/api/history?days=7", headers=h).json()["days"][-1]["burned"] == 415
    # Owner-only delete.
    eid = ex["recent"][0]["id"]
    assert client.delete(f"/api/exercise/{eid}", headers=H()).status_code == 404
    assert client.delete(f"/api/exercise/{eid}", headers=h).status_code == 200
    assert client.post("/api/exercise", headers=h, json={"activity_type": "run", "duration_min": 0}).status_code == 422
    assert client.put("/api/me", json={**PROFILE, "nationality": "Thai"}, headers=h).status_code == 422


def test_synced_activity_is_idempotent(client):
    from datetime import datetime, timezone

    from app.web import exercise

    h = H()
    uid = "web:" + h["X-Gindee-User"]
    when = datetime.now(timezone.utc)
    for kcal in (300, 320):  # re-sync of the same Strava activity updates it
        exercise.save_activity(uid, activity_type="run", duration_min=30, started_at=when,
                               kcal=kcal, source="strava", external_id="12345")
    items = client.get("/api/exercise", headers=h).json()["recent"]
    assert len(items) == 1 and items[0]["kcal"] == 320 and items[0]["source"] == "strava"


def test_scan_unavailable_without_key(client, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "openai_api_key", "")
    r = client.post("/api/scan", headers=H(), files={"file": ("a.jpg", b"x", "image/jpeg")})
    assert r.status_code == 503


def _png_bytes():
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), (200, 120, 40)).save(buf, "PNG")
    return buf.getvalue()


def _fake_model(monkeypatch, reply):
    """Record the OpenAI Responses request and provide a sample response."""
    import base64
    import httpx

    from app import llm
    from app.config import settings
    monkeypatch.setattr(settings, "openai_api_key", "test-key")
    calls = []

    def fake(url, *, json, headers, timeout):
        assert url == "https://api.openai.com/v1/responses"
        assert headers["Authorization"] == "Bearer test-key"
        assert json["store"] is False
        assert json["text"]["format"]["type"] == "json_object"
        assert "json" in json["input"][0]["content"][0]["text"].lower()
        image = next(part for part in json["input"][0]["content"] if part["type"] == "input_image")
        mime, encoded = image["image_url"].removeprefix("data:").split(";base64,", 1)
        calls.append({"mime": mime, "bytes": len(base64.b64decode(encoded))})
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "status": "completed",
            "output": [{"type": "message", "content": [{"type": "output_text", "text": reply}]}],
        })

    monkeypatch.setattr(llm.httpx, "post", fake)
    return calls


def test_scan_meal_end_to_end(client, monkeypatch):
    reply = ('```json\n{"is_food": true, "confidence": "high", "notes": "1 plate", "items": ['
             '{"name_en": "Pad Thai with shrimp", "name_th": "ผัดไทยกุ้ง", "estimated_grams": 300,'
             ' "calories_kcal": 999, "protein_g": 1, "carbs_g": 1, "fat_g": 1},'
             '{"name_en": "Mystery dessert", "name_th": "", "estimated_grams": 80,'
             ' "calories_kcal": 210, "protein_g": 3, "carbs_g": 30, "fat_g": 9}]}\n```')
    calls = _fake_model(monkeypatch, reply)
    h = H()
    client.put("/api/me", json=PROFILE, headers=h)
    r = client.post("/api/scan", headers=h, files={"file": ("meal.png", _png_bytes(), "image/png")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["is_food"] is True and body["confidence"] == "high" and body["notes"] == "1 plate"
    assert calls and calls[0]["mime"] == "image/png" and calls[0]["bytes"] > 0
    pad, other = body["items"]
    # Known dish: nutrition comes from the Thai food table (175 kcal/100 g), not the model's 999.
    assert pad["source"] == "thai_table" and pad["grams"] == 300 and pad["kcal"] == 525
    assert 0 <= pad["score"] <= 100
    # Unknown dish: falls back to the model's estimate.
    assert other["source"] == "ai_estimate" and other["kcal"] == 210
    # The scanned plate can be logged and shows up today.
    log = client.post("/api/log", headers=h, json={"slot": "lunch", "items": [
        {k: pad[k] for k in ("name_en", "name_th", "grams", "kcal", "protein_g", "carbs_g", "fat_g", "source")}]})
    assert log.status_code == 200, log.text
    day = client.get("/api/day", headers=h).json()
    assert [e["name_en"] for e in day["entries"]] == ["Pad Thai with shrimp"]
    assert day["totals"]["kcal"] == 525


def test_scan_not_food(client, monkeypatch):
    _fake_model(monkeypatch, '{"is_food": false, "items": [], "confidence": "high", "notes": "a cat"}')
    r = client.post("/api/scan", headers=H(), files={"file": ("x.jpg", _png_bytes(), "image/jpeg")})
    assert r.status_code == 200 and r.json()["is_food"] is False and r.json()["items"] == []


def test_scan_model_failure_and_bad_input(client, monkeypatch):
    calls = _fake_model(monkeypatch, "sorry, I can't help with that")
    h = H()
    r = client.post("/api/scan", headers=h, files={"file": ("x.jpg", _png_bytes(), "image/jpeg")})
    assert r.status_code == 502 and len(calls) == 2  # one retry, then a clean error
    assert client.post("/api/scan", headers=h, files={"file": ("x.txt", b"hi", "text/plain")}).status_code == 415
    assert client.post("/api/scan", headers=h, files={"file": ("x.jpg", b"", "image/jpeg")}).status_code == 400


def test_delete_all(client):
    h = H()
    client.put("/api/me", json=PROFILE, headers=h)
    client.post("/api/weights", json={"weight_kg": 65}, headers=h)
    assert client.delete("/api/me", headers=h).status_code == 200
    assert client.get("/api/me", headers=h).json()["onboarded"] is False
    assert client.get("/api/weights", headers=h).json()["items"] == []


def test_scoring_bounds():
    assert scoring.meal_score(0, 0, 0, 0, 2000) == 70
    lean = scoring.meal_score(400, 40, 30, 10, 2000)
    greasy = scoring.meal_score(900, 15, 70, 60, 1500)
    assert 5 <= greasy < lean <= 98
    assert scoring.macro_targets(2000) == {"protein_g": 125, "carbs_g": 250, "fat_g": 56}


def test_meal_plan_generate_targets_and_log(client):
    h = H()
    assert client.get("/api/plan", headers=h).status_code == 409  # needs a profile
    client.put("/api/me", json=PROFILE, headers=h)
    plan = client.get("/api/plan", headers=h).json()
    dates = [d["date"] for d in plan["days"]]
    assert len(dates) == 7 and plan["summary"]["planned_days"] == 0
    assert client.post("/api/plan/generate", json={"dates": dates}, headers=h).json()["filled"] == 7
    plan = client.get("/api/plan", headers=h).json()
    for d in plan["days"]:
        assert d["items"] and abs(d["kcal"] - d["target"]) <= d["target"] * 0.05
        assert d["kcal"] >= plan["floor"]
    s = plan["summary"]
    assert s["planned_days"] == 7
    assert s["projected_kg"] == round(-s["total_deficit"] / 7700, 2)
    # Filling again leaves planned days alone; replace reshuffles one day.
    assert client.post("/api/plan/generate", json={"dates": dates}, headers=h).json()["filled"] == 0
    assert client.post("/api/plan/generate", json={"dates": [dates[1]], "replace": True}, headers=h).json()["filled"] == 1

    # Day targets obey the same safety limits as the profile target.
    lo = plan["min_target"]
    assert client.put(f"/api/plan/days/{dates[2]}/target", json={"target_kcal": lo - 50}, headers=h).status_code == 422
    assert client.put(f"/api/plan/days/{dates[2]}/target", json={"target_kcal": lo + 300}, headers=h).status_code == 200
    day2 = client.get("/api/plan", headers=h).json()["days"][2]
    assert day2["target"] == lo + 300 and day2["target_custom"]

    # Log a planned item for today: it lands in the food log once.
    today = client.get("/api/day", headers=h).json()
    item = today["plan"][0]
    assert client.post(f"/api/plan/items/{item['id']}/log", headers=H()).status_code == 404
    assert client.post(f"/api/plan/items/{item['id']}/log", headers=h).status_code == 200
    client.post(f"/api/plan/items/{item['id']}/log", headers=h)
    after = client.get("/api/day", headers=h).json()
    assert len(after["entries"]) == 1 and after["entries"][0]["name_en"] == item["name_en"]
    assert all(p["id"] != item["id"] for p in after["plan"])
    # Only today's items can be logged; past dates can't be planned.
    later = client.get("/api/plan", headers=h).json()["days"][3]["items"][0]
    assert client.post(f"/api/plan/items/{later['id']}/log", headers=h).status_code == 422
    assert client.post("/api/plan/items", headers=h, json={"date": "2020-01-01", "slot": "lunch",
        "items": [{"name_en": "x", "kcal": 100}]}).status_code == 422


def test_plan_respects_diet_conditions():
    import random

    from app.web.plan import generate_day

    rng = random.Random(7)
    for _ in range(30):
        names = " ".join(i["name_en"].lower() for _, i in generate_day(1500, ["no_pork"], set(), rng))
        assert "pork" not in names and "moo" not in names
