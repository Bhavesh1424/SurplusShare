from datetime import timedelta
import pymysql
from flask import (
    Blueprint,
    current_app,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

from auth import role_required
from db import get_db
from notifications import notify_claim_created, notify_collection_confirmed
from time_utils import now_ist, parse_local_datetime, to_input_value, to_ist_iso

bp = Blueprint("listings", __name__)

FOOD_TYPES = ("Veg", "Non-Veg", "Vegan")


def expire_stale_listings(db, current_time=None):
    """Mark Available or Claimed listings past expiry_time as Expired."""
    now = current_time or now_ist()
    with db.cursor() as cur:
        cur.execute(
            "UPDATE listings SET status = 'Expired' "
            "WHERE status IN ('Available', 'Claimed') AND expiry_time <= %s",
            (now,),
        )
        updated = cur.rowcount
    if updated:
        db.commit()
    return updated


def validate_listing_form(form, localities, current_time=None):
    """Validate listing create/edit form data and return (cleaned_data, errors)."""
    now = current_time or now_ist()

    food_name = (form.get("food_name") or "").strip()
    food_type = (form.get("food_type") or "").strip()
    meals_raw = (form.get("meals_count") or "").strip()
    quantity_note = (form.get("quantity_note") or "").strip()
    area = (form.get("area") or "").strip()
    address = (form.get("address") or "").strip()
    prepared_raw = (form.get("prepared_at") or "").strip()
    expiry_raw = (form.get("expiry_time") or "").strip()

    cleaned = {
        "food_name": food_name,
        "food_type": food_type if food_type in FOOD_TYPES else "Veg",
        "meals_count": meals_raw,
        "quantity_note": quantity_note,
        "area": area if area in localities else localities[0],
        "address": address,
        "prepared_at": prepared_raw,
        "expiry_time": expiry_raw,
    }

    errors = []
    if len(food_name) < 2 or len(food_name) > 150:
        errors.append("Please enter a food name (2–150 characters).")
    if food_type not in FOOD_TYPES:
        errors.append("Please choose a valid food type (Veg, Non-Veg, or Vegan).")

    meals_count = None
    try:
        meals_count = int(meals_raw)
        if meals_count < 1 or meals_count > 500:
            errors.append("Meals count must be a whole number between 1 and 500.")
    except ValueError:
        errors.append("Meals count must be a valid whole number.")

    if len(quantity_note) > 120:
        errors.append("Quantity note must be 120 characters or fewer.")
    if area not in localities:
        errors.append("Please select a locality from the list.")
    if len(address) < 5 or len(address) > 255:
        errors.append("Please enter a complete pickup address (5–255 characters).")

    prepared_dt = parse_local_datetime(prepared_raw)
    expiry_dt = parse_local_datetime(expiry_raw)
    if prepared_dt is None:
        errors.append("Please provide a valid prepared time.")
    if expiry_dt is None:
        errors.append("Please provide a valid best-before time.")

    if prepared_dt is not None and expiry_dt is not None:
        if prepared_dt > now + timedelta(minutes=15):
            errors.append("Prepared time cannot be in the future.")
        if expiry_dt <= now:
            errors.append("Best-before time must be in the future.")
        if expiry_dt <= prepared_dt:
            errors.append("Best-before time must be after prepared time.")

    cleaned["meals_int"] = meals_count
    cleaned["prepared_dt"] = prepared_dt
    cleaned["expiry_dt"] = expiry_dt
    return cleaned, errors


@bp.route("/post", methods=["GET", "POST"])
@role_required("donor")
def post_listing():
    """Create a new surplus food listing (Donor only)."""
    localities = current_app.config["LOCALITIES"]
    now = now_ist()
    form_data = {
        "food_name": "",
        "food_type": "Veg",
        "meals_count": "",
        "quantity_note": "",
        "area": g.user["area"] if g.user["area"] in localities else localities[0],
        "address": "",
        "prepared_at": to_input_value(now),
        "expiry_time": to_input_value(now + timedelta(hours=3)),
    }

    if request.method == "POST":
        cleaned, errors = validate_listing_form(request.form, localities, now)
        if errors:
            for msg in errors:
                flash(msg, "error")
            return (
                render_template(
                    "donor/listing_form.html",
                    mode="create",
                    form_data=cleaned,
                    localities=localities,
                    food_types=FOOD_TYPES,
                ),
                400,
            )

        db = get_db()
        with db.cursor() as cur:
            cur.execute(
                "INSERT INTO listings (donor_id, food_name, food_type, meals_count, quantity_note, "
                "area, address, prepared_at, expiry_time, status) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'Available')",
                (
                    g.user["id"],
                    cleaned["food_name"],
                    cleaned["food_type"],
                    cleaned["meals_int"],
                    cleaned["quantity_note"] or None,
                    cleaned["area"],
                    cleaned["address"],
                    cleaned["prepared_dt"],
                    cleaned["expiry_dt"],
                ),
            )
        db.commit()
        flash("Food listing published to the live board.", "success")
        return redirect(url_for("donor_dashboard"))

    return render_template(
        "donor/listing_form.html",
        mode="create",
        form_data=form_data,
        localities=localities,
        food_types=FOOD_TYPES,
    )


@bp.route("/listings/<int:listing_id>/edit", methods=["GET", "POST"])
@role_required("donor")
def edit_listing(listing_id):
    """Edit an existing Available listing owned by the current donor."""
    db = get_db()
    now = now_ist()
    expire_stale_listings(db, now)

    with db.cursor() as cur:
        cur.execute("SELECT * FROM listings WHERE id = %s", (listing_id,))
        listing = cur.fetchone()

    if listing is None:
        return render_template("errors/404.html"), 404
    if listing["donor_id"] != g.user["id"]:
        return render_template("errors/403.html", required_roles=("donor",)), 403
    if listing["status"] != "Available":
        flash("Only Available listings can be edited.", "warning")
        return redirect(url_for("donor_dashboard"))

    localities = current_app.config["LOCALITIES"]
    if request.method == "POST":
        cleaned, errors = validate_listing_form(request.form, localities, now)
        if errors:
            for msg in errors:
                flash(msg, "error")
            return (
                render_template(
                    "donor/listing_form.html",
                    mode="edit",
                    listing_id=listing_id,
                    form_data=cleaned,
                    localities=localities,
                    food_types=FOOD_TYPES,
                ),
                400,
            )

        with db.cursor() as cur:
            cur.execute(
                "UPDATE listings SET food_name = %s, food_type = %s, meals_count = %s, "
                "quantity_note = %s, area = %s, address = %s, prepared_at = %s, expiry_time = %s "
                "WHERE id = %s AND donor_id = %s AND status = 'Available'",
                (
                    cleaned["food_name"],
                    cleaned["food_type"],
                    cleaned["meals_int"],
                    cleaned["quantity_note"] or None,
                    cleaned["area"],
                    cleaned["address"],
                    cleaned["prepared_dt"],
                    cleaned["expiry_dt"],
                    listing_id,
                    g.user["id"],
                ),
            )
            updated = cur.rowcount
        db.commit()

        if updated == 0:
            flash("This listing is no longer Available and could not be updated.", "warning")
        else:
            flash("Listing updated.", "success")
        return redirect(url_for("donor_dashboard"))

    form_data = {
        "food_name": listing["food_name"],
        "food_type": listing["food_type"],
        "meals_count": str(listing["meals_count"]),
        "quantity_note": listing["quantity_note"] or "",
        "area": listing["area"],
        "address": listing["address"],
        "prepared_at": to_input_value(listing["prepared_at"]),
        "expiry_time": to_input_value(listing["expiry_time"]),
    }
    return render_template(
        "donor/listing_form.html",
        mode="edit",
        listing_id=listing_id,
        form_data=form_data,
        localities=localities,
        food_types=FOOD_TYPES,
    )


@bp.route("/listings/<int:listing_id>/cancel", methods=["POST"])
@role_required("donor")
def cancel_listing(listing_id):
    """Cancel an Available listing owned by the current donor."""
    db = get_db()
    now = now_ist()
    expire_stale_listings(db, now)

    with db.cursor() as cur:
        cur.execute("SELECT id, donor_id, status FROM listings WHERE id = %s", (listing_id,))
        listing = cur.fetchone()

    if listing is None:
        return render_template("errors/404.html"), 404
    if listing["donor_id"] != g.user["id"]:
        return render_template("errors/403.html", required_roles=("donor",)), 403

    with db.cursor() as cur:
        cur.execute(
            "UPDATE listings SET status = 'Cancelled' "
            "WHERE id = %s AND donor_id = %s AND status = 'Available'",
            (listing_id, g.user["id"]),
        )
        updated = cur.rowcount
    db.commit()

    if updated == 1:
        flash("Listing cancelled and removed from the live board.", "info")
    else:
        flash("Only Available listings can be cancelled.", "warning")
    return redirect(url_for("donor_dashboard"))


def fetch_available_listings(db, now, area="", food_type="", max_minutes=None, q=""):
    """Fetch Available, unexpired listings sorted soonest-expiry first (area only)."""
    with db.cursor() as cur:
        cur.execute(
            "SELECT l.id, l.food_name, l.food_type, l.meals_count, l.quantity_note, "
            "l.area, l.prepared_at, l.expiry_time, l.status, "
            "u.name AS donor_name, u.organization_name AS donor_org "
            "FROM listings l "
            "JOIN users u ON u.id = l.donor_id "
            "WHERE l.status = 'Available' AND l.expiry_time > %s AND u.is_active = TRUE "
            "ORDER BY l.expiry_time ASC",
            (now,),
        )
        rows = cur.fetchall()

    area_filter = area.strip()
    type_filter = food_type.strip()
    keyword = q.strip().lower()
    cutoff = now + timedelta(minutes=max_minutes) if max_minutes else None

    listings_data = []
    for row in rows:
        if area_filter and row["area"] != area_filter:
            continue
        if type_filter and row["food_type"] != type_filter:
            continue
        if cutoff and row["expiry_time"] > cutoff:
            continue
        donor_label = row["donor_org"] or row["donor_name"]
        if keyword and keyword not in row["food_name"].lower() and keyword not in donor_label.lower():
            continue

        item = dict(row)
        item["expiry_iso"] = to_ist_iso(row["expiry_time"])
        item["prepared_display"] = (
            row["prepared_at"].strftime("%I:%M %p")
            if hasattr(row["prepared_at"], "strftime")
            else str(row["prepared_at"])
        )
        item["expiry_display"] = (
            row["expiry_time"].strftime("%I:%M %p")
            if hasattr(row["expiry_time"], "strftime")
            else str(row["expiry_time"])
        )
        listings_data.append(item)
    return listings_data


@bp.route("/board")
@role_required("receiver")
def live_board():
    """Show Available, unexpired food listings sorted soonest-expiry first (area only)."""
    db = get_db()
    now = now_ist()
    expire_stale_listings(db, now)

    area = request.args.get("area", "")
    food_type = request.args.get("food_type", "")
    q = request.args.get("q", "")
    max_minutes_raw = (request.args.get("max_minutes") or "").strip()
    max_minutes = int(max_minutes_raw) if max_minutes_raw.isdigit() and int(max_minutes_raw) > 0 else None

    listings_data = fetch_available_listings(
        db, now, area=area, food_type=food_type, max_minutes=max_minutes, q=q
    )

    return render_template(
        "receiver/board.html",
        listings=listings_data,
        localities=current_app.config["LOCALITIES"],
        food_types=FOOD_TYPES,
        filters={"area": area, "food_type": food_type, "max_minutes": max_minutes_raw, "q": q},
    )


@bp.route("/api/listings")
@role_required("receiver")
def api_live_listings():
    """JSON endpoint for live in-page board filtering (area only, never private address)."""
    db = get_db()
    now = now_ist()
    expire_stale_listings(db, now)

    area = request.args.get("area", "")
    food_type = request.args.get("food_type", "")
    q = request.args.get("q", "")
    max_minutes_raw = (request.args.get("max_minutes") or "").strip()
    max_minutes = int(max_minutes_raw) if max_minutes_raw.isdigit() and int(max_minutes_raw) > 0 else None

    items = fetch_available_listings(
        db, now, area=area, food_type=food_type, max_minutes=max_minutes, q=q
    )

    payload = [
        {
            "id": item["id"],
            "food_name": item["food_name"],
            "food_type": item["food_type"],
            "meals_count": item["meals_count"],
            "quantity_note": item["quantity_note"] or "",
            "area": item["area"],
            "donor_label": item["donor_org"] or item["donor_name"],
            "prepared_display": item["prepared_display"],
            "expiry_display": item["expiry_display"],
            "expiry_iso": item["expiry_iso"],
            "claim_url": url_for("listings.claim_listing", listing_id=item["id"]),
        }
        for item in items
    ]
    return jsonify({"listings": payload, "is_verified": bool(g.user["is_verified"])})


@bp.route("/claims")
@role_required("receiver")
def my_claims():
    """Show the receiver's claimed and collected listings, revealing private pickup addresses."""
    db = get_db()
    now = now_ist()
    expire_stale_listings(db, now)

    with db.cursor() as cur:
        cur.execute(
            "SELECT l.id, l.food_name, l.food_type, l.meals_count, l.quantity_note, "
            "l.area, l.address, l.prepared_at, l.expiry_time, l.status, "
            "u.name AS donor_name, u.organization_name AS donor_org, u.phone AS donor_phone, "
            "c.claimed_at, c.collected_at "
            "FROM claims c "
            "JOIN listings l ON l.id = c.listing_id "
            "JOIN users u ON u.id = l.donor_id "
            "WHERE c.receiver_id = %s "
            "ORDER BY FIELD(l.status, 'Claimed', 'Collected', 'Expired'), c.claimed_at DESC",
            (g.user["id"],),
        )
        rows = cur.fetchall()

    claims_data = []
    for row in rows:
        item = dict(row)
        item["expiry_iso"] = to_ist_iso(row["expiry_time"])
        claims_data.append(item)

    return render_template("receiver/claims.html", claims=claims_data)


@bp.route("/listings/<int:listing_id>/claim", methods=["POST"])
@role_required("receiver")
def claim_listing(listing_id):
    """Atomically claim an Available, unexpired listing inside one transaction."""
    if not g.user["is_verified"]:
        flash("Your receiver account must be verified by an admin before you can claim food.", "error")
        return redirect(url_for("listings.live_board")), 403

    db = get_db()
    now = now_ist()
    expire_stale_listings(db, now)

    try:
        with db.cursor() as cur:
            cur.execute(
                "UPDATE listings SET status = 'Claimed' "
                "WHERE id = %s AND status = 'Available' AND expiry_time > %s",
                (listing_id, now),
            )
            if cur.rowcount != 1:
                db.rollback()
                flash("This listing is no longer available (already claimed, cancelled, or expired).", "warning")
                return redirect(url_for("listings.live_board")), 409

            cur.execute(
                "INSERT INTO claims (listing_id, receiver_id, claimed_at) VALUES (%s, %s, %s)",
                (listing_id, g.user["id"], now),
            )
        db.commit()
    except pymysql.IntegrityError:
        db.rollback()
        flash("This listing was just claimed by another receiver.", "warning")
        return redirect(url_for("listings.live_board")), 409
    except Exception:
        db.rollback()
        raise

    # Non-blocking FR-10 email notifications after commit
    try:
        with db.cursor() as cur:
            cur.execute(
                "SELECT l.food_name, l.meals_count, l.area, l.address, l.expiry_time, "
                "u.name AS donor_name, u.email AS donor_email, u.phone AS donor_phone, "
                "u.organization_name AS donor_org "
                "FROM listings l JOIN users u ON u.id = l.donor_id WHERE l.id = %s",
                (listing_id,),
            )
            info = cur.fetchone()
        if info:
            donor_info = {
                "name": info["donor_name"],
                "email": info["donor_email"],
                "phone": info["donor_phone"],
                "organization_name": info["donor_org"],
            }
            notify_claim_created(donor_info, g.user, info)
    except Exception:
        pass

    flash("Listing claimed and locked for you! Pickup address is now visible below.", "success")
    return redirect(url_for("listings.my_claims"))


@bp.route("/listings/<int:listing_id>/release", methods=["POST"])
@role_required("receiver")
def release_claim(listing_id):
    """Release a Claimed listing back to Available if best-before time has not passed."""
    db = get_db()
    now = now_ist()
    expire_stale_listings(db, now)

    try:
        with db.cursor() as cur:
            cur.execute(
                "SELECT l.status, l.expiry_time, c.receiver_id "
                "FROM listings l JOIN claims c ON c.listing_id = l.id "
                "WHERE l.id = %s",
                (listing_id,),
            )
            row = cur.fetchone()
            if row is None:
                db.rollback()
                return render_template("errors/404.html"), 404
            if row["receiver_id"] != g.user["id"]:
                db.rollback()
                return render_template("errors/403.html", required_roles=("receiver",)), 403
            if row["status"] != "Claimed" or row["expiry_time"] <= now:
                db.rollback()
                flash("Only active, unexpired claims can be released.", "warning")
                return redirect(url_for("listings.my_claims"))

            cur.execute(
                "UPDATE listings SET status = 'Available' "
                "WHERE id = %s AND status = 'Claimed' AND expiry_time > %s",
                (listing_id, now),
            )
            if cur.rowcount != 1:
                db.rollback()
                flash("Unable to release claim; listing may have expired.", "warning")
                return redirect(url_for("listings.my_claims"))

            cur.execute(
                "DELETE FROM claims WHERE listing_id = %s AND receiver_id = %s",
                (listing_id, g.user["id"]),
            )
        db.commit()
    except Exception:
        db.rollback()
        raise

    flash("Claim released. The listing is back on the live board.", "info")
    return redirect(url_for("listings.my_claims"))


@bp.route("/listings/<int:listing_id>/collect", methods=["POST"])
@role_required("donor", "receiver")
def mark_collected(listing_id):
    """Confirm pickup on a Claimed listing, recording collected_at and confirmed_by."""
    db = get_db()
    now = now_ist()

    try:
        with db.cursor() as cur:
            cur.execute(
                "SELECT l.id, l.donor_id, l.status, c.receiver_id "
                "FROM listings l "
                "JOIN claims c ON c.listing_id = l.id "
                "WHERE l.id = %s",
                (listing_id,),
            )
            row = cur.fetchone()
            if row is None:
                db.rollback()
                return render_template("errors/404.html"), 404

            is_owner_donor = g.user["role"] == "donor" and row["donor_id"] == g.user["id"]
            is_claiming_receiver = g.user["role"] == "receiver" and row["receiver_id"] == g.user["id"]
            if not (is_owner_donor or is_claiming_receiver):
                db.rollback()
                return render_template("errors/403.html", required_roles=("donor", "receiver")), 403

            if row["status"] != "Claimed":
                db.rollback()
                flash("Only Claimed listings can be marked as Collected.", "warning")
                return redirect(url_for("donor_dashboard" if is_owner_donor else "listings.my_claims"))

            cur.execute(
                "UPDATE listings SET status = 'Collected' WHERE id = %s AND status = 'Claimed'",
                (listing_id,),
            )
            if cur.rowcount != 1:
                db.rollback()
                flash("Could not mark listing as collected.", "warning")
                return redirect(url_for("donor_dashboard" if is_owner_donor else "listings.my_claims"))

            cur.execute(
                "UPDATE claims SET collected_at = %s, confirmed_by = %s "
                "WHERE listing_id = %s AND collected_at IS NULL",
                (now, g.user["id"], listing_id),
            )
        db.commit()
    except Exception:
        db.rollback()
        raise

    # Non-blocking FR-10 collection email after commit
    try:
        with db.cursor() as cur:
            cur.execute(
                "SELECT l.food_name, l.meals_count, u.name AS donor_name, u.email AS donor_email "
                "FROM listings l JOIN users u ON u.id = l.donor_id WHERE l.id = %s",
                (listing_id,),
            )
            info = cur.fetchone()
        if info:
            notify_collection_confirmed(
                {"name": info["donor_name"], "email": info["donor_email"]},
                info,
            )
    except Exception:
        pass

    flash("Pickup confirmed! Meals saved updated.", "success")
    return redirect(url_for("donor_dashboard" if g.user["role"] == "donor" else "listings.my_claims"))
