import re
from functools import wraps
from flask import (
    Blueprint,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from db import get_db

bp = Blueprint("auth", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^[0-9+\-\s]{8,20}$")


def role_home_endpoint(role):
    """Return the default dashboard endpoint for a given user role."""
    mapping = {
        "donor": "donor_dashboard",
        "receiver": "receiver_dashboard",
        "admin": "admin.admin_dashboard",
    }
    return mapping.get(role, "home")


@bp.before_app_request
def load_logged_in_user():
    """Load the active authenticated user onto g.user before each dynamic request."""
    if request.endpoint in ("static", "health"):
        g.user = None
        return

    user_id = session.get("user_id")
    if user_id is None:
        g.user = None
        return

    db = get_db()
    with db.cursor() as cur:
        cur.execute(
            "SELECT id, name, email, role, organization_name, phone, area, "
            "is_verified, is_active, created_at "
            "FROM users WHERE id = %s",
            (user_id,),
        )
        user = cur.fetchone()

    if user is None or not user["is_active"]:
        session.clear()
        g.user = None
        return

    g.user = user


def login_required(view):
    """Require an authenticated active user; redirect anonymous visitors to login."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)

    return wrapped


def role_required(*allowed_roles):
    """Restrict a route to specific roles and render 403 Access Denied otherwise."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                flash("Please log in to continue.", "warning")
                return redirect(url_for("auth.login"))
            if g.user["role"] not in allowed_roles:
                return render_template("errors/403.html", required_roles=allowed_roles), 403
            return view(*args, **kwargs)

        return wrapped

    return decorator


@bp.route("/signup", methods=["GET", "POST"])
def signup():
    """Register a new donor or receiver account (admin signup is blocked)."""
    if g.user is not None:
        return redirect(url_for(role_home_endpoint(g.user["role"])))

    localities = current_app.config["LOCALITIES"]
    form_data = {
        "name": "",
        "email": "",
        "role": request.args.get("role", "donor") if request.args.get("role") in ("donor", "receiver") else "donor",
        "organization_name": "",
        "phone": "",
        "area": localities[0],
    }

    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        role = (request.form.get("role") or "").strip().lower()
        organization_name = (request.form.get("organization_name") or "").strip()
        phone = (request.form.get("phone") or "").strip()
        area = (request.form.get("area") or "").strip()

        form_data = {
            "name": name,
            "email": email,
            "role": role if role in ("donor", "receiver") else "donor",
            "organization_name": organization_name,
            "phone": phone,
            "area": area,
        }

        errors = []
        if len(name) < 2:
            errors.append("Please enter your full name (at least 2 characters).")
        if not EMAIL_RE.match(email):
            errors.append("Please enter a valid email address.")
        if len(password) < 8:
            errors.append("Password must be at least 8 characters long.")
        if role not in ("donor", "receiver"):
            errors.append("Please select either Donor or Receiver.")
        if role == "receiver" and len(organization_name) < 2:
            errors.append("Receivers must enter an NGO, shelter, or volunteer group name.")
        if not PHONE_RE.match(phone):
            errors.append("Please enter a valid phone number.")
        if area not in localities:
            errors.append("Please select a valid locality from the list.")

        if not errors:
            db = get_db()
            with db.cursor() as cur:
                cur.execute("SELECT id FROM users WHERE email = %s", (email,))
                if cur.fetchone() is not None:
                    errors.append("An account with this email already exists.")

        if errors:
            for msg in errors:
                flash(msg, "error")
            return render_template("auth/signup.html", form_data=form_data, localities=localities), 400

        # Donors can post right away; receivers wait for admin verification (FR-12).
        is_verified = role == "donor"
        pw_hash = generate_password_hash(password)
        db = get_db()
        with db.cursor() as cur:
            cur.execute(
                "INSERT INTO users (name, email, password_hash, role, organization_name, "
                "phone, area, is_verified, is_active) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE)",
                (
                    name,
                    email,
                    pw_hash,
                    role,
                    organization_name or None,
                    phone,
                    area,
                    is_verified,
                ),
            )
            new_user_id = cur.lastrowid
        db.commit()

        session.clear()
        session["user_id"] = new_user_id
        if role == "receiver":
            flash("Account created. An admin will verify your receiver profile before you can claim listings.", "info")
        else:
            flash("Welcome to SurplusShare! Your donor account is ready.", "success")
        return redirect(url_for(role_home_endpoint(role)))

    return render_template("auth/signup.html", form_data=form_data, localities=localities)


@bp.route("/login", methods=["GET", "POST"])
def login():
    """Authenticate an active user and redirect to their role dashboard."""
    if g.user is not None:
        return redirect(url_for(role_home_endpoint(g.user["role"])))

    email = ""
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""

        db = get_db()
        with db.cursor() as cur:
            cur.execute(
                "SELECT id, password_hash, role, is_active FROM users WHERE email = %s",
                (email,),
            )
            user = cur.fetchone()

        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Invalid email or password.", "error")
            return render_template("auth/login.html", email=email), 401

        if not user["is_active"]:
            flash("Your account has been deactivated. Please contact an administrator.", "error")
            return render_template("auth/login.html", email=email), 403

        session.clear()
        session["user_id"] = user["id"]
        session.permanent = bool(request.form.get("remember"))
        flash("Signed in successfully.", "success")
        return redirect(url_for(role_home_endpoint(user["role"])))

    return render_template("auth/login.html", email=email)


@bp.route("/logout", methods=["POST"])
def logout():
    """Clear the current user session."""
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("home"))
