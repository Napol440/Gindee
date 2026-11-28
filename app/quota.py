"""LINE monthly message quota checks (for guarding non-critical pushes)."""

import logging
from typing import Optional

from app.config import settings
from app.line_client import api

logger = logging.getLogger(__name__)


def monthly_usage_ratio() -> Optional[float]:
    """Return used/limit for this month, or None if unknown/unlimited.

    Uses GET /v2/bot/message/quota (limit) and GET /v2/bot/message/quota/consumption.
    """
    try:
        with api() as client:
            quota = client.get_message_quota()
            consumption = client.get_message_quota_consumption()
        if quota is None or consumption is None:
            return None
        limit = getattr(quota, "value", None)
        if limit is None or limit <= 0:
            return None  # unlimited or unknown
        return consumption.total_usage / limit
    except Exception as e:
        logger.warning("quota check failed: %s", type(e).__name__)
        return None


def should_skip_noncritical_push() -> bool:
    """True when usage >= QUOTA_WARN_RATIO: defer non-critical pushes.

    First reminders of a dose are critical and are NOT gated by this.
    Fails open (returns False) when the ratio is unknown so reminders still flow.
    """
    ratio = monthly_usage_ratio()
    if ratio is None:
        return False
    if ratio >= settings.quota_warn_ratio:
        logger.warning(
            "monthly message usage %.0f%% >= %.0f%% — skipping non-critical pushes",
            ratio * 100, settings.quota_warn_ratio * 100,
        )
        return True
    return False
