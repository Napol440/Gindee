"""Allergies (sign-up, alerts, filtering), circle meal photos, and Premium Food Search."""

import io
import json
import os
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import allergens, config, db, llm
from app.main import app
from app.web import foodsearch, photos


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config.settings, "db_path", str(tmp_path / "x.db"))
    monkeypatch.setattr(config.settings, "openai_api_key", "")
    monkeypatch.setattr(config.settings, "demo_mode", False)
    db.init_db()
    with TestClient(app) as c:
        yield c


def user(c, name="Nan", **extra):
    h = {"X-Gindee-User": str(uuid.uuid4())}
    body = {"display_name": name, "sex": "female", "age": 30, "height_cm": 160, "weight_kg": 58,
            "activity_level": "light", "goal": "lose", **extra}
    r = c.put("/api/me", json=body, headers=h)
    assert r.status_code == 200, r.text
    return h


def log(c, h, name, kcal=500):
    r = c.post("/api/log", headers=h, json={"slot": "lunch", "items": [{"name_en": name, "kcal": kcal, "protein_g": 20}]})
    return r.json()["ids"]


def jpeg_with_exif():
    img = Image.new("RGB", (2000, 1500), (200, 120, 50))
    exif = Image.Exif()
    exif[0x8825] = {2: (13, 45, 0)}  # GPS info
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Allergies
# ---------------------------------------------------------------------------

def test_detection_rules():
    assert allergens.detect("Pad Thai with shrimp") == ["peanut", "shellfish", "fish", "egg"]
    assert allergens.detect("Grilled salmon") == ["fish"]
    assert allergens.detect("", "ข้าวผัดกุ้ง") == ["shellfish", "fish", "egg", "soy"]
    assert allergens.detect("Mango") == []
    assert allergens.clean(["Peanuts", "dairy", "gluten", "nonsense"]) == ["peanut", "milk", "wheat"]
    assert allergens.matches(["egg"], ["peanut"], "coconut", "Coconut pudding") == ["other:coconut"]


def test_allergies_saved_at_signup_and_alerted(client, monkeypatch):
    h = user(client, allergies=["peanut", "bogus"], allergy_other="coconut")
    me = client.get("/api/me", headers=h).json()
    assert me["prefs"]["allergies"] == ["peanut"] and me["prefs"]["allergy_other"] == "coconut"
    me = client.patch("/api/prefs", json={"allergies": ["peanut", "shellfish"]}, headers=h).json()
    assert me["prefs"]["allergies"] == ["peanut", "shellfish"] and me["prefs"]["allergy_other"] == "coconut"

    foods = {f["name_en"]: f for f in client.get("/api/foods?limit=40", headers=h).json()["items"]}
    assert "peanut" in foods["Pad Thai with shrimp"]["allergens"]
    assert client.get("/api/allergens?name=Coconut%20ice%20cream", headers=h).json()["allergy_alert"] == ["other:coconut"]

    # A scanned/typed meal: AI allergens are merged with recipe knowledge and checked against the user.
    monkeypatch.setattr(config.settings, "openai_api_key", "k")
    monkeypatch.setattr(llm, "call_vision_llm", lambda *a, **k: json.dumps({"is_food": True, "confidence": "high", "notes": "",
        "items": [{"name_en": "Pad Thai with shrimp", "name_th": "ผัดไทยกุ้ง", "estimated_grams": 300, "calories_kcal": 500,
                   "protein_g": 20, "carbs_g": 60, "fat_g": 15, "allergens": ["peanuts", "egg"]},
                  {"name_en": "Mango smoothie", "estimated_grams": 300, "calories_kcal": 200, "protein_g": 2,
                   "carbs_g": 45, "fat_g": 1, "allergens": ["dairy"]}]}))
    items = client.post("/api/estimate", json={"text": "pad thai and a mango smoothie"}, headers=h).json()["items"]
    assert set(items[0]["allergy_alert"]) == {"peanut", "shellfish"}
    assert items[1]["allergens"] == ["milk"] and items[1]["allergy_alert"] == []


def test_plan_and_nudges_avoid_allergens(client):
    h = user(client, allergies=["peanut", "shellfish"])
    client.post("/api/premium/activate", json={}, headers=h)
    plan = client.get("/api/plan?days=7", headers=h).json()
    client.post("/api/plan/generate", json={"dates": [d["date"] for d in plan["days"]]}, headers=h)
    names = [i["name_en"] for d in client.get("/api/plan?days=7", headers=h).json()["days"] for i in d["items"]]
    assert names and not any(set(allergens.detect(n)) & {"peanut", "shellfish"} for n in names)
    from app.web import nudges
    ideas = nudges.protein_ideas(["allergy:peanut", "allergy:shellfish"], n=40)
    assert ideas and not any(set(allergens.detect(i["name_en"])) & {"peanut", "shellfish"} for i in ideas)


# ---------------------------------------------------------------------------
# Meal photos
# ---------------------------------------------------------------------------

def test_photo_upload_privacy_and_cleanup(client):
    mum, dad, stranger = user(client, "Mum"), user(client, "Dad"), user(client, "Stranger")
    ids = log(client, mum, "Green curry with chicken") + log(client, mum, "Steamed rice", 200)
    assert client.post("/api/log/photo", headers=stranger, data={"entry_ids": str(ids[0])},
                       files={"file": ("m.jpg", jpeg_with_exif(), "image/jpeg")}).status_code == 404
    r = client.post("/api/log/photo", headers=mum, data={"entry_ids": f"{ids[0]},{ids[1]}"},
                    files={"file": ("m.jpg", jpeg_with_exif(), "image/jpeg")})
    assert r.status_code == 200
    url = r.json()["photo_url"]
    img = client.get(url)
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
    saved = Image.open(io.BytesIO(img.content))
    assert max(saved.size) == photos.MAX_SIDE and 0x8825 not in saved.getexif()  # resized, location stripped
    assert client.get(url.replace("&s=", "&s=0")).status_code == 403
    assert client.get(url.split("?")[0] + "?e=1&s=abc").status_code == 403

    # Own history shows it; the circle shows it to members while meals are shared.
    day = client.get("/api/day", headers=mum).json()
    assert all(e["photo_url"] for e in day["entries"])
    code = client.post("/api/circle", json={"name": "Fam"}, headers=mum).json()["circle"]["code"]
    view = client.post("/api/circle/join", json={"code": code}, headers=dad).json()
    mum_card = next(m for m in view["members"] if m["name"] == "Mum")
    assert mum_card["meals"][0]["photo_url"]
    client.patch("/api/circle/me", json={"share_meals": False}, headers=mum)
    assert next(m for m in client.get("/api/circle", headers=dad).json()["members"] if m["name"] == "Mum")["meals"] is None

    # Deleting one meal keeps the shared plate photo; deleting all data removes the file.
    file = url.split("/api/photo/")[1].split("?")[0]
    path = os.path.join(photos.photo_dir(), file)
    client.delete(f"/api/log/{ids[0]}", headers=mum)
    assert os.path.exists(path)
    client.delete("/api/me", headers=mum)
    assert not os.path.exists(path)


def test_photo_rejects_non_images(client):
    h = user(client)
    ids = log(client, h, "Pad Thai")
    r = client.post("/api/log/photo", headers=h, data={"entry_ids": str(ids[0])},
                    files={"file": ("x.jpg", b"not an image", "image/jpeg")})
    assert r.status_code == 415


# ---------------------------------------------------------------------------
# Food Search
# ---------------------------------------------------------------------------

def test_categorize_uses_numbers_not_labels():
    f = {"kcal": 150, "protein_g": 30, "carbs_g": 2, "fat_g": 3, "sodium_mg": 400}
    assert foodsearch.categorize(f) == ["high_protein", "light", "low_sodium", "low_carb"]
    bad = {"kcal": 850, "protein_g": 30, "carbs_g": 10, "fat_g": 5, "sodium_mg": None}  # macros don't add up
    assert foodsearch.categorize(bad) == []
    bal = {"kcal": 500, "protein_g": 25, "carbs_g": 60, "fat_g": 15, "sodium_mg": 900}
    assert "balanced" in foodsearch.categorize(bal)


def test_food_search_premium_table_fallback(client):
    h = user(client, allergies=["peanut"])
    assert client.post("/api/foodsearch", json={}, headers=h).status_code == 402
    client.post("/api/premium/activate", json={}, headers=h)
    r = client.post("/api/foodsearch", json={"query": ""}, headers=h).json()
    assert r["mode"] == "table" and r["items"] and r["kcal_left"] > 0
    assert not any("peanut" in f["allergens"] for f in r["items"])
    assert set(r["categories"]) <= set(foodsearch.CATEGORIES)
    one = client.post("/api/foodsearch", json={"query": "grilled chicken"}, headers=h).json()["items"]
    assert [f["name_en"] for f in one] == ["Gai Yang (grilled chicken)"]
    # Som Tum usually has peanuts, so a peanut-allergic user never sees it.
    assert client.post("/api/foodsearch", json={"query": "som tum"}, headers=h).json()["hidden_for_allergies"] >= 1


def test_food_search_online(client, monkeypatch):
    h = user(client, allergies=["shellfish"])
    client.post("/api/premium/activate", json={}, headers=h)
    monkeypatch.setattr(config.settings, "openai_api_key", "k")
    calls = []

    def fake(url, *, json, headers, timeout):
        assert url == "https://api.openai.com/v1/responses"
        assert json["tools"] == [{
            "type": "web_search", "search_context_size": "medium",
            "user_location": {"type": "approximate", "country": "TH", "timezone": "Asia/Bangkok"},
        }]
        assert json["tool_choice"] == "required"
        calls.append(json["input"][0]["content"][0]["text"])
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "status": "completed",
            "output": [
                {"type": "web_search_call", "status": "completed",
                 "action": {"sources": [{"url": "https://example.com/chicken"}]}},
                {"type": "message", "content": [{"type": "output_text", "text": foods}]},
            ],
        })

    foods = json.dumps({"foods": [
        {"name_en": "7-Eleven chicken breast", "name_th": "อกไก่", "where": "7-Eleven", "grams": 100, "kcal": 150,
         "protein_g": 30, "carbs_g": 2, "fat_g": 3, "sodium_mg": 450, "allergens": [], "why": "Lean protein",
         "source_url": "https://example.com/chicken"},
        {"name_en": "Shrimp fried rice", "kcal": 520, "protein_g": 18, "carbs_g": 70, "fat_g": 16, "allergens": []},
        {"name_en": "Huge buffet", "kcal": 9999},
        {"name_en": "Boiled eggs", "kcal": 155, "protein_g": 13, "carbs_g": 1, "fat_g": 11,
         "source_url": "https://example.com/unverified"},
    ]})
    monkeypatch.setattr(llm.httpx, "post", fake)
    r = client.post("/api/foodsearch", json={"query": "lunch", "lang": "en"}, headers=h).json()
    assert r["mode"] == "online"
    assert "shellfish" in calls[0] and "lunch" in calls[0]
    names = [f["name_en"] for f in r["items"]]
    assert names == ["7-Eleven chicken breast", "Boiled eggs"]  # shrimp hidden, absurd item dropped
    assert r["hidden_for_allergies"] == 1
    assert r["items"][0]["categories"][0] == "high_protein" and r["items"][1]["source_url"] is None
    assert r["items"][0]["source_url"] == "https://example.com/chicken"
    client.post("/api/foodsearch", json={"query": "lunch", "lang": "en"}, headers=h)
    assert len(calls) == 1  # same search today is cached
