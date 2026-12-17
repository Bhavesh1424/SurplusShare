from pathlib import Path
import pytest
from werkzeug.security import generate_password_hash

import auth as auth_module
from app import create_app


class FakeCursor:
    """Minimal in-memory cursor supporting Phase 1 user auth queries."""

    def __init__(self, store):
        self.store = store
        self._result = None
        self.lastrowid = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, query, params=()):
        q = " ".join(query.split())
        if q.startswith("SELECT id, name, email, role, organization_name"):
            uid = params[0]
            user = self.store["users"].get(uid)
            self._result = dict(user) if user else None
        elif q.startswith("SELECT id FROM users WHERE email = %s"):
            email = params[0]
            found = next((u for u in self.store["users"].values() if u["email"] == email), None)
            self._result = {"id": found["id"]} if found else None
        elif q.startswith("SELECT id, password_hash, role, is_active FROM users WHERE email = %s"):
            email = params[0]
            found = next((u for u in self.store["users"].values() if u["email"] == email), None)
            self._result = (
                {
                    "id": found["id"],
                    "password_hash": found["password_hash"],
                    "role": found["role"],
                    "is_active": found["is_active"],
                }
                if found
                else None
            )
        elif q.startswith("INSERT INTO users"):
            name, email, pw_hash, role, org_name, phone, area, is_verified = params
            uid = self.store["next_id"]
            self.store["next_id"] += 1
            self.store["users"][uid] = {
                "id": uid,
                "name": name,
                "email": email,
                "password_hash": pw_hash,
                "role": role,
                "organization_name": org_name,
                "phone": phone,
                "area": area,
                "is_verified": bool(is_verified),
                "is_active": True,
                "created_at": "2026-12-18 00:00:00",
            }
            self.lastrowid = uid
            self._result = None
        else:
            raise AssertionError(f"Unexpected SQL in Phase 1 tests: {q}")

    def fetchone(self):
        return self._result


class FakeDB:
    def __init__(self, store):
        self.store = store
        self.committed = False

    def cursor(self):
        return FakeCursor(self.store)

    def commit(self):
        self.committed = True

    def close(self):
        pass


@pytest.fixture
def store():
    return {
        "next_id": 2,
        "users": {
            1: {
                "id": 1,
                "name": "Seed Admin",
                "email": "admin@surplusshare.local",
                "password_hash": generate_password_hash("AdminPass123!"),
                "role": "admin",
                "organization_name": "SurplusShare Moderation",
                "phone": "9999999999",
                "area": "Kalyan West",
                "is_verified": True,
                "is_active": True,
                "created_at": "2026-12-18 00:00:00",
            }
        },
    }


@pytest.fixture
def client(monkeypatch, store):
    fake_db = FakeDB(store)
    monkeypatch.setattr(auth_module, "get_db", lambda: fake_db)
    app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False, "SECRET_KEY": "test-secret"})
    with app.test_client() as test_client:
        yield test_client


def test_public_pages_load(client):
    for route in ("/", "/how-it-works", "/contact", "/login", "/signup"):
        resp = client.get(route)
        assert resp.status_code == 200


def test_donor_signup_and_dashboard(client, store):
    resp = client.post(
        "/signup",
        data={
            "name": "Spice Garden",
            "email": "kitchen@example.com",
            "password": "Password123!",
            "role": "donor",
            "organization_name": "Spice Garden Kitchen",
            "phone": "9876543210",
            "area": "Kalyan West",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/donor")

    created = store["users"][2]
    assert created["password_hash"] != "Password123!"
    assert created["role"] == "donor"
    assert created["is_verified"] is True

    dash = client.get("/donor")
    assert dash.status_code == 200
    assert b"Spice Garden" in dash.data


def test_receiver_signup_requires_org_and_starts_unverified(client, store):
    bad = client.post(
        "/signup",
        data={
            "name": "Asha Volunteer",
            "email": "asha@example.com",
            "password": "Password123!",
            "role": "receiver",
            "organization_name": "",
            "phone": "9876543210",
            "area": "Dombivli East",
        },
    )
    assert bad.status_code == 400

    ok = client.post(
        "/signup",
        data={
            "name": "Asha Volunteer",
            "email": "asha@example.com",
            "password": "Password123!",
            "role": "receiver",
            "organization_name": "Hope Shelter",
            "phone": "9876543210",
            "area": "Dombivli East",
        },
        follow_redirects=True,
    )
    assert ok.status_code == 200
    assert b"Pending Admin Verification" in ok.data
    assert store["users"][2]["is_verified"] is False


def test_admin_self_signup_blocked_and_duplicate_email_rejected(client):
    admin_attempt = client.post(
        "/signup",
        data={
            "name": "Hacker",
            "email": "hacker@example.com",
            "password": "Password123!",
            "role": "admin",
            "phone": "9876543210",
            "area": "Kalyan West",
        },
    )
    assert admin_attempt.status_code == 400

    dup = client.post(
        "/signup",
        data={
            "name": "Another Admin",
            "email": "admin@surplusshare.local",
            "password": "Password123!",
            "role": "donor",
            "phone": "9876543210",
            "area": "Kalyan West",
        },
    )
    assert dup.status_code == 400


def test_rbac_returns_403_for_wrong_role_and_redirects_anonymous(client):
    # Anonymous access redirects to /login
    for path in ("/donor", "/receiver", "/admin"):
        anon = client.get(path)
        assert anon.status_code == 302
        assert "/login" in anon.headers["Location"]

    # Admin cannot open /donor or /receiver
    login_resp = client.post(
        "/login",
        data={"email": "admin@surplusshare.local", "password": "AdminPass123!"},
        follow_redirects=False,
    )
    assert login_resp.status_code == 302
    assert login_resp.headers["Location"].endswith("/admin")
    assert client.get("/admin").status_code == 200

    for forbidden in ("/donor", "/receiver"):
        r = client.get(forbidden)
        assert r.status_code == 403
        assert b"Access Denied" in r.data


def test_deactivated_user_blocked_and_session_cleared(client, store):
    client.post(
        "/login",
        data={"email": "admin@surplusshare.local", "password": "AdminPass123!"},
    )
    assert client.get("/admin").status_code == 200

    # Deactivate active user
    store["users"][1]["is_active"] = False
    after = client.get("/admin")
    assert after.status_code == 302
    assert "/login" in after.headers["Location"]

    # Cannot log back in while deactivated
    relogin = client.post(
        "/login",
        data={"email": "admin@surplusshare.local", "password": "AdminPass123!"},
    )
    assert relogin.status_code == 403


def test_csrf_enforced_when_enabled(monkeypatch, store):
    monkeypatch.setattr(auth_module, "get_db", lambda: FakeDB(store))
    app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": True, "SECRET_KEY": "test-secret"})
    with app.test_client() as csrf_client:
        resp = csrf_client.post(
            "/login",
            data={"email": "admin@surplusshare.local", "password": "AdminPass123!"},
        )
        assert resp.status_code == 400


def test_schema_sql_contains_required_phase1_and_prd_constraints():
    sql = Path("schema.sql").read_text(encoding="utf-8")
    assert "is_active BOOLEAN NOT NULL DEFAULT TRUE" in sql
    assert "'Cancelled'" in sql
    assert "meals_count INT UNSIGNED NOT NULL" in sql
    assert "listing_id INT NOT NULL UNIQUE" in sql
