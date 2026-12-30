"""Tests for configuration loading and validation."""

from pathlib import Path

import pytest

from app.core.config import ConfigurationError, load_settings

VALID_ENV = {
    "ENVIRONMENT": "development",
    "CORS_ALLOWED_ORIGINS": "http://localhost:8501",
}
# A key for the tests of production settings: random-looking, longer than any algorithm needs.
TEST_AUTH_KEY = "q7Jk2mZp9xV4nL8wR3tY6uB1cE5hG0aSdF7jK2mZp9xV4nL8wR3tY6uB1cE5hG0a"
PRODUCTION_ENV = {
    "ENVIRONMENT": "production",
    "LLM_ZDR_CONFIRMED": "true",
    "AUTH_SECRET_KEY": TEST_AUTH_KEY,
    "DATA_CONTROLLER_NAME": "Hirelign Ekibi",
    "DATA_CONTROLLER_CONTACT": "kvkk@example.com",
}


def _set_env(monkeypatch: pytest.MonkeyPatch, **overrides: str) -> None:
    for name, value in {**VALID_ENV, **overrides}.items():
        monkeypatch.setenv(name, value)


def test_valid_environment_loads(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env)

    settings = load_settings(env_file=None)

    assert settings.environment == "development"
    assert settings.cors_allowed_origins == ["http://localhost:8501"]
    assert settings.app_name == "CookiEZ.ai"
    assert settings.debug is False


@pytest.mark.parametrize("missing", ["ENVIRONMENT", "CORS_ALLOWED_ORIGINS"])
def test_missing_required_variable_prevents_startup(
    clean_env: pytest.MonkeyPatch, missing: str
) -> None:
    _set_env(clean_env)
    clean_env.delenv(missing)

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert missing in str(error.value)


def test_unknown_environment_value_is_rejected(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env, ENVIRONMENT="staging")

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert "ENVIRONMENT" in str(error.value)


@pytest.mark.parametrize("origins", ["*", "http://ok.example,*", "localhost:8501", " , "])
def test_invalid_cors_origins_are_rejected(clean_env: pytest.MonkeyPatch, origins: str) -> None:
    _set_env(clean_env, CORS_ALLOWED_ORIGINS=origins)

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert "CORS_ALLOWED_ORIGINS" in str(error.value)


def test_multiple_origins_are_split_and_trailing_slash_removed(
    clean_env: pytest.MonkeyPatch,
) -> None:
    _set_env(clean_env, CORS_ALLOWED_ORIGINS="http://a.example:8501/, https://b.example")

    settings = load_settings(env_file=None)

    assert settings.cors_allowed_origins == ["http://a.example:8501", "https://b.example"]


def test_debug_is_forbidden_in_production(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env, **PRODUCTION_ENV, DEBUG="true")

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert "DEBUG" in str(error.value)


def test_error_message_does_not_echo_values(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env, ENVIRONMENT="super-secret-value")

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert "super-secret-value" not in str(error.value)


def test_settings_can_be_loaded_from_env_file(
    clean_env: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("ENVIRONMENT=test\nCORS_ALLOWED_ORIGINS=http://localhost:9000\n")

    settings = load_settings(env_file=str(env_file))

    assert settings.environment == "test"
    assert settings.cors_allowed_origins == ["http://localhost:9000"]


def test_llm_defaults(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env)

    settings = load_settings(env_file=None)

    assert settings.llm_provider == "openai"
    assert settings.llm_model == "gpt-4o-mini"
    assert settings.llm_temperature == 0.0
    assert settings.llm_timeout_seconds == 90
    assert settings.llm_max_retries == 3
    assert settings.llm_max_output_tokens == 12000
    assert settings.llm_zdr_confirmed is False
    assert settings.openai_api_key is None


def test_llm_settings_can_be_overridden_from_environment(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(
        clean_env,
        LLM_MODEL="another-model",
        LLM_TEMPERATURE="0.5",
        LLM_MAX_RETRIES="5",
        OPENAI_API_KEY="sk-test-not-a-real-key",
    )

    settings = load_settings(env_file=None)

    assert settings.llm_model == "another-model"
    assert settings.llm_temperature == 0.5
    assert settings.llm_max_retries == 5
    assert settings.openai_api_key is not None
    assert settings.openai_api_key.get_secret_value() == "sk-test-not-a-real-key"


def test_empty_temperature_switches_the_parameter_off(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env, LLM_TEMPERATURE="")

    assert load_settings(env_file=None).llm_temperature is None


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("LLM_TEMPERATURE", "5"),
        ("LLM_TIMEOUT_SECONDS", "0"),
        ("LLM_MAX_RETRIES", "-1"),
        ("LLM_MAX_OUTPUT_TOKENS", "0"),
        ("LLM_MODEL", ""),
        ("LLM_PROVIDER", "unknown"),
    ],
)
def test_invalid_llm_values_are_rejected(
    clean_env: pytest.MonkeyPatch, name: str, value: str
) -> None:
    _set_env(clean_env, **{name: value})

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert name in str(error.value)


def test_production_requires_zdr_confirmation(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env, ENVIRONMENT="production", AUTH_SECRET_KEY=TEST_AUTH_KEY)

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert "LLM_ZDR_CONFIRMED" in str(error.value)


def test_production_starts_when_zdr_is_confirmed(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env, **PRODUCTION_ENV)

    assert load_settings(env_file=None).environment == "production"


def test_api_key_value_is_not_echoed_in_error_messages(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env, OPENAI_API_KEY="sk-test-not-a-real-key", LLM_MAX_RETRIES="-1")

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert "sk-test-not-a-real-key" not in str(error.value)


def test_log_level_defaults_to_info_and_accepts_lowercase(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env)
    assert load_settings(env_file=None).log_level == "INFO"

    _set_env(clean_env, LOG_LEVEL="debug")
    assert load_settings(env_file=None).log_level == "DEBUG"


def test_invalid_log_level_is_rejected(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env, LOG_LEVEL="verbose")

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert "LOG_LEVEL" in str(error.value)


def test_pdf_settings_defaults(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env)

    settings = load_settings(env_file=None)

    assert settings.max_pdf_size_mb == 10
    assert settings.max_pdf_pages == 10
    assert settings.min_chars_per_page == 100


def test_pdf_settings_can_be_overridden(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env, MAX_PDF_SIZE_MB="2.5", MAX_PDF_PAGES="4", MIN_CHARS_PER_PAGE="30")

    settings = load_settings(env_file=None)

    assert (settings.max_pdf_size_mb, settings.max_pdf_pages, settings.min_chars_per_page) == (
        2.5,
        4,
        30,
    )


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("MAX_PDF_SIZE_MB", "0"),
        ("MAX_PDF_SIZE_MB", "-1"),
        ("MAX_PDF_SIZE_MB", "1000"),
        ("MAX_PDF_PAGES", "0"),
        ("MAX_PDF_PAGES", "100000"),
        ("MIN_CHARS_PER_PAGE", "0"),
        ("MAX_PDF_PAGES", "ten"),
    ],
)
def test_invalid_pdf_settings_are_rejected(
    clean_env: pytest.MonkeyPatch, name: str, value: str
) -> None:
    _set_env(clean_env, **{name: value})

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert name in str(error.value)


def test_cv_parsing_settings_defaults(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env)

    settings = load_settings(env_file=None)

    assert settings.cv_parse_max_retries == 2
    assert settings.min_cv_text_chars == 100
    assert settings.max_cv_text_chars == 30_000


def test_cv_parsing_settings_can_be_overridden(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env, CV_PARSE_MAX_RETRIES="4", MIN_CV_TEXT_CHARS="50", MAX_CV_TEXT_CHARS="9000")

    settings = load_settings(env_file=None)

    assert (settings.cv_parse_max_retries, settings.min_cv_text_chars) == (4, 50)
    assert settings.max_cv_text_chars == 9000


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("CV_PARSE_MAX_RETRIES", "-1"),
        ("CV_PARSE_MAX_RETRIES", "6"),
        ("MIN_CV_TEXT_CHARS", "0"),
        ("MAX_CV_TEXT_CHARS", "0"),
        ("CV_PARSE_MAX_RETRIES", "two"),
    ],
)
def test_invalid_cv_parsing_settings_are_rejected(
    clean_env: pytest.MonkeyPatch, name: str, value: str
) -> None:
    _set_env(clean_env, **{name: value})

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert name in str(error.value)


def test_max_cv_text_length_must_exceed_the_minimum(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env, MIN_CV_TEXT_CHARS="500", MAX_CV_TEXT_CHARS="500")

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert "MAX_CV_TEXT_CHARS" in str(error.value)


def test_job_posting_parsing_settings_defaults(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env)

    settings = load_settings(env_file=None)

    assert settings.job_parse_max_retries == 2
    assert settings.min_job_text_chars == 20
    assert settings.max_job_text_chars == 15_000


def test_job_posting_parsing_settings_can_be_overridden(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(
        clean_env, JOB_PARSE_MAX_RETRIES="0", MIN_JOB_TEXT_CHARS="5", MAX_JOB_TEXT_CHARS="3000"
    )

    settings = load_settings(env_file=None)

    assert (settings.job_parse_max_retries, settings.min_job_text_chars) == (0, 5)
    assert settings.max_job_text_chars == 3000


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("JOB_PARSE_MAX_RETRIES", "-1"),
        ("JOB_PARSE_MAX_RETRIES", "6"),
        ("MIN_JOB_TEXT_CHARS", "0"),
        ("MAX_JOB_TEXT_CHARS", "0"),
        ("JOB_PARSE_MAX_RETRIES", "two"),
    ],
)
def test_invalid_job_posting_parsing_settings_are_rejected(
    clean_env: pytest.MonkeyPatch, name: str, value: str
) -> None:
    _set_env(clean_env, **{name: value})

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert name in str(error.value)


def test_max_job_text_length_must_exceed_the_minimum(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env, MIN_JOB_TEXT_CHARS="500", MAX_JOB_TEXT_CHARS="500")

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert "MAX_JOB_TEXT_CHARS" in str(error.value)


def test_skill_normalization_settings_defaults(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env)

    settings = load_settings(env_file=None)

    assert settings.skill_llm_fallback_enabled is True
    assert settings.skill_llm_max_terms == 40


def test_skill_normalization_settings_can_be_overridden(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env, SKILL_LLM_FALLBACK_ENABLED="false", SKILL_LLM_MAX_TERMS="5")

    settings = load_settings(env_file=None)

    assert settings.skill_llm_fallback_enabled is False
    assert settings.skill_llm_max_terms == 5


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("SKILL_LLM_MAX_TERMS", "0"),
        ("SKILL_LLM_MAX_TERMS", "201"),
        ("SKILL_LLM_MAX_TERMS", "many"),
        ("SKILL_LLM_FALLBACK_ENABLED", "maybe"),
    ],
)
def test_invalid_skill_normalization_settings_are_rejected(
    clean_env: pytest.MonkeyPatch, name: str, value: str
) -> None:
    _set_env(clean_env, **{name: value})

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert name in str(error.value)


# --- semantic matching (card S2-4) -----------------------------------------------


def test_the_defaults(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env)

    settings = load_settings(env_file=None)

    assert settings.embedding_model == "text-embedding-3-small"
    assert settings.embedding_batch_size == 256
    assert settings.embedding_cache_size == 5000
    assert settings.semantic_match_threshold == 0.85


def test_the_settings_can_be_overridden(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(
        clean_env,
        EMBEDDING_MODEL="text-embedding-3-large",
        EMBEDDING_BATCH_SIZE="64",
        EMBEDDING_CACHE_SIZE="100",
        SEMANTIC_MATCH_THRESHOLD="0.72",
    )

    settings = load_settings(env_file=None)

    assert settings.embedding_model == "text-embedding-3-large"
    assert (settings.embedding_batch_size, settings.embedding_cache_size) == (64, 100)
    assert settings.semantic_match_threshold == 0.72


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("EMBEDDING_BATCH_SIZE", "0"),
        ("EMBEDDING_BATCH_SIZE", "2049"),
        ("EMBEDDING_CACHE_SIZE", "0"),
        ("SEMANTIC_MATCH_THRESHOLD", "-0.1"),
        ("SEMANTIC_MATCH_THRESHOLD", "1.5"),
        ("SEMANTIC_MATCH_THRESHOLD", "high"),
        ("EMBEDDING_MODEL", ""),
    ],
)
def test_invalid_settings_are_rejected(
    clean_env: pytest.MonkeyPatch, name: str, value: str
) -> None:
    _set_env(clean_env, **{name: value})

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert name in str(error.value)


# --- re-scoring and uplift (card S3-4) ------------------------------------------------


def test_the_uplift_settings_default_and_override(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env)
    settings = load_settings(env_file=None)
    assert settings.surface_evidenced_skills is True
    assert (settings.stuffing_max_mentions_per_position, settings.stuffing_max_density) == (2, 0.04)
    assert (settings.stuffing_penalty_points, settings.stuffing_max_penalty) == (5, 25)

    _set_env(
        clean_env,
        SURFACE_EVIDENCED_SKILLS="false",
        STUFFING_MAX_MENTIONS_PER_POSITION="3",
        STUFFING_MAX_DENSITY="0.06",
        STUFFING_PENALTY_POINTS="8",
        STUFFING_MAX_PENALTY="40",
    )
    settings = load_settings(env_file=None)
    assert settings.surface_evidenced_skills is False
    assert (settings.stuffing_max_mentions_per_position, settings.stuffing_max_density) == (3, 0.06)
    assert (settings.stuffing_penalty_points, settings.stuffing_max_penalty) == (8, 40)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("STUFFING_MAX_MENTIONS_PER_POSITION", "0"),
        ("STUFFING_MAX_DENSITY", "0"),
        ("STUFFING_MAX_DENSITY", "0.9"),
        ("STUFFING_PENALTY_POINTS", "-1"),
        ("STUFFING_MAX_PENALTY", "101"),
        ("SURFACE_EVIDENCED_SKILLS", "maybe"),
    ],
)
def test_invalid_uplift_settings_are_rejected(
    clean_env: pytest.MonkeyPatch, name: str, value: str
) -> None:
    _set_env(clean_env, **{name: value})

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert name in str(error.value)


def test_the_stuffing_cap_must_hold_one_penalty(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env, STUFFING_PENALTY_POINTS="20", STUFFING_MAX_PENALTY="10")

    with pytest.raises(ConfigurationError):
        load_settings(env_file=None)


# --- CV optimization (card S3-1) -----------------------------------------------------


def test_the_optimization_retries_default_and_override(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env)
    assert load_settings(env_file=None).optimize_max_retries == 2

    _set_env(clean_env, OPTIMIZE_MAX_RETRIES="4")
    assert load_settings(env_file=None).optimize_max_retries == 4


@pytest.mark.parametrize("value", ["-1", "6", "many"])
def test_invalid_optimization_retries_are_rejected(
    clean_env: pytest.MonkeyPatch, value: str
) -> None:
    _set_env(clean_env, OPTIMIZE_MAX_RETRIES=value)

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert "OPTIMIZE_MAX_RETRIES" in str(error.value)


# --- traffic-light thresholds (card S2-6) ------------------------------------------


def test_the_threshold_defaults_are_the_constants(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env)

    settings = load_settings(env_file=None)

    assert (settings.locked_threshold, settings.approved_threshold) == (65, 80)


def test_the_thresholds_can_be_overridden(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env, LOCKED_THRESHOLD="50", APPROVED_THRESHOLD="85")

    settings = load_settings(env_file=None)

    assert (settings.locked_threshold, settings.approved_threshold) == (50, 85)


@pytest.mark.parametrize(
    ("locked", "approved", "name"),
    [
        ("80", "80", "LOCKED_THRESHOLD"),
        ("90", "80", "LOCKED_THRESHOLD"),
        ("0", "80", "LOCKED_THRESHOLD"),
        ("100", "100", "LOCKED_THRESHOLD"),
        ("65", "101", "APPROVED_THRESHOLD"),
        ("65", "1", "APPROVED_THRESHOLD"),
        ("sixty", "80", "LOCKED_THRESHOLD"),
    ],
)
def test_thresholds_that_overlap_or_are_out_of_range_are_rejected(
    clean_env: pytest.MonkeyPatch, locked: str, approved: str, name: str
) -> None:
    _set_env(clean_env, LOCKED_THRESHOLD=locked, APPROVED_THRESHOLD=approved)

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert name in str(error.value) or "locked_threshold" in str(error.value).lower()


def test_llm_output_limit_is_large_enough_for_a_structured_cv(
    clean_env: pytest.MonkeyPatch,
) -> None:
    _set_env(clean_env)

    assert load_settings(env_file=None).llm_max_output_tokens >= 8000


def test_correction_batch_limit_default_and_override(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env)
    assert load_settings(env_file=None).max_correction_operations == 100

    _set_env(clean_env, MAX_CORRECTION_OPERATIONS="25")
    assert load_settings(env_file=None).max_correction_operations == 25


@pytest.mark.parametrize("value", ["0", "-5", "1001", "many"])
def test_invalid_correction_batch_limit_is_rejected(
    clean_env: pytest.MonkeyPatch, value: str
) -> None:
    _set_env(clean_env, MAX_CORRECTION_OPERATIONS=value)

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert "MAX_CORRECTION_OPERATIONS" in str(error.value)


# --- cover letter (card S3-5) --------------------------------------------------------


def test_the_cover_letter_retries_default_and_override(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env)
    assert load_settings(env_file=None).cover_letter_max_retries == 2

    _set_env(clean_env, COVER_LETTER_MAX_RETRIES="4")
    assert load_settings(env_file=None).cover_letter_max_retries == 4


@pytest.mark.parametrize("value", ["-1", "6", "many"])
def test_invalid_cover_letter_retries_are_rejected(
    clean_env: pytest.MonkeyPatch, value: str
) -> None:
    _set_env(clean_env, COVER_LETTER_MAX_RETRIES=value)

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert "COVER_LETTER_MAX_RETRIES" in str(error.value)


# --- PDF rendering (card S4-2) --------------------------------------------------------


def test_the_pdf_concurrency_default_and_override(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env)
    assert load_settings(env_file=None).pdf_max_concurrent_renders == 2

    _set_env(clean_env, PDF_MAX_CONCURRENT_RENDERS="8")
    assert load_settings(env_file=None).pdf_max_concurrent_renders == 8


@pytest.mark.parametrize("value", ["0", "-1", "17", "many"])
def test_an_invalid_pdf_concurrency_is_rejected(clean_env: pytest.MonkeyPatch, value: str) -> None:
    _set_env(clean_env, PDF_MAX_CONCURRENT_RENDERS=value)

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert "PDF_MAX_CONCURRENT_RENDERS" in str(error.value)
