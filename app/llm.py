"""OpenAI nutrition and medicine requests with defensive JSON parsing."""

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


def _image_url(image_bytes: bytes, mime: str) -> str:
    b64 = base64.b64encode(image_bytes).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _call_medicine_vision_llm(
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
        content.append({"type": "image_url", "image_url": {"url": _image_url(image_bytes, image_mime)}})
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
        for wait in (2, 5, None):  # brief back-off when OpenAI rate-limits (429)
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


def _openai_response(
    system_prompt: str,
    user_text: str,
    image_bytes: Optional[bytes] = None,
    image_mime: str = "image/jpeg",
    *,
    timeout: float = FIRST_TIMEOUT,
    max_tokens: int = 2400,
    web_search: bool = False,
) -> Optional[dict]:
    if not settings.openai_api_key:
        return None
    content = [{"type": "input_text", "text": user_text + "\n\nReturn a JSON object."}]
    if image_bytes is not None:
        content.append({
            "type": "input_image", "image_url": _image_url(image_bytes, image_mime), "detail": "auto",
        })
    payload: dict[str, Any] = {
        "model": settings.openai_model,
        "instructions": system_prompt,
        "input": [{"role": "user", "content": content}],
        "max_output_tokens": max_tokens,
        "store": False,
        "text": {"format": {"type": "json_object"}},
    }
    if settings.openai_model == "gpt-6-luna":
        payload["reasoning"] = {"effort": "none"}
    elif settings.openai_model == "gpt-6.1-terra":
        payload["reasoning"] = {"effort": "low"}
    if web_search:
        payload.update(
            tools=[{
                "type": "web_search",
                "search_context_size": "medium",
                "user_location": {"type": "approximate", "country": "TH", "timezone": "Asia/Bangkok"},
            }],
            tool_choice="required",
            include=["web_search_call.action.sources"],
        )
    try:
        waits = (2, 5, None) if web_search else (None,)
        for wait in waits:
            response = httpx.post(
                "https://api.openai.com/v1/responses",
                json=payload,
                headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                timeout=timeout,
            )
            if response.status_code != 429 or wait is None:
                break
            logger.info("OpenAI web search rate-limited, retrying in %ss", wait)
            time.sleep(wait)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict) or data.get("status") != "completed":
            logger.warning("OpenAI nutrition response did not complete")
            return None
        return data
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("OpenAI nutrition request failed: %s", type(exc).__name__)
        return None


def _output_text(response: dict) -> str:
    return "".join(
        part.get("text", "")
        for item in response.get("output", []) if item.get("type") == "message"
        for part in item.get("content", []) if part.get("type") == "output_text"
    )


def call_vision_llm(
    system_prompt: str,
    user_text: str,
    image_bytes: Optional[bytes] = None,
    image_mime: str = "image/jpeg",
    timeout: float = FIRST_TIMEOUT,
    max_tokens: int = 2400,
) -> Optional[str]:
    if not settings.openai_api_key:
        if settings.demo_mode:
            from app import demo
            return demo.fake_reply(system_prompt, user_text, image_bytes)
        return None
    data = _openai_response(system_prompt, user_text, image_bytes, image_mime,
                            timeout=timeout, max_tokens=max_tokens)
    if data is None:
        return None
    return _output_text(data) or None


def _call_vision_json(request, system_prompt, user_text, image_bytes, image_mime):
    content = request(system_prompt, user_text, image_bytes, image_mime)
    parsed = extract_json_object(content) if content else None
    if parsed is not None or (content is None and not image_bytes):
        return parsed
    reminder = (user_text + "\n\nIMPORTANT: Return ONLY the raw JSON object. "
                "No markdown fences, no commentary.").strip()
    retry = request(system_prompt, reminder, image_bytes, image_mime, timeout=RETRY_TIMEOUT)
    return extract_json_object(retry) if retry else None


def call_vision_json(system_prompt: str, user_text: str, image_bytes: bytes,
                     image_mime: str = "image/jpeg") -> Optional[dict]:
    return _call_vision_json(call_vision_llm, system_prompt, user_text, image_bytes, image_mime)


def call_medicine_vision_json(system_prompt: str, user_text: str, image_bytes: bytes,
                              image_mime: str = "image/jpeg") -> Optional[dict]:
    return _call_vision_json(_call_medicine_vision_llm, system_prompt, user_text, image_bytes, image_mime)


def call_text_json(system_prompt: str, user_text: str) -> Optional[dict]:
    return _call_vision_json(call_vision_llm, system_prompt, user_text, None, "image/jpeg")


def search_food_json(system_prompt: str, user_text: str) -> Optional[dict]:
    data = _openai_response(system_prompt, user_text, timeout=90, max_tokens=4000, web_search=True)
    if not data:
        return None
    searches = [item for item in data.get("output", [])
                if item.get("type") == "web_search_call" and item.get("status") == "completed"]
    if not searches:
        return None
    result = extract_json_object(_output_text(data))
    if not result or not isinstance(result.get("foods"), list):
        return None
    sources = {
        source.get("url")
        for search in searches for source in search.get("action", {}).get("sources", [])
    }
    for food in result["foods"]:
        if isinstance(food, dict) and str(food.get("source_url") or "") not in sources:
            food["source_url"] = None
    return result
