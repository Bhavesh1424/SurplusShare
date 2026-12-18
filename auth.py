import hashlib
import hmac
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
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

from db import get_db
from notifications import notify_password_reset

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
    if request.endpoint in ("static", "health", "manifest", "service_worker", "offline"):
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


def _reset_serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="surplusshare-password-reset")


def _password_fingerprint(password_hash):
    return hashlib.sha256((password_hash or "").encode("utf-8")).hexdigest()[:16]


def _build_reset_token(user):
    return _reset_serializer().dumps({"uid": user["id"], "ph": _password_fingerprint(user["password_hash"])})


def _verify_reset_token(token, max_age=1800):
    try:
        payload = _reset_serializer().loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None

    uid = payload.get("uid")
    ph = payload.get("ph") or ""
    if not isinstance(uid, int) or not ph:
        return None

    db = get_db()
    with db.cursor() as cur:
        cur.execute(
            "SELECT id, name, email, password_hash, is_active FROM users WHERE id = %s",
            (uid,),
        )
        user = cur.fetchone()

    if user is None or not user["is_active"]:
        return None
    if not hmac.compare_digest(_password_fingerprint(user["password_hash"]), ph):
        return None
    return user


@bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    """Request a 30-minute single-use password reset link."""
    if g.user is not None:
        return redirect(url_for(role_home_endpoint(g.user["role"])))

    email = ""
    dev_reset_url = None
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        if not EMAIL_RE.match(email):
            flash("Please enter a valid email address.", "error")
            return render_template("auth/forgot_password.html", email=email, dev_reset_url=None), 400

        db = get_db()
        with db.cursor() as cur:
            cur.execute(
                "SELECT id, name, email, password_hash, is_active FROM users WHERE email = %s",
                (email,),
            )
            user = cur.fetchone()

        if user is not None and user["is_active"]:
            token = _build_reset_token(user)
            reset_url = url_for("auth.reset_password", token=token, _external=True)
            notify_password_reset(user, reset_url)
            has_mail = any(
                current_app.config.get(k) for k in ("BREVO_API_KEY", "RESEND_API_KEY", "SMTP_HOST")
            )
            if current_app.debug and not has_mail:
                dev_reset_url = reset_url

        flash(
            "If an active account exists for that email, a password reset link has been sent (valid for 30 minutes).",
            "info",
        )
        return render_template("auth/forgot_password.html", email="", dev_reset_url=dev_reset_url)

    return render_template("auth/forgot_password.html", email=email, dev_reset_url=None)


@bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    """Set a new password using a valid single-use signed reset token."""
    if g.user is not None:
        return redirect(url_for(role_home_endpoint(g.user["role"])))

    user = _verify_reset_token(token)
    if user is None:
        flash("This password reset link is invalid or has expired. Please request a new one.", "error")
        return redirect(url_for("auth.forgot_password"))

    if request.method == "POST":
        password = request.form.get("password") or ""
        confirm_password = request.form.get("confirm_password") or ""

        if len(password) < 8:
            flash("Password must be at least 8 characters long.", "error")
            return render_template("auth/reset_password.html", token=token, email=user["email"]), 400
        if password != confirm_password:
            flash("Passwords do not match.", "error")
            return render_template("auth/reset_password.html", token=token, email=user["email"]), 400

        pw_hash = generate_password_hash(password)
        db = get_db()
        with db.cursor() as cur:
            cur.execute(
                "UPDATE users SET password_hash = %s WHERE id = %s",
                (pw_hash, user["id"]),
            )
        db.commit()

        flash("Your password has been updated. Please sign in with your new password.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/reset_password.html", token=token, email=user["email"])


@bp.route("/logout", methods=["POST"])
def logout():
    """Clear the current user session."""
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("home"))
