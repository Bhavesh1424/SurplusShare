from flask import Blueprint, flash, g, redirect, render_template, url_for

from auth import role_required
from db import get_db
from listings import expire_stale_listings
from time_utils import now_ist

bp = Blueprint("admin", __name__)


@bp.route("/admin")
@role_required("admin")
def admin_dashboard():
    """Render Admin moderation console: receiver verification, users, and active listings."""
    db = get_db()
    now = now_ist()
    expire_stale_listings(db, now)

    with db.cursor() as cur:
        cur.execute(
            "SELECT id, name, email, role, organization_name, phone, area, "
            "is_verified, is_active, created_at "
            "FROM users "
            "ORDER BY FIELD(role, 'receiver', 'donor', 'admin'), is_verified ASC, created_at DESC"
        )
        users = cur.fetchall()

        cur.execute(
            "SELECT l.id, l.food_name, l.food_type, l.meals_count, l.area, l.address, "
            "l.expiry_time, l.status, u.name AS donor_name, u.organization_name AS donor_org "
            "FROM listings l JOIN users u ON u.id = l.donor_id "
            "ORDER BY FIELD(l.status, 'Available', 'Claimed', 'Collected', 'Expired', 'Cancelled'), l.created_at DESC"
        )
        listings = cur.fetchall()

    receivers = [u for u in users if u["role"] == "receiver"]
    moderatable_users = [u for u in users if u["id"] != g.user["id"] and u["role"] != "admin"]
    active_listings = [l for l in listings if l["status"] in ("Available", "Claimed")]

    totals = {
        "total_users": len(users),
        "pending_verifications": sum(1 for r in receivers if not r["is_verified"] and r["is_active"]),
        "verified_receivers": sum(1 for r in receivers if r["is_verified"] and r["is_active"]),
        "available_listings": sum(1 for l in listings if l["status"] == "Available"),
        "claimed_listings": sum(1 for l in listings if l["status"] == "Claimed"),
        "collected_listings": sum(1 for l in listings if l["status"] == "Collected"),
        "meals_saved": sum(int(l["meals_count"] or 0) for l in listings if l["status"] == "Collected"),
    }

    return render_template(
        "admin/dashboard.html",
        totals=totals,
        receivers=receivers,
        users=moderatable_users,
        active_listings=active_listings,
    )


@bp.route("/admin/users/<int:user_id>/verify", methods=["POST"])
@role_required("admin")
def verify_receiver(user_id):
    """Mark a receiver account as verified so they can claim food (FR-12)."""
    db = get_db()
    with db.cursor() as cur:
        cur.execute(
            "UPDATE users SET is_verified = TRUE WHERE id = %s AND role = 'receiver'",
            (user_id,),
        )
        updated = cur.rowcount
    db.commit()

    if updated:
        flash("Receiver verified and unlocked for claiming.", "success")
    else:
        flash("Receiver account not found.", "warning")
    return redirect(url_for("admin.admin_dashboard"))


@bp.route("/admin/users/<int:user_id>/unverify", methods=["POST"])
@role_required("admin")
def unverify_receiver(user_id):
    """Revoke verification on a receiver account."""
    db = get_db()
    with db.cursor() as cur:
        cur.execute(
            "UPDATE users SET is_verified = FALSE WHERE id = %s AND role = 'receiver'",
            (user_id,),
        )
        updated = cur.rowcount
    db.commit()

    if updated:
        flash("Receiver verification revoked.", "info")
    else:
        flash("Receiver account not found.", "warning")
    return redirect(url_for("admin.admin_dashboard"))


@bp.route("/admin/users/<int:user_id>/toggle-active", methods=["POST"])
@role_required("admin")
def toggle_user_active(user_id):
    """Deactivate or reactivate a non-admin user (FR-13)."""
    if user_id == g.user["id"]:
        flash("You cannot deactivate your own admin account.", "warning")
        return redirect(url_for("admin.admin_dashboard")), 400

    db = get_db()
    with db.cursor() as cur:
        cur.execute("SELECT id, role, is_active FROM users WHERE id = %s", (user_id,))
        target = cur.fetchone()
        if target is None:
            return render_template("errors/404.html"), 404
        if target["role"] == "admin":
            flash("Admin accounts cannot be deactivated here.", "warning")
            return redirect(url_for("admin.admin_dashboard")), 403

        new_state = not bool(target["is_active"])
        cur.execute("UPDATE users SET is_active = %s WHERE id = %s", (new_state, user_id))
    db.commit()

    flash("User account reactivated." if new_state else "User account deactivated.", "info")
    return redirect(url_for("admin.admin_dashboard"))


@bp.route("/admin/listings/<int:listing_id>/remove", methods=["POST"])
@role_required("admin")
def remove_listing(listing_id):
    """Remove an unsafe or inappropriate listing from the live board (FR-13)."""
    db = get_db()
    with db.cursor() as cur:
        cur.execute("SELECT id, status FROM listings WHERE id = %s", (listing_id,))
        listing = cur.fetchone()
        if listing is None:
            return render_template("errors/404.html"), 404

        cur.execute(
            "UPDATE listings SET status = 'Cancelled' "
            "WHERE id = %s AND status IN ('Available', 'Claimed')",
            (listing_id,),
        )
        updated = cur.rowcount
    db.commit()

    if updated:
        flash("Listing removed from the live board.", "info")
    else:
        flash("Listing is already closed.", "warning")
    return redirect(url_for("admin.admin_dashboard"))
