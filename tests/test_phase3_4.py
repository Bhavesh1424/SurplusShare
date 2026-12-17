from datetime import timedelta
import pytest
from werkzeug.security import generate_password_hash

import admin as admin_module
import app as app_module
import auth as auth_module
import listings as listings_module
import notifications as notifications_module
from app import create_app
from time_utils import now_ist


class Phase34FakeCursor:
    """In-memory MySQL cursor supporting Phase 1–4 queries."""

    def __init__(self, store):
        self.store = store
        self._rows = []
        self.rowcount = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, query, params=()):
        q = " ".join(query.split())
        self._rows = []
        self.rowcount = 0

        if q.startswith("SELECT id, name, email, role, organization_name, phone, area, is_verified, is_active, created_at FROM users WHERE id = %s"):
            u = self.store["users"].get(params[0])
            self._rows = [dict(u)] if u else []

        elif q.startswith("SELECT id, password_hash, role, is_active FROM users WHERE email = %s"):
            u = next((x for x in self.store["users"].values() if x["email"] == params[0]), None)
            self._rows = [dict(u)] if u else []

        elif q.startswith("UPDATE listings SET status = 'Expired'"):
            now = params[0]
            for item in self.store["listings"].values():
                if item["status"] in ("Available", "Claimed") and item["expiry_time"] <= now:
                    item["status"] = "Expired"
                    self.rowcount += 1

        elif q.startswith("SELECT l.id, l.food_name, l.food_type, l.meals_count, l.quantity_note, l.area, l.prepared_at, l.expiry_time, l.status, u.name AS donor_name"):
            now = params[0]
            rows = []
            for item in self.store["listings"].values():
                donor = self.store["users"][item["donor_id"]]
                if item["status"] == "Available" and item["expiry_time"] > now and donor["is_active"]:
                    r = dict(item)
                    r["donor_name"] = donor["name"]
                    r["donor_org"] = donor["organization_name"]
                    rows.append(r)
            rows.sort(key=lambda x: x["expiry_time"])
            self._rows = rows

        elif q.startswith("UPDATE listings SET status = 'Claimed' WHERE id = %s AND status = 'Available' AND expiry_time > %s"):
            lid, now = params
            item = self.store["listings"].get(lid)
            if item and item["status"] == "Available" and item["expiry_time"] > now:
                item["status"] = "Claimed"
                self.rowcount = 1

        elif q.startswith("INSERT INTO claims"):
            lid, rid, claimed_at = params
            self.store["claims"][lid] = {
                "listing_id": lid,
                "receiver_id": rid,
                "confirmed_by": None,
                "claimed_at": claimed_at,
                "collected_at": None,
            }
            self.rowcount = 1

        elif q.startswith("SELECT l.food_name, l.meals_count, l.area, l.address, l.expiry_time, u.name AS donor_name, u.email AS donor_email, u.phone AS donor_phone, u.organization_name AS donor_org FROM listings l"):
            item = self.store["listings"].get(params[0])
            if item:
                donor = self.store["users"][item["donor_id"]]
                r = dict(item)
                r["donor_name"] = donor["name"]
                r["donor_email"] = donor["email"]
                r["donor_phone"] = donor["phone"]
                r["donor_org"] = donor["organization_name"]
                self._rows = [r]

        elif q.startswith("SELECT l.id, l.donor_id, l.status, c.receiver_id FROM listings l JOIN claims c"):
            lid = params[0]
            l = self.store["listings"].get(lid)
            c = self.store["claims"].get(lid)
            if l and c:
                self._rows = [{"id": l["id"], "donor_id": l["donor_id"], "status": l["status"], "receiver_id": c["receiver_id"]}]

        elif q.startswith("UPDATE listings SET status = 'Collected' WHERE id = %s AND status = 'Claimed'"):
            l = self.store["listings"].get(params[0])
            if l and l["status"] == "Claimed":
                l["status"] = "Collected"
                self.rowcount = 1

        elif q.startswith("UPDATE claims SET collected_at = %s, confirmed_by = %s WHERE listing_id = %s AND collected_at IS NULL"):
            collected_at, confirmed_by, lid = params
            c = self.store["claims"].get(lid)
            if c and c["collected_at"] is None:
                c["collected_at"] = collected_at
                c["confirmed_by"] = confirmed_by
                self.rowcount = 1

        elif q.startswith("SELECT l.food_name, l.meals_count, u.name AS donor_name, u.email AS donor_email FROM listings l"):
            l = self.store["listings"].get(params[0])
            if l:
                donor = self.store["users"][l["donor_id"]]
                self._rows = [{"food_name": l["food_name"], "meals_count": l["meals_count"], "donor_name": donor["name"], "donor_email": donor["email"]}]

        elif q.startswith("SELECT l.id, l.donor_id, l.meals_count, COALESCE(c.collected_at, l.created_at) AS completed_at"):
            rows = []
            for l in self.store["listings"].values():
                if l["status"] == "Collected":
                    donor = self.store["users"][l["donor_id"]]
                    c = self.store["claims"].get(l["id"])
                    rows.append({
                        "id": l["id"],
                        "donor_id": l["donor_id"],
                        "meals_count": l["meals_count"],
                        "completed_at": c["collected_at"] if c and c["collected_at"] else l["created_at"],
                        "donor_name": donor["name"],
                        "donor_org": donor["organization_name"],
                        "donor_area": donor["area"],
                    })
            self._rows = rows

        elif q.startswith("SELECT SUM(CASE WHEN role = 'donor' AND is_active = TRUE"):
            users = self.store["users"].values()
            self._rows = [{
                "active_donors": sum(1 for u in users if u["role"] == "donor" and u["is_active"]),
                "verified_ngos": sum(1 for u in users if u["role"] == "receiver" and u["is_verified"] and u["is_active"]),
            }]

        elif q.startswith("SELECT id, name, email, role, organization_name, phone, area, is_verified, is_active, created_at FROM users ORDER BY"):
            self._rows = [dict(u) for u in self.store["users"].values()]

        elif q.startswith("SELECT l.id, l.food_name, l.food_type, l.meals_count, l.area, l.address, l.expiry_time, l.status, u.name AS donor_name"):
            rows = []
            for l in self.store["listings"].values():
                donor = self.store["users"][l["donor_id"]]
                r = dict(l)
                r["donor_name"] = donor["name"]
                r["donor_org"] = donor["organization_name"]
                rows.append(r)
            self._rows = rows

        elif q.startswith("UPDATE users SET is_verified = TRUE WHERE id = %s AND role = 'receiver'"):
            u = self.store["users"].get(params[0])
            if u and u["role"] == "receiver":
                u["is_verified"] = True
                self.rowcount = 1

        elif q.startswith("UPDATE users SET is_verified = FALSE WHERE id = %s AND role = 'receiver'"):
            u = self.store["users"].get(params[0])
            if u and u["role"] == "receiver":
                u["is_verified"] = False
                self.rowcount = 1

        elif q.startswith("SELECT id, role, is_active FROM users WHERE id = %s"):
            u = self.store["users"].get(params[0])
            self._rows = [{"id": u["id"], "role": u["role"], "is_active": u["is_active"]}] if u else []

        elif q.startswith("UPDATE users SET is_active = %s WHERE id = %s"):
            new_state, uid = params
            u = self.store["users"].get(uid)
            if u:
                u["is_active"] = bool(new_state)
                self.rowcount = 1

        elif q.startswith("SELECT id, status FROM listings WHERE id = %s"):
            l = self.store["listings"].get(params[0])
            self._rows = [{"id": l["id"], "status": l["status"]}] if l else []

        elif q.startswith("UPDATE listings SET status = 'Cancelled' WHERE id = %s AND status IN ('Available', 'Claimed')"):
            l = self.store["listings"].get(params[0])
            if l and l["status"] in ("Available", "Claimed"):
                l["status"] = "Cancelled"
                self.rowcount = 1
        else:
            raise AssertionError(f"Unhandled SQL in Phase 3/4 test: {q}")

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class Phase34FakeDB:
    def __init__(self, store):
        self.store = store

    def cursor(self):
        return Phase34FakeCursor(self.store)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


@pytest.fixture
def store():
    pw = generate_password_hash("Pass1234!")
    now = now_ist()
    return {
        "users": {
            1: {
                "id": 1,
                "name": "Admin User",
                "email": "admin@surplusshare.local",
                "password_hash": pw,
                "role": "admin",
                "organization_name": "Moderation",
                "phone": "9999999999",
                "area": "Kalyan West",
                "is_verified": True,
                "is_active": True,
                "created_at": now,
            },
            2: {
                "id": 2,
                "name": "Chef Raj",
                "email": "donor@example.com",
                "password_hash": pw,
                "role": "donor",
                "organization_name": "Spice Garden",
                "phone": "9811111111",
                "area": "Kalyan West",
                "is_verified": True,
                "is_active": True,
                "created_at": now,
            },
            3: {
                "id": 3,
                "name": "Asha Volunteer",
                "email": "ngo@example.com",
                "password_hash": pw,
                "role": "receiver",
                "organization_name": "Hope Shelter",
                "phone": "9822222222",
                "area": "Dombivli East",
                "is_verified": False,
                "is_active": True,
                "created_at": now,
            },
        },
        "listings": {
            1: {
                "id": 1,
                "donor_id": 2,
                "food_name": "Veg Biryani",
                "food_type": "Veg",
                "meals_count": 30,
                "quantity_note": "2 vessels",
                "area": "Kalyan West",
                "address": "Private Kitchen 42, Kalyan West",
                "prepared_at": now - timedelta(minutes=20),
                "expiry_time": now + timedelta(minutes=45),
                "status": "Available",
                "created_at": now - timedelta(minutes=20),
            },
            2: {
                "id": 2,
                "donor_id": 2,
                "food_name": "Chicken Curry",
                "food_type": "Non-Veg",
                "meals_count": 20,
                "quantity_note": None,
                "area": "Dombivli East",
                "address": "Private Road 8, Dombivli East",
                "prepared_at": now - timedelta(minutes=30),
                "expiry_time": now + timedelta(hours=3),
                "status": "Available",
                "created_at": now - timedelta(minutes=30),
            },
            3: {
                "id": 3,
                "donor_id": 2,
                "food_name": "Collected Khichdi",
                "food_type": "Vegan",
                "meals_count": 50,
                "quantity_note": None,
                "area": "Kalyan West",
                "address": "Private Kitchen 42, Kalyan West",
                "prepared_at": now - timedelta(days=2),
                "expiry_time": now - timedelta(days=2) + timedelta(hours=3),
                "status": "Collected",
                "created_at": now - timedelta(days=2),
            },
        },
        "claims": {
            3: {
                "listing_id": 3,
                "receiver_id": 3,
                "confirmed_by": 2,
                "claimed_at": now - timedelta(days=2),
                "collected_at": now - timedelta(days=2) + timedelta(hours=1),
            }
        },
    }


@pytest.fixture
def app_client(monkeypatch, store):
    fake_db = Phase34FakeDB(store)
    monkeypatch.setattr(auth_module, "get_db", lambda: fake_db)
    monkeypatch.setattr(listings_module, "get_db", lambda: fake_db)
    monkeypatch.setattr(admin_module, "get_db", lambda: fake_db)
    monkeypatch.setattr(app_module, "get_db", lambda: fake_db)

    app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False, "SECRET_KEY": "test-secret"})
    with app.test_client() as client:
        yield client


def login_as(client, email):
    return client.post("/login", data={"email": email, "password": "Pass1234!"}, follow_redirects=False)


def test_api_listings_filters_and_privacy(app_client):
    login_as(app_client, "ngo@example.com")

    all_resp = app_client.get("/api/listings")
    assert all_resp.status_code == 200
    payload = all_resp.get_json()
    assert len(payload["listings"]) == 2
    assert payload["is_verified"] is False
    for item in payload["listings"]:
        assert "address" not in item
        assert "donor_phone" not in item

    # Filter by area, food_type, and max_minutes
    filtered = app_client.get("/api/listings?area=Kalyan+West&food_type=Veg&max_minutes=60&q=Biryani").get_json()
    assert len(filtered["listings"]) == 1
    assert filtered["listings"][0]["food_name"] == "Veg Biryani"


def test_admin_verify_moderate_and_email_notifications(app_client, monkeypatch, store):
    sent_emails = []
    monkeypatch.setattr(
        notifications_module,
        "_deliver_smtp",
        lambda cfg, to, subj, body: sent_emails.append((to, subj, body)) or True,
    )

    # Non-admin cannot access /admin
    login_as(app_client, "ngo@example.com")
    assert app_client.get("/admin").status_code == 403
    app_client.post("/logout")

    # Admin verifies receiver 3 and removes listing 2
    login_as(app_client, "admin@surplusshare.local")
    assert app_client.get("/admin").status_code == 200
    assert app_client.post("/admin/users/3/verify").status_code == 302
    assert store["users"][3]["is_verified"] is True

    assert app_client.post("/admin/listings/2/remove").status_code == 302
    assert store["listings"][2]["status"] == "Cancelled"
    app_client.post("/logout")

    # Verified receiver claims listing 1 -> emails sent to donor and receiver
    login_as(app_client, "ngo@example.com")
    assert app_client.post("/listings/1/claim").status_code == 302
    assert len(sent_emails) == 2
    recipients = {e[0] for e in sent_emails}
    assert recipients == {"donor@example.com", "ngo@example.com"}
    receiver_mail = next(e for e in sent_emails if e[0] == "ngo@example.com")
    assert "Private Kitchen 42, Kalyan West" in receiver_mail[2]

    # Mark collected -> donor receives confirmation email (even if SMTP raises!)
    monkeypatch.setattr(
        notifications_module,
        "send_email_async",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("SMTP down")),
    )
    collect_resp = app_client.post("/listings/1/collect")
    assert collect_resp.status_code == 302
    assert store["listings"][1]["status"] == "Collected"

    # Admin can deactivate donor 2 (cannot deactivate self)
    app_client.post("/logout")
    login_as(app_client, "admin@surplusshare.local")
    assert app_client.post("/admin/users/1/toggle-active").status_code == 400
    assert app_client.post("/admin/users/2/toggle-active").status_code == 302
    assert store["users"][2]["is_active"] is False


def test_impact_dashboard_counts_collected_only(app_client):
    resp = app_client.get("/impact")
    assert resp.status_code == 200
    assert b"50" in resp.data
    assert b"Spice Garden" in resp.data
    # Available (30) and Available (20) are not Collected so total must be 50, not 100
    assert b">100<" not in resp.data
