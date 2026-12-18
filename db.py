from pathlib import Path
import re
import ssl
import pymysql
from pymysql.cursors import DictCursor
from flask import current_app, g


def _build_ssl_config():
    """Build PyMySQL SSL options when connecting to TLS-enabled cloud MySQL."""
    ca_pem = (current_app.config.get("MYSQL_SSL_CA_PEM") or "").strip()
    ca_path = (current_app.config.get("MYSQL_SSL_CA") or "").strip()
    ssl_enabled = bool(current_app.config.get("MYSQL_SSL")) or bool(ca_pem) or bool(ca_path)
    if not ssl_enabled:
        return None

    if ca_pem:
        normalized_pem = ca_pem.replace("\\n", "\n")
        return ssl.create_default_context(cadata=normalized_pem)
    if ca_path:
        return {"ca": ca_path}
    if current_app.config.get("MYSQL_SSL_VERIFY"):
        return ssl.create_default_context()
    return {}


def create_connection(include_db=True):
    """Create a PyMySQL connection using current Flask app config."""
    params = {
        "host": current_app.config["MYSQL_HOST"],
        "port": current_app.config["MYSQL_PORT"],
        "user": current_app.config["MYSQL_USER"],
        "password": current_app.config["MYSQL_PASSWORD"],
        "charset": "utf8mb4",
        "cursorclass": DictCursor,
        "autocommit": False,
    }
    ssl_cfg = _build_ssl_config()
    if ssl_cfg is not None:
        params["ssl"] = ssl_cfg
    if include_db:
        params["database"] = current_app.config["MYSQL_DB"]
    return pymysql.connect(**params)


def get_db():
    """Return the per-request database connection, opening one if needed."""
    if "db" not in g:
        g.db = create_connection(include_db=True)
    return g.db


def close_db(exception=None):
    """Close the per-request database connection on teardown."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def apply_schema(schema_path="schema.sql"):
    """Execute schema.sql table statements against the configured MYSQL_DB."""
    sql_text = Path(schema_path).read_text(encoding="utf-8")
    statements = [stmt.strip() for stmt in sql_text.split(";") if stmt.strip()]

    db_name = current_app.config["MYSQL_DB"]
    if not re.match(r"^[A-Za-z0-9_$-]+$", db_name):
        raise ValueError(f"Unsafe database name: {db_name!r}")

    conn = create_connection(include_db=False)
    try:
        with conn.cursor() as cur:
            try:
                cur.execute(
                    f"CREATE DATABASE IF NOT EXISTS `{db_name}` "
                    "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                )
            except pymysql.MySQLError:
                # Managed hosts (e.g., Aiven/TiDB) may pre-provision the DB without CREATE DATABASE rights.
                pass

            conn.select_db(db_name)

            for stmt in statements:
                upper = stmt.lstrip().upper()
                if upper.startswith("CREATE DATABASE") or upper.startswith("USE "):
                    continue
                cur.execute(stmt)
        conn.commit()
    finally:
        conn.close()
