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


def test_https_email_providers_brevo_and_resend(monkeypatch):
    import json
    import notifications as notif_module

    captured = []

    class FakeResp:
        status = 201

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    def fake_urlopen(req, timeout=10):
        captured.append(
            {
                "url": req.full_url,
                "headers": {k.lower(): v for k, v in req.header_items()},
                "body": json.loads(req.data.decode("utf-8")),
            }
        )
        return FakeResp()

    monkeypatch.setattr(notif_module.urllib.request, "urlopen", fake_urlopen)

    app = create_app(
        {
            "TESTING": True,
            "BREVO_API_KEY": "xkeysib-test-key",
            "RESEND_API_KEY": "",
            "SMTP_FROM": "sender@example.com",
            "MAIL_SENDER_NAME": "SurplusShare",
        }
    )
    with app.app_context():
        notif_module.send_email_async("donor@example.com", "Claimed!", "Body text")

    assert len(captured) == 1
    assert captured[0]["url"] == "https://api.brevo.com/v3/smtp/email"
    assert captured[0]["headers"]["api-key"] == "xkeysib-test-key"
    assert captured[0]["body"]["sender"]["email"] == "sender@example.com"
    assert captured[0]["body"]["to"] == [{"email": "donor@example.com"}]
    assert captured[0]["body"]["textContent"] == "Body text"

    captured.clear()
    app_resend = create_app(
        {
            "TESTING": True,
            "BREVO_API_KEY": "",
            "RESEND_API_KEY": "re_test_key",
            "SMTP_FROM": "onboarding@resend.dev",
            "MAIL_SENDER_NAME": "SurplusShare",
        }
    )
    with app_resend.app_context():
        notif_module.send_email_async("ngo@example.com", "Reset", "Reset link")

    assert len(captured) == 1
    assert captured[0]["url"] == "https://api.resend.com/emails"
    assert captured[0]["headers"]["authorization"] == "Bearer re_test_key"
    assert captured[0]["body"]["to"] == ["ngo@example.com"]


def test_pwa_manifest_service_worker_icons_and_offline(monkeypatch):
    app = create_app({"TESTING": True})

    import auth as auth_module
    monkeypatch.setattr(
        auth_module,
        "get_db",
        lambda: (_ for _ in ()).throw(AssertionError("PWA shell endpoints must not query DB")),
    )

    client = app.test_client()
    with client.session_transaction() as sess:
        sess["user_id"] = 1

    manifest_resp = client.get("/manifest.webmanifest")
    assert manifest_resp.status_code == 200
    assert "application/manifest+json" in manifest_resp.content_type
    manifest = manifest_resp.get_json()
    assert manifest["short_name"] == "SurplusShare"
    assert manifest["display"] == "standalone"
    assert manifest["start_url"] == "/"
    assert {icon["sizes"] for icon in manifest["icons"]} == {"192x192", "512x512"}

    sw_resp = client.get("/sw.js")
    assert sw_resp.status_code == 200
    assert sw_resp.headers.get("Service-Worker-Allowed") == "/"
    assert b"surplusshare-pwa" in sw_resp.data

    offline_resp = client.get("/offline")
    assert offline_resp.status_code == 200
    assert b"offline" in offline_resp.data.lower()

    for size in (192, 512):
        icon_resp = client.get(f"/static/img/icon-{size}.png")
        assert icon_resp.status_code == 200
        assert icon_resp.data.startswith(b"\x89PNG\r\n\x1a\n")

    with client.session_transaction() as sess:
        sess.clear()
    home_resp = client.get("/")
    assert home_resp.status_code == 200
    assert b'rel="manifest"' in home_resp.data
    assert b"js/pwa.js?v=" in home_resp.data



