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
