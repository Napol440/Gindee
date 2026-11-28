"""scripts/connect_line.py against a stand-in LINE API, ngrok and local server."""

import json
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import connect_line as cl  # noqa: E402

TUNNEL = "https://abc123.ngrok-free.app"


class FakeLine:
    def __init__(self, token_ok=True, test_status=200, active=True):
        self.token_ok, self.test_status, self.active = token_ok, test_status, active
        self.endpoint = None
        self.calls = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        path = req.url.path
        self.calls.append((req.method, path))
        if path == "/v2/bot/info":
            if not self.token_ok:
                return httpx.Response(401, json={"message": "Authentication failed"})
            return httpx.Response(200, json={"displayName": "Gindee", "basicId": "@123abcd"})
        if path == "/v2/bot/channel/webhook/endpoint" and req.method == "PUT":
            self.endpoint = json.loads(req.content)["endpoint"]
            return httpx.Response(200, json={})
        if path == "/v2/bot/channel/webhook/endpoint":
            return httpx.Response(200, json={"endpoint": self.endpoint, "active": self.active})
        if path == "/v2/bot/channel/webhook/test":
            ok = self.test_status == 200
            return httpx.Response(200, json={"success": ok, "statusCode": self.test_status,
                                             "reason": "OK" if ok else "ERROR_STATUS_CODE", "detail": ""})
        return httpx.Response(404)


def local_transport(server_up=True, tunnel=TUNNEL, port=8000):
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/healthz":
            return httpx.Response(200, json={"ok": True}) if server_up else httpx.Response(503)
        if req.url.path == "/api/tunnels":
            tunnels = [{"public_url": tunnel, "config": {"addr": f"http://localhost:{port}"}}] if tunnel else []
            return httpx.Response(200, json={"tunnels": tunnels})
        return httpx.Response(404)
    return httpx.MockTransport(handler)


@pytest.fixture()
def creds(monkeypatch):
    monkeypatch.setattr(cl.settings, "line_channel_secret", "real-secret")
    monkeypatch.setattr(cl.settings, "line_channel_access_token", "real-token")


def run(fake, local=None, url=None):
    line = httpx.Client(base_url=cl.LINE_API, transport=httpx.MockTransport(fake))
    local = httpx.Client(transport=local or local_transport())
    return cl.connect(line, local, 8000, url, rich_menu=False)


def test_connects_through_running_tunnel(creds, capsys):
    fake = FakeLine()
    assert run(fake) is None  # reused the tunnel, started nothing
    assert fake.endpoint == TUNNEL + "/webhook"
    assert ("POST", "/v2/bot/channel/webhook/test") in fake.calls
    out = capsys.readouterr().out
    assert "Gindee" in out and "https://line.me/R/ti/p/%40123abcd" in out


def test_uses_given_public_url(creds):
    fake = FakeLine()
    run(fake, url="https://gindee.example.com/")
    assert fake.endpoint == "https://gindee.example.com/webhook"


@pytest.mark.parametrize("secret,token", [("", "t"), ("s", "your_channel_access_token")])
def test_missing_credentials(monkeypatch, secret, token):
    monkeypatch.setattr(cl.settings, "line_channel_secret", secret)
    monkeypatch.setattr(cl.settings, "line_channel_access_token", token)
    with pytest.raises(cl.Problem, match="not set in .env"):
        run(FakeLine())


def test_bad_token(creds):
    with pytest.raises(cl.Problem, match="rejected the channel access token"):
        run(FakeLine(token_ok=False))


def test_server_not_running(creds):
    with pytest.raises(cl.Problem, match="isn't answering on port 8000"):
        run(FakeLine(), local=local_transport(server_up=False))


def test_signature_mismatch_explained(creds):
    with pytest.raises(cl.Problem, match="Channel secret in .env"):
        run(FakeLine(test_status=400))


def test_warns_when_webhook_toggle_off(creds, capsys):
    run(FakeLine(active=False))
    assert '"Use webhook" is OFF' in capsys.readouterr().out


def test_rejects_plain_http(creds):
    with pytest.raises(cl.Problem, match="https"):
        run(FakeLine(), url="http://insecure.example.com")


def test_real_webhook_accepts_line_signature(monkeypatch):
    """The test event LINE sends must pass Gindee's signature check."""
    import base64
    import hashlib
    import hmac

    from fastapi.testclient import TestClient

    from app import main as app_main

    secret = "s3cret"
    monkeypatch.setattr(app_main, "parser", app_main.WebhookParser(secret))
    body = json.dumps({"destination": "Uxxx", "events": []})
    sig = base64.b64encode(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest()).decode()
    with TestClient(app_main.app) as c:
        assert c.post("/webhook", content=body, headers={"X-Line-Signature": sig}).status_code == 200
        assert c.post("/webhook", content=body, headers={"X-Line-Signature": "wrong"}).status_code == 400
