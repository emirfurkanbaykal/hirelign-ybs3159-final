"""Job alerts: a saved search that runs by itself and tells the person what is new."""

from app.services.alerts.plans import manual_runs_per_day, next_slot, runs_per_day
from app.services.alerts.runner import run_alert
from app.services.alerts.scheduler import (
    AlertRuntime,
    alert_loop,
    run_due,
    seconds_until_next_round,
)

__all__ = [
    "AlertRuntime",
    "alert_loop",
    "manual_runs_per_day",
    "next_slot",
    "run_alert",
    "run_due",
    "runs_per_day",
    "seconds_until_next_round",
]
