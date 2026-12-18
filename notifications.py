import logging
import smtplib
import threading
from email.message import EmailMessage
from flask import current_app

logger = logging.getLogger("surplusshare.mail")


def _deliver_smtp(cfg, to_email, subject, body):
    """Send a plain-text email via SMTP, logging failures without raising."""
    host = cfg.get("SMTP_HOST")
    if not host:
        logger.info("Email skipped (SMTP_HOST not configured): to=%s subject=%r", to_email, subject)
        return False

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg.get("SMTP_FROM") or cfg.get("SMTP_USER") or "noreply@surplusshare.local"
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
    }

    if current_app.config.get("TESTING"):
        _deliver_smtp(cfg, to_email, subject, body)
        return

    thread = threading.Thread(
        target=_deliver_smtp,
        args=(cfg, to_email, subject, body),
        daemon=True,
        name="smtp-notify",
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
