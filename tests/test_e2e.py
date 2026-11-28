"""End-to-end webhook tests: signed requests through FastAPI + full flows."""

import base64
import hashlib
import hmac
import json
import os

import pytest
from fastapi.testclient import TestClient

# Must be set before app import.
os.environ.setdefault("LINE_CHANNEL_SECRET", "testsecret")
os.environ.setdefault("DB_PATH", "data/test_e2e.db")

from app import db  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)


def _sign(body: bytes) -> str:
    mac = hmac.new(b"testsecret", body, hashlib.sha256).digest()
    return base64.b64encode(mac).decode()


def _post(events: list):
    body = json.dumps({"events": events, "destination": "x"}).encode()
    return client.post("/webhook", content=body,
                       headers={"X-Line-Signature": _sign(body)})


def _base() -> dict:
    return {
        "replyToken": "rt", "timestamp": 1, "mode": "active",
        "webhookEventId": "w",
        "deliveryContext": {"isRedelivery": False},
        "source": {"type": "user", "userId": "U123"},
    }


def _msg(message: dict) -> dict:
    return {**_base(), "type": "message", "message": message}


def _postback(data: str) -> dict:
    return {**_base(), "type": "postback", "postback": {"data": data}}


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "e2e.db"))
    # Reload settings db_path binding used by db.db().
    from app import config
    monkeypatch.setattr(config.settings, "db_path", str(tmp_path / "e2e.db"))
    db.init_db()
    yield


class TestWebhookBasics:
    def test_healthz(self):
        r = client.get("/healthz")
        assert r.status_code == 200 and r.json() == {"ok": True}

    def test_bad_signature_rejected(self):
        body = b"{}"
        r = client.post("/webhook", content=body,
                        headers={"X-Line-Signature": "bad"})
        assert r.status_code == 400

    def test_valid_signature_empty_events(self):
        r = _post([])
        assert r.status_code == 200

    def test_lang_detection_th_en(self):
        assert _post([_msg({"type": "text", "id": "1", "text": "สวัสดี",
                            "quoteToken": "q"})]).status_code == 200
        assert db.get_lang("U123") == "th"
        assert _post([_msg({"type": "text", "id": "2", "text": "hello there",
                            "quoteToken": "q"})]).status_code == 200
        assert db.get_lang("U123") == "en"

    def test_unknown_postback_no_crash(self):
        assert _post([_postback("action=nonexistent")]).status_code == 200

    def test_follow_event(self):
        ev = {**_base(), "type": "follow",
              "follow": {"isUnblocked": False}}
        assert _post([ev]).status_code == 200


class TestStateRouting:
    def test_food_scan_image_routing(self):
        _post([_postback("action=food_scan")])
        state, _ = db.get_state("U123")
        assert state == "awaiting_food_photo"
        # Image with contentProvider (required by SDK model).
        _post([_msg({"type": "image", "id": "img1", "quoteToken": "q",
                     "contentProvider": {"type": "line"}})])
        state, _ = db.get_state("U123")
        assert state is None  # consumed even though LLM download failed

    def test_med_scan_image_routing(self):
        _post([_postback("action=med_scan")])
        state, _ = db.get_state("U123")
        assert state == "awaiting_medicine_photo"
        _post([_msg({"type": "image", "id": "img2", "quoteToken": "q",
                     "contentProvider": {"type": "line"}})])
        state, _ = db.get_state("U123")
        assert state is None

    def test_image_without_state_no_crash(self):
        r = _post([_msg({"type": "image", "id": "img3", "quoteToken": "q",
                         "contentProvider": {"type": "line"}})])
        assert r.status_code == 200

    def test_video_routing_no_pending_dose(self):
        r = _post([_msg({"type": "video", "id": "v1", "quoteToken": "q",
                         "duration": 5000,
                         "contentProvider": {"type": "line"}})])
        assert r.status_code == 200


class TestOnboardingFlow:
    def test_full_onboarding_and_target_safety(self):
        from app.features.food_log import (
            _get_profile,
            maintenance_calories,
            validate_target,
        )

        _post([_postback("action=log_open")])
        state, data = db.get_state("U123")
        assert state == "log_onboarding" and data["step"] == "sex"

        _post([_postback("action=log_onboard_sex&v=female")])
        _, data = db.get_state("U123")
        assert data["step"] == "age"

        _post([_msg({"type": "text", "id": "a1", "text": "30",
                     "quoteToken": "q"})])
        _, data = db.get_state("U123")
        assert data["step"] == "height" and data["age"] == 30

        # Out-of-range age rejected, step unchanged.
        _post([_msg({"type": "text", "id": "a2", "text": "5",
                     "quoteToken": "q"})])
        _, data = db.get_state("U123")
        assert data["step"] == "height" and data["age"] == 30

        _post([_msg({"type": "text", "id": "a3", "text": "165",
                     "quoteToken": "q"})])
        _, data = db.get_state("U123")
        assert data["step"] == "weight" and data["height_cm"] == 165.0

        _post([_msg({"type": "text", "id": "a4", "text": "60",
                     "quoteToken": "q"})])
        _, data = db.get_state("U123")
        assert data["step"] == "activity"

        _post([_postback("action=log_onboard_activity&v=light")])
        _, data = db.get_state("U123")
        assert data["step"] == "confirm" and "proposed_target" in data

        _post([_postback("action=log_onboard_confirm&v=use")])
        state, _ = db.get_state("U123")
        p = _get_profile("U123")
        assert state is None and p is not None
        assert p["sex"] == "female"
        # Saved target must pass safety validation.
        maint = maintenance_calories(p["sex"], p["age"], p["height_cm"],
                                     p["weight_kg"], p["activity_level"])
        ok, _ = validate_target(p["daily_target_kcal"], p["sex"], maint)
        assert ok

    def test_target_edit_and_floor_rejection(self):
        from app.features.food_log import _get_profile

        # Seed a profile quickly via direct save.
        from app.features.food_log import _save_profile
        _save_profile("U123", {
            "sex": "female", "age": 30, "height_cm": 165.0,
            "weight_kg": 60.0, "activity_level": "light",
        }, 1600)

        _post([_postback("action=log_edit_target")])
        state, _ = db.get_state("U123")
        assert state == "log_target_edit"

        _post([_msg({"type": "text", "id": "t1", "text": "1500",
                     "quoteToken": "q"})])
        state, _ = db.get_state("U123")
        p = _get_profile("U123")
        assert state is None and p["daily_target_kcal"] == 1500

        # Below-floor target rejected (female floor 1200, but deficit cap
        # for this profile may bind first either way — value must not drop).
        _post([_postback("action=log_edit_target")])
        _post([_msg({"type": "text", "id": "t2", "text": "1000",
                     "quoteToken": "q"})])
        p = _get_profile("U123")
        assert p["daily_target_kcal"] == 1500

    def test_delete_all_wipes_profile(self):
        from app.features.food_log import _get_profile, _save_profile
        _save_profile("U123", {
            "sex": "male", "age": 40, "height_cm": 175.0,
            "weight_kg": 80.0, "activity_level": "sedentary",
        }, 2200)
        assert _get_profile("U123") is not None
        _post([_postback("action=delete_all_ask")])
        _post([_postback("action=delete_all_yes")])
        assert _get_profile("U123") is None
