"""Shared OpenAI vision/chat helper with defensive JSON parsing."""

import base64
import json
import logging
import re
from typing import Any, Optional

import time

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

FIRST_TIMEOUT = 30.0
RETRY_TIMEOUT = 20.0

_FENCE_RE = re.compile(r"^```[a-zA-Z]*\s*\n?|\n?```$", re.MULTILINE)


def strip_code_fences(text: str) -> str:
    return _FENCE_RE.sub("", text.strip()).strip()


def extract_json_object(text: str) -> Optional[dict]:
    """Parse a JSON object from model output; strip fences, tolerate prose around it."""
    if not text:
        return None
    cleaned = strip_code_fences(text)
    try:
        obj = json.loads(cleaned)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        obj = json.loads(cleaned[start:end + 1])
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        return None


def _image_part(image_bytes: bytes, mime: str = "image/jpeg") -> dict:
    b64 = base64.b64encode(image_bytes).decode("ascii")
    return {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}


def call_vision_llm(
    system_prompt: str,
    user_text: str,
    image_bytes: Optional[bytes] = None,
    image_mime: str = "image/jpeg",
    timeout: float = FIRST_TIMEOUT,
    model: Optional[str] = None,
    max_tokens: int = 1200,
) -> Optional[str]:
    """Single chat-completions call. Returns raw content or None on error.

    Never logs image bytes or the API key.
    """
    if not settings.openai_api_key:
        if settings.demo_mode:
            from app import demo
            return demo.fake_reply(system_prompt, user_text, image_bytes)
        logger.warning("OPENAI_API_KEY not set")
        return None
    content: list[dict[str, Any]] = []
    if image_bytes is not None:
        content.append(_image_part(image_bytes, image_mime))
    if user_text:
        content.append({"type": "text", "text": user_text})
    payload = {
        "model": model or settings.openai_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": content},
        ],
        "max_completion_tokens": max_tokens,
        "reasoning_effort": "none",
    }
    headers = {
        "Authorization": f"Bearer {settings.openai_api_key}",
        "Content-Type": "application/json",
    }
    try:
        for wait in (2, 5, None):  # brief back-off when the API rate-limits (429)
            resp = httpx.post(
                "https://api.openai.com/v1/chat/completions",
                json=payload,
                headers=headers,
                timeout=timeout,
            )
            if resp.status_code != 429 or wait is None:
                break
            logger.info("LLM rate-limited, retrying in %ss", wait)
            time.sleep(wait)
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
        logger.warning("LLM call failed: %s", type(e).__name__)
        return None


def call_vision_json(
    system_prompt: str,
    user_text: str,
    image_bytes: Optional[bytes] = None,
    image_mime: str = "image/jpeg",
) -> Optional[dict]:
    """Call the LLM and parse JSON; one retry on invalid JSON, then None."""
    content = call_vision_llm(system_prompt, user_text, image_bytes, image_mime)
    parsed = extract_json_object(content) if content else None
    if parsed is not None:
        return parsed
    if content is None and not image_bytes:
        return None
    # Retry once with a stricter reminder.
    reminder = (user_text + "\n\nIMPORTANT: Return ONLY the raw JSON object. "
                "No markdown fences, no commentary.").strip()
    content2 = call_vision_llm(
        system_prompt, reminder, image_bytes, image_mime, timeout=RETRY_TIMEOUT
    )
    return extract_json_object(content2) if content2 else None


def call_text_json(system_prompt: str, user_text: str,
                   timeout: float = FIRST_TIMEOUT, model: Optional[str] = None,
                   max_tokens: int = 1200) -> Optional[dict]:
    """Text-only JSON call with one retry."""
    content = call_vision_llm(system_prompt, user_text, None, timeout=timeout, model=model, max_tokens=max_tokens)
    parsed = extract_json_object(content) if content else None
    if parsed is not None:
        return parsed
    reminder = (user_text + "\n\nIMPORTANT: Return ONLY the raw JSON object. "
                "No markdown fences, no commentary.").strip()
    content2 = call_vision_llm(system_prompt, reminder, None,
                               timeout=RETRY_TIMEOUT, model=model, max_tokens=max_tokens)
    return extract_json_object(content2) if content2 else None



def call_responses_json(
    system_prompt: str,
    user_text: str,
    timeout: float = FIRST_TIMEOUT,
    model: Optional[str] = None,
    max_tokens: int = 1200,
    web_search: bool = False,
) -> Optional[dict]:
    """Call the Responses API and return a parsed JSON object.

    Food Search uses the hosted web-search tool; other model tasks continue to
    use Chat Completions. The API key and any user data are never logged.
    """
    if not settings.openai_api_key:
        logger.warning("OPENAI_API_KEY not set")
        return None
    payload: dict[str, Any] = {
        "model": model or settings.openai_model,
        "input": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_text},
        ],
        "max_output_tokens": max_tokens,
        "reasoning": {"effort": "none"},
        "text": {"format": {"type": "json_object"}},
    }
    if web_search:
        payload["tools"] = [{
            "type": "web_search",
            "search_context_size": "medium",
            "user_location": {"type": "approximate", "country": "TH", "timezone": "Asia/Bangkok"},
        }]
        payload["tool_choice"] = "required"
    headers = {"Authorization": f"Bearer {settings.openai_api_key}", "Content-Type": "application/json"}
    try:
        for wait in (2, 5, None):
            resp = httpx.post("https://api.openai.com/v1/responses", json=payload,
                              headers=headers, timeout=timeout)
            if resp.status_code != 429 or wait is None:
                break
            logger.info("OpenAI API rate-limited, retrying in %ss", wait)
            time.sleep(wait)
        resp.raise_for_status()
        data = resp.json()
        parts = [part.get("text", "")
                 for item in data.get("output", []) if item.get("type") == "message"
                 for part in item.get("content", []) if part.get("type") == "output_text"]
        return extract_json_object("".join(parts))
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
        logger.warning("OpenAI Responses call failed: %s", type(exc).__name__)
        return None


def call_coach_json(system_prompt: str, user_text: str) -> Optional[dict]:
    """Use the same coaching provider for the website and LINE."""
    if settings.openai_api_key or not settings.gemini_coach_api_key:
        return call_text_json(system_prompt, user_text)

    try:
        response = httpx.post(
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent",
            headers={"x-goog-api-key": settings.gemini_coach_api_key},
            json={
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"parts": [{"text": user_text}]}],
                "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": 1200},
            },
            timeout=12.0,
        )
        response.raise_for_status()
        parts = response.json()["candidates"][0]["content"]["parts"]
        return extract_json_object("".join(part.get("text", "") for part in parts if not part.get("thought")))
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
        logger.warning("Gemini coaching call failed: %s", type(exc).__name__)
        return None
