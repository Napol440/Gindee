"""Shared SQLite helper: connections, migrations, per-user conversation state."""

import json
import sqlite3
import time
from contextlib import contextmanager
from typing import Any, Optional

from app import config

# ---------------------------------------------------------------------------
# Connections
# ---------------------------------------------------------------------------


@contextmanager
def db():
    conn = sqlite3.connect(config.settings.db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Migrations (ordered, applied once, tracked in schema_migrations)
# ---------------------------------------------------------------------------


def _migration_v1_foundation(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS user_state (
            user_id TEXT PRIMARY KEY,
            state TEXT,
            state_data TEXT,
            state_expires_at INTEGER,
            lang TEXT NOT NULL DEFAULT 'th',
            updated_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS pending_scan (
            user_id TEXT NOT NULL,
            message_id TEXT NOT NULL,
            payload TEXT NOT NULL,
            created_at INTEGER NOT NULL,
            PRIMARY KEY (user_id, message_id)
        );
        """
    )


def _migration_v2_food_log(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS user_profile (
            user_id TEXT PRIMARY KEY,
            sex TEXT NOT NULL,
            age INTEGER NOT NULL,
            height_cm REAL NOT NULL,
            weight_kg REAL NOT NULL,
            activity_level TEXT NOT NULL,
            timezone TEXT NOT NULL DEFAULT 'Asia/Bangkok',
            daily_target_kcal INTEGER NOT NULL,
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS food_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            eaten_at TEXT NOT NULL,
            dish_name TEXT NOT NULL,
            estimated_grams INTEGER,
            kcal REAL NOT NULL,
            protein_g REAL,
            carbs_g REAL,
            fat_g REAL,
            source TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_food_log_user_eaten
            ON food_log(user_id, eaten_at);
        """
    )


def _migration_v3_medicine(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS medication (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            name TEXT NOT NULL,
            dose_text TEXT,
            instructions_text TEXT,
            meal_timing TEXT NOT NULL DEFAULT 'none',
            start_date TEXT NOT NULL,
            end_date TEXT,
            active INTEGER NOT NULL DEFAULT 1,
            created_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS medication_time (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            medication_id INTEGER NOT NULL,
            time_of_day TEXT NOT NULL,
            label TEXT,
            FOREIGN KEY (medication_id) REFERENCES medication(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS dose_event (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            medication_id INTEGER NOT NULL,
            scheduled_for TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            confirmed_at TEXT,
            confirmation_method TEXT,
            reminder_sent_at TEXT,
            missed_followup_sent INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (medication_id) REFERENCES medication(id) ON DELETE CASCADE
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_dose_event_unique
            ON dose_event(medication_id, scheduled_for);
        CREATE INDEX IF NOT EXISTS idx_dose_event_status_sched
            ON dose_event(status, scheduled_for);

        CREATE TABLE IF NOT EXISTS contact_link (
            user_id TEXT NOT NULL,
            contact_user_id TEXT NOT NULL,
            created_at INTEGER NOT NULL,
            consented INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (user_id, contact_user_id)
        );
        """
    )


def _migration_v4_video(conn: sqlite3.Connection) -> None:
    conn.execute(
        "ALTER TABLE medication ADD COLUMN requires_video_confirmation "
        "INTEGER NOT NULL DEFAULT 0"
    )
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS video_consent (
            user_id TEXT PRIMARY KEY,
            consented_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS video_review (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            dose_event_id INTEGER NOT NULL,
            user_id TEXT NOT NULL,
            video_path TEXT NOT NULL,
            created_at INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
        );
        """
    )


def _migration_v5_contact_nudge(conn: sqlite3.Connection) -> None:
    conn.execute(
        "ALTER TABLE dose_event ADD COLUMN contact_nudged "
        "INTEGER NOT NULL DEFAULT 0"
    )


def _migration_v6_web_app(conn: sqlite3.Connection) -> None:
    """Gindee web app: meal slots/scores, weight history, display preferences."""
    conn.execute("ALTER TABLE food_log ADD COLUMN meal_slot TEXT")
    conn.execute("ALTER TABLE food_log ADD COLUMN score INTEGER")
    conn.execute("ALTER TABLE food_log ADD COLUMN name_th TEXT")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS weight_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            weight_kg REAL NOT NULL,
            logged_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_weight_log_user
            ON weight_log(user_id, logged_at);

        CREATE TABLE IF NOT EXISTS user_prefs (
            user_id TEXT PRIMARY KEY,
            display_name TEXT,
            goal TEXT NOT NULL DEFAULT 'maintain',
            goal_weight_kg REAL,
            display_mode TEXT NOT NULL DEFAULT 'detailed',
            conditions TEXT NOT NULL DEFAULT '[]',
            updated_at INTEGER NOT NULL
        );
        """
    )


def _migration_v7_exercise(conn: sqlite3.Connection) -> None:
    """Exercise log (manual now, fitness-app sync later) and profile nationality."""
    conn.execute("ALTER TABLE user_prefs ADD COLUMN nationality TEXT")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS exercise_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            started_at TEXT NOT NULL,
            activity_type TEXT NOT NULL,
            name TEXT,
            intensity TEXT NOT NULL DEFAULT 'moderate',
            duration_min REAL NOT NULL,
            distance_km REAL,
            kcal REAL NOT NULL,
            kcal_estimated INTEGER NOT NULL DEFAULT 1,
            source TEXT NOT NULL DEFAULT 'manual',
            external_id TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_exercise_user_started
            ON exercise_log(user_id, started_at);
        -- Synced activities (Strava, Apple Health...) dedupe on the provider id.
        -- Manual rows have NULL external_id, which never conflicts.
        CREATE UNIQUE INDEX IF NOT EXISTS idx_exercise_external
            ON exercise_log(user_id, source, external_id);
        """
    )


def _migration_v8_meal_plan(conn: sqlite3.Connection) -> None:
    """Meal planning: planned items per local day/slot and per-day targets."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS meal_plan (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            plan_date TEXT NOT NULL,
            slot TEXT NOT NULL,
            name_en TEXT NOT NULL,
            name_th TEXT,
            grams INTEGER,
            kcal REAL NOT NULL,
            protein_g REAL NOT NULL DEFAULT 0,
            carbs_g REAL NOT NULL DEFAULT 0,
            fat_g REAL NOT NULL DEFAULT 0,
            source TEXT NOT NULL DEFAULT 'manual',
            logged_entry_id INTEGER,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_meal_plan_user_date
            ON meal_plan(user_id, plan_date);

        CREATE TABLE IF NOT EXISTS plan_day (
            user_id TEXT NOT NULL,
            plan_date TEXT NOT NULL,
            target_kcal INTEGER NOT NULL,
            PRIMARY KEY (user_id, plan_date)
        );
        """
    )


def _migration_v9_social(conn: sqlite3.Connection) -> None:
    """Personal protein goal and the friends & family circle (invite code, cheers)."""
    conn.execute("ALTER TABLE user_prefs ADD COLUMN protein_goal_g REAL")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS circle (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            code TEXT NOT NULL UNIQUE,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS circle_member (
            user_id TEXT PRIMARY KEY,          -- one circle per user
            circle_id INTEGER NOT NULL,
            share_meals INTEGER NOT NULL DEFAULT 1,
            joined_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_circle_member_circle ON circle_member(circle_id);
        CREATE TABLE IF NOT EXISTS circle_cheer (
            from_user TEXT NOT NULL,
            to_user TEXT NOT NULL,
            cheer_date TEXT NOT NULL,          -- sender's local date; one cheer per pair per day
            emoji TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (from_user, to_user, cheer_date)
        );
        CREATE INDEX IF NOT EXISTS idx_circle_cheer_to ON circle_cheer(to_user, cheer_date);
        """
    )


def _migration_v10_premium_game(conn: sqlite3.Connection) -> None:
    """Premium flag (demo upgrade), chosen buddy style, cached AI nutrient reports."""
    conn.execute("ALTER TABLE user_prefs ADD COLUMN premium_since TEXT")
    conn.execute("ALTER TABLE user_prefs ADD COLUMN buddy_style TEXT")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS nutrient_report (
            user_id TEXT NOT NULL,
            period_key TEXT NOT NULL,          -- e.g. 2026-11-19..2026-11-25:<hash of meals>
            payload TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (user_id, period_key)
        );
        """
    )


def _migration_v11_allergies_photos(conn: sqlite3.Connection) -> None:
    """Food allergies (sign-up and settings) and meal photos (shared in the circle)."""
    conn.execute("ALTER TABLE user_prefs ADD COLUMN allergies TEXT NOT NULL DEFAULT '[]'")
    conn.execute("ALTER TABLE user_prefs ADD COLUMN allergy_other TEXT")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS meal_photo (
            entry_id INTEGER PRIMARY KEY,      -- food_log.id; one plate photo can cover several entries
            user_id TEXT NOT NULL,
            file TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_meal_photo_user ON meal_photo(user_id);
        CREATE TABLE IF NOT EXISTS app_secret (
            name TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        """
    )


def _migration_v12_photo_credit(conn: sqlite3.Connection) -> None:
    """Credit line for licensed sample photos (demo mode)."""
    conn.execute("ALTER TABLE meal_photo ADD COLUMN credit TEXT")


def _migration_v13_line_sync(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS line_web_link (
            token TEXT PRIMARY KEY, user_id TEXT NOT NULL, expires INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS line_web_session (
            token TEXT PRIMARY KEY, user_id TEXT NOT NULL, expires INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS line_meal_draft (
            user_id TEXT NOT NULL, message_id TEXT NOT NULL, payload TEXT, expires INTEGER NOT NULL,
            PRIMARY KEY (user_id, message_id)
        );
        """
    )


def _migration_v14_web_auth(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS web_account (
            user_id TEXT PRIMARY KEY,
            username TEXT UNIQUE COLLATE NOCASE,
            password_hash TEXT,
            line_sub TEXT UNIQUE,
            created_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS web_auth_session (
            token TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            expires INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_web_auth_session_user ON web_auth_session(user_id);
        CREATE TABLE IF NOT EXISTS web_login_state (
            state_hash TEXT PRIMARY KEY,
            nonce TEXT NOT NULL,
            expires INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS web_login_attempt (
            username_key TEXT PRIMARY KEY,
            failures INTEGER NOT NULL,
            window_started INTEGER NOT NULL
        );
        """
    )

def _migration_v14_line_profile_reset(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS line_profile_reset (
            user_id TEXT PRIMARY KEY, token TEXT NOT NULL, expires INTEGER NOT NULL
        )"""
    )


def _migration_v15_line_connection(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE TABLE line_connection (user_id TEXT PRIMARY KEY)")
    conn.execute("INSERT INTO line_connection SELECT DISTINCT user_id FROM line_web_session")


def _migration_v15_daily_wellness(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS daily_intake (
            user_id TEXT NOT NULL,
            local_date TEXT NOT NULL,
            water_cups REAL NOT NULL DEFAULT 0,
            msg_mg REAL NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (user_id, local_date)
        );
        CREATE TABLE IF NOT EXISTS supplement_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            local_date TEXT NOT NULL,
            name TEXT NOT NULL,
            dose TEXT,
            taken_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_supplement_log_user_date
            ON supplement_log(user_id, local_date, taken_at);
        """
    )


def _migration_v16_scheduled_reports(conn: sqlite3.Connection) -> None:
    """Idempotency records for scheduled LINE nutrition reports."""
    conn.executescript(
        """
        CREATE TABLE scheduled_report_delivery (
            user_id TEXT NOT NULL,
            report_type TEXT NOT NULL,
            period_key TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'sending',
            claimed_at INTEGER NOT NULL,
            delivered_at INTEGER,
            PRIMARY KEY (user_id, report_type, period_key)
        );
        """
    )


MIGRATIONS = [
    ("v1_foundation", _migration_v1_foundation),
    ("v2_food_log", _migration_v2_food_log),
    ("v3_medicine", _migration_v3_medicine),
    ("v4_video", _migration_v4_video),
    ("v5_contact_nudge", _migration_v5_contact_nudge),
    ("v6_web_app", _migration_v6_web_app),
    ("v7_exercise", _migration_v7_exercise),
    ("v8_meal_plan", _migration_v8_meal_plan),
    ("v9_social", _migration_v9_social),
    ("v10_premium_game", _migration_v10_premium_game),
    ("v11_allergies_photos", _migration_v11_allergies_photos),
    ("v12_photo_credit", _migration_v12_photo_credit),
    ("v13_line_sync", _migration_v13_line_sync),
    ("v14_web_auth", _migration_v14_web_auth),
    ("v14_line_profile_reset", _migration_v14_line_profile_reset),
    ("v15_line_connection", _migration_v15_line_connection),
    ("v15_daily_wellness", _migration_v15_daily_wellness),
    ("v16_scheduled_reports", _migration_v16_scheduled_reports),
]


def init_db() -> None:
    import os

    parent = os.path.dirname(config.settings.db_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with db() as conn:
        # WAL is a persistent database setting. Configure it once during
        # startup instead of asking SQLite to negotiate it for every short-
        # lived request connection.
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "name TEXT PRIMARY KEY, applied_at INTEGER NOT NULL)"
        )
        applied = {
            row["name"]
            for row in conn.execute("SELECT name FROM schema_migrations")
        }
        for name, fn in MIGRATIONS:
            if name in applied:
                continue
            fn(conn)
            conn.execute(
                "INSERT INTO schema_migrations (name, applied_at) VALUES (?, ?)",
                (name, int(time.time())),
            )


# ---------------------------------------------------------------------------
# Per-user conversation state (shared by all features)
# ---------------------------------------------------------------------------


def set_state(user_id: str, state: str, data: Optional[dict] = None,
              ttl_seconds: Optional[int] = None) -> None:
    now = int(time.time())
    expires = now + ttl_seconds if ttl_seconds else None
    with db() as conn:
        conn.execute(
            """
            INSERT INTO user_state (user_id, state, state_data, state_expires_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                state = excluded.state,
                state_data = excluded.state_data,
                state_expires_at = excluded.state_expires_at,
                updated_at = excluded.updated_at
            """,
            (user_id, state, json.dumps(data) if data is not None else None,
             expires, now),
        )


def get_state(user_id: str) -> tuple[Optional[str], Optional[dict]]:
    """Return (state, data). Expired states are cleared and return (None, None)."""
    with db() as conn:
        row = conn.execute(
            "SELECT state, state_data, state_expires_at FROM user_state WHERE user_id = ?",
            (user_id,),
        ).fetchone()
    if row is None or row["state"] is None:
        return None, None
    if row["state_expires_at"] is not None and row["state_expires_at"] < int(time.time()):
        clear_state(user_id)
        return None, None
    data = json.loads(row["state_data"]) if row["state_data"] else None
    return row["state"], data


def clear_state(user_id: str) -> None:
    with db() as conn:
        conn.execute(
            "UPDATE user_state SET state = NULL, state_data = NULL, "
            "state_expires_at = NULL, updated_at = ? WHERE user_id = ?",
            (int(time.time()), user_id),
        )


def set_state_data(user_id: str, data: dict) -> None:
    """Update data of the current state without changing its TTL."""
    with db() as conn:
        conn.execute(
            "UPDATE user_state SET state_data = ?, updated_at = ? WHERE user_id = ?",
            (json.dumps(data), int(time.time()), user_id),
        )


# ---------------------------------------------------------------------------
# Language preference
# ---------------------------------------------------------------------------


def get_lang(user_id: str) -> str:
    with db() as conn:
        row = conn.execute(
            "SELECT lang FROM user_state WHERE user_id = ?", (user_id,)
        ).fetchone()
    return row["lang"] if row else "th"


def set_lang(user_id: str, lang: str) -> None:
    now = int(time.time())
    with db() as conn:
        conn.execute(
            """
            INSERT INTO user_state (user_id, lang, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET lang = excluded.lang, updated_at = excluded.updated_at
            """,
            (user_id, lang, now),
        )


# ---------------------------------------------------------------------------
# Pending food-scan results (for "Save to my log", 30 min TTL)
# ---------------------------------------------------------------------------


def save_pending_scan(user_id: str, message_id: str, payload: dict) -> None:
    with db() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO pending_scan (user_id, message_id, payload, created_at) "
            "VALUES (?, ?, ?, ?)",
            (user_id, message_id, json.dumps(payload, ensure_ascii=False),
             int(time.time())),
        )


def get_pending_scan(user_id: str, message_id: str) -> Optional[dict]:
    """Read a pending scan without consuming it; None if missing or expired (30 min)."""
    with db() as conn:
        row = conn.execute(
            "SELECT payload, created_at FROM pending_scan WHERE user_id = ? AND message_id = ?",
            (user_id, message_id),
        ).fetchone()
    if row is None or int(time.time()) - row["created_at"] > 30 * 60:
        return None
    return json.loads(row["payload"])


def pop_pending_scan(user_id: str, message_id: str) -> Optional[dict]:
    """Fetch and delete a pending scan; returns None if missing or expired (30 min)."""
    with db() as conn:
        row = conn.execute(
            "SELECT payload, created_at FROM pending_scan WHERE user_id = ? AND message_id = ?",
            (user_id, message_id),
        ).fetchone()
        if row is None:
            return None
        if int(time.time()) - row["created_at"] > 30 * 60:
            conn.execute(
                "DELETE FROM pending_scan WHERE user_id = ? AND message_id = ?",
                (user_id, message_id),
            )
            return None
        conn.execute(
            "DELETE FROM pending_scan WHERE user_id = ? AND message_id = ?",
            (user_id, message_id),
        )
        return json.loads(row["payload"])


# ---------------------------------------------------------------------------
# Housekeeping / deletion
# ---------------------------------------------------------------------------


def cleanup_expired_states() -> None:
    with db() as conn:
        conn.execute(
            "DELETE FROM user_state WHERE state IS NOT NULL AND state_expires_at IS NOT NULL "
            "AND state_expires_at < ?",
            (int(time.time()),),
        )
        conn.execute(
            "DELETE FROM pending_scan WHERE created_at < ?",
            (int(time.time()) - 30 * 60,),
        )


def cleanup_food_log(retention_days: int) -> int:
    """Delete food_log rows created more than retention_days ago. 0 = keep forever."""
    if retention_days <= 0:
        return 0
    import datetime as _dt

    cutoff = (_dt.datetime.now(_dt.timezone.utc)
              - _dt.timedelta(days=retention_days)).isoformat(timespec="seconds")
    with db() as conn:
        cur = conn.execute("DELETE FROM food_log WHERE created_at < ?", (cutoff,))
        return cur.rowcount


def delete_all_user_data(user_id: str) -> None:
    """Remove every row belonging to this user across all tables."""
    with db() as conn:
        med_ids = [
            r["id"]
            for r in conn.execute(
                "SELECT id FROM medication WHERE user_id = ?", (user_id,)
            )
        ]
        for mid in med_ids:
            conn.execute("DELETE FROM dose_event WHERE medication_id = ?", (mid,))
            conn.execute("DELETE FROM medication_time WHERE medication_id = ?", (mid,))
        conn.execute("DELETE FROM medication WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM user_profile WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM food_log WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM pending_scan WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM line_web_link WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM line_web_session WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM line_connection WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM line_meal_draft WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM line_profile_reset WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM user_state WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM contact_link WHERE user_id = ? OR contact_user_id = ?",
                     (user_id, user_id))
        conn.execute("DELETE FROM video_consent WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM video_review WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM weight_log WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM daily_intake WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM supplement_log WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM user_prefs WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM exercise_log WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM meal_plan WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM plan_day WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM nutrient_report WHERE user_id = ?", (user_id,))
        photo_files = [r["file"] for r in conn.execute("SELECT DISTINCT file FROM meal_photo WHERE user_id = ?", (user_id,))]
        conn.execute("DELETE FROM meal_photo WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM circle_member WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM circle_cheer WHERE from_user = ? OR to_user = ?", (user_id, user_id))
        # A circle with nobody left in it goes too.
        conn.execute("DELETE FROM circle WHERE id NOT IN (SELECT circle_id FROM circle_member)")
    from app.web import photos
    for f in photo_files:
        photos.remove_file(f)


def row_to_dict(row: Optional[sqlite3.Row]) -> Optional[dict[str, Any]]:
    return dict(row) if row is not None else None
