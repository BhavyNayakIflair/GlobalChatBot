import logging
import smtplib
from email.message import EmailMessage

from app.core.config import settings

logger = logging.getLogger(__name__)


def send_email(config: dict, subject: str, body: str, to: str | None = None) -> bool:
    """Send a plain-text email using the integration's SMTP settings, falling back to the server's."""
    recipients = [r.strip() for r in (to or config.get("to", "")).split(",") if r.strip()]
    host = config.get("smtp_host") or settings.smtp_host
    if not recipients:
        return False
    if not host:
        logger.warning("Email not sent (no SMTP host configured). To=%s Subject=%s\n%s", recipients, subject, body)
        return False

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = config.get("from_email") or settings.smtp_from or settings.smtp_user
    msg["To"] = ", ".join(recipients)
    msg.set_content(body)

    port = int(config.get("smtp_port") or settings.smtp_port)
    user = config.get("smtp_user") or settings.smtp_user
    password = config.get("smtp_password") or settings.smtp_password
    try:
        with smtplib.SMTP(host, port, timeout=15) as smtp:
            if settings.smtp_use_tls:
                smtp.starttls()
            if user:
                smtp.login(user, password)
            smtp.send_message(msg)
        return True
    except (smtplib.SMTPException, OSError):
        logger.exception("Failed to send email to %s", recipients)
        return False
