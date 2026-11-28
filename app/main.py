"""Gindee: FastAPI app serving the web app, its JSON API and the LINE webhook.

Event routing:
- postback -> registry.dispatch
- image    -> food_scan / scan_medicine (by conversation state)
- video    -> video_verify
- text     -> lang detection + onboarding / target-edit text handlers
- follow   -> welcome message
"""

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Optional

from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from linebot.v3.messaging import TextMessage
from linebot.v3.webhook import InvalidSignatureError, WebhookParser
from linebot.v3.webhooks.models import (
    Event,
    FollowEvent,
    ImageMessageContent,
    MessageEvent,
    PostbackEvent,
    TextMessageContent,
    VideoMessageContent,
)

from app import db, line_client, registry, scheduler
from app.config import settings
from app.web.api import router as web_router
from app.web.auth import router as auth_router
from app.web.line_sync import router as line_sync_router
from app.web.exercise import router as exercise_router
from app.web.plan import router as plan_router
from app.web.circle import router as circle_router
from app.web.game import router as game_router
from app.web.premium import router as premium_router
from app.web.photos import router as photos_router
from app.web.foodsearch import router as foodsearch_router
from app.constants import (
    STATE_AWAITING_FOOD_PHOTO,
    STATE_AWAITING_EXERCISE_LOG,
    STATE_AWAITING_FORM_VIDEO,
    STATE_DETAILS_TEXT_EDIT,
    STATE_AWAITING_MEDICINE_PHOTO,
    STATE_LOG_ONBOARDING,
    STATE_LOG_TARGET_EDIT,
)
from app.features import (
    food_log,
    food_scan,
    exercise_log,
    form_check,
    line_meals,
    scan_medicine,
    video_verify,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

parser = WebhookParser(settings.line_channel_secret)

WELCOME_TH = (
    "สวัสดีค่ะ! ยินดีต้อนรับสู่ Gindee 🎉\n"
    "ฉันช่วยเรื่องสแกนอาหาร บันทึกแคลอรี่ เตือนกินยา "
    "และยืนยันการกินยาด้วยวิดีโอ\n\n"
    "พิมพ์ 'ฟอร์ม' เพื่อตรวจท่าออกกำลังกายจากวิดีโอ\n"
    "แตะปุ่มเมนูด้านล่างเพื่อเริ่มได้เลยค่ะ"
)
WELCOME_EN = (
    "Hello! Welcome to Gindee 🎉\n"
    "I can scan meals, track calories, remind you about medicine, "
    "and verify doses with a short video.\n\n"
    "Type \"form\" to check an exercise video.\n"
    "Tap a menu button below to get started."
)
NO_STATE_TH = "กรุณาแตะปุ่มเมนูก่อนแล้วส่งข้อความ/รูปมาได้เลยนะคะ"
NO_STATE_EN = "Please tap a menu button first, then send your message or photo."
UNKNOWN_ACTION_TH = "ขออภัย ไม่เข้าใจคำสั่งนี้ กรุณาลองใหม่อีกครั้ง"
UNKNOWN_ACTION_EN = "Sorry, I didn't understand that. Please try again."


def _detect_lang(text: str) -> Optional[str]:
    """Thai chars -> 'th', Latin letters -> 'en', digits/emoji only -> None."""
    has_thai = any("\u0e00" <= ch <= "\u0e7f" for ch in text)
    if has_thai:
        return "th"
    has_latin = any(("a" <= ch.lower() <= "z") for ch in text if ch.isalpha())
    return "en" if has_latin else None


def _update_lang(user_id: str, text: str) -> None:
    lang = _detect_lang(text)
    if lang and lang != db.get_lang(user_id):
        db.set_lang(user_id, lang)


def _user_id(event: Event) -> Optional[str]:
    src = getattr(event, "source", None)
    return getattr(src, "user_id", None) if src else None


# ---------------------------------------------------------------------------
# Event handlers
# ---------------------------------------------------------------------------


def _handle_postback(event: PostbackEvent, user_id: str) -> None:
    data = event.postback.data if event.postback else ""
    action, params = registry.parse_postback_data(data or "")
    if not action:
        return
    if not registry.dispatch(action, event, params):
        lang = db.get_lang(user_id)
        text = UNKNOWN_ACTION_TH if lang == "th" else UNKNOWN_ACTION_EN
        line_client.safe_reply(event.reply_token, [TextMessage(text=text)])


def _handle_text(event: MessageEvent, user_id: str) -> None:
    text = (event.message.text or "").strip()
    if not text:
        return
    if not form_check.is_command(text):
        _update_lang(user_id, text)
    state, _ = db.get_state(user_id)
    if state == STATE_LOG_ONBOARDING:
        food_log.onboard_text(event, text)
        return
    if state == STATE_DETAILS_TEXT_EDIT:
        food_log.details_text_edit(event, text)
        return
    if state == STATE_LOG_TARGET_EDIT:
        food_log.set_target_text(event, text)
        return
    if state == STATE_AWAITING_FORM_VIDEO and form_check.is_cancel(text):
        form_check.cancel(event, {})
        return
    if state == STATE_AWAITING_FOOD_PHOTO:
        food_scan.handle_text(event, user_id, text)
        return
    if state == STATE_AWAITING_EXERCISE_LOG:
        exercise_log.handle_text(event, user_id, text)
        return
    if state in (None, STATE_AWAITING_FORM_VIDEO):
        if form_check.start(event, user_id, text):
            return
    # No menu state: treat a typed meal ("ข้าวผัดกะเพรา 1 จาน") as a food log estimate.
    if state is None and settings.openai_api_key and len(text) >= 3:  # real AI only, not the demo stand-in
        if food_scan.handle_text(event, user_id, text, free_text=True):
            return
    lang = db.get_lang(user_id)
    text_out = NO_STATE_TH if lang == "th" else NO_STATE_EN
    line_client.safe_reply(event.reply_token, [TextMessage(text=text_out)])


def _handle_image(event: MessageEvent, user_id: str) -> None:
    state, _ = db.get_state(user_id)
    if state == STATE_AWAITING_FOOD_PHOTO:
        food_scan.handle_image(event, user_id)
        return
    if state == STATE_AWAITING_MEDICINE_PHOTO:
        scan_medicine.handle_image(event, user_id)
        return
    lang = db.get_lang(user_id)
    text = NO_STATE_TH if lang == "th" else NO_STATE_EN
    line_client.safe_reply(event.reply_token, [TextMessage(text=text)])


def _handle_video(event: MessageEvent, user_id: str) -> None:
    state, data = db.get_state(user_id)
    if state == STATE_AWAITING_FORM_VIDEO:
        movement = (data or {}).get("movement") or "push_up"
        form_check.handle_video(event, user_id, movement)
        return
    video_verify.handle_video(event, user_id)


def _handle_follow(event: FollowEvent, user_id: str) -> None:
    lang = db.get_lang(user_id)
    text = WELCOME_TH if lang == "th" else WELCOME_EN
    line_client.safe_reply(event.reply_token, [TextMessage(text=text)])


def handle_event(event: Event) -> None:
    user_id = _user_id(event)
    if not user_id:
        return  # group/room/broadcast without a user — ignore
    try:
        if isinstance(event, PostbackEvent):
            _handle_postback(event, user_id)
        elif isinstance(event, MessageEvent):
            msg = event.message
            if isinstance(msg, TextMessageContent):
                _handle_text(event, user_id)
            elif isinstance(msg, ImageMessageContent):
                _handle_image(event, user_id)
            elif isinstance(msg, VideoMessageContent):
                _handle_video(event, user_id)
            # other content types (sticker/audio/file) — ignored
        elif isinstance(event, FollowEvent):
            _handle_follow(event, user_id)
    except Exception:
        logger.exception("event handling failed (type=%s)", getattr(event, "type", "?"))


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------


@asynccontextmanager
async def lifespan(app: FastAPI):
    import os

    os.makedirs(os.path.dirname(settings.db_path) or ".", exist_ok=True)
    db.init_db()
    if settings.line_rich_menu_auto_create and settings.line_channel_access_token:
        try:
            from scripts.create_rich_menu import main as ensure_rich_menu
            await asyncio.to_thread(ensure_rich_menu, ensure=True)
        except Exception:
            logger.exception("rich menu bootstrap failed; app startup will continue")
    task = asyncio.create_task(scheduler.scheduler_loop())
    logger.info("app started")
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        logger.info("app stopped")


app = FastAPI(title="Gindee", lifespan=lifespan)
app.include_router(web_router)
app.include_router(auth_router)
app.include_router(line_sync_router)
app.include_router(exercise_router)
app.include_router(plan_router)
app.include_router(circle_router)
app.include_router(game_router)
app.include_router(premium_router)
app.include_router(photos_router)
app.include_router(foodsearch_router)

STATIC_DIR = Path(__file__).resolve().parent / "web" / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}


@app.post("/webhook")
async def webhook(request: Request) -> Response:
    signature = request.headers.get("X-Line-Signature", "")
    body = await request.body()
    try:
        events = parser.parse(body.decode("utf-8"), signature)
    except InvalidSignatureError:
        return Response(status_code=400, content="invalid signature")
    except Exception:
        logger.exception("webhook parse failed")
        return Response(status_code=400, content="bad request")
    # Process synchronously in-order; reply tokens are one-shot and each
    # handler does exactly one reply per event.
    for event in events:
        handle_event(event)
    return Response(status_code=200)



@app.post("/callback")
async def meal_callback(request: Request) -> Response:
    signature = request.headers.get("X-Line-Signature", "")
    if not settings.line_channel_secret:
        return Response(status_code=503, content="LINE is not configured")
    try:
        events = parser.parse((await request.body()).decode("utf-8"), signature)
    except InvalidSignatureError:
        return Response(status_code=401, content="invalid signature")
    except Exception:
        logger.exception("LINE meal webhook parse failed")
        return Response(status_code=400, content="bad request")
    for event in events:
        # The channel may use /callback for the shared diary while the rich
        # menu posts the same action payloads used by /webhook. Route those
        # taps through the menu registry instead of letting the diary handler
        # ignore unrelated postbacks.
        if isinstance(event, PostbackEvent) and (event.postback.data or "").startswith("action="):
            user_id = _user_id(event)
            if user_id:
                _handle_postback(event, user_id)
            continue
        await line_meals.handle_event(event)
    return Response(status_code=200)
