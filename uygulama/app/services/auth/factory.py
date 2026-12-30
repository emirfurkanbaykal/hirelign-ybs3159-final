"""Builds the parts of authentication that live for the whole process, from the settings."""

from dataclasses import dataclass

from app.core.addresses import login_key
from app.core.config import Settings
from app.core.security import PasswordHasher, TokenConfig, TokenManager


@dataclass(frozen=True)
class AuthComponents:
    """Shared by every request: the hasher (it keeps a dummy hash), the token maker, the switch."""

    hasher: PasswordHasher
    tokens: TokenManager
    registration_enabled: bool
    policy_version: str
    login_key: bytes | None = None


def build_auth_components(settings: Settings) -> AuthComponents:
    """The password hasher and the token manager the settings describe. Build once and share."""
    return AuthComponents(
        hasher=PasswordHasher(settings.auth_bcrypt_rounds),
        tokens=TokenManager(
            TokenConfig(
                secret=settings.jwt_secret,
                algorithm=settings.auth_jwt_algorithm,
                expires_minutes=settings.auth_access_token_expire_minutes,
                issuer=settings.auth_jwt_issuer,
                audience=settings.auth_jwt_audience,
                session_max_hours=settings.auth_session_max_hours,
            )
        ),
        registration_enabled=settings.auth_registration_enabled,
        policy_version=settings.privacy_policy_version,
        login_key=login_key(settings.vault_key.get_secret_value()) if settings.vault_key else None,
    )
