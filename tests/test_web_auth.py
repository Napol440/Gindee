"""Web account password updates."""

import uuid

import pytest
from fastapi.testclient import TestClient

from app import db, config
from app.main import app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config.settings, "db_path", str(tmp_path / "auth.db"))
    db.init_db()
    with TestClient(app, base_url="https://gindee.test") as c:
        yield c


def test_password_change_checks_current_and_keeps_current_session(client):
    old_password = "CurrentDemoPass9"
    new_password = "NewDemoPass567"
    created = client.post("/api/auth/register", json={
        "username": "demo-user",
        "password": old_password,
        "device_id": str(uuid.uuid4()),
    })
    assert created.status_code == 200

    wrong = client.post("/api/auth/password", json={
        "current_password": "WrongDemoPass9",
        "new_password": new_password,
    })
    assert wrong.status_code == 401
    assert wrong.json()["detail"] == "invalid_current_password"

    changed = client.post("/api/auth/password", json={
        "current_password": old_password,
        "new_password": new_password,
    })
    assert changed.status_code == 200
    assert client.get("/api/auth/me").status_code == 200

    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={
        "username": "demo-user", "password": old_password,
    }).status_code == 401
    assert client.post("/api/auth/login", json={
        "username": "demo-user", "password": new_password,
    }).status_code == 200
