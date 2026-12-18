import json
import logging
import smtplib
import threading
import urllib.error
import urllib.request
from email.message import EmailMessage
from flask import current_app

logger = logging.getLogger("surplusshare.mail")


def _sender_email(cfg):
    return (cfg.get("SMTP_FROM") or cfg.get("SMTP_USER") or "noreply@surplusshare.local").strip()


def _deliver_brevo(cfg, to_email, subject, body):
    """Send an email over HTTPS using Brevo API v3 (works on Render Free tier)."""
    api_key = (cfg.get("BREVO_API_KEY") or "").strip()
    if not api_key:
        return False

    payload = json.dumps(
        {
            "sender": {
                "name": cfg.get("MAIL_SENDER_NAME") or "SurplusShare",
                "email": _sender_email(cfg),
            },
            "to": [{"email": to_email}],
            "subject": subject,
            "textContent": body,
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        "https://api.brevo.com/v3/smtp/email",
        data=payload,
        method="POST",
        headers={
            "accept": "application/json",
            "content-type": "application/json",
            "api-key": api_key,
            "User-Agent": "SurplusShare/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return 200 <= resp.status < 300
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="ignore")
        logger.warning("Brevo API delivery failed: to=%s status=%s body=%s", to_email, exc.code, err_body)
        return False
    except Exception as exc:
        logger.warning("Brevo API delivery failed: to=%s error=%s", to_email, exc)
        return False


def _deliver_resend(cfg, to_email, subject, body):
    """Send an email over HTTPS using Resend API (works on Render Free tier)."""
    api_key = (cfg.get("RESEND_API_KEY") or "").strip()
    if not api_key:
        return False

    sender_name = cfg.get("MAIL_SENDER_NAME") or "SurplusShare"
    sender_email = _sender_email(cfg)
    payload = json.dumps(
        {
            "from": f"{sender_name} <{sender_email}>",
            "to": [to_email],
            "subject": subject,
            "text": body,
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        "https://api.resend.com/emails",
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "SurplusShare/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return 200 <= resp.status < 300
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="ignore")
        logger.warning("Resend API delivery failed: to=%s status=%s body=%s", to_email, exc.code, err_body)
        return False
    except Exception as exc:
        logger.warning("Resend API delivery failed: to=%s error=%s", to_email, exc)
        return False


def _deliver_smtp(cfg, to_email, subject, body):
    """Send a plain-text email via SMTP, logging failures without raising."""
    host = cfg.get("SMTP_HOST")
    if not host:
        logger.info("Email skipped (no mail transport configured): to=%s subject=%r", to_email, subject)
        return False

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = _sender_email(cfg)
    msg["To"] = to_email
    msg.set_content(body)

    try:
        with smtplib.SMTP(host, int(cfg.get("SMTP_PORT", 587)), timeout=10) as server:
            if cfg.get("SMTP_USE_TLS", True):
                server.starttls()
            user = cfg.get("SMTP_USER")
            password = cfg.get("SMTP_PASSWORD")
            if user and password:
                server.login(user, password)
            server.send_message(msg)
        return True
    except Exception as exc:
        logger.warning("Email delivery failed (non-blocking): to=%s error=%s", to_email, exc)
        return False


def _deliver_email(cfg, to_email, subject, body):
    """Route email delivery via Brevo HTTPS, Resend HTTPS, or SMTP fallback."""
    if (cfg.get("BREVO_API_KEY") or "").strip():
        return _deliver_brevo(cfg, to_email, subject, body)
    if (cfg.get("RESEND_API_KEY") or "").strip():
        return _deliver_resend(cfg, to_email, subject, body)
    return _deliver_smtp(cfg, to_email, subject, body)


def send_email_async(to_email, subject, body):
    """Dispatch an email notification asynchronously so requests never block or fail."""
    if not to_email:
        return
    cfg = {
        "SMTP_HOST": current_app.config.get("SMTP_HOST", ""),
        "SMTP_PORT": current_app.config.get("SMTP_PORT", 587),
        "SMTP_USER": current_app.config.get("SMTP_USER", ""),
        "SMTP_PASSWORD": current_app.config.get("SMTP_PASSWORD", ""),
        "SMTP_FROM": current_app.config.get("SMTP_FROM", "noreply@surplusshare.local"),
        "SMTP_USE_TLS": current_app.config.get("SMTP_USE_TLS", True),
        "BREVO_API_KEY": current_app.config.get("BREVO_API_KEY", ""),
        "RESEND_API_KEY": current_app.config.get("RESEND_API_KEY", ""),
        "MAIL_SENDER_NAME": current_app.config.get("MAIL_SENDER_NAME", "SurplusShare"),
    }

    if current_app.config.get("TESTING"):
        _deliver_email(cfg, to_email, subject, body)
        return

    thread = threading.Thread(
        target=_deliver_email,
        args=(cfg, to_email, subject, body),
        daemon=True,
        name="mail-notify",
    )
    thread.start()


def notify_claim_created(donor, receiver, listing):
    """Email both donor and claiming receiver on claim (FR-10)."""
    receiver_label = receiver.get("organization_name") or receiver.get("name")
    donor_label = donor.get("organization_name") or donor.get("name")

    send_email_async(
        donor["email"],
        f"SurplusShare: '{listing['food_name']}' has been claimed",
        (
            f"Hello {donor['name']},\n\n"
            f"Your listing '{listing['food_name']}' ({listing['meals_count']} meals) "
            f"has been claimed by {receiver_label}.\n"
            f"Receiver contact: {receiver['name']} ({receiver['phone']})\n\n"
            "Once pickup happens, please confirm collection in your Donor Dashboard.\n\n"
            "— SurplusShare"
        ),
    )

    send_email_async(
        receiver["email"],
        f"SurplusShare: Pickup details for '{listing['food_name']}'",
        (
            f"Hello {receiver['name']},\n\n"
            f"You have claimed '{listing['food_name']}' ({listing['meals_count']} meals) "
            f"from {donor_label}.\n\n"
            f"Area: {listing['area']}\n"
            f"Pickup Address: {listing['address']}\n"
            f"Donor Contact: {donor['name']} ({donor['phone']})\n"
            f"Best before: {listing['expiry_time']}\n\n"
            "Please collect before the best-before time.\n\n"
            "— SurplusShare"
        ),
    )


def notify_collection_confirmed(donor, listing):
    """Email donor when pickup is confirmed as Collected (FR-10)."""
    send_email_async(
        donor["email"],
        f"SurplusShare: '{listing['food_name']}' marked as Collected",
        (
            f"Hello {donor['name']},\n\n"
            f"Pickup for '{listing['food_name']}' ({listing['meals_count']} meals) "
            "has been confirmed as Collected. Thank you for saving food from going to waste!\n\n"
            "— SurplusShare"
        ),
    )


def notify_password_reset(user, reset_url):
    """Email a time-limited password reset link to the user."""
    send_email_async(
        user["email"],
        "SurplusShare: Reset your password",
        (
            f"Hello {user['name']},\n\n"
            "We received a request to reset your SurplusShare password.\n"
            f"Reset your password using the link below (valid for 30 minutes, single use):\n\n"
            f"{reset_url}\n\n"
            "If you did not request this, you can safely ignore this email.\n\n"
            "— SurplusShare"
        ),
    )
