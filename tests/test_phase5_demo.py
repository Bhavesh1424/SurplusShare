import seed as seed_module
from time_utils import now_ist


class SeedFakeCursor:
    def __init__(self, store):
        self.store = store
        self._row = None
        self.lastrowid = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, query, params=()):
        q = " ".join(query.split())
        self._row = None
        if q.startswith("SELECT id FROM users WHERE email = %s"):
            u = next((x for x in self.store["users"].values() if x["email"] == params[0]), None)
            self._row = {"id": u["id"]} if u else None
        elif q.startswith("INSERT INTO users"):
            uid = self.store["next_uid"]
            self.store["next_uid"] += 1
            self.store["users"][uid] = {"id": uid, "email": params[1]}
            self.lastrowid = uid
        elif q.startswith("SELECT id FROM listings WHERE donor_id = %s AND food_name = %s AND status = %s"):
            donor_id, food_name, status = params
            found = next(
                (
                    l for l in self.store["listings"].values()
                    if l["donor_id"] == donor_id and l["food_name"] == food_name and l["status"] == status
                ),
                None,
            )
            self._row = {"id": found["id"]} if found else None
        elif q.startswith("INSERT INTO listings"):
            lid = self.store["next_lid"]
            self.store["next_lid"] += 1
            self.store["listings"][lid] = {
                "id": lid,
                "donor_id": params[0],
                "food_name": params[1],
                "status": params[9],
            }
            self.lastrowid = lid
        elif q.startswith("INSERT INTO claims"):
            self.store["claims"].append(params[0])

    def fetchone(self):
        return self._row


class SeedFakeDB:
    def __init__(self, store):
        self.store = store

    def cursor(self):
        return SeedFakeCursor(self.store)

    def commit(self):
        pass


def test_seed_demo_data_is_idempotent():
    store = {"next_uid": 1, "next_lid": 1, "users": {}, "listings": {}, "claims": []}
    db = SeedFakeDB(store)
    now = now_ist()

    first_added = seed_module.seed_demo_data(db, now)
    assert first_added == 11
    assert len(store["users"]) == 6
    assert len(store["listings"]) == 11
    assert len(store["claims"]) == 5

    # Running a second time must not duplicate any demo rows
    second_added = seed_module.seed_demo_data(db, now)
    assert second_added == 0
    assert len(store["users"]) == 6
    assert len(store["listings"]) == 11
