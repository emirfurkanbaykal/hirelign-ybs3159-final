"""Settings of the web interface, read from the environment (or ``.env``).

* ``BACKEND_URL``: where the FastAPI backend listens (default ``http://localhost:8000``).
* ``FRONTEND_MAX_UPLOAD_MB``: the largest CV the interface accepts (default 5 MB).
* ``FRONTEND_MIN_JOB_TEXT_CHARS`` / ``FRONTEND_MAX_JOB_TEXT_CHARS``: how short and how long a pasted
  job description may be (the backend's own defaults: 20 readable characters, 15,000 in all).
* ``BACKEND_TIMEOUT_SECONDS``: how long to wait for the backend (default 120 s: a CV goes through
  a language model).
* ``BACKEND_OPTIMIZE_TIMEOUT_SECONDS``: how long to wait for the optimization, the longest call
  (default 180 s: the backend's own limit is 120 s, so its answer arrives before this one runs out).
"""

from functools import lru_cache
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


class FrontendSettings(BaseSettings):
    """Validated settings of the web interface."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
    )

    backend_url: str = "http://localhost:8000"
    frontend_max_upload_mb: Annotated[float, Field(gt=0, le=100)] = 5.0
    backend_timeout_seconds: Annotated[float, Field(gt=0, le=600)] = 120.0
    backend_optimize_timeout_seconds: Annotated[float, Field(gt=0, le=900)] = 180.0
    frontend_min_job_text_chars: Annotated[int, Field(ge=1, le=10_000)] = 20
    frontend_max_job_text_chars: Annotated[int, Field(ge=1, le=200_000)] = 15_000

    @field_validator("backend_url")
    @classmethod
    def _a_plain_http_address(cls, value: str) -> str:
        """Only ``http(s)://host[:port][/prefix]``: no credentials, query or fragment."""
        text = value.strip()
        parts = urlsplit(text)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise ValueError("BACKEND_URL must look like http://host:port or https://host")
        if parts.username or parts.password or parts.query or parts.fragment:
            raise ValueError("BACKEND_URL must not contain credentials, a query or a fragment")
        return text.rstrip("/")

    @model_validator(mode="after")
    def _the_job_text_limits_agree(self) -> "FrontendSettings":
        if self.frontend_max_job_text_chars <= self.frontend_min_job_text_chars:
            raise ValueError(
                "FRONTEND_MAX_JOB_TEXT_CHARS must be larger than FRONTEND_MIN_JOB_TEXT_CHARS"
            )
        return self

    @property
    def max_upload_bytes(self) -> int:
        return int(self.frontend_max_upload_mb * 1024 * 1024)

    @property
    def sends_over_plain_http_to_a_remote_host(self) -> bool:
        """True when a password and a CV would travel unencrypted beyond this machine."""
        parts = urlsplit(self.backend_url)
        return parts.scheme == "http" and (parts.hostname or "") not in LOCAL_HOSTS


@lru_cache
def get_frontend_settings() -> FrontendSettings:
    return FrontendSettings()
