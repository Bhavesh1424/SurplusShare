from pathlib import Path
import pymysql
from pymysql.cursors import DictCursor
from flask import current_app, g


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
    """Execute schema.sql statements against the configured MySQL server."""
    sql_text = Path(schema_path).read_text(encoding="utf-8")
    statements = [stmt.strip() for stmt in sql_text.split(";") if stmt.strip()]

    conn = create_connection(include_db=False)
    try:
        with conn.cursor() as cur:
            for stmt in statements:
                cur.execute(stmt)
        conn.commit()
    finally:
        conn.close()
