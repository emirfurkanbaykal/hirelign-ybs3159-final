"""Development e-mail: printed in the terminal, never sent, never allowed in production."""

import asyncio
import io

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.services.mail import build_mailer
from app.services.mail.console import ConsoleMailer
from app.services.mail.smtp import SmtpMailer


def settings(**changes: object) -> Settings:
    values: dict[str, object] = {
        "environment": "development",
        "cors_allowed_origins": ["http://localhost:8000"],
    }
    return Settings(_env_file=None, **(values | changes))  # type: ignore[arg-type]


def test_the_message_and_its_link_are_printed_instead_of_sent() -> None:
    out = io.StringIO()

    asyncio.run(
        ConsoleMailer(out).send(
            "a@b.co", "Hirelign: adresini doğrula", "Bağlantı: http://localhost:8000/x?token=t"
        )
    )

    text = out.getvalue()
    assert "Kime: a@b.co" in text and "http://localhost:8000/x?token=t" in text
    assert "gönderilmedi" in text


def test_the_console_is_used_only_when_asked_and_without_smtp() -> None:
    base = {"public_base_url": "http://localhost:8000"}

    assert build_mailer(settings(**base)) is None
    assert isinstance(build_mailer(settings(mail_to_console=True, **base)), ConsoleMailer)
    real = settings(mail_to_console=True, smtp_host="smtp.example.com", smtp_from="a@b.co", **base)
    assert isinstance(build_mailer(real), SmtpMailer)
    assert build_mailer(settings(mail_to_console=True)) is None  # no address for the links


def test_production_refuses_the_console() -> None:
    with pytest.raises(ValidationError, match="MAIL_TO_CONSOLE"):
        settings(
            environment="production",
            mail_to_console=True,
            llm_zdr_confirmed=True,
            auth_secret_key="q7Jk2mZp9xV4nL8wR3tY6uB1cE5hG0aSdF7jK2mZp9xV4nL8wR3tY6uB1cE5hG0a",
            data_controller_name="Hirelign",
            data_controller_contact="kvkk@example.com",
        )
