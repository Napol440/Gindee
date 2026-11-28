"""LINE API client helpers: reply/push wrappers (reply-only by default), content download."""

import logging
import os
from contextlib import contextmanager
from typing import Optional

import certifi
from linebot.v3.messaging import (
    ApiClient,
    Configuration,
    Message,
    MessagingApi,
    MessagingApiBlob,
    PushMessageRequest,
    ReplyMessageRequest,
    ShowLoadingAnimationRequest,
)

from app.config import settings

logger = logging.getLogger(__name__)


def _api_configuration() -> Configuration:
    return Configuration(
        access_token=settings.line_channel_access_token,
        ssl_ca_cert=os.environ.get("SSL_CERT_FILE") or certifi.where(),
    )


@contextmanager
def api():
    with ApiClient(_api_configuration()) as client:
        yield MessagingApi(client)


@contextmanager
def blob_api():
    with ApiClient(_api_configuration()) as client:
        yield MessagingApiBlob(client)


def _log_api_error(prefix: str, e: Exception) -> None:
    """Log API failure with LINE's validation details (never logs tokens)."""
    detail = ""
    body = getattr(e, "body", None)
    if isinstance(body, (bytes, bytearray)):
        try:
            body = body.decode("utf-8", "replace")
        except Exception:
            body = None
    if body:
        detail = f" body={body[:500]}"
    status = getattr(e, "status", None)
    logger.warning("%s: %s status=%s%s", prefix, type(e).__name__, status, detail)


def safe_reply(reply_token: str, messages: list[Message]) -> bool:
    """Send a reply. Returns False on failure (reply tokens are one-shot)."""
    try:
        with api() as client:
            client.reply_message(
                ReplyMessageRequest(reply_token=reply_token, messages=messages)
            )
        return True
    except Exception as e:
        _log_api_error("reply failed", e)
        return False


def safe_push(user_id: str, messages: list[Message]) -> bool:
    """Push message: scheduled reminders, caregiver notices, async form results."""
    from app.constants import WEB_USER_PREFIX

    if user_id.startswith(WEB_USER_PREFIX):
        # Web app users have no LINE chat; reminders surface in the app UI.
        return False
    try:
        with api() as client:
            client.push_message(
                PushMessageRequest(to=user_id, messages=messages)
            )
        return True
    except Exception as e:
        _log_api_error("push failed", e)
        return False


def show_loading(user_id: str, seconds: int = 20) -> None:
    """Best-effort loading animation (1:1 chats only)."""
    try:
        with api() as client:
            client.show_loading_animation(
                ShowLoadingAnimationRequest(chat_id=user_id, loading_seconds=seconds)
            )
    except Exception as e:
        logger.debug("loading animation unavailable: %s", type(e).__name__)


def get_message_content(message_id: str) -> Optional[bytes]:
    """Download message content (image/video). Never logs the bytes."""
    try:
        with blob_api() as client:
            data = client.get_message_content(message_id=message_id)
            return bytes(data)
    except Exception as e:
        logger.warning("content download failed: %s", type(e).__name__)
        return None
