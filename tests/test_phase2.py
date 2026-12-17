from datetime import timedelta
import pytest
from werkzeug.security import generate_password_hash

import app as app_module
import auth as auth_module
import listings as listings_module
from app import create_app
from time_utils import now_ist, to_input_value


class Phase2FakeCursor:
    """In-memory MySQL cursor supporting users, listings, and claims queries."""

    def __init__(self, store):
        self.store = store
        self._rows = []
        self.rowcount = 0
        self.lastrowid = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, query, params=()):
        q = " ".join(query.split())
        self._rows = []
        self.rowcount = 0

        if q.startswith("SELECT id, name, email, role, organization_name"):
            u = self.store["users"].get(params[0])
            self._rows = [dict(u)] if u else []

        elif q.startswith("SELECT id, password_hash, role, is_active FROM users WHERE email = %s"):
            u = next((x for x in self.store["users"].values() if x["email"] == params[0]), None)
            self._rows = [dict(u)] if u else []

        elif q.startswith("UPDATE listings SET status = 'Expired' WHERE status IN ('Available', 'Claimed') AND expiry_time <= %s"):
            now = params[0]
            count = 0
            for item in self.store["listings"].values():
                if item["status"] in ("Available", "Claimed") and item["expiry_time"] <= now:
                    item["status"] = "Expired"
                    count += 1
            self.rowcount = count

        elif q.startswith("INSERT INTO listings"):
            donor_id, food_name, food_type, meals_count, quantity_note, area, address, prepared_at, expiry_time = params
            lid = self.store["next_listing_id"]
            self.store["next_listing_id"] += 1
            self.store["listings"][lid] = {
                "id": lid,
                "donor_id": donor_id,
                "food_name": food_name,
                "food_type": food_type,
                "meals_count": meals_count,
                "quantity_note": quantity_note,
                "area": area,
                "address": address,
                "prepared_at": prepared_at,
                "expiry_time": expiry_time,
                "status": "Available",
                "created_at": now_ist(),
            }
            self.lastrowid = lid
            self.rowcount = 1

        elif q.startswith("SELECT * FROM listings WHERE id = %s"):
            item = self.store["listings"].get(params[0])
            self._rows = [dict(item)] if item else []

        elif q.startswith("SELECT id, donor_id, status FROM listings WHERE id = %s"):
            item = self.store["listings"].get(params[0])
            self._rows = [{"id": item["id"], "donor_id": item["donor_id"], "status": item["status"]}] if item else []

        elif q.startswith("UPDATE listings SET food_name = %s"):
            food_name, food_type, meals_count, quantity_note, area, address, prepared_at, expiry_time, lid, donor_id = params
            item = self.store["listings"].get(lid)
            if item and item["donor_id"] == donor_id and item["status"] == "Available":
                item.update({
                    "food_name": food_name,
                    "food_type": food_type,
                    "meals_count": meals_count,
                    "quantity_note": quantity_note,
                    "area": area,
                    "address": address,
                    "prepared_at": prepared_at,
                    "expiry_time": expiry_time,
                })
                self.rowcount = 1

        elif q.startswith("UPDATE listings SET status = 'Cancelled' WHERE id = %s AND donor_id = %s AND status = 'Available'"):
            lid, donor_id = params
            item = self.store["listings"].get(lid)
            if item and item["donor_id"] == donor_id and item["status"] == "Available":
                item["status"] = "Cancelled"
                self.rowcount = 1

        elif q.startswith("SELECT l.id, l.food_name, l.food_type, l.meals_count, l.quantity_note, l.area, l.prepared_at, l.expiry_time, l.status"):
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
            lid, receiver_id, claimed_at = params
            cid = self.store["next_claim_id"]
            self.store["next_claim_id"] += 1
            self.store["claims"][lid] = {
                "id": cid,
                "listing_id": lid,
                "receiver_id": receiver_id,
                "confirmed_by": None,
                "claimed_at": claimed_at,
                "collected_at": None,
            }
            self.lastrowid = cid
            self.rowcount = 1

        elif q.startswith("SELECT l.id, l.food_name, l.food_type, l.meals_count, l.quantity_note, l.area, l.address"):
            rid = params[0]
            rows = []
            for c in self.store["claims"].values():
                if c["receiver_id"] == rid:
                    l = self.store["listings"][c["listing_id"]]
                    donor = self.store["users"][l["donor_id"]]
                    row = dict(l)
                    row["donor_name"] = donor["name"]
                    row["donor_org"] = donor["organization_name"]
                    row["donor_phone"] = donor["phone"]
                    row["claimed_at"] = c["claimed_at"]
                    row["collected_at"] = c["collected_at"]
                    rows.append(row)
            self._rows = rows

        elif q.startswith("SELECT l.status, l.expiry_time, c.receiver_id FROM listings l JOIN claims c"):
            lid = params[0]
            l = self.store["listings"].get(lid)
            c = self.store["claims"].get(lid)
            if l and c:
                self._rows = [{"status": l["status"], "expiry_time": l["expiry_time"], "receiver_id": c["receiver_id"]}]

        elif q.startswith("UPDATE listings SET status = 'Available' WHERE id = %s AND status = 'Claimed' AND expiry_time > %s"):
            lid, now = params
            l = self.store["listings"].get(lid)
            if l and l["status"] == "Claimed" and l["expiry_time"] > now:
                l["status"] = "Available"
                self.rowcount = 1

        elif q.startswith("DELETE FROM claims WHERE listing_id = %s AND receiver_id = %s"):
            lid, rid = params
            c = self.store["claims"].get(lid)
            if c and c["receiver_id"] == rid:
                del self.store["claims"][lid]
                self.rowcount = 1

        elif q.startswith("SELECT l.id, l.donor_id, l.status, c.receiver_id FROM listings l JOIN claims c"):
            lid = params[0]
            l = self.store["listings"].get(lid)
            c = self.store["claims"].get(lid)
            if l and c:
                self._rows = [{"id": l["id"], "donor_id": l["donor_id"], "status": l["status"], "receiver_id": c["receiver_id"]}]

        elif q.startswith("UPDATE listings SET status = 'Collected' WHERE id = %s AND status = 'Claimed'"):
            lid = params[0]
            l = self.store["listings"].get(lid)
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

        elif q.startswith("SELECT l.*, c.claimed_at, c.collected_at"):
            donor_id = params[0]
            rows = []
            for l in self.store["listings"].values():
                if l["donor_id"] == donor_id:
                    r = dict(l)
                    c = self.store["claims"].get(l["id"])
                    if c:
                        rec = self.store["users"][c["receiver_id"]]
                        r["claimed_at"] = c["claimed_at"]
                        r["collected_at"] = c["collected_at"]
                        r["receiver_name"] = rec["name"]
                        r["receiver_org"] = rec["organization_name"]
                        r["receiver_phone"] = rec["phone"]
                    else:
                        r["claimed_at"] = None
                        r["collected_at"] = None
                        r["receiver_name"] = None
                        r["receiver_org"] = None
                        r["receiver_phone"] = None
                    rows.append(r)
            self._rows = rows

        elif q.startswith("SELECT COUNT(*) AS cnt FROM listings l"):
            now = params[0]
            cnt = sum(
                1
                for l in self.store["listings"].values()
                if l["status"] == "Available" and l["expiry_time"] > now and self.store["users"][l["donor_id"]]["is_active"]
            )
            self._rows = [{"cnt": cnt}]

        elif q.startswith("SELECT SUM(CASE WHEN l.status = 'Claimed'"):
            rid = params[0]
            active_claims = 0
            collected_count = 0
            meals_received = 0
            for c in self.store["claims"].values():
                if c["receiver_id"] == rid:
                    l = self.store["listings"][c["listing_id"]]
                    if l["status"] == "Claimed":
                        active_claims += 1
                    elif l["status"] == "Collected":
                        collected_count += 1
                        meals_received += l["meals_count"]
            self._rows = [{
                "active_claims": active_claims,
                "collected_count": collected_count,
                "meals_received": meals_received,
            }]
        else:
            raise AssertionError(f"Unhandled SQL in Phase 2 test: {q}")

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class Phase2FakeDB:
    def __init__(self, store):
        self.store = store

    def cursor(self):
        return Phase2FakeCursor(self.store)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


@pytest.fixture
def store():
    pw = generate_password_hash("Pass1234!")
    return {
        "next_listing_id": 1,
        "next_claim_id": 1,
        "users": {
            1: {
                "id": 1,
                "name": "Donor One",
                "email": "donor1@example.com",
                "password_hash": pw,
                "role": "donor",
                "organization_name": "Spice Garden",
                "phone": "9811111111",
                "area": "Kalyan West",
                "is_verified": True,
                "is_active": True,
                "created_at": now_ist(),
            },
            2: {
                "id": 2,
                "name": "Donor Two",
                "email": "donor2@example.com",
                "password_hash": pw,
                "role": "donor",
                "organization_name": "Hostel Mess",
                "phone": "9822222222",
                "area": "Dombivli East",
                "is_verified": True,
                "is_active": True,
                "created_at": now_ist(),
            },
            3: {
                "id": 3,
                "name": "Verified Receiver",
                "email": "ngo@example.com",
                "password_hash": pw,
                "role": "receiver",
                "organization_name": "Hope Shelter",
                "phone": "9833333333",
                "area": "Kalyan West",
                "is_verified": True,
                "is_active": True,
                "created_at": now_ist(),
            },
            4: {
                "id": 4,
                "name": "Unverified Receiver",
                "email": "pending@example.com",
                "password_hash": pw,
                "role": "receiver",
                "organization_name": "New Volunteer Group",
                "phone": "9844444444",
                "area": "Thane",
                "is_verified": False,
                "is_active": True,
                "created_at": now_ist(),
            },
        },
        "listings": {},
        "claims": {},
    }


@pytest.fixture
def app_client(monkeypatch, store):
    fake_db = Phase2FakeDB(store)
    monkeypatch.setattr(auth_module, "get_db", lambda: fake_db)
    monkeypatch.setattr(listings_module, "get_db", lambda: fake_db)
    monkeypatch.setattr(app_module, "get_db", lambda: fake_db)

    app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False, "SECRET_KEY": "test-secret"})
    with app.test_client() as client:
        yield client


def login_as(client, email):
    return client.post("/login", data={"email": email, "password": "Pass1234!"}, follow_redirects=False)


def test_post_edit_and_cancel_listing_flow(app_client, store):
    now = now_ist()
    login_as(app_client, "donor1@example.com")

    # Reject past expiry_time
    bad = app_client.post(
        "/post",
        data={
            "food_name": "Old Rice",
            "food_type": "Veg",
            "meals_count": "20",
            "area": "Kalyan West",
            "address": "14 Station Road, Kalyan West",
            "prepared_at": to_input_value(now - timedelta(hours=3)),
            "expiry_time": to_input_value(now - timedelta(minutes=10)),
        },
    )
    assert bad.status_code == 400

    # Create valid listing
    ok = app_client.post(
        "/post",
        data={
            "food_name": "Veg Biryani",
            "food_type": "Veg",
            "meals_count": "25",
            "quantity_note": "2 steel handis",
            "area": "Kalyan West",
            "address": "Shop 4, Shivaji Chowk, Kalyan West",
            "prepared_at": to_input_value(now - timedelta(minutes=20)),
            "expiry_time": to_input_value(now + timedelta(hours=2)),
        },
        follow_redirects=False,
    )
    assert ok.status_code == 302
    assert store["listings"][1]["status"] == "Available"

    # Donor 1 can edit own Available listing
    edit_ok = app_client.post(
        "/listings/1/edit",
        data={
            "food_name": "Special Veg Biryani",
            "food_type": "Veg",
            "meals_count": "30",
            "quantity_note": "3 containers",
            "area": "Kalyan West",
            "address": "Shop 4, Shivaji Chowk, Kalyan West",
            "prepared_at": to_input_value(now - timedelta(minutes=20)),
            "expiry_time": to_input_value(now + timedelta(hours=3)),
        },
        follow_redirects=False,
    )
    assert edit_ok.status_code == 302
    assert store["listings"][1]["food_name"] == "Special Veg Biryani"
    assert store["listings"][1]["meals_count"] == 30

    # Donor 2 cannot edit or cancel Donor 1's listing
    app_client.post("/logout")
    login_as(app_client, "donor2@example.com")
    assert app_client.get("/listings/1/edit").status_code == 403
    assert app_client.post("/listings/1/cancel").status_code == 403

    # Donor 1 cancels listing
    app_client.post("/logout")
    login_as(app_client, "donor1@example.com")
    cancel_ok = app_client.post("/listings/1/cancel", follow_redirects=False)
    assert cancel_ok.status_code == 302
    assert store["listings"][1]["status"] == "Cancelled"


def test_live_board_privacy_claim_lock_release_and_collect(app_client, store):
    now = now_ist()
    store["listings"][1] = {
        "id": 1,
        "donor_id": 1,
        "food_name": "Dal Tadka & Rotis",
        "food_type": "Veg",
        "meals_count": 40,
        "quantity_note": "3 boxes",
        "area": "Dombivli East",
        "address": "Secret Street 99, Dombivli East",
        "prepared_at": now - timedelta(minutes=30),
        "expiry_time": now + timedelta(hours=2),
        "status": "Available",
        "created_at": now,
    }
    # Expired listing should never show up on /board
    store["listings"][2] = {
        "id": 2,
        "donor_id": 1,
        "food_name": "Expired Curry",
        "food_type": "Veg",
        "meals_count": 10,
        "quantity_note": None,
        "area": "Kalyan West",
        "address": "Hidden Lane",
        "prepared_at": now - timedelta(hours=5),
        "expiry_time": now - timedelta(minutes=5),
        "status": "Available",
        "created_at": now - timedelta(hours=4),
    }

    # Unverified receiver can view board (area only) but cannot claim
    login_as(app_client, "pending@example.com")
    board_unverified = app_client.get("/board")
    assert board_unverified.status_code == 200
    assert b"Dal Tadka &amp; Rotis" in board_unverified.data
    assert b"Dombivli East" in board_unverified.data
    assert b"Secret Street 99" not in board_unverified.data
    assert b"Expired Curry" not in board_unverified.data
    assert store["listings"][2]["status"] == "Expired"

    denied_claim = app_client.post("/listings/1/claim")
    assert denied_claim.status_code == 403
    assert store["listings"][1]["status"] == "Available"

    # Verified receiver claims atomically -> redirects to /claims revealing address
    app_client.post("/logout")
    login_as(app_client, "ngo@example.com")
    claimed = app_client.post("/listings/1/claim", follow_redirects=True)
    assert claimed.status_code == 200
    assert store["listings"][1]["status"] == "Claimed"
    assert b"Secret Street 99, Dombivli East" in claimed.data
    assert b"9811111111" in claimed.data

    # Second claim attempt is rejected (409)
    second_claim = app_client.post("/listings/1/claim")
    assert second_claim.status_code == 409

    # Release claim before best-before returns it to Available
    released = app_client.post("/listings/1/release", follow_redirects=False)
    assert released.status_code == 302
    assert store["listings"][1]["status"] == "Available"
    assert 1 not in store["claims"]

    # Re-claim and then Donor confirms pickup collected
    app_client.post("/listings/1/claim")
    app_client.post("/logout")
    login_as(app_client, "donor1@example.com")
    collected = app_client.post("/listings/1/collect", follow_redirects=False)
    assert collected.status_code == 302
    assert store["listings"][1]["status"] == "Collected"
    assert store["claims"][1]["confirmed_by"] == 1
    assert store["claims"][1]["collected_at"] is not None


def test_claimed_listing_expires_when_past_best_before(store):
    now = now_ist()
    store["listings"][1] = {
        "id": 1,
        "donor_id": 1,
        "food_name": "Pulao",
        "food_type": "Veg",
        "meals_count": 15,
        "quantity_note": None,
        "area": "Kalyan West",
        "address": "Station Road",
        "prepared_at": now - timedelta(hours=4),
        "expiry_time": now - timedelta(minutes=1),
        "status": "Claimed",
        "created_at": now - timedelta(hours=3),
    }
    db = Phase2FakeDB(store)
    expired_count = listings_module.expire_stale_listings(db, now)
    assert expired_count == 1
    assert store["listings"][1]["status"] == "Expired"
