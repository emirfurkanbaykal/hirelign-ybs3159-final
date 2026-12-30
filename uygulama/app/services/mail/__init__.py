"""Sending the e-mail of the alerts (plain text, SMTP)."""

from app.services.mail.smtp import Mailer, SmtpMailer, alert_email, build_mailer

__all__ = ["Mailer", "SmtpMailer", "alert_email", "build_mailer"]
