"""Meal logging replies for GinDee's built-in LINE callback."""

import asyncio
import logging
import os
import re
from io import BytesIO
from urllib.parse import urlsplit

from fastapi import HTTPException, UploadFile
from linebot.v3.messaging import MessageAction, PostbackAction, QuickReply, QuickReplyItem, TextMessage, URIAction
from linebot.v3.webhooks.models import FollowEvent, ImageMessageContent, MessageEvent, PostbackEvent, TextMessageContent, UserSource
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers

from app import db, line_client
from app.features import food_log
from app.web import api, line_sync

logger = logging.getLogger(__name__)
CONNECT = MessageAction(label="Connect GinDee", text="Connect GinDee")
CREATE_PROFILE = MessageAction(label="Create profile", text="Profile")
EDIT_PROFILE = MessageAction(label="Edit profile", text="Profile")
OPEN = MessageAction(label="Open GinDee", text="Open GinDee")
FORGET_PROFILE = MessageAction(label="Forget profile", text="Forget profile")
PROFILE_RESET_PREFIX = "gindee:forget-profile:"
SUMMARY = MessageAction(label="Today's summary", text="Today's summary")
SEND_MEAL = "Send a food photo or describe what you ate."
WELCOME = (
    "🥗 Hello! I’m your personal nutrition assistant.\n\n"
    "✨ Tap Connect GinDee to sync your diary with the website.\n"
    "📸 Send a meal photo or type what you ate for a nutrition estimate and a tip.\n"
    "✅ Tap Log meal to save it, or send Today to see what you’ve logged.\n\n"
    "Send Help any time to see these steps again."
)
USE_FORGET = "To disconnect this LINE account and reset your diary, use Forget profile."
COACH_TIP_TIMEOUT = 15
FETCHING_DELAY = 2.0


def _reply(text, *actions):
    quick_reply = QuickReply(items=[QuickReplyItem(action=action) for action in actions]) if actions else None
    return TextMessage(text=text[:4500], quick_reply=quick_reply)


def _with_diary_shortcuts(reply):
    items = reply.quick_reply.items if reply.quick_reply else []
    labels = {item.action.label for item in items}
    shortcuts = [QuickReplyItem(action=action) for action in (SUMMARY, OPEN) if action.label not in labels]
    reply.quick_reply = QuickReply(items=[*items, *shortcuts])
    return reply


async def _profile_action(user_id):
    if await run_in_threadpool(food_log._get_profile, user_id):
        return EDIT_PROFILE
    return CREATE_PROFILE


async def _diary_reply(user_id, text):
    connected = await run_in_threadpool(line_sync.is_connected, user_id)
    profile = await _profile_action(user_id)
    profile_actions = (profile, FORGET_PROFILE) if connected or profile is EDIT_PROFILE else (profile,)
    if connected:
        if text == WELCOME:
            text = text.replace("Tap Connect GinDee to sync your diary with the website.",
                                "Tap Open GinDee to view your synced diary.")
        return _reply(text, *profile_actions)
    return _reply(text, CONNECT, *profile_actions)


async def _website_link(user_id, *, profile=False):
    origin = os.environ.get("GINDEE_BASE_URL", "").rstrip("/")
    parsed = urlsplit(origin)
    retry = await _profile_action(user_id) if profile else OPEN
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.path or parsed.query or parsed.fragment):
        logger.warning("Set GINDEE_BASE_URL to the public HTTPS website origin")
        return _reply("Website sign-in is unavailable right now. Please try again later.", retry)
    token = (await run_in_threadpool(line_sync.issue_link, user_id))["token"]
    link = f"{origin}/#line-link={token}"
    if profile:
        return _reply(
            f"Open GinDee to {'edit your profile' if retry is EDIT_PROFILE else 'create your profile'}. "
            "This one-time link expires in five minutes.",
            URIAction(label=retry.label, uri=link + "&open=profile"),
        )
    return _reply(
        "Open your GinDee diary with this one-time link. It expires in five minutes.",
        URIAction(label="Open GinDee", uri=link),
    )


def _nutrition(item):
    return (
        f"{item['kcal']:g} kcal · {item['protein_g']:g} g protein · "
        f"{item['carbs_g']:g} g carbs · {item['fat_g']:g} g fat"
    )


def _download_image(message_id):
    with line_client.blob_api() as client:
        response = client.get_message_content_with_http_info(message_id, _request_timeout=30)
    mime = (response.headers.get("Content-Type") or "image/jpeg").split(";", 1)[0]
    return UploadFile(BytesIO(response.data), headers=Headers({"content-type": mime}))


async def _estimate_photo(message_id, user_id):
    image = await run_in_threadpool(_download_image, message_id)
    try:
        return await line_sync.scan_photo(message_id, image, user_id)
    finally:
        await image.close()


async def _meal_reply_with_status(message_id, user_id, estimate, *, show_status):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + FETCHING_DELAY
    estimate_result = await estimate
    if estimate_result.get("already_logged"):
        return _reply("Already in your GinDee diary.")
    if not estimate_result["is_food"]:
        return _reply("GinDee couldn't identify a meal. Try a clearer photo or description.")

    result = asyncio.create_task(_meal_reply(message_id, user_id, estimate_result["items"]))
    try:
        if show_status:
            await asyncio.wait({result}, timeout=max(0, deadline - loop.time()))
            if not result.done():
                # A separate push preserves the reply token for the estimate.
                await run_in_threadpool(line_client.safe_push, user_id, [_with_diary_shortcuts(_reply("Fetching..."))])
        return await result
    finally:
        if not result.done():
            result.cancel()
            await asyncio.gather(result, return_exceptions=True)


async def _message_reply(message, user_id, *, show_status):
    if isinstance(message, ImageMessageContent):
        return await _meal_reply_with_status(
            message.id, user_id, _estimate_photo(message.id, user_id), show_status=show_status,
        )
    if isinstance(message, TextMessageContent):
        text = message.text.strip()
        command = text.casefold().removeprefix("/").strip()
        if command in {"help", "start"}:
            return await _diary_reply(user_id, WELCOME)
        if command in {"connect gindee", "open gindee"}:
            return await _website_link(user_id)
        if command in {"profile", "create profile", "edit profile"}:
            return await _website_link(user_id, profile=True)
        if command == "forget profile":
            token = await run_in_threadpool(line_sync.request_profile_reset, user_id)
            return _reply(
                "Permanently delete your GinDee profile, saved meals and meal photos, and sign out on all devices? "
                "This gives you an empty diary. Exercise and medicine records stay saved. "
                "This confirmation expires in five minutes.",
                PostbackAction(label="Confirm reset", data=PROFILE_RESET_PREFIX + token),
            )
        if command == "log meal":
            return _reply("Tap Log meal under a KinDee estimate to save it.")
        if command == "sign out":
            return _reply(USE_FORGET, FORGET_PROFILE)
        if command in {"today", "today's summary", "today’s summary"}:
            day = await run_in_threadpool(line_sync.today, user_id)
            entries = day["entries"]
            if not entries:
                return await _diary_reply(user_id, "Your GinDee diary has no meals for today.")
            lines = [f"Today's diary · {day['date']}", _nutrition(day["totals"])]
            lines.extend(f"{item['time']} · {item['name_en']} · {item['kcal']:g} kcal" for item in entries[:15])
            if len(entries) > 15:
                lines.append(f"+ {len(entries) - 15} more in GinDee")
            return await _diary_reply(user_id, "\n".join(lines))
        if command.startswith("goal="):
            return await _diary_reply(user_id, "You can set your nutrition goal in GinDee.")
        if text.startswith("/"):
            return _reply("I don’t recognize that command. Send Help to see what I can do.")
        food = text.partition("|")[0].strip()
        if len(food) < 2:
            return _reply(SEND_MEAL)
        body = line_sync.DescribeIn(text=food[:300], message_id=message.id)
        return await _meal_reply_with_status(
            message.id, user_id, line_sync.estimate_text(body, user_id), show_status=show_status,
        )
    return _reply(SEND_MEAL)


async def _meal_reply(message_id, user_id, items):
    lines = ["KinDee Estimate"]
    lines.extend(f"{item['name_en']} · {_nutrition(item)}" for item in items)
    lang = await run_in_threadpool(db.get_lang, user_id)
    try:
        body = api.CoachIn(items=items, lang=lang)
        # The estimate and its Log meal action still work if coaching is slow or unavailable.
        async with asyncio.timeout(COACH_TIP_TIMEOUT):
            coaching = await api.coach(body, user_id)
        if coaching.get("tip"):
            label = "เคล็ดลับ" if lang == "th" else "Tip"
            lines.extend(("", f"{label}: {coaching['tip']}"))
    except (HTTPException, TimeoutError) as exc:
        logger.info("LINE meal tip unavailable (%s)", type(exc).__name__)
    return _reply("\n".join(lines), PostbackAction(label="Log meal", data=f"gindee:log:{message_id}"))


async def handle_event(event):
    reply_token = getattr(event, "reply_token", None)
    if not reply_token:
        return
    try:
        if isinstance(event, FollowEvent):
            if isinstance(event.source, UserSource) and event.source.user_id:
                reply = await _diary_reply(event.source.user_id, WELCOME)
            else:
                reply = _reply(WELCOME, CONNECT, SUMMARY, CREATE_PROFILE)
        elif isinstance(event, (MessageEvent, PostbackEvent)):
            if not isinstance(event.source, UserSource) or not event.source.user_id:
                reply = _reply("Please message me in a one-to-one chat.")
            elif isinstance(event, MessageEvent):
                reply = await _message_reply(
                    event.message, event.source.user_id,
                    show_status=not event.delivery_context.is_redelivery,
                )
            elif (event.postback.data or "").startswith(PROFILE_RESET_PREFIX):
                token = event.postback.data.removeprefix(PROFILE_RESET_PREFIX)
                reset = await run_in_threadpool(line_sync.forget_profile, event.source.user_id, token)
                if reset:
                    reply = await _diary_reply(
                        event.source.user_id, "Your profile and diary have been reset. Tap Create profile to start again.",
                    )
                else:
                    reply = _reply("This reset confirmation is no longer valid. Tap Forget profile to try again.",
                                   FORGET_PROFILE)
            elif event.postback.data == "gindee:signout":
                reply = _reply(USE_FORGET, FORGET_PROFILE)
            else:
                match = re.fullmatch(r"gindee:log:([0-9]{1,32})", event.postback.data or "")
                if not match:
                    return
                try:
                    result = await run_in_threadpool(line_sync.confirm, match[1], event.source.user_id)
                except HTTPException as exc:
                    if exc.status_code not in (404, 410):
                        raise
                    reply = _reply("This estimate expired. Send your meal again to log it.")
                else:
                    text = ("Already in your GinDee diary." if result.get("already_logged")
                            else "✅ Added to your GinDee diary.")
                    reply = await _diary_reply(event.source.user_id, text)
        else:
            return
    except Exception as exc:
        logger.warning("LINE meal processing failed (%s)", type(exc).__name__)
        reply = _reply("GinDee couldn't complete that request. Please try again.")
    if isinstance(event.source, UserSource) and event.source.user_id:
        _with_diary_shortcuts(reply)
    await run_in_threadpool(line_client.safe_reply, reply_token, [reply])
