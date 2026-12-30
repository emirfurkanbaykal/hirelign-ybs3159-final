"""What a plan allows, and when an alert is searched.

The free plan is ``free``; every other value of ``users.plan`` is a paid one (the administrator
gives it; there is no payment in this application yet).

* The person chooses the **hours of the day** when the alert is searched (Turkish time, UTC+3,
  which has no summer time). The plan sets how many hours: free three, paid five.
* "Search now" is extra: it does not use those hours and has its own limit in 24 hours.
"""

from app.core.config import Settings
from app.services.vault.schedule import TURKEY, next_slot

FREE_PLAN = "free"

__all__ = ["FREE_PLAN", "TURKEY", "manual_runs_per_day", "next_slot", "runs_per_day"]


def runs_per_day(settings: Settings, plan: str) -> int:
    """How many hours of the day the person may choose for the scheduled search."""
    return (
        settings.alerts_runs_per_day_free
        if plan == FREE_PLAN
        else settings.alerts_runs_per_day_paid
    )


def manual_runs_per_day(settings: Settings, plan: str) -> int:
    """How many times "search now" may be pressed in 24 hours."""
    return (
        settings.alerts_manual_runs_per_day_free
        if plan == FREE_PLAN
        else settings.alerts_manual_runs_per_day_paid
    )
