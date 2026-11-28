import asyncio
import base64
import hashlib
import hmac
import json
from contextlib import nullcontext
from types import SimpleNamespace

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import config, db, line_client, llm
from app.features import line_meals
from app.main import app
from app.web import line_sync

UID = "U" + "a" * 32
BOT = {"Authorization": "Bearer test-secret", "X-Line-User": UID}
MEAL = {
    "name_en": "Pad Thai", "name_th": "", "kcal": 400, "grams": 200,
    "protein_g": 12, "carbs_g": 50, "fat_g": 10, "source": "thai_table",
}


def test_cross_platform(tmp_path, monkeypatch):
    monkeypatch.setattr(config.settings, "db_path", str(tmp_path / "sync.db"))
    monkeypatch.setenv("GINDEE_SYNC_SECRET", "test-secret")
    db.init_db()
    web = TestClient(app, base_url="https://gindee.test")
    guest = TestClient(app, base_url="https://gindee.test", headers={"X-Gindee-User": UID})
    bot = TestClient(app, base_url="https://gindee.test", headers=BOT)

    assert guest.post("/api/line/link", headers={"X-Line-User": UID}).status_code == 401
    token = bot.post("/api/line/link").json()["token"]
    assert web.post("/api/line/session", json={"token": token}).status_code == 200
    assert web.post("/api/line/session", json={"token": token}).status_code == 410
    assert web.get("/api/me").json()["line_connected"]
    assert guest.get("/api/me").status_code == 401

    async def estimate(*args):
        return {"is_food": True, "items": [MEAL]}

    monkeypatch.setattr(line_sync.api, "estimate_text", estimate)
    monkeypatch.setattr(line_sync.api, "scan_food", estimate)
    assert bot.post("/api/line/estimate", json={"message_id": "123", "text": "Pad Thai"}).json()["items"]
    assert bot.post("/api/line/scan/124", files={"file": ("test.jpg", b"image", "image/jpeg")}).json()["items"]
    assert web.get("/api/day").json()["entries"] == []
    assert bot.post("/api/line/confirm/123", headers={"X-Line-User": "U" + "b" * 32}).status_code == 404
    assert bot.post("/api/line/confirm/123").json()["ids"]
    assert bot.post("/api/line/confirm/123").json()["already_logged"]
    assert bot.post("/api/line/confirm/124").json()["ids"]
    assert len(web.get("/api/day").json()["entries"]) == 2
    assert guest.get("/api/day").status_code == 401

    assert web.post("/api/log", json={"slot": "lunch", "items": [{**MEAL, "name_en": "Website lunch"}]}).status_code == 200
    summary = bot.get("/api/line/day").json()
    assert len(summary["entries"]) == 3
    assert any(row["name_en"] == "Website lunch" for row in summary["entries"])
    assert summary["totals"]["kcal"] == 1200
    assert web.delete("/api/line/session").status_code == 200
    assert web.get("/api/day").status_code == 401
    assert line_sync.is_connected(UID)

    token = bot.post("/api/line/link").json()["token"]
    assert web.post("/api/line/session", json={"token": token}).status_code == 200
    with db.db() as conn:
        conn.execute("UPDATE line_web_session SET expires = 0 WHERE user_id = ?", (UID,))
    db.init_db()
    assert web.get("/api/day").status_code == 401
    assert line_sync.is_connected(UID)


def test_signed_callback_syncs_directly(tmp_path, monkeypatch):
    monkeypatch.setattr(config.settings, "db_path", str(tmp_path / "direct.db"))
    monkeypatch.setenv("GINDEE_BASE_URL", "https://gindee.test")
    monkeypatch.delenv("GINDEE_SYNC_SECRET", raising=False)
    monkeypatch.setattr(config.settings, "demo_mode", True)
    monkeypatch.setattr(config.settings, "openai_api_key", "openai-test-key")

    def openai_reply(url, *, headers, json, timeout):
        assert url == "https://api.openai.com/v1/responses"
        assert headers["Authorization"] == "Bearer openai-test-key"
        prompt = json["input"][0]["content"][0]["text"]
        tip = ("Ask for extra bean sprouts." if "Pad Thai" in prompt
               else "Add vegetables to the soup.")
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "status": "completed",
            "output": [{"type": "message", "content": [
                {"type": "output_text", "text": '{"tip": "' + tip + '"}'},
            ]}],
        })

    monkeypatch.setattr(llm.httpx, "post", openai_reply)
    db.init_db()
    db.set_lang(UID, "en")
    client = TestClient(app, base_url="https://gindee.test")
    phone_browser = TestClient(app, base_url="https://gindee.test")
    teammate_browser = TestClient(app, base_url="https://gindee.test")
    replies = []
    pushes = []
    monkeypatch.setattr(line_client, "safe_reply", lambda token, messages: replies.extend(messages))

    def assert_diary_shortcuts(message):
        labels = [item.action.label for item in message.quick_reply.items]
        assert labels.count("Today's summary") == 1
        assert labels.count("Open GinDee") == 1

    def reject_push(user_id, messages):
        for message in messages:
            assert_diary_shortcuts(message)
            pushes.append((user_id, message.text))
        return False  # The actual reply must work even when the acknowledgement cannot be sent.

    monkeypatch.setattr(line_client, "safe_push", reject_push)

    async def estimate(*args):
        return {"is_food": True, "items": [MEAL]}

    async def scan(file, user_id):
        assert file.content_type == "image/jpeg"
        assert await file.read() == b"image"
        return await estimate()

    blob = SimpleNamespace(get_message_content_with_http_info=lambda *args, **kwargs:
                           SimpleNamespace(data=b"image", headers={"Content-Type": "image/jpeg"}))
    monkeypatch.setattr(line_client, "blob_api", lambda: nullcontext(blob))
    monkeypatch.setattr(line_sync.api, "estimate_text", estimate)
    monkeypatch.setattr(line_sync.api, "scan_food", scan)

    def callback(event_type, *, expect_fetching=False, **fields):
        event = {
            "type": event_type, "source": {"type": "user", "userId": UID},
            "timestamp": 1700000000000, "mode": "active", "replyToken": "reply",
            "webhookEventId": "test-event", "deliveryContext": {"isRedelivery": False}, **fields,
        }
        if event_type == "message":
            event["message"]["quoteToken"] = "quote"
        body = json.dumps({"events": [event]}).encode()
        signature = hmac.new(config.settings.line_channel_secret.encode(), body, hashlib.sha256)
        pushed_before = len(pushes)
        assert client.post("/callback", content=body, headers={
            "X-Line-Signature": base64.b64encode(signature.digest()).decode(),
        }).status_code == 200
        expected_push = [(event["source"]["userId"], "Fetching...")] if expect_fetching else []
        assert pushes[pushed_before:] == expected_push
        assert_diary_shortcuts(replies[-1])
        return replies[-1]

    assert client.post("/callback", content=b"{}", headers={"X-Line-Signature": "bad"}).status_code == 401
    assert not replies
    verification = b'{"events":[]}'
    signature = hmac.new(config.settings.line_channel_secret.encode(), verification, hashlib.sha256)
    assert client.post("/callback", content=verification, headers={
        "X-Line-Signature": base64.b64encode(signature.digest()).decode(),
    }).status_code == 200
    assert not replies and not pushes
    welcome = callback("follow", follow={"isUnblocked": False})
    assert "🥗 Hello! I’m your personal nutrition assistant." in welcome.text
    assert "Tap Connect GinDee" in welcome.text
    assert "Tap Log meal" in welcome.text and "send Today" in welcome.text
    assert welcome.quick_reply.items[0].action.label == "Connect GinDee"
    assert welcome.quick_reply.items[-1].action.label == "Open GinDee"

    help_reply = callback("message", message={"type": "text", "id": "100", "text": "Help"})
    assert help_reply.text == welcome.text
    slash_help = callback("message", message={"type": "text", "id": "119", "text": "/help"})
    assert slash_help.text == welcome.text
    connect = callback("message", message={"type": "text", "id": "101", "text": "Connect GinDee"})
    uri = connect.quick_reply.items[0].action.uri
    assert uri.startswith("https://gindee.test/#line-link=")
    token = uri.split("=", 1)[1]
    assert client.post("/api/line/session", json={"token": token}).status_code == 200
    assert phone_browser.post("/api/line/session", json={"token": token}).status_code == 410
    unblocked = callback("follow", follow={"isUnblocked": True})
    assert "Tap Open GinDee" in unblocked.text
    assert "Connect GinDee" not in [item.action.label for item in unblocked.quick_reply.items]
    phone_link = callback("message", message={"type": "text", "id": "106", "text": "Open GinDee"})
    phone_token = phone_link.quick_reply.items[0].action.uri.split("=", 1)[1]
    assert phone_browser.post("/api/line/session", json={"token": phone_token}).status_code == 200
    teammate = {"type": "user", "userId": "U" + "b" * 32}
    teammate_link = callback("message", source=teammate,
                             message={"type": "text", "id": "107", "text": "Connect GinDee"})
    teammate_token = teammate_link.quick_reply.items[0].action.uri.split("=", 1)[1]
    assert teammate_browser.post("/api/line/session", json={"token": teammate_token}).status_code == 200

    web_coach = client.post("/api/coach", json={"items": [MEAL], "lang": "en"})
    assert web_coach.status_code == 200
    website_tip = web_coach.json()["tip"]
    assert website_tip == "Ask for extra bean sprouts."
    another_meal = client.post("/api/coach", json={
        "items": [{**MEAL, "name_en": "Clear soup"}], "lang": "en",
    })
    assert another_meal.json()["tip"] == "Add vegetables to the soup."
    estimate_reply = callback("message", message={"type": "text", "id": "102", "text": "Pad Thai"})
    assert estimate_reply.text.startswith("KinDee Estimate\nPad Thai")
    assert estimate_reply.text.endswith("\n\nTip: " + website_tip)

    async def slow_nonfood(*args):
        await asyncio.sleep(0.08)
        return {"is_food": False, "items": []}

    with monkeypatch.context() as slow:
        slow.setattr(line_meals, "FETCHING_DELAY", 0.02)
        slow.setattr(line_sync.api, "estimate_text", slow_nonfood)
        nonfood_reply = callback("message", message={"type": "text", "id": "124", "text": "Hello there"})
        assert "couldn't identify a meal" in nonfood_reply.text
        unknown = callback("message", message={"type": "text", "id": "122", "text": "/unknown"})
        assert "recognize that command" in unknown.text

    coach = line_sync.api.coach

    async def slow_coach(*args):
        await asyncio.sleep(0.08)
        return await coach(*args)

    with monkeypatch.context() as slow:
        slow.setattr(line_meals, "FETCHING_DELAY", 0.02)
        slow.setattr(line_sync.api, "coach", slow_coach)
        slow_reply = callback("message", expect_fetching=True,
                              message={"type": "text", "id": "120", "text": "Pad Thai"})
        assert slow_reply.text.endswith("\n\nTip: " + website_tip)
        slow_photo_reply = callback("message", expect_fetching=True, message={
            "type": "image", "id": "121", "contentProvider": {"type": "line"},
        })
        assert slow_photo_reply.text.endswith("\n\nTip: " + website_tip)
        redelivered = callback("message", deliveryContext={"isRedelivery": True},
                               message={"type": "text", "id": "120", "text": "Pad Thai"})
        assert redelivered.text.startswith("KinDee Estimate")
        start = callback("message", message={"type": "text", "id": "125", "text": "/start"})
        assert "Tap Open GinDee" in start.text
        typed_log = callback("message", message={"type": "text", "id": "126", "text": "Log meal"})
        assert "under a KinDee estimate" in typed_log.text
    assert client.get("/api/day").json()["entries"] == []
    log_action = estimate_reply.quick_reply.items[0].action.data
    assert "Added" in callback("postback", postback={"data": log_action}).text
    assert "Already" in callback("postback", postback={"data": log_action}).text
    assert len(client.get("/api/day").json()["entries"]) == 1
    assert len(phone_browser.get("/api/day").json()["entries"]) == 1
    assert teammate_browser.get("/api/day").json()["entries"] == []

    image_reply = callback("message", message={
        "type": "image", "id": "103", "contentProvider": {"type": "line"},
    })
    assert image_reply.text.endswith("\n\nTip: " + website_tip)
    assert "Added" in callback("postback", postback={"data": image_reply.quick_reply.items[0].action.data}).text

    assert phone_browser.post("/api/log", json={
        "slot": "lunch", "items": [{**MEAL, "name_en": "Website lunch"}],
    }).status_code == 200
    assert teammate_browser.post("/api/log", json={
        "slot": "lunch", "items": [{**MEAL, "name_en": "Teammate lunch"}],
    }).status_code == 200
    summary = callback("message", message={"type": "text", "id": "104", "text": "Today's summary"})
    assert "1200 kcal" in summary.text
    assert "Website lunch" in summary.text
    assert "Teammate lunch" not in summary.text
    actions = [item.action.label for item in summary.quick_reply.items]
    assert "Connect GinDee" not in actions
    assert "Open GinDee" in actions
    assert "Forget profile" in actions
    assert "Sign out" not in actions
    teammate_summary = callback("message", source=teammate,
                                message={"type": "text", "id": "108", "text": "Today's summary"})
    assert "Teammate lunch" in teammate_summary.text
    assert "Website lunch" not in teammate_summary.text

    async def coach_unavailable(*args):
        raise HTTPException(502, "coach_failed")

    monkeypatch.setattr(line_sync.api, "coach", coach_unavailable)
    without_tip = callback("message", message={"type": "text", "id": "109", "text": "Pad Thai"})
    assert without_tip.text.startswith("KinDee Estimate")
    assert "Tip:" not in without_tip.text
    assert without_tip.quick_reply.items[0].action.label == "Log meal"

    assert client.delete("/api/line/session").status_code == 200
    assert phone_browser.get("/api/me").json()["line_connected"]
    assert phone_browser.delete("/api/line/session").status_code == 200
    reconnect = callback("message", message={"type": "text", "id": "105", "text": "Today's summary"})
    assert "Connect GinDee" not in [item.action.label for item in reconnect.quick_reply.items]
    assert reconnect.quick_reply.items[-1].action.label == "Open GinDee"
    assert line_sync.is_connected(UID)


    def profile_link(message_id, expected_action):
        reply = callback("message", message={"type": "text", "id": message_id, "text": "Profile"})
        action = reply.quick_reply.items[0].action
        assert action.label == expected_action
        assert action.uri.endswith("&open=profile")
        return action.uri.split("#line-link=", 1)[1].split("&", 1)[0]

    profile_token = profile_link("110", "Create profile")
    assert client.post("/api/line/session", json={"token": profile_token}).status_code == 200
    assert not client.get("/api/me").json()["onboarded"]
    assert client.put("/api/me", json={
        "display_name": "Test diary", "sex": "female", "age": 30,
        "height_cm": 165, "weight_kg": 60, "activity_level": "light",
    }).json()["onboarded"]
    second_session = profile_link("111", "Edit profile")
    assert phone_browser.post("/api/line/session", json={"token": second_session}).status_code == 200
    pending_link = profile_link("112", "Edit profile")

    legacy_command = callback("message", message={"type": "text", "id": "113", "text": "Sign out"})
    assert "use Forget profile" in legacy_command.text
    legacy_button = callback("postback", postback={"data": "gindee:signout"})
    assert "use Forget profile" in legacy_button.text
    assert client.get("/api/me").json()["line_connected"]
    assert phone_browser.get("/api/me").json()["line_connected"]
    assert teammate_browser.get("/api/me").json()["line_connected"]
    assert line_sync.is_connected(UID)
    assert client.get("/api/me").json()["prefs"]["display_name"] == "Test diary"
    assert len(client.get("/api/day").json()["entries"]) == 3

    reset_summary = callback("message", message={"type": "text", "id": "115", "text": "Today"})
    assert "Forget profile" in [item.action.label for item in reset_summary.quick_reply.items]
    reset_confirmation = callback("message", message={"type": "text", "id": "116", "text": "Forget profile"})
    assert "Permanently delete" in reset_confirmation.text
    assert client.get("/api/me").json()["onboarded"]
    assert len(client.get("/api/day").json()["entries"]) == 3

    reset_action = reset_confirmation.quick_reply.items[0].action.data
    foreign_attempt = callback("postback", source=teammate, postback={"data": reset_action})
    assert "no longer valid" in foreign_attempt.text
    assert len(teammate_browser.get("/api/day").json()["entries"]) == 1

    reset = callback("postback", postback={"data": reset_action})
    assert "profile and diary have been reset" in reset.text
    assert "Create profile" in [item.action.label for item in reset.quick_reply.items]
    assert "Open GinDee" in [item.action.label for item in reset.quick_reply.items]
    assert not line_sync.is_connected(UID)
    assert phone_browser.get("/api/me").json()["detail"] == "line_session_expired"
    assert phone_browser.post("/api/line/session", json={"token": pending_link}).status_code == 410
    assert client.get("/api/me").json()["detail"] == "line_session_expired"
    assert teammate_browser.get("/api/me").json()["line_connected"]

    fresh_link = profile_link("117", "Create profile")
    assert client.post("/api/line/session", json={"token": fresh_link}).status_code == 200
    fresh_user = client.get("/api/me").json()
    assert not fresh_user["onboarded"] and fresh_user["prefs"]["display_name"] == ""
    assert client.get("/api/day").json()["entries"] == []
    assert line_sync.is_connected(UID)
    assert client.post("/api/log", json={
        "slot": "lunch", "items": [{**MEAL, "name_en": "New diary lunch"}],
    }).status_code == 200

    replay = callback("postback", postback={"data": reset_action})
    assert "no longer valid" in replay.text
    assert len(client.get("/api/day").json()["entries"]) == 1
    assert len(teammate_browser.get("/api/day").json()["entries"]) == 1
