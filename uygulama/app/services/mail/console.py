"""Development only: an e-mail is printed in the terminal of the server instead of being sent.

So that sign-up, the verification link, the password reset and the alert e-mails can be tried
without an SMTP account (``MAIL_TO_CONSOLE=true``). It writes to standard output, never to the
log files, and the settings refuse it in production: the address and the links of a real person
must never land in a terminal.
"""

import sys
from typing import TextIO

RULE = "=" * 72


class ConsoleMailer:
    """A ``Mailer`` that prints the message instead of sending it."""

    def __init__(self, stream: TextIO | None = None) -> None:
        self._stream = stream

    async def send(
        self, to: str, subject: str, body: str, *, unsubscribe_url: str | None = None
    ) -> None:
        stream = self._stream or sys.stdout
        lines = [
            "",
            RULE,
            "E-POSTA (gönderilmedi, MAIL_TO_CONSOLE=true: yalnızca geliştirme)",
            f"Kime: {to}",
            f"Konu: {subject}",
            "-" * 72,
            body,
        ]
        if unsubscribe_url:
            lines.append(f"[List-Unsubscribe: {unsubscribe_url}]")
        lines += [RULE, ""]
        stream.write("\n".join(lines) + "\n")
        stream.flush()
