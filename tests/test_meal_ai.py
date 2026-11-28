"""Typed meal estimates and per-meal coaching: web API and LINE, with a stand-in AI."""

import base64
import hashlib
import hmac
import json
import os
import uuid

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("LINE_CHANNEL_SECRET", "testsecret")

from app import config, db, line_client, llm  # noqa: E402
from app.features import meal_ai  # noqa: E402
from app.main import app  # noqa: E402

ESTIMATE = {"is_food": True, "confidence": "medium", "notes": "1 plate",
            "items": [{"name_en": "Khao Man Gai", "name_th": "ข้าวมันไก่", "estimated_grams": 350,
                       "calories_kcal": 600, "protein_g": 30, "carbs_g": 70, "fat_g": 20},
                      {"name_en": "Thai iced tea", "name_th": "ชาเย็น", "estimated_grams": 250,
                       "calories_kcal": 230, "protein_g": 3, "carbs_g": 40, "fat_g": 7}]}
COACH = {"feedback": "Filling, but the tea adds a lot of sugar.",
         "swaps": [{"current": "Thai iced tea", "alternative": "Unsweetened iced tea", "benefit": "Cuts sugar",
                    "kcal_change": -130},
                   {"current": "Chicken skin", "alternative": "Skinless chicken", "benefit": "Less fat",
                    "kcal_change": "-90"},
                   {"current": "bad", "alternative": "", "benefit": "dropped: no alternative"},
                   {"current": "x", "alternative": "y", "kcal_change": 5},
                   {"current": "too", "alternative": "many", "kcal_change": -1}],
         "next_meal": "Grilled fish with vegetables.", "tip": "Ask for less sugar.",
         "sodium_mg": 1400, "fibre_g": "3.4"}


@pytest.fixture()
def fake_ai(monkeypatch, tmp_path):
    monkeypatch.setattr(config.settings, "db_path", str(tmp_path / "t.db"))
    monkeypatch.setattr(config.settings, "openrouter_api_key", "test-key")
    db.init_db()
    seen = []

    def fake(system_prompt, user_text, image_bytes=None, image_mime="image/jpeg", timeout=0, **kw):
        seen.append({"system": system_prompt, "user": user_text})
        if system_prompt == meal_ai.TEXT_PROMPT:
            if "hello" in user_text.lower():
                return json.dumps({"is_food": False, "items": [], "confidence": "high", "notes": ""})
            return json.dumps(ESTIMATE)
        return json.dumps(COACH)

    monkeypatch.setattr(llm, "call_vision_llm", fake)
    return seen


def H():
    return {"X-Gindee-User": str(uuid.uuid4())}


PROFILE = {"display_name": "Nan", "sex": "female", "age": 29, "height_cm": 165,
           "weight_kg": 60, "activity_level": "light", "goal": "lose"}


# ---------------------------------------------------------------------------
# Web API
# ---------------------------------------------------------------------------

def test_estimate_from_typed_meal(fake_ai):
    with TestClient(app) as c:
        h = H()
        c.put("/api/me", json=PROFILE, headers=h)
        r = c.post("/api/estimate", json={"text": "ข้าวมันไก่ กับชาเย็น"}, headers=h)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["is_food"] and [i["source"] for i in body["items"]] == ["thai_table", "thai_table"]
        assert body["items"][1]["kcal"] == 150  # grounded on the table (60 kcal/100 g), not the model's 230
        assert "ข้าวมันไก่ กับชาเย็น" in fake_ai[0]["user"]
        assert c.post("/api/estimate", json={"text": "hello there"}, headers=h).json()["is_food"] is False
        assert c.post("/api/estimate", json={"text": "x"}, headers=h).status_code == 422
        assert c.post("/api/estimate", json={"text": "a" * 301}, headers=h).status_code == 422


def test_coach_is_personalised_and_validated(fake_ai):
    with TestClient(app) as c:
        h = H()
        c.put("/api/me", json=PROFILE, headers=h)
        c.patch("/api/prefs", json={"conditions": ["halal", "low_sugar", "bogus"]}, headers=h)
        assert c.get("/api/me", headers=h).json()["prefs"]["conditions"] == ["halal", "low_sugar"]
        items = [{"name_en": "Khao Man Gai", "grams": 350, "kcal": 600, "protein_g": 30, "carbs_g": 70, "fat_g": 20},
                 {"name_en": "Thai iced tea", "grams": 250, "kcal": 230, "protein_g": 3, "carbs_g": 40, "fat_g": 7}]
        r = c.post("/api/coach", json={"items": items, "lang": "th"}, headers=h)
        assert r.status_code == 200, r.text
        out = r.json()
        prompt = fake_ai[-1]
        assert "Thai" in prompt["system"] and "halal" in prompt["user"] and "low sugar" in prompt["user"]
        assert "lose weight" in prompt["user"] and "830 kcal" in prompt["user"]
        assert len(out["swaps"]) == 3  # invalid swap dropped, capped at 3
        assert out["swaps"][1]["kcal_change"] == -90  # string coerced
        assert out["meal_kcal"] == 830 and out["kcal_after_swaps"] == 610
        assert out["sodium_mg"] == 1400 and out["sodium_level"] == "high" and out["fibre_g"] == 3.4
        assert c.post("/api/coach", json={"items": []}, headers=h).status_code == 422


def test_coach_and_estimate_need_key(fake_ai, monkeypatch):
    monkeypatch.setattr(config.settings, "openrouter_api_key", "")
    with TestClient(app) as c:
        h = H()
        assert c.post("/api/estimate", json={"text": "pad thai"}, headers=h).status_code == 503
        assert c.post("/api/coach", json={"items": [{"kcal": 100}]}, headers=h).status_code == 503


def test_coach_failure_is_clean(fake_ai, monkeypatch):
    monkeypatch.setattr(llm, "call_vision_llm", lambda *a, **k: "not json")
    with TestClient(app) as c:
        r = c.post("/api/coach", json={"items": [{"kcal": 100}]}, headers=H())
        assert r.status_code == 502


# ---------------------------------------------------------------------------
# LINE
# ---------------------------------------------------------------------------

def _sign(body: bytes) -> str:
    return base64.b64encode(hmac.new(b"testsecret", body, hashlib.sha256).digest()).decode()


def _event(kind: str, payload: dict, msg_id: str = "m1") -> dict:
    base = {"replyToken": "rt", "timestamp": 1, "mode": "active", "webhookEventId": "w",
            "deliveryContext": {"isRedelivery": False}, "source": {"type": "user", "userId": "U9"}}
    if kind == "text":
        return {**base, "type": "message", "message": {"type": "text", "id": msg_id, "text": payload["text"],
                                                       "quoteToken": "q"}}
    return {**base, "type": "postback", "postback": {"data": payload["data"]}}


@pytest.fixture()
def line(fake_ai, monkeypatch):
    sent = []
    monkeypatch.setattr(line_client, "safe_reply", lambda token, msgs: sent.append(msgs) or True)
    monkeypatch.setattr(line_client, "show_loading", lambda *a, **k: None)
    from app import main as app_main
    monkeypatch.setattr(app_main, "parser", app_main.WebhookParser("testsecret"))
    client = TestClient(app)

    def post(*events):
        body = json.dumps({"destination": "x", "events": list(events)}).encode()
        assert client.post("/webhook", content=body, headers={"X-Line-Signature": _sign(body)}).status_code == 200
        return sent[-1]
    return post


def _texts(msgs):
    return [m.text for m in msgs]


def _quick(msgs):
    return [i.action.data for i in msgs[0].quick_reply.items]


def test_line_typed_meal_after_food_scan(line):
    start = line(_event("postback", {"data": "action=food_scan"}))
    assert "type what you ate" in _texts(start)[0] or "พิมพ์บอกว่ากินอะไร" in _texts(start)[0]
    reply = line(_event("text", {"text": "chicken rice and iced tea"}, "m42"))
    assert "Khao Man Gai" in _texts(reply)[0]
    assert _quick(reply) == ["action=save_meal&mid=m42", "action=meal_tips&mid=m42"]
    assert db.get_state("U9")[0] is None

    tips = line(_event("postback", {"data": "action=meal_tips&mid=m42"}))
    text = _texts(tips)[0]
    assert "Unsweetened iced tea" in text and "Sodium ~1400 mg (high)" in text and "Next meal" in text
    # Tips don't consume the scan: it can still be saved afterwards.
    line(_event("postback", {"data": "action=save_meal&mid=m42"}))
    assert db.get_pending_scan("U9", "m42") is None


def test_line_free_text_without_menu(line):
    reply = line(_event("text", {"text": "pad kra pao with rice"}, "m7"))
    assert "Khao Man Gai" in _texts(reply)[0]  # estimated even without tapping Food Scan
    hint = line(_event("text", {"text": "hello bot"}, "m8"))
    assert "menu" in _texts(hint)[0].lower()  # not food -> the usual menu hint


def test_line_non_food_text_keeps_food_scan_open(line):
    line(_event("postback", {"data": "action=food_scan"}))
    reply = line(_event("text", {"text": "hello?"}, "m9"))
    assert "couldn't find a food" in _texts(reply)[0].lower()
    assert db.get_state("U9")[0] == "awaiting_food_photo"


def test_line_tips_expired(line):
    reply = line(_event("postback", {"data": "action=meal_tips&mid=nope"}))
    assert "No recent scan" in _texts(reply)[0] or "ไม่พบผลการสแกน" in _texts(reply)[0]
