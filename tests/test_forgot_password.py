from werkzeug.security import check_password_hash, generate_password_hash

import auth as auth_module
from app import create_app


class ResetFakeCursor:
    def __init__(self, store):
        self.store = store
        self._row = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, query, params=()):
        q = " ".join(query.split())
        self._row = None
        if q.startswith("SELECT id, name, email, role, organization_name"):
            u = self.store["users"].get(params[0])
            self._row = dict(u) if u else None
        elif q.startswith("SELECT id, name, email, password_hash, is_active FROM users WHERE email = %s"):
            u = next((x for x in self.store["users"].values() if x["email"] == params[0]), None)
            self._row = dict(u) if u else None
        elif q.startswith("SELECT id, name, email, password_hash, is_active FROM users WHERE id = %s"):
            u = self.store["users"].get(params[0])
            self._row = dict(u) if u else None
        elif q.startswith("SELECT id, password_hash, role, is_active FROM users WHERE email = %s"):
            u = next((x for x in self.store["users"].values() if x["email"] == params[0]), None)
            self._row = dict(u) if u else None
        elif q.startswith("UPDATE users SET password_hash = %s WHERE id = %s"):
            new_hash, uid = params
            if uid in self.store["users"]:
                self.store["users"][uid]["password_hash"] = new_hash

    def fetchone(self):
        return self._row


class ResetFakeDB:
    def __init__(self, store):
        self.store = store
        self.commits = 0

    def cursor(self):
        return ResetFakeCursor(self.store)

    def commit(self):
        self.commits += 1


def _make_client(monkeypatch):
    store = {
        "users": {
            1: {
                "id": 1,
                "name": "Asha Donor",
                "email": "asha@example.com",
                "password_hash": generate_password_hash("OldPass123!"),
                "role": "donor",
                "organization_name": "Asha Kitchen",
                "phone": "9876543210",
                "area": "Kalyan West",
                "is_verified": True,
                "is_active": True,
                "created_at": None,
            }
        }
    }
    fake_db = ResetFakeDB(store)
    monkeypatch.setattr(auth_module, "get_db", lambda: fake_db)
    app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False, "SECRET_KEY": "test-secret-key"})
    return app, app.test_client(), store


def test_login_page_links_to_forgot_password(monkeypatch):
    _app, client, _store = _make_client(monkeypatch)
    resp = client.get("/login")
    assert resp.status_code == 200
    assert b"/forgot-password" in resp.data
    assert b"Forgot password?" in resp.data


def test_forgot_and_reset_password_single_use(monkeypatch):
    _app, client, store = _make_client(monkeypatch)
    sent = []
    monkeypatch.setattr(auth_module, "notify_password_reset", lambda user, url: sent.append((user["email"], url)))

    # Unknown email must still succeed neutrally without leaking existence
    resp_unknown = client.post("/forgot-password", data={"email": "nobody@example.com"})
    assert resp_unknown.status_code == 200
    assert b"If an active account exists" in resp_unknown.data
    assert sent == []

    # Active user gets reset email with signed link
    resp_known = client.post("/forgot-password", data={"email": "asha@example.com"})
    assert resp_known.status_code == 200
    assert len(sent) == 1
    assert sent[0][0] == "asha@example.com"
    reset_path = "/" + sent[0][1].split("/", 3)[3]

    # Reset page renders
    resp_form = client.get(reset_path)
    assert resp_form.status_code == 200
    assert b"Set new password" in resp_form.data

    # Mismatched passwords fail
    resp_mismatch = client.post(reset_path, data={"password": "NewPass123!", "confirm_password": "Different123!"})
    assert resp_mismatch.status_code == 400
    assert b"Passwords do not match" in resp_mismatch.data

    # Matching valid password updates hash and redirects to login
    resp_ok = client.post(reset_path, data={"password": "NewPass123!", "confirm_password": "NewPass123!"})
    assert resp_ok.status_code == 302
    assert "/login" in resp_ok.headers["Location"]
    assert check_password_hash(store["users"][1]["password_hash"], "NewPass123!")

    # Token is automatically single-use because password_hash changed
    resp_reuse = client.get(reset_path, follow_redirects=True)
    assert resp_reuse.status_code == 200
    assert b"invalid or has expired" in resp_reuse.data

    # Tampered token rejected
    resp_bad = client.get("/reset-password/not-a-valid-token", follow_redirects=True)
    assert resp_bad.status_code == 200
    assert b"invalid or has expired" in resp_bad.data
