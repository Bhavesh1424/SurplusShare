import os
from urllib.parse import parse_qs, unquote, urlparse
from dotenv import load_dotenv

load_dotenv()

LOCALITIES = (
    "Kalyan West",
    "Kalyan East",
    "Dombivli West",
    "Dombivli East",
    "Ulhasnagar",
    "Ambernath",
    "Thane",
    "Mulund",
    "Navi Mumbai",
)


def _as_bool(value, default=False):
    if value is None or value == "":
        return default
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def _parse_mysql_url(raw_url):
    """Extract connection fields from a mysql:// or mysql+pymysql:// URL."""
    if not raw_url:
        return {}
    normalized = raw_url.replace("mysql+pymysql://", "mysql://", 1)
    parsed = urlparse(normalized)
    if parsed.scheme != "mysql":
        return {}

    query = parse_qs(parsed.query)
    ssl_mode = (query.get("ssl-mode") or query.get("ssl_mode") or [""])[0].lower()
    ssl_flag = (query.get("ssl") or [""])[0].lower()
    ssl_enabled = ssl_mode in ("required", "verify_ca", "verify_identity") or _as_bool(ssl_flag, False)

    return {
        "host": parsed.hostname,
        "port": parsed.port,
        "user": unquote(parsed.username) if parsed.username else None,
        "password": unquote(parsed.password) if parsed.password else None,
        "db": parsed.path.lstrip("/") if parsed.path and parsed.path != "/" else None,
        "ssl": ssl_enabled,
    }


_url_cfg = _parse_mysql_url(os.getenv("MYSQL_URL") or os.getenv("DATABASE_URL"))
_is_render = _as_bool(os.getenv("RENDER"), False)


class Config:
    """Application configuration loaded from environment variables."""

    SECRET_KEY = os.getenv("SECRET_KEY", "dev-insecure-fallback-change-in-env")
    MYSQL_HOST = os.getenv("MYSQL_HOST") or _url_cfg.get("host") or "127.0.0.1"
    MYSQL_PORT = int(os.getenv("MYSQL_PORT") or _url_cfg.get("port") or 3306)
    MYSQL_USER = os.getenv("MYSQL_USER") or _url_cfg.get("user") or "root"
    MYSQL_PASSWORD = (
        os.getenv("MYSQL_PASSWORD")
        if os.getenv("MYSQL_PASSWORD") is not None
        else (_url_cfg.get("password") or "")
    )
    MYSQL_DB = os.getenv("MYSQL_DB") or _url_cfg.get("db") or "surplusshare"
    MYSQL_SSL = _as_bool(os.getenv("MYSQL_SSL"), bool(_url_cfg.get("ssl", False)))
    MYSQL_SSL_CA = os.getenv("MYSQL_SSL_CA", "")
    MYSQL_SSL_CA_PEM = os.getenv("MYSQL_SSL_CA_PEM", "")
    MYSQL_SSL_VERIFY = _as_bool(os.getenv("MYSQL_SSL_VERIFY"), False)

    SMTP_HOST = os.getenv("SMTP_HOST", "")
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER = os.getenv("SMTP_USER", "")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
    SMTP_FROM = os.getenv("SMTP_FROM", "noreply@surplusshare.local")
    SMTP_USE_TLS = _as_bool(os.getenv("SMTP_USE_TLS"), True)
    BREVO_API_KEY = os.getenv("BREVO_API_KEY", "")
    RESEND_API_KEY = os.getenv("RESEND_API_KEY", "")
    MAIL_SENDER_NAME = os.getenv("MAIL_SENDER_NAME", "SurplusShare")

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _as_bool(os.getenv("SESSION_COOKIE_SECURE"), _is_render)
    SEND_FILE_MAX_AGE_DEFAULT = int(os.getenv("STATIC_MAX_AGE", "86400"))
    WTF_CSRF_TIME_LIMIT = 3600
    LOCALITIES = LOCALITIES
