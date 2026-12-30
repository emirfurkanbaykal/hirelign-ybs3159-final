"""Application configuration.

All configuration comes from environment variables (optionally loaded from a
local ``.env`` file). Nothing sensitive is hardcoded. Missing or invalid values
stop the application at startup with a short message naming the variable.
"""

import re
import secrets
from functools import lru_cache
from typing import Annotated, Final, Literal

from pydantic import (
    Field,
    PrivateAttr,
    SecretStr,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

# A Chrome extension origin: the 32-letter id is a-p only (no wildcard, no upper case).
_EXTENSION_ORIGIN = re.compile(r"chrome-extension://[a-p]{32}")

# Traffic-light thresholds (card S2-6). A score below LOCKED_THRESHOLD is red, from there up to
# (not including) APPROVED_THRESHOLD is yellow, from APPROVED_THRESHOLD up is green. Everything
# that needs a threshold reads them from here (or from the settings that default to them).
LOCKED_THRESHOLD: Final[int] = 65
APPROVED_THRESHOLD: Final[int] = 80


# The database (card S5-1). Only asynchronous drivers: a synchronous one would block the event loop.
SUPPORTED_DATABASE_DRIVERS: Final[tuple[str, ...]] = ("postgresql+asyncpg", "sqlite+aiosqlite")
DEFAULT_DATABASE_URL: Final[str] = "sqlite+aiosqlite:///./local_data/cookiez.db"

# Authentication (card S5-3). Only HMAC algorithms: with one shared secret there is nothing to gain
# from an asymmetric one, and a short list closes the "algorithm confusion" family of attacks.
# The minimum length of the secret is the size of the hash (RFC 7518, section 3.2), in bytes.
JWT_ALGORITHMS: Final[tuple[str, ...]] = ("HS256", "HS384", "HS512")
MIN_JWT_SECRET_BYTES: Final[dict[str, int]] = {"HS256": 32, "HS384": 48, "HS512": 64}
MIN_SECRET_DISTINCT_CHARS: Final[int] = 10
MIN_PRODUCTION_BCRYPT_ROUNDS: Final[int] = 12


# A policy version is a label, not text: a date or a number, 1-32 characters, no spaces.
POLICY_VERSION_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$"
# The Privacy Policy version in force unless PRIVACY_POLICY_VERSION says otherwise.
DEFAULT_PRIVACY_POLICY_VERSION = "2026-12-22.2"


class ConfigurationError(RuntimeError):
    """Raised when the application configuration is missing or invalid."""


class DatabaseSettings(BaseSettings):
    """The database settings alone, so that the migration tool does not need the whole application.

    ``DATABASE_URL`` holds a password in production: it is a secret (never printed, never logged,
    never part of an error message). The default is a local SQLite file for development.
    """

    # ``hide_input_in_errors``: a validation error must not repeat the value that was rejected.
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
    )

    database_url: SecretStr = SecretStr(DEFAULT_DATABASE_URL)
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_pool_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    db_pool_recycle_seconds: int = Field(default=1800, ge=60, le=86_400)

    @field_validator("database_url")
    @classmethod
    def _asynchronous_driver_only(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value().strip()
        scheme, separator, _ = raw.partition("://")
        allowed = ", ".join(SUPPORTED_DATABASE_DRIVERS)
        if not separator:
            raise ValueError(f"DATABASE_URL must look like driver://... with one of: {allowed}")
        if scheme not in SUPPORTED_DATABASE_DRIVERS:
            raise ValueError(
                f"DATABASE_URL must use an asynchronous driver ({allowed}); "
                f"the driver given is {scheme!r}"
            )
        try:
            make_url(raw)
        # (a bad port is a ValueError, and its message holds part of the URL)
        except (ArgumentError, ValueError):
            raise ValueError("DATABASE_URL could not be parsed (the value is not shown)") from None
        return SecretStr(raw)


class Settings(DatabaseSettings):
    """Validated application settings.

    Required variables: ``ENVIRONMENT``, ``CORS_ALLOWED_ORIGINS``.
    Optional variables: ``APP_NAME``, ``DEBUG``, ``LOG_LEVEL`` and the
    ``LLM_*`` / ``OPENAI_API_KEY`` group. The API key is optional at startup so
    the app (and ``/health``) runs without it; building the LLM provider without
    a key raises a clear error.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
    )

    environment: Literal["development", "test", "production"]
    # NoDecode: pydantic-settings must not try to parse the value as JSON;
    # the comma-separated string is split by the validator below.
    cors_allowed_origins: Annotated[list[str], NoDecode]
    app_name: str = "CookiEZ.ai"
    # Serve the web app (the ``web/`` folder: the Hirelign PWA) at ``/``, next to the API.
    web_enabled: bool = True
    debug: bool = False
    # Log level never changes what is logged, only how much: user content is never logged.
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    # --- PDF reading (card S1-1) ---
    max_pdf_size_mb: float = Field(default=10.0, gt=0, le=100)
    max_pdf_pages: int = Field(default=10, gt=0, le=200)
    # Average readable (non-whitespace) characters per page below which a PDF counts as scanned.
    min_chars_per_page: int = Field(default=100, ge=1)

    # --- CV parsing (card S1-3) ---
    cv_parse_max_retries: int = Field(default=2, ge=0, le=5)
    min_cv_text_chars: int = Field(default=100, ge=1)
    max_cv_text_chars: int = Field(default=30_000, ge=1)

    # --- Job posting parsing (card S2-2) ---
    job_parse_max_retries: int = Field(default=2, ge=0, le=5)
    min_job_text_chars: int = Field(default=20, ge=1)
    max_job_text_chars: int = Field(default=15_000, ge=1)
    # How many posting readings the process remembers, and for how long (card S8-1): the same text
    # is read once, so one posting cannot give two different lists of requirements. 0 switches it
    # off. Only the reading is kept (never the text, never a CV), in memory, nothing on a disk.
    job_posting_cache_entries: int = Field(default=128, ge=0, le=10_000)
    job_posting_cache_ttl_seconds: float = Field(default=3600.0, gt=0)
    # Drop names that appear only in the company text or benefits (sections.drop_out_of_context).
    job_posting_context_filter: bool = True
    # Whole analyses of the candidate's bank (F2, M3): the same posting twice costs one model
    # call. 0 switches it off. In memory only.
    analysis_cache_entries: int = Field(default=256, ge=0, le=10_000)
    analysis_cache_ttl_seconds: float = Field(
        default=3600.0, gt=0, le=86_400, allow_inf_nan=False
    )

    # analyze-mine (F2): the shortest posting text (spaces squeezed) it reads, and how often one
    # person may ask (in memory, per process). The floor of 300 is part of the API contract.
    analyze_mine_min_chars: int = Field(default=300, ge=300, le=15_000)
    analyze_mine_per_minute: int = Field(default=6, ge=1, le=1_000)
    analyze_mine_per_hour: int = Field(default=60, ge=1, le=100_000)

    # --- Skill normalization (card S2-3) ---
    # Names the synonym dictionary does not know may be matched to standard skills by one batched
    # model call. Switch it off for a fully local, free and deterministic normalization.
    skill_llm_fallback_enabled: bool = True
    skill_llm_max_terms: int = Field(default=40, ge=1, le=200)

    # --- Cover letter (card S3-5): repeats when the model's letter breaks the rules ---
    cover_letter_max_retries: int = Field(default=2, ge=0, le=5)

    # --- PDF rendering (card S4-2): how many PDFs are made at the same time ---
    pdf_max_concurrent_renders: int = Field(default=2, ge=1, le=16)

    # --- Re-scoring and uplift (card S3-4) ---
    # Add the skills a candidate's own experience text names to the skills list (never invents).
    surface_evidenced_skills: bool = True
    # A required keyword named more often than this in one position is stuffing (a CV that already
    # repeats it that often is not penalized for it).
    stuffing_max_mentions_per_position: int = Field(default=2, ge=1, le=10)
    stuffing_max_density: float = Field(default=0.04, gt=0, le=0.5)
    stuffing_penalty_points: int = Field(default=5, ge=0, le=50)
    stuffing_max_penalty: int = Field(default=25, ge=0, le=100)

    # --- CV optimization (card S3-1) ---
    optimize_max_retries: int = Field(default=2, ge=0, le=5)

    # --- Traffic-light decision engine (card S2-6) ---
    locked_threshold: int = Field(default=LOCKED_THRESHOLD, ge=1, le=99)
    approved_threshold: int = Field(default=APPROVED_THRESHOLD, ge=2, le=100)

    # --- Semantic matching (card S2-4) ---
    embedding_model: str = Field(default="text-embedding-3-small", min_length=1)
    embedding_batch_size: int = Field(default=256, ge=1, le=2048)
    embedding_cache_size: int = Field(default=5000, ge=1)
    # Cosine similarity from which a requirement counts as matched. Calibrate it with
    # `python -m scripts.calibrate_matching`: the best value depends on the embedding model.
    semantic_match_threshold: float = Field(default=0.85, ge=0, le=1)

    # --- Match quality (card S6-3) ---
    # Embeddings compare skill names and miss a specific skill that meets a broader requirement
    # ("CNN" for "image-based AI systems"). One batched model call looks at the requirements the
    # embeddings left open; its answer is checked in code. Switch it off for embeddings only.
    match_judge_enabled: bool = True
    match_judge_max_requirements: int = Field(default=40, ge=1, le=200)
    match_judge_max_skills: int = Field(default=150, ge=1, le=500)
    # A requirement that is close to a CV skill, but under the threshold, earns part of a point:
    # 0 at ``partial_credit_floor``, up to ``partial_credit_max`` just below the threshold.
    partial_credit_floor: float = Field(default=0.65, ge=0, le=1)
    partial_credit_max: float = Field(default=0.5, ge=0, lt=1)
    # What a missing mandatory requirement costs on top of its share of the score, and the most all
    # of them cost together. The formula was made with 10 and 30; the product owner halved both on
    # 22 December 2026 (three missing of twelve took a CV from 75 to 45).
    missing_mandatory_points: float = Field(default=5.0, ge=0, le=50)
    missing_mandatory_max_points: float = Field(default=15.0, ge=0, le=100)
    # The same for a missing preferred requirement: a CV that meets every mandatory one but lacks
    # two of five wanted extras is a good match (about 78), not an almost perfect one (92).
    missing_preferred_points: float = Field(default=7.0, ge=0, le=50)
    missing_preferred_max_points: float = Field(default=14.0, ge=0, le=100)

    # --- CV corrections (card S1-4) ---
    max_correction_operations: int = Field(default=100, ge=1, le=1000)

    # --- Requests (card S5-5) ---
    # The most a JSON or form request body may have. A body is read in full before the token is
    # looked at, so without a limit anyone could make the server hold a body of any size.
    max_request_body_kb: int = Field(default=512, ge=16, le=10_240)
    # The most time the match endpoints take, the AI model calls included. One call may already
    # wait 30 s and be retried: without a deadline a request could take minutes.
    match_timeout_seconds: float = Field(default=120.0, gt=0, le=600)

    # --- LLM access (card S0-2) ---
    llm_provider: Literal["openai"] = "openai"
    openai_api_key: SecretStr | None = None
    llm_model: str = Field(default="gpt-4o-mini", min_length=1)
    # ``None`` means "do not send a temperature" (some newer models reject it).
    llm_temperature: float | None = Field(default=0.0, ge=0, le=2)
    # The model that writes the tailored CV and the cover letter (everything else: ``llm_model``).
    cv_writer_model: str = Field(default="gpt-6.1-terra", min_length=1)
    # How much that model thinks first; thinking is billed as output. ``None`` (empty) sends
    # nothing, for a model without the setting; ``llm_temperature`` is then sent as usual.
    cv_writer_reasoning_effort: (
        Literal["none", "minimal", "low", "medium", "high", "xhigh", "max"] | None
    ) = "low"
    llm_timeout_seconds: float = Field(default=90.0, gt=0)
    llm_max_retries: int = Field(default=3, ge=0, le=10)
    llm_retry_base_delay_seconds: float = Field(default=1.0, ge=0)
    # A structured CV answer is long (every bullet is repeated word for word, plus the JSON
    # keys). 2000 tokens would cut off an ordinary 2-3 page CV, so the default is generous.
    llm_max_output_tokens: int = Field(default=12000, gt=0)
    # Zero data retention is an account/contract setting that code cannot verify.
    # This flag records the operator's confirmation and is enforced in production.
    llm_zdr_confirmed: bool = False

    # --- Job search (the "jobs that fit your CV" step) ---
    # Which source finds the listings: ``web_search`` (the OpenAI web search tool, needs only
    # OPENAI_API_KEY). Only job titles, skills and a place are sent to it, never a CV.
    jobs_source: Literal["web_search"] = "web_search"
    jobs_web_search_model: str = Field(default="gpt-4.1", min_length=1)
    jobs_timeout_seconds: float = Field(default=45.0, gt=0)
    # LinkedIn's public job search is asked too (no tokens; see app/services/jobs/linkedin.py).
    jobs_linkedin_search: bool = True
    jobs_linkedin_timeout_seconds: float = Field(default=8.0, gt=0, le=60)
    jobs_check_links: bool = True
    # A listing is scored only when its text has at least this many characters (a title alone
    # says too little to be scored).
    jobs_min_snippet_chars: int = Field(default=200, ge=50, le=5000)
    # One posting page may take this long to answer, all of a search's pages together at most the
    # budget; later answers count as "not checked" (the search goes on).
    jobs_link_timeout_seconds: float = Field(default=3.0, gt=0, le=30)
    jobs_link_budget_seconds: float = Field(default=4.0, gt=0, le=60)
    # The same search within these minutes is answered from memory (0 = off). Only titles, skills,
    # a place and filters make the key; it lives in the memory of the process.
    jobs_search_cache_minutes: float = Field(default=45.0, ge=0, le=24 * 60)

    # --- The account vault: a CV the person chose to keep, and one job alert (opt-in) ---
    # A Fernet key (made with ``Fernet.generate_key()``, see .env.example).
    # Without it the vault is off: nothing can be saved. What is saved is sealed with it.
    vault_key: SecretStr | None = None

    # --- The CRM (F5): the outbox sender. Off unless all of the address, the key and VAULT_KEY ---
    # ENGINE_KEY is a secret of the server: never printed, logged, or sent to the extension.
    crm_base_url: str | None = Field(default=None, max_length=255)
    engine_key: SecretStr | None = None
    # Adds ``occurred_at`` to activity, consent and career bodies. CRM v6 refuses it (422, every
    # body is extra=forbid), so it stays false until the CRM revision that takes it (E129).
    crm_send_occurred_at: bool = False
    crm_poll_seconds: float = Field(default=5, gt=0, le=3600)
    crm_timeout_seconds: float = Field(default=5, gt=0, le=60)
    crm_batch_size: int = Field(default=50, ge=1, le=1000)
    crm_max_attempts: int = Field(default=12, ge=1, le=100)
    crm_retry_base_seconds: float = Field(default=2, gt=0)
    crm_retry_max_seconds: float = Field(default=21_600, gt=0)

    # --- Sponsored cards of the interview pool ---
    # A JSON file with the sponsor of each category (see app.services.interview.sponsors). Empty
    # by default: without it there is no card. The card depends on the category only, never on
    # a person.
    sponsors_file: str | None = None
    # The nightly run of the job alerts (03:00 in Turkey = 00:00 UTC). Off unless asked for.
    alerts_scheduler_enabled: bool = False
    # The person chooses the hours of the day when the alert is searched (Turkish time). This many
    # hours at most, by plan: the free plan three; any other plan (``users.plan``, e.g. "pro",
    # given by the administrator) gets the paid number.
    alerts_runs_per_day_free: int = Field(default=3, ge=1, le=24)
    alerts_runs_per_day_paid: int = Field(default=5, ge=1, le=24)
    # "Search now" is extra: it does not use the hours above. This many times in 24 hours at most.
    alerts_manual_runs_per_day_free: int = Field(default=3, ge=1, le=24)
    alerts_manual_runs_per_day_paid: int = Field(default=5, ge=1, le=24)
    # One hourly round never searches for more alerts than this (a ceiling on the cost).
    alerts_max_runs_per_hour: int = Field(default=10, ge=1, le=1000)
    # How many found listings an alert keeps (the oldest go first).
    alerts_keep_matches: int = Field(default=30, ge=5, le=100)

    # --- Accounts that sign in with an e-mail address or with Google ---
    # Needs VAULT_KEY (the address is sealed there) and the SMTP settings below (the verification
    # and reset links are e-mailed). Off unless asked for.
    email_signup_enabled: bool = False
    # The "Client ID" of a Google Cloud OAuth client (Web). Empty: no Google button. Needs VAULT_KEY
    # only (Google proves the address, so no e-mail is sent).
    google_client_id: str | None = Field(default=None, max_length=255)
    # Tries allowed: sign-in per address and address of the person, sign-ups and mails per hour.
    login_attempts_per_15min: int = Field(default=8, ge=1, le=100)
    signups_per_hour: int = Field(default=5, ge=1, le=1000)
    mails_per_hour: int = Field(default=3, ge=1, le=100)

    # --- E-mail (alerts, verification, password reset): off unless all of these are set ---
    smtp_host: str | None = Field(default=None, max_length=255)
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_user: str | None = Field(default=None, max_length=255)
    smtp_password: SecretStr | None = None
    smtp_from: str | None = Field(default=None, max_length=255)
    # The address of this app as the person's browser sees it (the "stop these e-mails" link).
    public_base_url: str | None = Field(default=None, max_length=255)
    # Development only: no SMTP needed, every e-mail (its links included) is printed in the terminal
    # of the server instead of being sent. Refused when ENVIRONMENT=production.
    mail_to_console: bool = False

    # --- Authentication (card S5-3) ---
    # The key that signs the access tokens. Required in production; in development and tests a
    # random key is made for the process (tokens then stop working when it restarts).
    auth_secret_key: SecretStr | None = None
    auth_jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    auth_access_token_expire_minutes: int = Field(default=30, ge=1, le=1440)
    # While the person works the web app renews its token (POST /api/v1/auth/refresh), so a session
    # is not cut after AUTH_ACCESS_TOKEN_EXPIRE_MINUTES; it ends this many hours after the sign-in.
    auth_session_max_hours: int = Field(default=12, ge=1, le=168)
    auth_jwt_issuer: str = Field(default="cookiez-api", min_length=1, max_length=64)
    auth_jwt_audience: str = Field(default="cookiez-clients", min_length=1, max_length=64)
    # The cost of a password hash: each step doubles the time (12 is about a quarter of a second).
    auth_bcrypt_rounds: int = Field(default=12, ge=4, le=16)
    # Anyone may open an account only if this is true: the default keeps the API closed.
    auth_registration_enabled: bool = False

    # --- Consent and retention (card S5-7) ---
    # The version of the Privacy Policy / Terms of Service that is in force. A user who has not
    # accepted exactly this version must accept it again before their CV is processed. Change it
    # when the text changes (a date or a number: letters, digits, dot, dash, underscore).
    privacy_policy_version: str = Field(
        default=DEFAULT_PRIVACY_POLICY_VERSION, pattern=POLICY_VERSION_PATTERN
    )
    # Who runs this server (the data controller of the KVKK and the GDPR) and where a person sends
    # a request about their data (an address or an e-mail). Shown on the privacy screens through
    # ``GET /api/v1/legal``. Required when ENVIRONMENT=production: a privacy notice must name them.
    data_controller_name: Annotated[str, Field(max_length=200)] | None = None
    data_controller_contact: Annotated[str, Field(max_length=200)] | None = None
    # How long usage logs are kept, in days. At least 31: the monthly quota is counted from the
    # logs of the current month, and a shorter retention would erase part of it.
    max_retention_days: int = Field(default=90, ge=31, le=3650)
    # How many logs one DELETE removes (each batch is its own short transaction).
    retention_purge_batch_size: int = Field(default=5000, ge=100, le=100_000)

    _auth_secret_is_ephemeral: bool = PrivateAttr(default=False)

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        """Accept a comma-separated string such as ``http://a:1,http://b:2``."""
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("cors_allowed_origins")
    @classmethod
    def _validate_origins(cls, origins: list[str]) -> list[str]:
        """Require explicit http(s) origins or one browser extension id; no wildcards (M7)."""
        if not origins:
            raise ValueError("at least one origin is required")
        cleaned: list[str] = []
        for origin in origins:
            if "*" in origin:
                raise ValueError("wildcards ('*') are not allowed, list explicit origins")
            if origin.startswith("chrome-extension://"):
                if not _EXTENSION_ORIGIN.fullmatch(origin):
                    raise ValueError(
                        "an extension origin is chrome-extension:// and its 32-letter id (a-p)"
                    )
                cleaned.append(origin)
                continue
            if not origin.startswith(("http://", "https://")):
                raise ValueError(
                    "every origin must start with http://, https:// or chrome-extension://"
                )
            cleaned.append(origin.rstrip("/"))
        return cleaned

    @field_validator("log_level", mode="before")
    @classmethod
    def _uppercase_log_level(cls, value: object) -> object:
        """Accept ``info`` as well as ``INFO``."""
        return value.upper() if isinstance(value, str) else value

    @field_validator("llm_temperature", "cv_writer_reasoning_effort", mode="before")
    @classmethod
    def _empty_model_option_means_none(cls, value: object) -> object:
        """Allow ``LLM_TEMPERATURE=`` (or the effort, empty) to switch the parameter off."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("crm_base_url", "engine_key", mode="before")
    @classmethod
    def _empty_crm_value_means_none(cls, value: object) -> object:
        """Allow ``CRM_BASE_URL=`` and ``ENGINE_KEY=`` (empty) to leave the CRM off."""
        if isinstance(value, str) and not value.strip():
            return None
        if isinstance(value, SecretStr) and not value.get_secret_value().strip():
            return None
        return value

    @field_validator("crm_base_url")
    @classmethod
    def _crm_address_is_http(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not re.fullmatch(r"https?://[^\s/?#]+[^\s]*", value):
            raise ValueError("CRM_BASE_URL must be an http:// or https:// address")
        return value.rstrip("/")

    @model_validator(mode="after")
    def _crm_retry_window_and_https(self) -> "Settings":
        if self.crm_retry_max_seconds < self.crm_retry_base_seconds:
            raise ValueError("CRM_RETRY_MAX_SECONDS must not be less than CRM_RETRY_BASE_SECONDS")
        if (
            self.environment == "production"
            and self.crm_base_url is not None
            and not self.crm_base_url.startswith("https://")
        ):
            raise ValueError("CRM_BASE_URL must be an https:// address in production")
        return self

    @property
    def crm_enabled(self) -> bool:
        """The CRM is on only with its address, ENGINE_KEY and VAULT_KEY (the sealed outbox)."""
        return (
            self.crm_base_url is not None
            and self.engine_key is not None
            and self.vault_key is not None
        )

    @model_validator(mode="after")
    def _cv_text_limits_are_consistent(self) -> "Settings":
        if self.max_cv_text_chars <= self.min_cv_text_chars:
            raise ValueError("MAX_CV_TEXT_CHARS must be larger than MIN_CV_TEXT_CHARS")
        return self

    @model_validator(mode="after")
    def _job_text_limits_are_consistent(self) -> "Settings":
        if self.max_job_text_chars <= self.min_job_text_chars:
            raise ValueError("MAX_JOB_TEXT_CHARS must be larger than MIN_JOB_TEXT_CHARS")
        return self

    @model_validator(mode="after")
    def _the_signing_key_is_present_and_strong_enough(self) -> "Settings":
        if self.auth_secret_key is None:
            if self.environment == "production":
                raise ValueError("AUTH_SECRET_KEY must be set when ENVIRONMENT=production")
            return self  # made in ``model_post_init``
        secret = self.auth_secret_key.get_secret_value()
        minimum = MIN_JWT_SECRET_BYTES[self.auth_jwt_algorithm]
        if len(secret.encode("utf-8")) < minimum:
            raise ValueError(
                f"AUTH_SECRET_KEY must be at least {minimum} bytes long for "
                f"{self.auth_jwt_algorithm} (generate one: python -c "
                '"import secrets; print(secrets.token_urlsafe(64))")'
            )
        if len(set(secret)) < MIN_SECRET_DISTINCT_CHARS:
            raise ValueError("AUTH_SECRET_KEY is too repetitive: use a random key")
        return self

    @model_validator(mode="after")
    def _production_hashes_passwords_with_enough_work(self) -> "Settings":
        if (
            self.environment == "production"
            and self.auth_bcrypt_rounds < MIN_PRODUCTION_BCRYPT_ROUNDS
        ):
            raise ValueError(
                f"AUTH_BCRYPT_ROUNDS must be at least {MIN_PRODUCTION_BCRYPT_ROUNDS} "
                "when ENVIRONMENT=production"
            )
        return self

    def model_post_init(self, __context: object) -> None:
        """Make a signing key for this process when none is set (never in production)."""
        if self.auth_secret_key is None and self.environment != "production":
            size = MIN_JWT_SECRET_BYTES[self.auth_jwt_algorithm]
            self.auth_secret_key = SecretStr(secrets.token_urlsafe(size))
            self._auth_secret_is_ephemeral = True

    @property
    def jwt_secret(self) -> SecretStr:
        """The key that signs access tokens (always set once the settings exist)."""
        if self.auth_secret_key is None:  # pragma: no cover (post-init made one)
            raise RuntimeError("the signing key was not made")
        return self.auth_secret_key

    @property
    def auth_secret_is_ephemeral(self) -> bool:
        """True when the key was made for this process: tokens die with it."""
        return self._auth_secret_is_ephemeral

    @model_validator(mode="after")
    def _forbid_debug_in_production(self) -> "Settings":
        if self.environment == "production" and self.debug:
            raise ValueError("DEBUG must be false when ENVIRONMENT=production")
        return self

    @model_validator(mode="after")
    def _require_zdr_confirmation_in_production(self) -> "Settings":
        if self.environment == "production" and not self.llm_zdr_confirmed:
            raise ValueError(
                "LLM_ZDR_CONFIRMED must be true when ENVIRONMENT=production "
                "(confirm zero data retention / enterprise data terms with the LLM provider first)"
            )
        return self

    @model_validator(mode="after")
    def _no_console_mail_in_production(self) -> "Settings":
        if self.environment == "production" and self.mail_to_console:
            raise ValueError("MAIL_TO_CONSOLE must be false when ENVIRONMENT=production")
        return self

    @model_validator(mode="after")
    def _require_the_data_controller_in_production(self) -> "Settings":
        for name in ("data_controller_name", "data_controller_contact"):
            value = getattr(self, name)
            setattr(self, name, value.strip() or None if value else None)
        if self.environment == "production" and not (
            self.data_controller_name and self.data_controller_contact
        ):
            raise ValueError(
                "DATA_CONTROLLER_NAME and DATA_CONTROLLER_CONTACT must be set when "
                "ENVIRONMENT=production (the privacy notice must name who processes the data)"
            )
        return self

    @model_validator(mode="after")
    def _the_stuffing_cap_holds_one_penalty(self) -> "Settings":
        if self.stuffing_max_penalty < self.stuffing_penalty_points:
            raise ValueError("STUFFING_MAX_PENALTY must not be below STUFFING_PENALTY_POINTS")
        return self

    @model_validator(mode="after")
    def _thresholds_do_not_overlap(self) -> "Settings":
        if self.locked_threshold >= self.approved_threshold:
            raise ValueError("LOCKED_THRESHOLD must be lower than APPROVED_THRESHOLD")
        return self


def _format_validation_error(error: ValidationError) -> str:
    """Build a readable message that names variables but never echoes values."""
    lines = ["Invalid or missing configuration. Check your .env file (see .env.example):"]
    for item in error.errors(include_input=False):
        location = ".".join(str(part) for part in item["loc"]).upper() or "SETTINGS"
        lines.append(f"  - {location}: {item['msg']}")
    return "\n".join(lines)


def load_settings(env_file: str | None = ".env") -> Settings:
    """Load and validate settings.

    Args:
        env_file: Path of the dotenv file, or ``None`` to read only real
            environment variables.

    Raises:
        ConfigurationError: If a required variable is missing or a value is invalid.
    """
    try:
        return Settings(_env_file=env_file)
    except ValidationError as error:
        # ``from None`` keeps raw validation details (which may contain input
        # values) out of the traceback; the formatted message is enough.
        raise ConfigurationError(_format_validation_error(error)) from None


def load_database_settings(env_file: str | None = ".env") -> DatabaseSettings:
    """Load only the database settings (for the migration tool).

    Raises:
        ConfigurationError: If a value is invalid. The message never contains the URL.
    """
    try:
        return DatabaseSettings(_env_file=env_file)
    except ValidationError as error:
        raise ConfigurationError(_format_validation_error(error)) from None


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings instance (loaded once)."""
    return load_settings()
