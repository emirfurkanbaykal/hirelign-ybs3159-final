"""Authentication routes: log in, open an account (if allowed), change the password, who am I."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Form, Query, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.security import OAuth2PasswordRequestForm

from app.api.dependencies import (
    CurrentUserDep,
    bearer_token,
    get_app_settings,
    get_auth_service,
    get_identity_service,
    get_limits,
    get_mailer,
)
from app.core.config import Settings
from app.core.exceptions import TooManyAttemptsError
from app.schemas.accounts import UserRead
from app.schemas.auth import CurrentUser, PasswordChangeRequest, SignUpRequest, TokenResponse
from app.schemas.error import ErrorResponse
from app.schemas.identity import (
    Accepted,
    AuthConfig,
    EmailRequest,
    EmailSignUpRequest,
    GoogleRequest,
    ResetRequest,
)
from app.services.auth import AuthService
from app.services.identity import IdentityService, Limits
from app.services.mail import Mailer

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
_UNAUTHORIZED: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Not authenticated"}
}


def _never_cache(response: Response) -> None:
    """A token must not be kept by a browser or a proxy (RFC 6749, section 5.1)."""
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Log in",
    responses={
        401: {"model": ErrorResponse, "description": "Incorrect username or password"},
        409: {"model": ErrorResponse, "description": "Not the privacy policy version in force"},
    },
)
async def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    auth: AuthServiceDep,
    response: Response,
    request: Request,
    limits: Annotated[Limits, Depends(get_limits)],
    consent_policy_version: Annotated[
        str | None,
        Form(description="Optional: accept this version of the privacy policy at this sign-in"),
    ] = None,
) -> TokenResponse:
    """Exchange a user name and a password (as a form, OAuth 2.0 style) for an access token.

    Send ``consent_policy_version`` as well to accept the privacy policy in force while signing in
    (the time is recorded). Without it you still get a token, but CV processing is refused until
    the policy is accepted (see ``/api/v1/consent/me``).
    """
    if not (
        limits.login.allow("id:" + form.username.strip().lower())
        and limits.login_place.allow("ip:" + _place(request))
    ):
        raise TooManyAttemptsError("Too many sign-in tries, wait a few minutes")
    token = await auth.login(form.username, form.password, consent_policy_version)
    _never_cache(response)
    return token


def _place(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post(
    "/register",
    response_model=UserRead,
    status_code=201,
    summary="Open an account",
    responses={
        403: {"model": ErrorResponse, "description": "Registration is closed"},
        409: {
            "model": ErrorResponse,
            "description": "The user name is taken, or not the policy version in force",
        },
    },
)
async def register(request: SignUpRequest, auth: AuthServiceDep) -> UserRead:
    """Open an account. Closed unless the installation sets ``AUTH_REGISTRATION_ENABLED``.

    The new user says which version of the privacy policy they accept; it is recorded with the time.
    """
    return await auth.register(request)


@router.post(
    "/password",
    response_model=TokenResponse,
    summary="Change the password",
    responses={**_UNAUTHORIZED, 403: {"model": ErrorResponse, "description": "Wrong password"}},
)
async def change_password(
    request: PasswordChangeRequest, user: CurrentUserDep, auth: AuthServiceDep, response: Response
) -> TokenResponse:
    """Change the password. Every token made before is cancelled; a new one is returned."""
    token = await auth.change_password(user.id, request)
    _never_cache(response)
    return token


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Renew the token of my session",
    responses=_UNAUTHORIZED,
)
async def refresh(
    token: Annotated[str, Depends(bearer_token)],
    auth: Annotated[AuthService, Depends(get_auth_service)],
) -> TokenResponse:
    """A fresh token for a session that is still valid (the interface calls it while you work).

    Never past ``AUTH_SESSION_MAX_HOURS`` after the sign-in, and never for an account that was
    closed or whose password changed since.
    """
    return await auth.refresh(token)


@router.get("/me", response_model=CurrentUser, summary="Who am I", responses=_UNAUTHORIZED)
async def me(user: CurrentUserDep) -> CurrentUser:
    """The account of the token: the simplest protected route."""
    return user


# --- accounts with an e-mail address or Google (open routes: the person has no token yet) -----

IdentityDep = Annotated[IdentityService, Depends(get_identity_service)]
_PAGE = (
    "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
    "<title>Hirelign</title><body style='font-family:system-ui;max-width:32rem;margin:4rem auto;"
    "padding:0 1rem'><h1>Hirelign</h1><p>{text}</p><p><a href='/panel/'>Hirelign'a git</a></p>"
)


@router.get("/config", response_model=AuthConfig, summary="What the sign-in screen offers")
async def sign_in_options(
    settings: Annotated[Settings, Depends(get_app_settings)],
    mailer: Annotated[Mailer | None, Depends(get_mailer)],
) -> AuthConfig:
    ready = bool(
        settings.email_signup_enabled
        and settings.vault_key
        and mailer is not None
        and settings.public_base_url
    )
    google = bool(settings.google_client_id and settings.vault_key)
    return AuthConfig(
        email_signup=ready, google_client_id=settings.google_client_id if google else None
    )


@router.post("/signup", response_model=Accepted, status_code=202, summary="Open an account")
async def sign_up(body: EmailSignUpRequest, request: Request, identity: IdentityDep) -> Accepted:
    """Open an account with an e-mail address. A link is e-mailed; the account works after it.

    The answer is the same whether or not the address already has an account.
    """
    await identity.sign_up(body.email, body.password, _place(request))
    return Accepted()


@router.get(
    "/verify", response_class=HTMLResponse, summary="Prove the address (link of the e-mail)"
)
async def verify(
    token: Annotated[str, Query(max_length=2000)], identity: IdentityDep
) -> HTMLResponse:
    headers = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
    if await identity.verify(token):
        text = "E-posta adresin doğrulandı. Şimdi giriş yapabilirsin."
        return HTMLResponse(_PAGE.format(text=text), headers=headers)
    text = (
        "Bu bağlantı geçersiz veya süresi dolmuş. "
        "Giriş ekranından yeni bir bağlantı isteyebilirsin."
    )
    return HTMLResponse(_PAGE.format(text=text), status_code=400, headers=headers)


@router.post("/resend", response_model=Accepted, status_code=202, summary="Send the link again")
async def resend(body: EmailRequest, identity: IdentityDep) -> Accepted:
    await identity.resend(body.email)
    return Accepted()


@router.post("/forgot", response_model=Accepted, status_code=202, summary="I forgot my password")
async def forgot(body: EmailRequest, identity: IdentityDep) -> Accepted:
    await identity.forgot(body.email)
    return Accepted()


@router.post("/reset", response_model=TokenResponse, summary="Set a new password with the link")
async def reset(body: ResetRequest, identity: IdentityDep, response: Response) -> TokenResponse:
    token = await identity.reset(body.token, body.new_password)
    _never_cache(response)
    return token


@router.post("/google", response_model=TokenResponse, summary="Sign in with Google")
async def google(
    body: GoogleRequest, request: Request, identity: IdentityDep, response: Response
) -> TokenResponse:
    token = await identity.google_sign_in(body.credential, _place(request))
    _never_cache(response)
    return token
