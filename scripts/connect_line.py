"""Connect the running Gindee server to your LINE Official Account in one step.

What it does:
  1. Checks LINE_CHANNEL_SECRET / LINE_CHANNEL_ACCESS_TOKEN in .env and that
     LINE accepts the token (shows your bot's name).
  2. Checks the Gindee server is running locally.
  3. Gets a public https URL: reuses a running ngrok tunnel, starts one, or
     uses --url if you host Gindee somewhere public.
  4. Points the channel's webhook at <public URL>/webhook and asks LINE to send
     a test event, so you know the whole path works.
  5. Optionally creates the 4-button rich menu (--rich-menu).

If it started ngrok, it keeps running to hold the tunnel open: leave the
window open while you use the bot and press Ctrl-C to disconnect. A free ngrok
address changes on every start, so just run this again; it re-points LINE.

Usage:
    .venv/bin/python scripts/connect_line.py              # tunnel + webhook
    .venv/bin/python scripts/connect_line.py --rich-menu  # ...and the menu
    .venv/bin/python scripts/connect_line.py --url https://gindee.example.com
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional
from urllib.parse import quote

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import settings  # noqa: E402

LINE_API = "https://api.line.me"
NGROK_API = "http://127.0.0.1:4040"
PLACEHOLDERS = {"", "your_channel_secret", "your_channel_access_token"}


class Problem(Exception):
    """A setup problem with a human-readable fix."""


def say(msg: str = "") -> None:
    print(msg, flush=True)


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------

def check_credentials(secret: str, token: str) -> None:
    missing = [name for name, v in (("LINE_CHANNEL_SECRET", secret),
                                    ("LINE_CHANNEL_ACCESS_TOKEN", token))
               if (v or "").strip() in PLACEHOLDERS]
    if missing:
        raise Problem(
            f"{' and '.join(missing)} not set in .env.\n"
            "  LINE Developers Console -> your Messaging API channel:\n"
            "  - Basic settings tab: Channel secret\n"
            "  - Messaging API tab: Channel access token (long-lived) -> Issue\n"
            "  Paste both into .env, save, then restart the Gindee server.")


def bot_info(line: httpx.Client) -> dict:
    r = line.get("/v2/bot/info")
    if r.status_code == 401:
        raise Problem("LINE rejected the channel access token (401). Re-issue it in the "
                      "Messaging API tab, paste it into .env and try again.")
    if r.status_code != 200:
        raise Problem(f"LINE /v2/bot/info answered {r.status_code}: {r.text[:200]}")
    return r.json()


def local_server_ok(local: httpx.Client, port: int) -> None:
    try:
        r = local.get(f"http://127.0.0.1:{port}/healthz")
        if r.status_code == 200:
            return
    except httpx.HTTPError:
        pass
    raise Problem(f"The Gindee server isn't answering on port {port}. Start it first:\n"
                  f"  .venv/bin/uvicorn app.main:app --port {port} --reload")


# ---------------------------------------------------------------------------
# Public URL (ngrok)
# ---------------------------------------------------------------------------

def find_tunnel(local: httpx.Client, port: int) -> Optional[str]:
    """Return the https URL of a running ngrok tunnel to this port, if any."""
    try:
        r = local.get(f"{NGROK_API}/api/tunnels")
        tunnels = r.json().get("tunnels", []) if r.status_code == 200 else []
    except (httpx.HTTPError, ValueError):
        return None
    for t in tunnels:
        addr = str((t.get("config") or {}).get("addr", ""))
        url = t.get("public_url", "")
        if url.startswith("https://") and addr.rstrip("/").endswith(f":{port}"):
            return url
    return None


def start_ngrok(local: httpx.Client, port: int, wait_s: float = 15.0) -> tuple[subprocess.Popen, str]:
    exe = shutil.which("ngrok")
    if not exe:
        raise Problem("ngrok isn't installed. Install it and add your free authtoken:\n"
                      "  brew install ngrok\n"
                      "  ngrok config add-authtoken <token from dashboard.ngrok.com>\n"
                      "Or pass --url if Gindee is already reachable on the internet.")
    proc = subprocess.Popen([exe, "http", str(port), "--log", "stderr"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    deadline = time.time() + wait_s
    while time.time() < deadline:
        if proc.poll() is not None:
            err = (proc.stderr.read() if proc.stderr else "")[-600:]
            raise Problem("ngrok stopped right away. Usually the authtoken is missing or "
                          "another free-plan tunnel is already running elsewhere.\n"
                          "  ngrok config add-authtoken <token from dashboard.ngrok.com>\n"
                          f"ngrok said: {err.strip() or '(nothing)'}")
        url = find_tunnel(local, port)
        if url:
            return proc, url
        time.sleep(0.5)
    proc.terminate()
    raise Problem("ngrok started but no tunnel appeared within 15 s.")


# ---------------------------------------------------------------------------
# Webhook
# ---------------------------------------------------------------------------

def set_webhook(line: httpx.Client, endpoint: str) -> None:
    r = line.put("/v2/bot/channel/webhook/endpoint", json={"endpoint": endpoint})
    if r.status_code != 200:
        raise Problem(f"LINE refused the webhook URL ({r.status_code}): {r.text[:200]}")


def webhook_status(line: httpx.Client) -> dict:
    r = line.get("/v2/bot/channel/webhook/endpoint")
    return r.json() if r.status_code == 200 else {}


def test_webhook(line: httpx.Client, endpoint: str) -> dict:
    r = line.post("/v2/bot/channel/webhook/test", json={"endpoint": endpoint}, timeout=30)
    return r.json() if r.status_code == 200 else {"success": False, "reason": f"HTTP {r.status_code}",
                                                   "detail": r.text[:200]}


def explain_test_failure(res: dict) -> str:
    code = res.get("statusCode")
    if code == 400:
        return ("Gindee rejected LINE's signed test message (400). The Channel secret in .env "
                "doesn't match this channel, or the server was started before you edited .env: "
                "restart the server and run this again.")
    if code in (502, 503, 504) or "COULD_NOT_CONNECT" in str(res.get("reason", "")):
        return "LINE couldn't reach the tunnel. Check that ngrok and the Gindee server are both running."
    return f"LINE's test failed: {res.get('reason')} {res.get('detail') or ''}".strip()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def connect(line: httpx.Client, local: httpx.Client, port: int, url: Optional[str],
            rich_menu: bool) -> Optional[subprocess.Popen]:
    """Run every step; returns the ngrok process if this run started one."""
    check_credentials(settings.line_channel_secret, settings.line_channel_access_token)
    info = bot_info(line)
    say(f"✓ LINE token OK: bot \"{info.get('displayName', '?')}\" ({info.get('basicId', '?')})")

    local_server_ok(local, port)
    say(f"✓ Gindee server is running on port {port}")

    proc = None
    if url:
        base = url.rstrip("/")
        say(f"✓ Using your public URL {base}")
    else:
        base = find_tunnel(local, port)
        if base:
            say(f"✓ Reusing the running ngrok tunnel {base}")
        else:
            proc, base = start_ngrok(local, port)
            say(f"✓ Started ngrok tunnel {base}")
    if not base.startswith("https://"):
        raise Problem("LINE only accepts https webhook URLs.")

    endpoint = base + "/webhook"
    try:
        set_webhook(line, endpoint)
        say(f"✓ Webhook URL set to {endpoint}")
        res = test_webhook(line, endpoint)
        if not res.get("success"):
            raise Problem(explain_test_failure(res))
        say("✓ LINE sent a test message and Gindee answered it")
        if not webhook_status(line).get("active", False):
            say("! \"Use webhook\" is OFF. Turn it on: LINE Developers Console -> "
                "Messaging API tab -> Webhook settings.")
        if rich_menu:
            say("… Creating the rich menu")
            done = subprocess.run([sys.executable, str(ROOT / "scripts" / "create_rich_menu.py")], cwd=ROOT)
            if done.returncode != 0:
                raise Problem("Creating the rich menu failed; see the error above.")
            say("✓ Rich menu set as default")
    except Exception:
        if proc:
            proc.terminate()
        raise

    basic = info.get("basicId")
    say("")
    say("Connected. Before chatting:")
    say("  • LINE Official Account Manager -> Settings -> Response settings:")
    say("    turn OFF Auto-response and Greeting message (Gindee replies itself).")
    if basic:
        say(f"  • Add the bot as a friend: https://line.me/R/ti/p/{quote(basic)}")
    return proc


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Connect Gindee to your LINE Official Account.")
    ap.add_argument("--port", type=int, default=8000, help="local Gindee port (default 8000)")
    ap.add_argument("--url", help="public https base URL if Gindee is hosted (skips ngrok)")
    ap.add_argument("--rich-menu", action="store_true", help="also create the 4-button menu")
    args = ap.parse_args(argv)

    headers = {"Authorization": f"Bearer {settings.line_channel_access_token}"}
    with httpx.Client(base_url=LINE_API, headers=headers, timeout=20) as line, \
            httpx.Client(timeout=5) as local:
        try:
            proc = connect(line, local, args.port, args.url, args.rich_menu)
        except Problem as e:
            say(f"✗ {e}")
            return 1
        except httpx.HTTPError as e:
            say(f"✗ Network problem talking to LINE or ngrok: {e.__class__.__name__}")
            return 1
    if proc:
        say("")
        say("Keep this window open while you use the bot. Press Ctrl-C to disconnect.")
        try:
            proc.wait()
            say("✗ ngrok stopped; the bot is offline. Run this script again to reconnect.")
            return 1
        except KeyboardInterrupt:
            proc.terminate()
            say("\nDisconnected. LINE messages won't reach Gindee until you run this again.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
