"""The link of "stop these e-mails" (opened from a mailbox, so it needs no sign-in).

The token names the account and can only switch the e-mails of its alert off. It answers a small
page, whether or not there was anything to change (it says nothing about which accounts exist).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import HTMLResponse

from app.api.dependencies import get_app_settings, get_vault_service
from app.core.config import Settings
from app.services.alerts.unsubscribe import read_token
from app.services.vault import VaultService

router = APIRouter(prefix="/api/v1", tags=["alerts"])

_PAGE = (
    "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
    "<title>Hirelign</title><body style='font-family:system-ui;max-width:32rem;margin:4rem auto;"
    "padding:0 1rem'><h1>Hirelign</h1><p>{text}</p>"
)


@router.get("/unsubscribe", response_class=HTMLResponse, summary="Stop the e-mails of my alert")
async def unsubscribe(
    token: Annotated[str, Query(max_length=2000)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    vault: Annotated[VaultService, Depends(get_vault_service)],
) -> HTMLResponse:
    headers = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
    user_id = read_token(settings.jwt_secret.get_secret_value(), token)
    if user_id is None:
        text = (
            "Bu bağlantı geçersiz veya süresi dolmuş. "
            "Uygulamada uyarı ayarlarından e-postayı kapatabilirsin."
        )
        return HTMLResponse(_PAGE.format(text=text), status_code=400, headers=headers)
    await vault.unsubscribe(user_id)
    text = "Tamam: ilan uyarın için e-posta göndermeyeceğiz. E-posta adresin de silindi."
    return HTMLResponse(_PAGE.format(text=text), headers=headers)
