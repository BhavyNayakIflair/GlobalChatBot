import logging
import smtplib
import socket
import ssl
import time
from email.message import EmailMessage

from app.core.config import settings
from app.integrations.delivery import DeliveryResult

logger = logging.getLogger(__name__)


def _resolve_smtp_mode(config: dict, port: int) -> str:
    mode = (config.get("smtp_mode") or "default").strip().lower()
    if mode in ("none", "starttls", "ssl"):
        return mode
    global_mode = (settings.smtp_mode or "default").strip().lower()
    if global_mode in ("none", "starttls", "ssl"):
        return global_mode
    if port == 465:
        return "ssl"
    return "starttls" if settings.smtp_use_tls else "none"


def send_email_detailed(config: dict, subject: str, body: str, to: str | None = None) -> DeliveryResult:
    """Send a plain-text email via SMTP (none/STARTTLS/SSL) and return a typed DeliveryResult."""
    recipients = [r.strip() for r in (to or config.get("to", "")).split(",") if r.strip()]
    host = (config.get("smtp_host") or settings.smtp_host or "").strip()
    if not recipients:
        return DeliveryResult(ok=False, error_code="invalid_config", error_message="No recipient email configured")
    if not host:
        logger.warning("Email not sent (no SMTP host configured). To=%s Subject=%s", recipients, subject)
        return DeliveryResult(ok=False, error_code="invalid_config", error_message="No SMTP host configured")

    raw_port = config.get("smtp_port") or settings.smtp_port
    try:
        port = int(raw_port)
    except (TypeError, ValueError):
        return DeliveryResult(ok=False, error_code="invalid_config", error_message="Invalid SMTP port")

    mode = _resolve_smtp_mode(config, port)
    user = config.get("smtp_user") or settings.smtp_user
    password = config.get("smtp_password") or settings.smtp_password
    sender = config.get("from_email") or settings.smtp_from or user

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = ", ".join(recipients)
    msg.set_content(body)

    started = time.monotonic()
    try:
        if mode == "ssl":
            context = ssl.create_default_context()
            with smtplib.SMTP_SSL(host, port, timeout=15, context=context) as smtp:
                if user:
                    smtp.login(user, password)
                smtp.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=15) as smtp:
                if mode == "starttls":
                    smtp.starttls(context=ssl.create_default_context())
                if user:
                    smtp.login(user, password)
                smtp.send_message(msg)
        latency_ms = int((time.monotonic() - started) * 1000)
        return DeliveryResult(ok=True, latency_ms=latency_ms, response_preview=f"Sent via {mode.upper()} to {len(recipients)} recipient(s)")
    except smtplib.SMTPAuthenticationError:
        latency_ms = int((time.monotonic() - started) * 1000)
        return DeliveryResult(ok=False, latency_ms=latency_ms, error_code="smtp_auth_error", error_message="SMTP authentication failed")
    except (TimeoutError, socket.timeout):
        latency_ms = int((time.monotonic() - started) * 1000)
        return DeliveryResult(ok=False, latency_ms=latency_ms, error_code="timeout", error_message="timeout: SMTP server did not respond in time")
    except ConnectionRefusedError:
        latency_ms = int((time.monotonic() - started) * 1000)
        return DeliveryResult(ok=False, latency_ms=latency_ms, error_code="connection_refused", error_message="connection refused by SMTP server")
    except (smtplib.SMTPException, ssl.SSLError, OSError) as exc:
        latency_ms = int((time.monotonic() - started) * 1000)
        logger.exception("Failed to send email to %s", recipients)
        return DeliveryResult(ok=False, latency_ms=latency_ms, error_code="smtp_error", error_message=f"SMTP error ({type(exc).__name__})")


def send_email(config: dict, subject: str, body: str, to: str | None = None) -> bool:
    """Send a plain-text email using the integration's SMTP settings, falling back to the server's."""
    return send_email_detailed(config, subject, body, to=to).ok
