"""
InsightPulse — Gmail Client

Sends update emails via Resend API (preferred) or Gmail SMTP (fallback).
For production / team use: switch to Gmail OAuth2 (google-auth library).
"""

from __future__ import annotations

import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import requests

from insightpulse.config import _get, load_config

logger = logging.getLogger(__name__)

RESEND_API_URL = "https://api.resend.com/emails"


def send_email(
    subject: str,
    body: str,
    to_recipients: list[str] | None = None,
    sender_email: str | None = None,
    sender_password: str | None = None,
) -> bool:
    """
    Send an email via Resend (preferred) or Gmail SMTP (fallback).

    Priority:
    1. RESEND_API_KEY in .env → Resend API
    2. GMAIL_FROM + GMAIL_APP_PASSWORD in .env → Gmail SMTP

    Args:
        subject: Email subject line
        body: Plain-text email body
        to_recipients: List of recipient emails. Defaults to config EMAIL_RECIPIENTS.
        sender_email: From address. Defaults to config EMAIL_FROM (Resend) or GMAIL_FROM.
        sender_password: Gmail App Password (for SMTP fallback).

    Returns:
        True if sent successfully, False otherwise.
    """
    config = load_config()

    to_recipients = to_recipients or config.email_recipients

    # Try Resend first
    resend_api_key = _get("RESEND_API_KEY")
    if resend_api_key:
        return _send_via_resend(
            api_key=resend_api_key,
            subject=subject,
            body=body,
            to_recipients=to_recipients,
            from_email=sender_email or _get("EMAIL_FROM"),
        )

    # Fallback to Gmail SMTP
    return _send_via_gmail(
        subject=subject,
        body=body,
        to_recipients=to_recipients,
        sender_email=sender_email or config.gmail_from,
        sender_password=sender_password or config.gmail_app_password,
    )


def _send_via_resend(
    api_key: str,
    subject: str,
    body: str,
    to_recipients: list[str],
    from_email: str | None,
) -> bool:
    """Send email via Resend API."""
    if not from_email:
        logger.error("EMAIL_FROM not configured for Resend")
        return False

    try:
        # Resend expects single 'to' or array; we'll send individually for clarity
        for to in to_recipients:
            payload = {
                "from": from_email,
                "to": [to],
                "subject": subject,
                "text": body,
            }
            resp = requests.post(
                RESEND_API_URL,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=payload,
                timeout=15,
            )
            if not resp.ok:
                logger.error("Resend API error: %s — %s", resp.status_code, resp.text)
                return False

        logger.info("Email sent via Resend to %s", to_recipients)
        return True

    except Exception as exc:
        logger.error("Failed to send via Resend: %s", exc)
        return False


def _send_via_gmail(
    subject: str,
    body: str,
    to_recipients: list[str],
    sender_email: str,
    sender_password: str,
) -> bool:
    """Send email via Gmail SMTP (legacy fallback)."""
    if not sender_email or not sender_password:
        logger.error("Missing GMAIL_FROM or GMAIL_APP_PASSWORD in config")
        return False

    if not to_recipients:
        logger.warning("No recipients configured — skipping send")
        return False

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = sender_email
        msg["To"] = ", ".join(to_recipients)

        text_part = MIMEText(body, "plain")
        msg.attach(text_part)

        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(sender_email, sender_password)
            server.sendmail(sender_email, to_recipients, msg.as_string())

        logger.info("Email sent via Gmail to %s", to_recipients)
        return True

    except smtplib.SMTPAuthenticationError:
        logger.error(
            "Gmail auth failed — check your App Password. "
            "Generate one at: https://myaccount.google.com/apppasswords"
        )
        return False
    except Exception as exc:
        logger.error("Failed to send email: %s", exc)
        return False
