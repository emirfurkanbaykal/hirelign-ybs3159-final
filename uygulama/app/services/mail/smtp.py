"""The e-mail of an alert: plain text over SMTP (STARTTLS): the listings and a way out.

An address is the person's own and is kept only inside the sealed alert. It is never logged. Every
message carries the link that switches the e-mails off with one click (also as a
``List-Unsubscribe`` header). Turkish law (No. 6563) wants the recipient's prior approval: the
app sends only when the person ticked the e-mail consent of the alert.
"""

import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage
from typing import Protocol

from app.core.config import Settings
from app.schemas.vault import AlertMatch

logger = logging.getLogger(__name__)

SHOWN = 5


class Mailer(Protocol):
    async def send(
        self, to: str, subject: str, body: str, *, unsubscribe_url: str | None = None
    ) -> None: ...


def alert_email(matches: list[AlertMatch], unsubscribe_url: str) -> tuple[str, str]:
    """The subject and the text of the message for these new listings (the best ones first)."""
    best = sorted(matches, key=lambda m: m.score, reverse=True)[:SHOWN]
    lines = [f"Hirelign: CV'ne uyan {len(matches)} yeni ilan buldum.", ""]
    for match in best:
        who = f" ({match.company})" if match.company else ""
        lines += [f"- {match.title}{who}: {match.score}/100", f"  {match.url}"]
    if len(matches) > len(best):
        lines.append(f"... ve {len(matches) - len(best)} ilan daha, uygulamada.")
    lines += [
        "",
        "Bu puanlar ilk tahmindir; ilanı sen okur, başvuruyu sen yaparsın.",
        "",
        "Bu e-postayı, ilan uyarında e-posta bildirimine onay verdiğin için aldın.",
        f"Bir tıkla durdurmak için: {unsubscribe_url}",
    ]
    return f"Hirelign: {len(matches)} yeni ilan", "\n".join(lines)


class SmtpMailer:
    def __init__(self, settings: Settings) -> None:
        self._host = str(settings.smtp_host)
        self._port = settings.smtp_port
        self._user = settings.smtp_user
        self._password = (
            settings.smtp_password.get_secret_value() if settings.smtp_password else None
        )
        self._from = str(settings.smtp_from)

    def _send(self, to: str, subject: str, body: str, unsubscribe_url: str | None) -> None:
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = self._from, to, subject
        if unsubscribe_url:
            message["List-Unsubscribe"] = f"<{unsubscribe_url}>"
        message.set_content(body)
        with smtplib.SMTP(self._host, self._port, timeout=30) as server:
            server.starttls(context=ssl.create_default_context())
            if self._user and self._password:
                server.login(self._user, self._password)
            server.send_message(message)

    async def send(
        self, to: str, subject: str, body: str, *, unsubscribe_url: str | None = None
    ) -> None:
        await asyncio.to_thread(self._send, to, subject, body, unsubscribe_url)


def build_mailer(settings: Settings) -> Mailer | None:
    """The mailer, or ``None`` when the e-mail is not set up (host, sender and public address).

    With ``MAIL_TO_CONSOLE=true`` (development only) and no SMTP host, the messages are printed in
    the terminal instead.
    """
    if settings.mail_to_console and not settings.smtp_host and settings.public_base_url:
        from app.services.mail.console import ConsoleMailer

        return ConsoleMailer()
    if not (settings.smtp_host and settings.smtp_from and settings.public_base_url):
        return None
    return SmtpMailer(settings)
