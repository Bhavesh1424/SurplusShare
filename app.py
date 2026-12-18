import codecs
import encodings.idna  # noqa: F401 - pre-register IDNA codec before threaded WSGI workers start
import os
from pathlib import Path
import threading
import time

try:
    codecs.lookup("idna")
except LookupError:
    def _fallback_idna_search(name):
        if name.lower() == "idna":
            return codecs.lookup("ascii")
        return None
    codecs.register(_fallback_idna_search)
from flask import Flask, Response, flash, g, jsonify, redirect, render_template, send_from_directory, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix

from admin import bp as admin_bp
from auth import bp as auth_bp, login_required, role_home_endpoint, role_required
from config import Config
from db import close_db, create_connection, get_db
from impact import compute_impact_stats
from listings import bp as listings_bp, expire_stale_listings
from time_utils import now_ist, to_ist_iso

csrf = CSRFProtect()
_STATS_LOCK = threading.Lock()
_STATS_CACHE = {"expires_at": 0.0, "data": None}
_STATS_TTL_SECONDS = 30.0


def _get_impact_stats_cached(app, run_expiry=False):
    """Return impact stats with a short in-memory TTL cache in production."""
    if app.config.get("TESTING"):
        db = get_db()
        now = now_ist()
        if run_expiry:
            expire_stale_listings(db, now)
        return compute_impact_stats(db, now)

    now_mono = time.monotonic()
    with _STATS_LOCK:
        if _STATS_CACHE["data"] is not None and now_mono < _STATS_CACHE["expires_at"]:
            return _STATS_CACHE["data"]

    db = get_db()
    now = now_ist()
    if run_expiry:
        expire_stale_listings(db, now)
    stats = compute_impact_stats(db, now)

    with _STATS_LOCK:
        _STATS_CACHE["data"] = stats
        _STATS_CACHE["expires_at"] = time.monotonic() + _STATS_TTL_SECONDS
    return stats


def _start_expiry_scheduler(app):
    """Run periodic listing expiry in a background daemon thread (skipped in TESTING)."""
    if app.config.get("TESTING"):
        return
    if app.debug and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        return

    def worker():
        first_run = True
        while True:
            if not first_run:
                time.sleep(60)
            first_run = False
            try:
                with app.app_context():
                    conn = create_connection(include_db=True)
                    try:
                        now = now_ist()
                        expire_stale_listings(conn, now)
                        stats = compute_impact_stats(conn, now)
                        with _STATS_LOCK:
                            _STATS_CACHE["data"] = stats
                            _STATS_CACHE["expires_at"] = time.monotonic() + _STATS_TTL_SECONDS
                    finally:
                        conn.close()
            except Exception:
                # Read-time expiry guarantees correctness even if scheduled pass hits transient DB downtime.
                pass

    thread = threading.Thread(target=worker, daemon=True, name="expiry-scheduler")
    thread.start()


def create_app(test_config=None):
    """Create and configure the SurplusShare Flask application."""
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
    csrf.init_app(app)
    app.teardown_appcontext(close_db)

    static_versions = {}
    static_root = Path(app.static_folder or "static")

    @app.url_defaults
    def _version_static_assets(endpoint, values):
        if endpoint != "static":
            return
        filename = values.get("filename")
        if not filename or "v" in values:
            return
        ver = static_versions.get(filename)
        if ver is None:
            try:
                ver = str(int((static_root / filename).stat().st_mtime))
            except OSError:
                ver = "1"
            static_versions[filename] = ver
        values["v"] = ver
    app.register_blueprint(auth_bp)
    app.register_blueprint(listings_bp)
    app.register_blueprint(admin_bp)

    @app.cli.command("expire-listings")
    def expire_listings_command():
        """Expire all Available or Claimed listings past their best-before time."""
        conn = create_connection(include_db=True)
        try:
            count = expire_stale_listings(conn)
            print(f"Expired {count} listing(s).")
        finally:
            conn.close()

    @app.route("/health")
    def health():
        return jsonify({"status": "ok"}), 200

    @app.route("/manifest.webmanifest")
    def manifest():
        payload = {
            "id": "/",
            "name": "SurplusShare — Food Rescue Network",
            "short_name": "SurplusShare",
            "description": "Don't waste it. Share it. Connect surplus cooked food with verified NGOs and shelters.",
            "start_url": "/",
            "scope": "/",
            "display": "standalone",
            "orientation": "any",
            "background_color": "#F5F1E7",
            "theme_color": "#163B28",
            "icons": [
                {
                    "src": url_for("static", filename="img/icon-192.png"),
                    "sizes": "192x192",
                    "type": "image/png",
                    "purpose": "any maskable",
                },
                {
                    "src": url_for("static", filename="img/icon-512.png"),
                    "sizes": "512x512",
                    "type": "image/png",
                    "purpose": "any maskable",
                },
            ],
        }
        resp = jsonify(payload)
        resp.mimetype = "application/manifest+json"
        resp.headers["Cache-Control"] = "public, max-age=3600"
        return resp

    @app.route("/sw.js")
    def service_worker():
        resp = send_from_directory(static_root / "js", "sw.js", mimetype="application/javascript")
        resp.headers["Cache-Control"] = "no-cache"
        resp.headers["Service-Worker-Allowed"] = "/"
        return resp

    @app.route("/offline")
    def offline():
        return render_template("offline.html")

    @app.route("/")
    def home():
        return render_template("home.html")

    @app.route("/how-it-works")
    def how_it_works():
        stats = {
            "total_meals_saved": 0,
            "total_donations": 0,
            "active_donors": 0,
            "verified_ngos": 0,
        }
        try:
            stats = _get_impact_stats_cached(app, run_expiry=False)
        except Exception:
            pass
        return render_template("how-it-works.html", stats=stats)

    @app.route("/impact")
    def impact_dashboard():
        stats = _get_impact_stats_cached(app, run_expiry=True)
        return render_template("impact.html", stats=stats)

    @app.route("/contact")
    def contact():
        return render_template("contact.html", localities=app.config["LOCALITIES"])

    @app.route("/dashboard")
    @login_required
    def dashboard():
        return redirect(url_for(role_home_endpoint(g.user["role"])))

    @app.route("/donor")
    @role_required("donor")
    def donor_dashboard():
        db = get_db()
        now = now_ist()
        expire_stale_listings(db, now)

        with db.cursor() as cur:
            cur.execute(
                "SELECT l.*, c.claimed_at, c.collected_at, "
                "r.name AS receiver_name, r.organization_name AS receiver_org, r.phone AS receiver_phone "
                "FROM listings l "
                "LEFT JOIN claims c ON c.listing_id = l.id "
                "LEFT JOIN users r ON r.id = c.receiver_id "
                "WHERE l.donor_id = %s "
                "ORDER BY FIELD(l.status, 'Claimed', 'Available', 'Collected', 'Expired', 'Cancelled'), l.created_at DESC",
                (g.user["id"],),
            )
            rows = cur.fetchall()

        active_listings = []
        past_listings = []
        meals_saved = 0

        for row in rows:
            item = dict(row)
            item["expiry_iso"] = to_ist_iso(row["expiry_time"])
            if row["status"] in ("Available", "Claimed"):
                active_listings.append(item)
            else:
                if row["status"] == "Collected":
                    meals_saved += int(row["meals_count"] or 0)
                past_listings.append(item)

        return render_template(
            "donor/dashboard.html",
            active_listings=active_listings,
            past_listings=past_listings,
            meals_saved=meals_saved,
        )

    @app.route("/receiver")
    @role_required("receiver")
    def receiver_dashboard():
        db = get_db()
        now = now_ist()
        expire_stale_listings(db, now)

        with db.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) AS cnt FROM listings l "
                "JOIN users u ON u.id = l.donor_id "
                "WHERE l.status = 'Available' AND l.expiry_time > %s AND u.is_active = TRUE",
                (now,),
            )
            available_count = cur.fetchone()["cnt"]

            cur.execute(
                "SELECT "
                "SUM(CASE WHEN l.status = 'Claimed' THEN 1 ELSE 0 END) AS active_claims, "
                "SUM(CASE WHEN l.status = 'Collected' THEN 1 ELSE 0 END) AS collected_count, "
                "COALESCE(SUM(CASE WHEN l.status = 'Collected' THEN l.meals_count ELSE 0 END), 0) AS meals_received "
                "FROM claims c JOIN listings l ON l.id = c.listing_id "
                "WHERE c.receiver_id = %s",
                (g.user["id"],),
            )
            stats = cur.fetchone()

        return render_template(
            "receiver/dashboard.html",
            available_count=available_count,
            active_claims=int(stats["active_claims"] or 0),
            collected_count=int(stats["collected_count"] or 0),
            meals_received=int(stats["meals_received"] or 0),
        )

    @app.errorhandler(403)
    def forbidden(_err):
        return render_template("errors/403.html", required_roles=()), 403

    @app.errorhandler(404)
    def not_found(_err):
        return render_template("errors/404.html"), 404

    @app.errorhandler(CSRFError)
    def handle_csrf_error(err):
        flash(f"Form session expired ({err.description}). Please try again.", "error")
        return redirect(url_for("home")), 400

    _start_expiry_scheduler(app)
    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
