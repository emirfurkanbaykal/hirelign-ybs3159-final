"""Central API router.

New route modules are registered here, so ``main.py`` never has to change when
endpoints are added.
"""

from fastapi import APIRouter

from app.api.routes import (
    auth,
    consent,
    cv,
    health,
    interview,
    jobs,
    legal,
    match,
    match_mine,
    match_saved,
    site_forms,
    unsubscribe,
    usage,
    users,
    vault,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(consent.router)
api_router.include_router(usage.router)
api_router.include_router(users.router)
api_router.include_router(cv.router)
api_router.include_router(match.router)
api_router.include_router(match_mine.router)
api_router.include_router(match_saved.router)
api_router.include_router(site_forms.router)
api_router.include_router(jobs.router)
api_router.include_router(vault.router)
api_router.include_router(unsubscribe.router)
api_router.include_router(legal.router)
api_router.include_router(interview.router)
