import ssl

import config as config_module
import db as db_module
from app import create_app


def test_health_endpoint():
    app = create_app({"TESTING": True})
    client = app.test_client()
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok"}


def test_parse_mysql_url_with_ssl_mode():
    parsed = config_module._parse_mysql_url(
        "mysql://avnadmin:secret%40123@mysql-demo.aivencloud.com:24567/defaultdb?ssl-mode=REQUIRED"
    )
    assert parsed["host"] == "mysql-demo.aivencloud.com"
    assert parsed["port"] == 24567
    assert parsed["user"] == "avnadmin"
    assert parsed["password"] == "secret@123"
    assert parsed["db"] == "defaultdb"
    assert parsed["ssl"] is True


def test_build_ssl_config_modes():
    app = create_app({"TESTING": True, "MYSQL_SSL": False, "MYSQL_SSL_CA": "", "MYSQL_SSL_CA_PEM": ""})
    with app.app_context():
        assert db_module._build_ssl_config() is None

    app_tls = create_app(
        {"TESTING": True, "MYSQL_SSL": True, "MYSQL_SSL_CA": "", "MYSQL_SSL_CA_PEM": "", "MYSQL_SSL_VERIFY": False}
    )
    with app_tls.app_context():
        assert db_module._build_ssl_config() == {}

    app_verify = create_app(
        {"TESTING": True, "MYSQL_SSL": True, "MYSQL_SSL_CA": "", "MYSQL_SSL_CA_PEM": "", "MYSQL_SSL_VERIFY": True}
    )
    with app_verify.app_context():
        assert isinstance(db_module._build_ssl_config(), ssl.SSLContext)


def test_static_request_skips_user_db_lookup(monkeypatch):
    app = create_app({"TESTING": True})
    called = {"count": 0}

    def fail_if_called():
        called["count"] += 1
        raise AssertionError("Static requests should not open a DB connection")

    import auth as auth_module
    monkeypatch.setattr(auth_module, "get_db", fail_if_called)

    client = app.test_client()
    with client.session_transaction() as sess:
        sess["user_id"] = 1

    resp = client.get("/health")
    assert resp.status_code == 200
    resp_static = client.get("/static/js/page-transition.js")
    assert resp_static.status_code == 200
    assert b"SurplusShare-SoftNav" in resp_static.data
    resp_pointer = client.get("/static/js/pointer.js")
    assert resp_pointer.status_code == 200
    assert b"#0B0B0B" in resp_pointer.data
    assert called["count"] == 0

    with client.session_transaction() as sess:
        sess.clear()
    resp_home = client.get("/")
    assert resp_home.status_code == 200
    assert b'id="page-scripts"' in resp_home.data
    assert b"js/pointer.js?v=" in resp_home.data
    assert b"css/site.css?v=" in resp_home.data

