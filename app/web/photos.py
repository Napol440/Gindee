"""Meal photos: saved with a logged meal, shown in your history and to your circle.

- Uploads are re-encoded as JPEG (max 1024 px), which also strips EXIF data
  such as GPS location.
- Images are served through signed, expiring links (/api/photo/<file>?e=&s=),
  because <img> tags can't send the user header. Links are only handed out to
  the owner and to circle members the owner shares meals with.
"""

from __future__ import annotations

import hashlib
import hmac
import io
import os
import secrets
import time
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app import config, db
from app.web.api import current_user

router = APIRouter(prefix="/api")

MAX_SIDE = 1024
MAX_UPLOAD = 8 * 1024 * 1024
LINK_DAYS = 2


def photo_dir() -> str:
    d = os.path.join(os.path.dirname(config.settings.db_path) or ".", "photos")
    os.makedirs(d, exist_ok=True)
    return d


def _secret() -> bytes:
    with db.db() as conn:
        row = conn.execute("SELECT value FROM app_secret WHERE name = 'photo'").fetchone()
        if row:
            return row["value"].encode()
        value = secrets.token_hex(32)
        conn.execute("INSERT OR IGNORE INTO app_secret (name, value) VALUES ('photo', ?)", (value,))
        return conn.execute("SELECT value FROM app_secret WHERE name = 'photo'").fetchone()["value"].encode()


def _sig(file: str, exp: int) -> str:
    return hmac.new(_secret(), f"{file}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]


def url(file: str) -> str:
    exp = (int(time.time()) // 86400 + LINK_DAYS) * 86400  # stable for a day, so browsers can cache
    return f"/api/photo/{file}?e={exp}&s={_sig(file, exp)}"


def remove_file(file: str) -> None:
    path = os.path.join(photo_dir(), os.path.basename(file))
    try:
        os.remove(path)
    except FileNotFoundError:
        pass


def detach(entry_id: int) -> None:
    """Forget a deleted meal's photo; delete the file when no meal uses it."""
    with db.db() as conn:
        row = conn.execute("SELECT file FROM meal_photo WHERE entry_id = ?", (entry_id,)).fetchone()
        if not row:
            return
        conn.execute("DELETE FROM meal_photo WHERE entry_id = ?", (entry_id,))
        still = conn.execute("SELECT 1 FROM meal_photo WHERE file = ?", (row["file"],)).fetchone()
    if not still:
        remove_file(row["file"])


def save_image(data: bytes) -> str:
    from PIL import Image, ImageOps, UnidentifiedImageError
    try:
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img).convert("RGB")
    except (UnidentifiedImageError, OSError, ValueError):
        raise HTTPException(415, "not_an_image")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    name = uuid.uuid4().hex + ".jpg"
    img.save(os.path.join(photo_dir(), name), "JPEG", quality=82, optimize=True)
    return name


def attach(user_id: str, entry_ids: list[int], data: bytes, credit: Optional[str] = None) -> str:
    with db.db() as conn:
        rows = conn.execute(f"SELECT id FROM food_log WHERE user_id = ? AND id IN ({','.join('?' * len(entry_ids))})",
                            (user_id, *entry_ids)).fetchall()
    if len(rows) != len(set(entry_ids)):
        raise HTTPException(404, "entry_not_found")
    name = save_image(data)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with db.db() as conn:
        for eid in set(entry_ids):
            old = conn.execute("SELECT file FROM meal_photo WHERE entry_id = ?", (eid,)).fetchone()
            conn.execute("INSERT OR REPLACE INTO meal_photo (entry_id, user_id, file, created_at, credit) VALUES (?, ?, ?, ?, ?)",
                         (eid, user_id, name, now, credit))
            if old and not conn.execute("SELECT 1 FROM meal_photo WHERE file = ?", (old["file"],)).fetchone():
                remove_file(old["file"])
    return name


@router.post("/log/photo")
async def upload_photo(file: UploadFile = File(...), entry_ids: str = Form(...),
                       user_id: str = Depends(current_user)) -> dict:
    """Attach one plate photo to the meal entries it shows."""
    try:
        ids = [int(x) for x in entry_ids.split(",") if x.strip()][:10]
    except ValueError:
        raise HTTPException(422, "bad_entry_ids")
    if not ids:
        raise HTTPException(422, "bad_entry_ids")
    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(415, "image_required")
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "image_too_large")
    name = attach(user_id, ids, data)
    return {"photo_url": url(name)}


@router.get("/photo/{file}", include_in_schema=False)
def serve_photo(file: str, e: int, s: str):
    if os.path.basename(file) != file or not file.endswith(".jpg"):
        raise HTTPException(404)
    if e < time.time() or not hmac.compare_digest(s, _sig(file, e)):
        raise HTTPException(403, "link_expired_or_invalid")
    path = os.path.join(photo_dir(), file)
    if not os.path.exists(path):
        raise HTTPException(404)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})
