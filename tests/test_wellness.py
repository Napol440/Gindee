"""Daily hydration, MSG and supplement tracking."""

import uuid

import pytest
from fastapi.testclient import TestClient

from app import config, db
from app.main import app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config.settings, "db_path", str(tmp_path / "wellness.db"))
    db.init_db()
    with TestClient(app, base_url="https://gindee.test") as c:
        c.post("/api/auth/register", json={
            "username": "wellness-user",
            "password": "CurrentDemoPass9",
            "device_id": str(uuid.uuid4()),
        }).raise_for_status()
        yield c


def test_daily_water_and_msg_are_saved_and_can_be_updated_independently(client):
    initial = client.get("/api/intake").json()
    assert initial["water_cups"] == 0 and initial["water_ml"] == 0
    assert initial["cup_ml"] == 240

    saved = client.put("/api/intake", json={"water_cups": 4.5, "msg_mg": 350}).json()
    assert saved["water_cups"] == 4.5 and saved["water_ml"] == 1080
    assert saved["msg_mg"] == 350

    updated = client.put("/api/intake", json={"water_cups": 5}).json()
    assert updated["water_cups"] == 5 and updated["water_ml"] == 1200
    assert updated["msg_mg"] == 350

    assert client.put("/api/intake", json={"msg_mg": 12000}).status_code == 422


def test_supplements_can_be_logged_and_removed(client):
    created = client.post("/api/supplements", json={"name": "Vitamin D", "dose": "1000 IU"})
    assert created.status_code == 200
    entry_id = created.json()["id"]
    assert client.get("/api/intake").json()["supplements"] == [{
        "id": entry_id, "name": "Vitamin D", "dose": "1000 IU",
        "taken_at": client.get("/api/intake").json()["supplements"][0]["taken_at"],
    }]
    assert client.delete(f"/api/supplements/{entry_id}").status_code == 200
    assert client.get("/api/intake").json()["supplements"] == []
