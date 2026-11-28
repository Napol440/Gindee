# Gindee (กินดี)

Eat well, the Thai way. Gindee is a Thai food calorie tracker with photo meal scanning, a Gindee score for every meal and day, exercise logging, and weight trends. It runs as a **web app** and as a **LINE Official Account bot**, both on one FastAPI backend and SQLite database.

## Web app

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env          # add OPENAI_API_KEY to enable AI features
.venv/bin/uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000. Screens:

| Screen | What it does |
|---|---|
| **Today** | **Gindee buddy**: an animated rice-bowl character whose mood follows today's eating (happy, okay, sleepy before breakfast, hungry, sluggish, stuffed; never body size), with a workout headband and streak badge, a speech-bubble summary and today's meals. Gindee score, kcal left (target + exercise earned back), macros, today's exercise, insight plus **nutrient nudges** (protein still needed with Thai dish ideas, fat/carbs over goal), recent meals, cheers from your circle, weight progress |
| **Log** | Snap/upload/drop a meal photo or **type what you ate** ("ข้าวมันไก่ กับชาเย็น"); both use the LLM and are grounded on `data/thai_foods.json`. Or search the Thai food table. Adjust portions with live score; **Get tips** gives up to 3 healthier swaps with the calorie change, sodium/fibre estimates, a next-meal idea and one tip, tuned to your goal and diet settings; log to a meal slot |
| **History** | Diary and trends in one place: a 7/30-day calorie chart vs target with averages and streak; tap any bar (or use ‹ ›) to open that day's meals, exercise and totals below; then average macros, weight chart with goal line and recent weigh-ins. Old `#/diary` and `#/trends` links redirect here |
| **Plan** | Plan meals for the coming days (up to 60 ahead): auto-plan fills empty days with Thai dishes portioned to your target (rice added to curries/salads, respects no-pork/halal/vegetarian), shuffle a day, add/remove dishes, set a per-day calorie target within the safe range, see each day's deficit vs maintenance and the week's projected weight change (~7,700 kcal/kg); planned meals for today can be logged in one tap from Today or Plan |
| **Exercise** | Log 11 activity types (walk, run, cycle, swim, strength, yoga, HIIT, football, badminton, Muay Thai, other) with duration, intensity, distance; calories estimated from MET × body weight or taken from your watch; 7/30-day active minutes; 150 min/week WHO goal; Strava / Apple Health / Health Connect cards (coming soon) |
| **Circle** | Friends & family: start a circle or join with a 6-character invite code. A streak board shows each member's buddy, streak, today's score, active minutes and (if they allow it) today's meal names; send one cheer a day per person. Calories, weight and health settings are never shared. `scripts/demo_seed.py` fills a running server with a demo family for presentations |
| **Buddy** | XP and levels from logging, balanced meals, exercise and weigh-ins; 3 daily quests (same for everyone each day); 11 badges; unlockable buddy looks (chef hat Lv 3, shades Lv 5, crown for a 7-day streak, golden and sakura bowls with Premium). All derived from logged data, never rewarding eating less |
| **Food Search** (Premium, in Log) | Search online for foods you can get in Thailand today (street food, 7-Eleven/FamilyMart items, recipes) that fit your remaining calories, protein, diet and allergies. Uses OpenAI's Responses API web-search tool; Gindee sorts results into High protein / Light / Low carb / Low sodium / Balanced from the numbers, hides allergy clashes and links sources. Falls back to the Thai food table without a key. Cached per day |
| **Allergies** | Chosen at sign-up (peanuts, tree nuts, shellfish, fish incl. fish sauce, egg, milk, soy, wheat/gluten, sesame, plus free text) and in Settings. Meals that may contain them show a red alert (typical-recipe knowledge + AI + name keywords, `app/allergens.py`); meal plans, protein ideas, tips and Food Search avoid them |
| **Meal photos** | Scanned photos are saved with the meal (re-encoded, max 1024 px, location data stripped) and shown in History and Today. In the Circle, **Today's plates** shows members' photos; tap to enlarge. Shared only while a member shares meals; links are signed and expire |
| **Premium** | Paywall (฿79/month, **demo**: no payment provider connected, upgrade is a free switch). Unlocks daily nutrient nudges and a custom protein goal, exclusive buddy looks, the **deep report** (7/30 days: averages vs targets, findings, weekday pattern, top/best/toughest meals, printable) and an **AI micronutrient estimate** (sodium, sugar, fibre, iron, magnesium, calcium, potassium, vitamins A and C vs adult reference values, cached per period) |
| **Settings** | Profile (name, nationality, age, body stats)/targets, Simple vs Detailed display, Thai/English, light/dark/system theme, health conditions, delete all data, personal **protein goal** |

Code: `app/web/api.py` (JSON API under `/api`), `app/web/exercise.py` (exercise log, calorie estimate, sync entry point), `app/web/plan.py` (meal plan, generator, deficit projection), `app/web/scoring.py` (Gindee score), `app/web/static/` (vanilla JS front end, no build step). Without `OPENAI_API_KEY` the app still works; photo scanning is hidden and search/manual entry are offered instead.

**Exercise and the food budget:** half of the calories burned are added back to the day's food budget (`EAT_BACK_RATIO`), because trackers and MET estimates overstate burn. The safety floor on the base target is unchanged.

**Fitness app sync (planned):** a connector only needs to call `exercise.save_activity(..., source="strava", external_id=<provider id>)`. The unique `(user_id, source, external_id)` index makes re-syncing idempotent. Strava can connect directly over OAuth; Apple Health has no web API, so it needs an iPhone Shortcut posting to Gindee or a native iOS app. Flip `available` in `exercise.CONNECTIONS` when a connector ships.

Medicine reminders remain in the LINE bot only; the web app doesn't show them.

**Web sign-in:** the web app supports username/password accounts and sign-in through the existing LINE chat-link flow. Passwords are PBKDF2-hashed, and the server issues opaque, HTTP-only session cookies. Existing device data is retained when a user creates an account on that same browser. A LINE sign-in link is single-use and expires after five minutes; using it signs the browser in as that LINE user, sharing the bot's diary. Web-only accounts do not receive LINE pushes.

The **Continue with LINE** button uses the existing chat-link flow: open the Gindee Official Account, send `Connect GinDee`, then open the bot's five-minute one-time link. That links the current browser session to the same LINE user and diary the bot uses. Set `LINE_BOT_URL` to the Official Account chat URL to show an **Open LINE chat** link in the sign-in instructions. No separate LINE Login channel is required.

### Deploy the complete app on Render

The repository includes `render.yaml` for deploying the web app and FastAPI backend together as one **free** Render web service. The free service has an ephemeral filesystem, so SQLite data and uploaded meal photos can be lost whenever Render restarts, redeploys, or spins the service down. Use this setup for a demo or trial, not for storing data you need to keep.

1. Push this repository, including `render.yaml`, to GitHub.
2. In Render, choose **New → Blueprint**, connect the GitHub repository, and apply the Blueprint.
3. Enter `OPENAI_API_KEY` when Render prompts for it. Add `LINE_CHANNEL_SECRET` and `LINE_CHANNEL_ACCESS_TOKEN` if you want LINE chat and its sign-in link enabled.
4. Once Render provides the public service URL, set `GINDEE_BASE_URL` to that URL so the bot can create working sign-in links. Optionally set `LINE_BOT_URL` to the official account chat URL. Set the LINE webhook to `https://<your-service>.onrender.com/webhook`.
   For Connect GinDee and the shared diary, set the LINE webhook to `https://<your-service>.onrender.com/callback`. The existing `/webhook` route serves the rich-menu bot workflows.

The service listens on Render's `$PORT` and exposes `/healthz` as its health check. Keep it as one instance: the app uses SQLite and runs its reminder scheduler inside the web process. Free Render services spin down after 15 minutes without traffic and can take about a minute to wake up. Render requires a paid service for persistent disks; its free Postgres database expires after 30 days. OpenAI API usage is billed separately by OpenAI.

### Demo mode (presentations)

```bash
DEMO_MODE=true .venv/bin/uvicorn app.main:app --port 8000 --reload
```

A yellow **Demo** label appears next to the logo. **Settings → Load demo data** (or "Load the demo profile" on the sign-up screen) fills your device with a two-week profile: meals, exercise, weight, a meal plan, Premium and a family circle with cheers. Without `OPENAI_API_KEY`, AI features (photo scan, typed meals, tips, micronutrients) use a built-in stand-in that answers from the Thai food table and says "Demo mode" in its notes; photos get a sample plate, not a real reading. Add a real key and the real model takes over automatically. Medicine and video checks in the LINE bot still need a real key.

## LINE bot

LINE Official Account bot for Thai food calorie estimation, food logging, medicine reminders, and video-based dose verification.

## Features

| Button | What it does |
|---|---|
| **Food Scan** | Photo of a meal, or a typed description, → LLM estimates calories/macros, grounded against `data/thai_foods.json` where possible. Save to log with one tap, or tap **💡 Healthier swaps** for per-meal coaching. Typing a meal without tapping a button also works. |
| **My Food Log** | Daily/weekly/monthly views, calorie target with safety floors (1,200 F / 1,500 M kcal/day, max 500 kcal deficit), entry deletion, full data deletion. |
| **Scan Medicine** | Photo of a label → LLM reads the schedule → **mandatory confirmation** before anything is saved → reminders at your times. |
| **My Medicines** | List, pause, delete, toggle video confirmation per medicine. |
| **Form check** (text) | Type `form` (or `form squat`, `plank`, ...) then send a short side-view video. MoveCheck counts reps, checks joint ranges, and replies with colour-coded faults + drills. |

**Video dose verification:** consent required before first video → 30 s / 15 MB limit → ffmpeg extracts frames → vision LLM checks (medicine visible + putting in mouth + medium/high confidence) → dose marked taken. Videos are deleted immediately after analysis. Without ffmpeg, the bot degrades gracefully to the "I took it" button.

## Architecture

- **FastAPI + line-bot-sdk v3** — reply-API driven except scheduler pushes and async form-check results.
- **SQLite (WAL)** — migrations v1–v5 in `app/db.py`.
- **OpenAI API** (`app/llm.py`) — Responses for meal descriptions, meal photos, coaching, micronutrient estimates, and Food Search. Medicine label scans and dose verification use Chat Completions. Both use `OPENAI_API_KEY` and default to `gpt-6-luna`.
- **Asyncio scheduler** (`app/scheduler.py`) — 60 s tick: reminders (critical, always sent), missed-dose follow-ups + caregiver nudges (quota-gated at `QUOTA_WARN_RATIO`), daily dose-event top-up, retention cleanup, 24 h video-review purge.
- **Postback registry** (`app/registry.py`) — adding a button = new handler in a feature module + one `HANDLERS` entry + one rich-menu area in `scripts/create_rich_menu.py`.

### LINE replies

Each webhook event uses at most one reply. On `/callback`, the bot can send a **Fetching...** push after two seconds once it identifies the input as food and is still preparing the reply. Startup and follow events, commands, button taps, non-food input, and LINE redeliveries skip the acknowledgement. Open GinDee is available in private chat replies and issues a fresh one-time web sign-in link. Browser sign-out and session expiry leave the LINE connection in place. Confirm Forget profile in LINE to clear the connection and reset the diary. If LINE rejects the push, the bot still sends the normal reply. Scheduled reminders, caregiver notices, and form-check results also use pushes.

Send **Help** to replay the welcome instructions. **Forget profile** opens a one-time confirmation to clear your profile and meal diary and sign out on all devices. You can then tap **Create profile** to start with an empty diary.

### Language

Tracked from the user's last text message: Thai chars → `th`, Latin → `en`, default `th`.

## Setup

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env   # fill in LINE keys and OPENAI_API_KEY
```

Environment variables are documented in `.env.example`.

For AI features, create an API key in the [OpenAI API dashboard](https://platform.openai.com/api-keys) and set `OPENAI_API_KEY` in `.env` locally or in your host's secret/environment settings. The key stays on the server and is never placed in the browser. ChatGPT subscriptions and API usage are billed separately.

### Run

```powershell
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Expose the webhook at `POST /webhook` (e.g. via ngrok, cloudflared, or a public host). `GET /healthz` for liveness.

**One-command connect (local development):** with the server running and the LINE keys in `.env`,

```bash
.venv/bin/python scripts/connect_line.py --rich-menu
```

checks the LINE token, opens (or reuses) an ngrok tunnel, sets the channel's webhook URL to `<tunnel>/webhook`, asks LINE to send a signed test event, and creates the rich menu. Keep it running to hold the tunnel open; a free ngrok URL changes each start, so just run it again. If Gindee is hosted publicly, pass `--url https://your-host` instead of using ngrok.

### Rich menu

```powershell
python scripts/create_rich_menu.py
```

Uploads `data/richmenu.jpg` (2500×1686) with one full-width top action and three bottom actions. The file must be 1 MB or smaller. On Render, `LINE_RICH_MENU_AUTO_CREATE=true` runs a safe create-if-missing check at service startup using the configured `LINE_CHANNEL_ACCESS_TOKEN`, so a paid Shell is not required.

### Video verification (optional)

Install ffmpeg + ffprobe on the PATH. Without them, video messages get a friendly fallback to the confirmation button.

### Exercise form check (optional)

This reuses the sibling `movement-analysis` project (MediaPipe + OpenCV) in its
own virtualenv, so this bot's dependencies stay light:

```powershell
# once, in ../movement-analysis
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

`MOVECHECK_DIR` defaults to `../movement-analysis`; `MOVECHECK_PYTHON` defaults
to `<MOVECHECK_DIR>/.venv/Scripts/python.exe`. Videos up to
`MOVECHECK_MAX_SECONDS` (20) / `MOVECHECK_MAX_MB` (25) are analysed in a
background thread, then deleted. The bot replies "analyzing" and pushes the
result (one extra push per check). Type `form` for push-ups, or `form squat`,
`form plank`, etc.

## Tests

```powershell
python -m pytest tests/ -q
python scripts/smoke_test.py
```

## Privacy design

- Image/video bytes and API keys are never logged.
- Videos are written to a temp dir and deleted in `finally` after analysis.
- `delete_all_ask` / `delete_all_yes` postbacks wipe every row for that user.
- Contact (caregiver) review of videos is **off by default** (`CONTACT_VIDEO_REVIEW_ENABLED=false`); when on, reviewed videos are purged after 24 h.
- UI copy never claims proof of swallowing — video checks "support confirmation".

## Safety

- Calorie floors: 1,200 (F) / 1,500 (M and undisclosed) kcal/day.
- Targets never more than 500 kcal/day below maintenance (Mifflin-St Jeor × activity).
- Medicine data is saved only after explicit user confirmation.
- Disclaimer on every nutrition estimate: not medical or dietary advice.
