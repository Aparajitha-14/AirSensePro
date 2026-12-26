"""
Email System (Section 41).

Sends the generated report by SMTP or through Brevo, chosen by EMAIL_PROVIDER.
The look of the message lives in email_template.py.

If SMTP is not configured (SMTP_HOST unset -- the out-of-the-box demo state),
this logs the send instead of raising, so the report-generation flow still
completes and the file remains downloadable via the API.
"""
import base64
import logging
import smtplib
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path

import httpx

from ..config import settings
from .email_template import render_report_email

logger = logging.getLogger("aqi_system.email")


def email_report(to_email: str, context: dict, attachment: Path) -> bool:
    """Returns True once the mail provider has accepted the message."""
    brevo = settings.email_provider.lower() == "brevo"
    try:
        # Brevo's API has no inline pictures, so that version goes without them
        mail = render_report_email(context, attachment, with_images=not brevo)
        return _send_with_brevo(to_email, mail, attachment) if brevo else _send_with_smtp(to_email, mail, attachment)
    except Exception as e:
        logger.error(f"Failed to send report email to {to_email}: {e}")
        return False


def _send_with_smtp(to_email: str, mail: dict, attachment: Path) -> bool:
    if not settings.smtp_host:
        logger.info(f"[EMAIL DISABLED - no SMTP configured] Would send '{mail['subject']}' to {to_email} "
                    f"with attachment {attachment.name}")
        return False

    msg = EmailMessage()
    msg["Subject"] = mail["subject"]
    msg["From"] = formataddr((settings.email_from_name, settings.smtp_from))
    msg["To"] = to_email
    msg.set_content(mail["text"])
    msg.add_alternative(mail["html"], subtype="html")
    for cid, picture in mail["images"].items():
        msg.get_payload()[1].add_related(picture.read_bytes(), "image", "png" if picture.suffix == ".png" else "jpeg",
                                         cid=f"<{cid}>", filename=picture.name, disposition="inline")
    subtype = "pdf" if attachment.suffix == ".pdf" else "vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    msg.add_attachment(attachment.read_bytes(), maintype="application", subtype=subtype, filename=attachment.name)

    smtp_class = smtplib.SMTP_SSL if settings.smtp_port == 465 else smtplib.SMTP
    with smtp_class(settings.smtp_host, settings.smtp_port, timeout=20) as server:
        if settings.smtp_port != 465:
            server.starttls()
        if settings.smtp_username:
            server.login(settings.smtp_username, settings.smtp_password)
        server.send_message(msg)
    return True


def _send_with_brevo(to_email: str, mail: dict, attachment: Path) -> bool:
    if not settings.brevo_api_key or not settings.smtp_from:
        logger.error("Brevo email is enabled but BREVO_API_KEY or SMTP_FROM is missing")
        return False

    response = httpx.post(
        settings.brevo_api_base,
        headers={"accept": "application/json", "api-key": settings.brevo_api_key,
                 "content-type": "application/json"},
        json={
            "sender": {"name": settings.email_from_name, "email": settings.smtp_from},
            "to": [{"email": to_email}],
            "subject": mail["subject"],
            "htmlContent": mail["html"],
            "textContent": mail["text"],
            "attachment": [{
                "content": base64.b64encode(attachment.read_bytes()).decode("ascii"),
                "name": attachment.name,
            }],
        },
        timeout=20,
    )
    response.raise_for_status()
    logger.info(f"Brevo accepted report email for {to_email}")
    return True
