"""Shared constants: schedule defaults, activity multipliers, validation limits."""

SCHEDULE_DEFAULT_TIMES = {
    "morning": "08:00",
    "noon": "12:00",
    "evening": "18:00",
    "bedtime": "21:00",
}

SCHEDULE_LABEL_ORDER = ("morning", "noon", "evening", "bedtime")

ACTIVITY_MULTIPLIERS = {
    "sedentary": 1.2,
    "light": 1.375,
    "moderate": 1.55,
    "active": 1.725,
}

# Minimum daily calorie target by sex. "other" (undisclosed) uses the higher,
# more conservative floor so we never encourage very low intake.
KCAL_FLOOR = {
    "female": 1200,
    "male": 1500,
    "other": 1500,
}

# A target may never be more than this far below maintenance.
MAX_DAILY_DEFICIT = 500

AGE_RANGE = (18, 100)
HEIGHT_CM_RANGE = (100.0, 230.0)
WEIGHT_KG_RANGE = (30.0, 250.0)

# Manual target input sanity bounds (beyond floor/deficit rules).
TARGET_KCAL_RANGE = (800, 8000)

# State names for per-user conversation state.
STATE_AWAITING_FOOD_PHOTO = "awaiting_food_photo"
STATE_AWAITING_MEDICINE_PHOTO = "awaiting_medicine_photo"
STATE_MED_DRAFT = "med_draft"
STATE_LOG_ONBOARDING = "log_onboarding"
STATE_LOG_TARGET_EDIT = "log_target_edit"
STATE_AWAITING_FORM_VIDEO = "awaiting_form_video"
STATE_AWAITING_EXERCISE_LOG = "awaiting_exercise_log"
STATE_DETAILS_TEXT_EDIT = "details_text_edit"

PHOTO_STATE_TTL_SECONDS = 600          # 10 minutes
DRAFT_STATE_TTL_SECONDS = 1800         # 30 minutes
ONBOARDING_STATE_TTL_SECONDS = 1800    # refreshed on every step
FORM_STATE_TTL_SECONDS = 600           # 10 minutes
EXERCISE_STATE_TTL_SECONDS = 900       # 15 minutes
DETAILS_STATE_TTL_SECONDS = 900        # 15 minutes

# Rich menu
RICH_MENU_NAME = "gindee-main-menu-v3"

# Web app users are namespaced so LINE pushes never target them.
WEB_USER_PREFIX = "web:"
RICH_MENU_WIDTH = 2500
RICH_MENU_HEIGHT = 1686
