"""The extension may call the engine; nothing broader than that (M7, F2-AC-19, F2-AC-20)."""

import pytest

from app.core.config import ConfigurationError, load_settings

EXTENSION_ID = "abcdefghijklmnopabcdefghijklmnop"  # 32 letters from a to p
ENV = {"ENVIRONMENT": "development"}


def origins_from(clean_env: pytest.MonkeyPatch, value: str) -> list[str]:
    for name, item in {**ENV, "CORS_ALLOWED_ORIGINS": value}.items():
        clean_env.setenv(name, item)
    return load_settings(env_file=None).cors_allowed_origins


def test_extension_origin_validation(clean_env: pytest.MonkeyPatch) -> None:
    accepted = f"chrome-extension://{EXTENSION_ID}"
    assert origins_from(clean_env, f"http://localhost:8501,{accepted}") == [
        "http://localhost:8501",
        accepted,
    ]

    for refused in (
        "*",
        "chrome-extension://*",
        f"chrome-extension://{EXTENSION_ID.upper()}",  # an id is lower case
        "chrome-extension://abc",  # too short
        "ftp://example.com",
    ):
        with pytest.raises(ConfigurationError) as error:
            origins_from(clean_env, refused)
        assert "CORS_ALLOWED_ORIGINS" in str(error.value), refused


def test_extension_preflight_is_answered_only_for_the_allowed_id(settings: object) -> None:
    """F2-AC-20: the listed extension gets its origin back and may send Authorization."""
    from fastapi.testclient import TestClient

    from app.main import create_app

    accepted = f"chrome-extension://{EXTENSION_ID}"
    other = "chrome-extension://ponmlkjihgfedcbaponmlkjihgfedcba"
    app = create_app(settings.model_copy(update={"cors_allowed_origins": [accepted]}))  # type: ignore[attr-defined]
    request_headers = {
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization,content-type",
    }
    with TestClient(app) as client:
        ok = client.options(
            "/api/v1/match/analyze-mine", headers={"Origin": accepted, **request_headers}
        )
        refused = client.options(
            "/api/v1/match/analyze-mine", headers={"Origin": other, **request_headers}
        )

    assert ok.headers.get("access-control-allow-origin") == accepted
    assert "authorization" in ok.headers.get("access-control-allow-headers", "").lower()
    assert refused.headers.get("access-control-allow-origin") is None


@pytest.mark.parametrize(
    "refused",
    ["https://*", "http://*.example.com", "https://ex*ample.com",
     f"chrome-extension://{EXTENSION_ID}/", f"chrome-extension://{EXTENSION_ID}/path",
     f" chrome-extension://{EXTENSION_ID}x"],
)  # fmt: skip
def test_partial_wildcards_and_bent_extension_origins_are_refused(
    clean_env: pytest.MonkeyPatch, refused: str
) -> None:
    with pytest.raises(ConfigurationError) as error:
        origins_from(clean_env, refused)
    assert "CORS_ALLOWED_ORIGINS" in str(error.value)


def test_two_extension_ids_and_spaces_around_items(clean_env: pytest.MonkeyPatch) -> None:
    other = "chrome-extension://ponmlkjihgfedcbaponmlkjihgfedcba"
    value = f" chrome-extension://{EXTENSION_ID} , {other} "
    assert origins_from(clean_env, value) == [f"chrome-extension://{EXTENSION_ID}", other]
