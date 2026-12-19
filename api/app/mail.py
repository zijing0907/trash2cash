"""Sending e-mail (Phase 9a: password reset links; Phase 9b, part 3: notification copies). Plain SMTP with
STARTTLS, so any provider works.

Without SMTP_HOST nothing is sent: the message is written to the log instead, which is what a demo or a local run
needs. Tests replace app.state.mailer with one that only records.
"""

import logging
import smtplib
import ssl
from email.message import EmailMessage

from .config import Settings

log = logging.getLogger(__name__)


class Mailer:
    def __init__(self, settings: Settings):
        self.s = settings

    def send(self, to: str, subject: str, body: str) -> None:
        if not self.s.smtp_host:
            log.warning("E-mail is not set up (SMTP_HOST is empty). Not sent to %s: %s\n%s", to, subject, body)
            return
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self.s.smtp_from, to, subject
        msg.set_content(body)
        try:
            with smtplib.SMTP(self.s.smtp_host, self.s.smtp_port, timeout=15) as smtp:
                smtp.starttls(context=ssl.create_default_context())
                if self.s.smtp_user:
                    smtp.login(self.s.smtp_user, self.s.smtp_password)
                smtp.send_message(msg)
        except (OSError, smtplib.SMTPException):
            # Runs after the response was sent, so the person already saw "check your e-mail"; the log says why not
            log.exception("Could not send e-mail to %s", to)
