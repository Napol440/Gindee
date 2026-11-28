"""Username/password web authentication; LINE sign-in uses the bot's one-time link flow."""

import hashlib
import hmac
import re
import secrets
import time
import uuid

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from urllib.parse import urlsplit

from app import db
from app.config import settings
from app.constants import WEB_USER_PREFIX

router = APIRouter(prefix="/api/auth", tags=["authentication"])
COOKIE = "gindee_auth_session"
SESSION_TTL = 30 * 86400
LOGIN_FAILURE_LIMIT = 8
LOGIN_WINDOW = 15 * 60
PBKDF2_ROUNDS = 310_000


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _password_hash(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${PBKDF2_ROUNDS}${salt.hex()}${digest.hex()}"


def _password_matches(password: str, encoded: str) -> bool:
    try:
        algorithm, rounds, salt_hex, expected = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                     bytes.fromhex(salt_hex), int(rounds)).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def _secure_request(request: Request) -> bool:
    return (request.url.scheme == "https"
            or request.headers.get("x-forwarded-proto", "").lower() == "https"
            or settings.gindee_base_url.lower().startswith("https://"))


def session_user(token: str | None) -> str | None:
    if not token:
        return None
    with db.db() as conn:
        row = conn.execute(
            "SELECT user_id FROM web_auth_session WHERE token = ? AND expires > ?",
            (_digest(token), int(time.time())),
        ).fetchone()
    return row["user_id"] if row else None


def _new_session(user_id: str, response: Response, request: Request) -> None:
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with db.db() as conn:
        conn.execute("DELETE FROM web_auth_session WHERE expires <= ?", (now,))
        conn.execute("INSERT INTO web_auth_session VALUES (?, ?, ?)",
                     (_digest(token), user_id, now + SESSION_TTL))
    secure = _secure_request(request)
    response.set_cookie(COOKIE, token, max_age=SESSION_TTL, secure=secure,
                        httponly=True, samesite="lax", path="/")


def _account_payload(user_id: str) -> dict:
    with db.db() as conn:
        row = conn.execute("SELECT username, line_sub FROM web_account WHERE user_id = ?",
                           (user_id,)).fetchone()
    return {"ok": True, "username": row["username"] if row else None,
            "line_connected": bool(row and row["line_sub"])}


class CredentialsIn(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=10, max_length=128)
    device_id: str | None = None

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        value = value.strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]{3,32}", value):
            raise ValueError("Use 3–32 letters, numbers, dots, dashes, or underscores")
        return value


class PasswordChangeIn(BaseModel):
    current_password: str = Field(min_length=10, max_length=128)
    new_password: str = Field(min_length=10, max_length=128)


def _rate_limited(username: str) -> bool:
    now = int(time.time())
    key = _digest(username.casefold())
    with db.db() as conn:
        row = conn.execute("SELECT failures, window_started FROM web_login_attempt WHERE username_key = ?",
                           (key,)).fetchone()
    return bool(row and row["window_started"] > now - LOGIN_WINDOW and row["failures"] >= LOGIN_FAILURE_LIMIT)


def _record_login_failure(username: str, success: bool = False) -> None:
    now = int(time.time())
    key = _digest(username.casefold())
    with db.db() as conn:
        row = conn.execute("SELECT failures, window_started FROM web_login_attempt WHERE username_key = ?",
                           (key,)).fetchone()
        if success:
            conn.execute("DELETE FROM web_login_attempt WHERE username_key = ?", (key,))
        elif not row or row["window_started"] <= now - LOGIN_WINDOW:
            conn.execute("INSERT OR REPLACE INTO web_login_attempt VALUES (?, 1, ?)", (key, now))
        else:
            conn.execute("UPDATE web_login_attempt SET failures = failures + 1 WHERE username_key = ?", (key,))


@router.get("/config")
def auth_config() -> dict:
    url = settings.line_bot_url.strip()
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname not in {"line.me", "lin.ee"}:
        url = ""
    return {"line_bot_url": url}


@router.get("/me")
def auth_me(request: Request) -> dict:
    user_id = session_user(request.cookies.get(COOKIE))
    if not user_id:
        from app.web.line_sync import session_user as line_session_user

        user_id = line_session_user(request.cookies.get("gindee_line_session"))
    if not user_id:
        raise HTTPException(401, "authentication_required")
    payload = _account_payload(user_id)
    if not payload["line_connected"] and user_id.startswith("U"):
        payload["line_connected"] = True
    return payload


@router.post("/register")
def register(body: CredentialsIn, request: Request, response: Response) -> dict:
    if not body.device_id:
        raise HTTPException(422, "device_id_required")
    try:
        device_id = str(uuid.UUID(body.device_id))
    except (ValueError, AttributeError) as exc:
        raise HTTPException(422, "invalid_device_id") from exc
    user_id = WEB_USER_PREFIX + device_id
    now = int(time.time())
    with db.db() as conn:
        if conn.execute("SELECT 1 FROM web_account WHERE username = ? COLLATE NOCASE",
                        (body.username,)).fetchone():
            raise HTTPException(409, "username_taken")
        row = conn.execute("SELECT user_id, password_hash, line_sub FROM web_account WHERE user_id = ?",
                           (user_id,)).fetchone()
        if row:
            if row["password_hash"]:
                raise HTTPException(409, "device_already_registered")
            conn.execute("UPDATE web_account SET username = ?, password_hash = ? WHERE user_id = ?",
                         (body.username, _password_hash(body.password), user_id))
        else:
            conn.execute("INSERT INTO web_account (user_id, username, password_hash, created_at) VALUES (?, ?, ?, ?)",
                         (user_id, body.username, _password_hash(body.password), now))
    _new_session(user_id, response, request)
    return _account_payload(user_id)


@router.post("/login")
def login(body: CredentialsIn, request: Request, response: Response) -> dict:
    if _rate_limited(body.username):
        raise HTTPException(429, "too_many_login_attempts")
    with db.db() as conn:
        row = conn.execute("SELECT user_id, password_hash FROM web_account WHERE username = ? COLLATE NOCASE",
                           (body.username.strip(),)).fetchone()
    if row and row["password_hash"]:
        password_ok = _password_matches(body.password, row["password_hash"])
    else:
        hashlib.pbkdf2_hmac("sha256", body.password.encode("utf-8"), b"gindee-dummy-salt", PBKDF2_ROUNDS)
        password_ok = False
    valid = bool(row and row["password_hash"] and password_ok)
    if not valid:
        _record_login_failure(body.username)
        raise HTTPException(401, "invalid_credentials")
    _record_login_failure(body.username, success=True)
    _new_session(row["user_id"], response, request)
    return _account_payload(row["user_id"])


@router.post("/password")
def change_password(body: PasswordChangeIn, request: Request) -> dict:
    token = request.cookies.get(COOKIE)
    user_id = session_user(token)
    if not user_id or not token:
        raise HTTPException(401, "authentication_required")
    with db.db() as conn:
        row = conn.execute("SELECT password_hash FROM web_account WHERE user_id = ?", (user_id,)).fetchone()
        if not row or not row["password_hash"] or not _password_matches(body.current_password, row["password_hash"]):
            raise HTTPException(401, "invalid_current_password")
        conn.execute("UPDATE web_account SET password_hash = ? WHERE user_id = ?",
                     (_password_hash(body.new_password), user_id))
        conn.execute("DELETE FROM web_auth_session WHERE user_id = ? AND token != ?",
                     (user_id, _digest(token)))
    return {"ok": True}


@router.post("/logout")
def logout(request: Request, response: Response) -> dict:
    token = request.cookies.get(COOKIE)
    if token:
        with db.db() as conn:
            conn.execute("DELETE FROM web_auth_session WHERE token = ?", (_digest(token),))
    secure = _secure_request(request)
    response.delete_cookie(COOKIE, path="/", secure=secure,
                           httponly=True, samesite="lax")
    line_token = request.cookies.get("gindee_line_session")
    if line_token:
        with db.db() as conn:
            conn.execute("DELETE FROM line_web_session WHERE token = ?", (_digest(line_token),))
    response.delete_cookie("gindee_line_session", path="/api", secure=secure,
                           httponly=True, samesite="lax")
    return {"ok": True}


