"""Postback/action registry.

Adding a new rich menu button = new feature module + one entry in HANDLERS
+ one entry in the rich menu AREAS list (scripts/create_rich_menu.py).
"""

from typing import Callable

from app.features import (
    food_log,
    food_scan,
    exercise_log,
    form_check,
    scan_medicine,
    video_verify,
)

# action name -> handler(event, params)
HANDLERS: dict[str, Callable] = {
    # Food Scan
    "log_food": food_scan.start,
    "log_exercise": exercise_log.start,
    "food_scan": food_scan.start,
    "save_meal": food_log.save_meal,
    "meal_tips": food_scan.tips,
    # My Food Log
    "change_details": food_log.change_details,
    "details_edit_field": food_log.details_edit_field,
    "details_set_value": food_log.details_set_value,
    "details_activity_options": food_log.details_activity_options,
    "details_set_activity": food_log.details_set_activity,
    "log_open": food_log.open_log,
    "log_week": food_log.week_view,
    "log_day": food_log.day_view,
    "log_month": food_log.month_view,
    "log_edit_target": food_log.edit_target_start,
    "log_set_target": food_log.set_target_manual,
    "log_delete_entry": food_log.delete_entry_list,
    "log_delete_do": food_log.delete_entry_do,
    "log_onboard_sex": food_log.onboard_sex,
    "log_onboard_activity": food_log.onboard_activity,
    "log_onboard_confirm": food_log.onboard_confirm,
    "log_delete_all_ask": food_log.delete_all_ask,
    "log_delete_all_yes": food_log.delete_all_yes,
    # Scan Medicine
    "med_scan": scan_medicine.start,
    "med_confirm": scan_medicine.confirm,
    "med_cancel": scan_medicine.cancel,
    "med_edit_times": scan_medicine.edit_times,
    "med_set_time": scan_medicine.set_time,
    "med_set_meal": scan_medicine.set_meal_timing,
    "med_list": scan_medicine.list_medicines,
    "med_pause": scan_medicine.pause_med,
    "med_delete": scan_medicine.delete_med,
    "med_video_toggle": scan_medicine.toggle_video_confirmation,
    "med_taken": scan_medicine.mark_taken,
    # Form check (video)
    "form_cancel": form_check.cancel,
    # Video verification
    "video_consent_yes": video_verify.consent_yes,
    "video_consent_no": video_verify.consent_no,
    "video_fallback_taken": video_verify.fallback_taken,
    "contact_review_ok": video_verify.contact_review,
    "contact_review_bad": video_verify.contact_review,
    # Account
    "delete_all_ask": food_log.delete_all_ask,
    "delete_all_yes": food_log.delete_all_yes,
}


def dispatch(action: str, event, params: dict) -> bool:
    """Run the handler for an action. Returns True if handled."""
    handler = HANDLERS.get(action)
    if handler is None:
        return False
    handler(event, params)
    return True


def parse_postback_data(data: str) -> tuple[str, dict]:
    """Parse 'action=foo&a=1&b=2' into ('foo', {'a': '1', 'b': '2'})."""
    params: dict[str, str] = {}
    action = ""
    for part in (data or "").split("&"):
        if not part:
            continue
        if "=" in part:
            k, v = part.split("=", 1)
        else:
            k, v = part, ""
        if k == "action":
            action = v
        else:
            params[k] = v
    return action, params
