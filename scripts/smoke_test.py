"""Smoke test: app startup, webhook signature, registry, food table."""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ["DB_PATH"] = os.path.join(tempfile.gettempdir(), "smoke_bot.db")

from fastapi.testclient import TestClient  # noqa: E402

from app import db, registry  # noqa: E402
from app.features.food_scan import _load_table, match_dish  # noqa: E402
from app.main import app  # noqa: E402

db.init_db()

client = TestClient(app)

r = client.get("/healthz")
assert r.status_code == 200 and r.json() == {"ok": True}, r.text
print("healthz: ok")

r = client.post("/webhook", content=b"{}", headers={"X-Line-Signature": "bad"})
assert r.status_code == 400, r.status_code
print("bad signature rejected:", r.status_code)

body = b'{"events":[]}'
r = client.post("/webhook", content=body,
                headers={"X-Line-Signature": "bad"})
assert r.status_code == 400, r.status_code
print("bad signature on valid json rejected:", r.status_code)

# Valid signature path (empty events list should still parse if sig matched).
import base64
import hashlib
import hmac

secret = os.environ.get("LINE_CHANNEL_SECRET", "").encode()
if secret:
    sig = base64.b64encode(hmac.new(secret, body, hashlib.sha256).digest())
    r = client.post("/webhook", content=body,
                    headers={"X-Line-Signature": sig.decode()})
    assert r.status_code == 200, (r.status_code, r.text)
    print("valid signature accepted:", r.status_code)
else:
    print("LINE_CHANNEL_SECRET not set; skipping valid-sig check")

missing = [k for k, v in registry.HANDLERS.items() if not callable(v)]
assert not missing, missing
print("registry handlers:", len(registry.HANDLERS), "all callable")

table = _load_table()
assert len(table) >= 30, len(table)
print("thai_foods entries:", len(table))

m = match_dish("pad thai", "")
assert m is not None, "expected pad thai match"
print("match 'pad thai':", m["dish_en"])

m2 = match_dish("", "ข้าวผัด")
assert m2 is not None, "expected ข้าวผัด match"
print("match ข้าวผัด:", m2["dish_en"])

# null per_100g entry falls back
from app.features.food_scan import compute_from_table
null_entry = next(d for d in table if d.get("per_100g") is None)
assert compute_from_table(null_entry, 100) is None
print("null per_100g -> ai fallback: ok")

print("ALL SMOKE CHECKS PASSED")
