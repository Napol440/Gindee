import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()


def _get_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _get_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _get_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


@dataclass
class Settings:
    line_channel_secret: str = field(default_factory=lambda: os.environ.get("LINE_CHANNEL_SECRET", ""))
    line_channel_access_token: str = field(default_factory=lambda: os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", ""))
    line_rich_menu_auto_create: bool = field(default_factory=lambda: _get_bool("LINE_RICH_MENU_AUTO_CREATE", False))
    line_bot_url: str = field(default_factory=lambda: os.environ.get("LINE_BOT_URL", ""))
    gindee_base_url: str = field(default_factory=lambda: os.environ.get("GINDEE_BASE_URL", ""))
    openai_api_key: str = field(default_factory=lambda: os.environ.get("OPENAI_API_KEY", "").strip())
    openai_model: str = field(default_factory=lambda: os.environ.get("OPENAI_MODEL", "").strip() or "gpt-6-luna")
    gemini_coach_api_key: str = field(default_factory=lambda: os.environ.get("GINDEE_COACH_GEMINI_API_KEY", ""))
    # Demo mode: stand-in AI when no key is set, plus one-tap demo data (see app/demo.py).
    demo_mode: bool = field(default_factory=lambda: _get_bool("DEMO_MODE", False))
    db_path: str = field(default_factory=lambda: os.environ.get("DB_PATH", "data/bot.db"))
    default_timezone: str = field(default_factory=lambda: os.environ.get("DEFAULT_TIMEZONE", "Asia/Bangkok"))
    food_log_retention_days: int = field(default_factory=lambda: _get_int("FOOD_LOG_RETENTION_DAYS", 0))
    reminder_confirm_window_minutes: int = field(default_factory=lambda: _get_int("REMINDER_CONFIRM_WINDOW_MINUTES", 60))
    reminder_missed_followup_enabled: bool = field(default_factory=lambda: _get_bool("REMINDER_MISSED_FOLLOWUP_ENABLED", True))
    quota_warn_ratio: float = field(default_factory=lambda: _get_float("QUOTA_WARN_RATIO", 0.9))
    contact_missed_dose_push_enabled: bool = field(default_factory=lambda: _get_bool("CONTACT_MISSED_DOSE_PUSH_ENABLED", True))
    contact_video_review_enabled: bool = field(default_factory=lambda: _get_bool("CONTACT_VIDEO_REVIEW_ENABLED", False))
    video_max_seconds: int = field(default_factory=lambda: _get_int("VIDEO_MAX_SECONDS", 30))
    video_max_mb: int = field(default_factory=lambda: _get_int("VIDEO_MAX_MB", 15))
    movecheck_dir: str = field(default_factory=lambda: os.environ.get("MOVECHECK_DIR", "").strip())
    movecheck_python: str = field(default_factory=lambda: os.environ.get("MOVECHECK_PYTHON", "").strip())
    movecheck_max_seconds: int = field(default_factory=lambda: _get_int("MOVECHECK_MAX_SECONDS", 20))
    movecheck_max_mb: int = field(default_factory=lambda: _get_int("MOVECHECK_MAX_MB", 25))
    movecheck_timeout_seconds: int = field(default_factory=lambda: _get_int("MOVECHECK_TIMEOUT_SECONDS", 180))


settings = Settings()
