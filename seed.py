import argparse
import os
import sys
import time
from datetime import timedelta
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash

from app import create_app
from db import apply_schema, create_connection
from time_utils import now_ist

DEMO_PASSWORD = "DemoUser@123"


def seed_admin(update_existing=True, fail_on_missing_password=True):
    """Initialize schema.sql and ensure the initial admin account exists."""
    load_dotenv()
    admin_name = os.getenv("ADMIN_NAME", "SurplusShare Admin").strip()
    admin_email = os.getenv("ADMIN_EMAIL", "admin@surplusshare.local").strip().lower()
    admin_password = os.getenv("ADMIN_PASSWORD", "")

    has_valid_pw = bool(admin_password and len(admin_password) >= 8)
    if not has_valid_pw and fail_on_missing_password:
        print("Error: Set ADMIN_PASSWORD (at least 8 characters) in .env before running seed.py.")
        sys.exit(1)

    app = create_app()
    with app.app_context():
        apply_schema("schema.sql")
        if not has_valid_pw:
            print("Schema initialized; skipped admin creation (ADMIN_PASSWORD unset or < 8 chars).")
            return
        conn = create_connection(include_db=True)
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT id, role FROM users WHERE email = %s", (admin_email,))
                existing = cur.fetchone()
                pw_hash = generate_password_hash(admin_password)

                if existing:
                    if update_existing:
                        cur.execute(
                            "UPDATE users SET name = %s, password_hash = %s, role = 'admin', "
                            "is_verified = TRUE, is_active = TRUE WHERE id = %s",
                            (admin_name, pw_hash, existing["id"]),
                        )
                        print(f"Updated existing admin account: {admin_email}")
                    else:
                        print(f"Admin account already exists: {admin_email}")
                else:
                    cur.execute(
                        "INSERT INTO users (name, email, password_hash, role, organization_name, "
                        "phone, area, is_verified, is_active) "
                        "VALUES (%s, %s, %s, 'admin', 'SurplusShare Moderation', '0000000000', "
                        "'Kalyan West', TRUE, TRUE)",
                        (admin_name, admin_email, pw_hash),
                    )
                    print(f"Created admin account: {admin_email}")
            conn.commit()
        finally:
            conn.close()


def seed_demo_data(conn, current_time=None):
    """Idempotently insert realistic Kalyan-Dombivli & MMR demo users, listings, and claims."""
    now = current_time or now_ist()
    pw_hash = generate_password_hash(DEMO_PASSWORD)

    demo_users = [
        ("Rajesh Sharma", "donor.kalyan@surplusshare.local", "donor", "Spice Garden Kitchen", "9820111222", "Kalyan West", True),
        ("Meena Kulkarni", "donor.dombivli@surplusshare.local", "donor", "Metro Hostel Mess", "9820333444", "Dombivli East", True),
        ("Imran Shaikh", "donor.thane@surplusshare.local", "donor", "Royal Caterers", "9820555666", "Thane", True),
        ("Asha Deshmukh", "ngo.hope@surplusshare.local", "receiver", "Hope Shelter Kalyan", "9820777888", "Kalyan West", True),
        ("Vikram Patil", "ngo.seva@surplusshare.local", "receiver", "Dombivli Seva Trust", "9820999000", "Dombivli West", True),
        ("Sneha Joshi", "ngo.pending@surplusshare.local", "receiver", "Kalyan Youth Volunteers", "9820123456", "Kalyan East", False),
    ]

    user_ids = {}
    with conn.cursor() as cur:
        for name, email, role, org, phone, area, verified in demo_users:
            cur.execute("SELECT id FROM users WHERE email = %s", (email,))
            row = cur.fetchone()
            if row:
                user_ids[email] = row["id"]
            else:
                cur.execute(
                    "INSERT INTO users (name, email, password_hash, role, organization_name, "
                    "phone, area, is_verified, is_active) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE)",
                    (name, email, pw_hash, role, org, phone, area, verified),
                )
                user_ids[email] = cur.lastrowid

        demo_listings = [
            # Available live listings (soonest expiry first)
            (
                "donor.dombivli@surplusshare.local",
                "Dal Tadka & Phulkas",
                "Veg",
                40,
                "3 steel containers",
                "Dombivli East",
                "Plot 14, Phadke Road, Dombivli East",
                now - timedelta(minutes=35),
                now + timedelta(minutes=24),
                "Available",
                None,
                None,
            ),
            (
                "donor.kalyan@surplusshare.local",
                "Veg Dum Biryani",
                "Veg",
                25,
                "2 insulated handis",
                "Kalyan West",
                "Shop 7, Shivaji Chowk, Kalyan West",
                now - timedelta(minutes=25),
                now + timedelta(hours=1, minutes=45),
                "Available",
                None,
                None,
            ),
            (
                "donor.thane@surplusshare.local",
                "Chicken Pulao & Raita",
                "Non-Veg",
                30,
                "25 foil meal boxes",
                "Thane",
                "Gate 2, Gokhale Road, Naupada, Thane",
                now - timedelta(minutes=15),
                now + timedelta(hours=2, minutes=40),
                "Available",
                None,
                None,
            ),
            (
                "donor.kalyan@surplusshare.local",
                "Moong Dal Khichdi",
                "Vegan",
                20,
                "1 large vessel",
                "Kalyan East",
                "Near Chakkis Naka, Kalyan East",
                now - timedelta(minutes=20),
                now + timedelta(hours=3, minutes=15),
                "Available",
                None,
                None,
            ),
            # Active Claimed listing awaiting pickup confirmation
            (
                "donor.dombivli@surplusshare.local",
                "Pav Bhaji & Pulao",
                "Veg",
                35,
                "2 large trays",
                "Dombivli East",
                "Canteen Block B, MIDC Phase 1, Dombivli East",
                now - timedelta(minutes=45),
                now + timedelta(hours=1, minutes=50),
                "Claimed",
                "ngo.hope@surplusshare.local",
                None,
            ),
            # Historical Collected listings across recent weeks for Impact Dashboard charts
            (
                "donor.kalyan@surplusshare.local",
                "Paneer Masala & Rotis",
                "Veg",
                45,
                "Sealed packs",
                "Kalyan West",
                "Shop 7, Shivaji Chowk, Kalyan West",
                now - timedelta(days=2, hours=3),
                now - timedelta(days=2),
                "Collected",
                "ngo.hope@surplusshare.local",
                now - timedelta(days=2, hours=1),
            ),
            (
                "donor.dombivli@surplusshare.local",
                "Rajma Chawal",
                "Vegan",
                60,
                "4 containers",
                "Dombivli East",
                "Plot 14, Phadke Road, Dombivli East",
                now - timedelta(days=8, hours=4),
                now - timedelta(days=8),
                "Collected",
                "ngo.seva@surplusshare.local",
                now - timedelta(days=8, hours=2),
            ),
            (
                "donor.thane@surplusshare.local",
                "Vegetable Pulao",
                "Veg",
                55,
                "Banquet trays",
                "Thane",
                "Gate 2, Gokhale Road, Naupada, Thane",
                now - timedelta(days=15, hours=3),
                now - timedelta(days=15),
                "Collected",
                "ngo.hope@surplusshare.local",
                now - timedelta(days=15, hours=1),
            ),
            (
                "donor.kalyan@surplusshare.local",
                "Chole & Steamed Rice",
                "Vegan",
                35,
                "2 steel drums",
                "Kalyan West",
                "Shop 7, Shivaji Chowk, Kalyan West",
                now - timedelta(days=22, hours=3),
                now - timedelta(days=22),
                "Collected",
                "ngo.seva@surplusshare.local",
                now - timedelta(days=22, hours=1),
            ),
            # Expired and Cancelled history examples
            (
                "donor.thane@surplusshare.local",
                "Evening Snacks Pack",
                "Veg",
                15,
                None,
                "Thane",
                "Gate 2, Gokhale Road, Naupada, Thane",
                now - timedelta(days=1, hours=5),
                now - timedelta(days=1, hours=2),
                "Expired",
                None,
                None,
            ),
            (
                "donor.kalyan@surplusshare.local",
                "Curd Rice",
                "Veg",
                12,
                None,
                "Kalyan West",
                "Shop 7, Shivaji Chowk, Kalyan West",
                now - timedelta(days=3, hours=3),
                now - timedelta(days=3),
                "Cancelled",
                None,
                None,
            ),
        ]

        inserted = 0
        for (
            donor_email,
            food_name,
            food_type,
            meals_count,
            qty_note,
            area,
            address,
            prepared_at,
            expiry_time,
            status,
            claimer_email,
            collected_at,
        ) in demo_listings:
            donor_id = user_ids[donor_email]
            cur.execute(
                "SELECT id FROM listings WHERE donor_id = %s AND food_name = %s AND status = %s",
                (donor_id, food_name, status),
            )
            if cur.fetchone():
                continue

            cur.execute(
                "INSERT INTO listings (donor_id, food_name, food_type, meals_count, quantity_note, "
                "area, address, prepared_at, expiry_time, status, created_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    donor_id,
                    food_name,
                    food_type,
                    meals_count,
                    qty_note,
                    area,
                    address,
                    prepared_at,
                    expiry_time,
                    status,
                    prepared_at,
                ),
            )
            listing_id = cur.lastrowid
            inserted += 1

            if claimer_email and status in ("Claimed", "Collected"):
                receiver_id = user_ids[claimer_email]
                confirmed_by = donor_id if status == "Collected" else None
                claimed_at = prepared_at + timedelta(minutes=25)
                cur.execute(
                    "INSERT INTO claims (listing_id, receiver_id, confirmed_by, claimed_at, collected_at) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (listing_id, receiver_id, confirmed_by, claimed_at, collected_at),
                )

    conn.commit()
    return inserted


def _wait_for_db(max_attempts=10, delay_seconds=2):
    """Wait briefly for MySQL to become reachable during container startup."""
    app = create_app()
    with app.app_context():
        for attempt in range(1, max_attempts + 1):
            try:
                conn = create_connection(include_db=False)
                conn.close()
                return
            except Exception as exc:
                if attempt == max_attempts:
                    raise
                print(f"Waiting for MySQL ({attempt}/{max_attempts}): {exc}")
                time.sleep(delay_seconds)


def main():
    parser = argparse.ArgumentParser(description="Initialize SurplusShare database and seed accounts.")
    parser.add_argument("--demo", action="store_true", help="Also seed realistic demo donors, NGOs, and listings.")
    parser.add_argument(
        "--bootstrap",
        action="store_true",
        help="Production boot mode: apply schema, create admin if missing, and seed demo data once if SEED_DEMO_ON_BOOT=true.",
    )
    args = parser.parse_args()

    if args.bootstrap:
        _wait_for_db()
        seed_admin(update_existing=False, fail_on_missing_password=False)
        seed_on_boot = os.getenv("SEED_DEMO_ON_BOOT", "false").strip().lower() in ("1", "true", "yes")
        if seed_on_boot:
            app = create_app()
            with app.app_context():
                conn = create_connection(include_db=True)
                try:
                    with conn.cursor() as cur:
                        cur.execute("SELECT COUNT(*) AS cnt FROM listings")
                        count = int((cur.fetchone() or {}).get("cnt") or 0)
                    if count == 0:
                        added = seed_demo_data(conn)
                        print(f"Initial boot demo seed complete ({added} listing(s) added).")
                finally:
                    conn.close()
        return

    seed_admin()
    if args.demo:
        app = create_app()
        with app.app_context():
            conn = create_connection(include_db=True)
            try:
                added = seed_demo_data(conn)
                print(f"Demo seed complete ({added} new listing(s) added). Demo password: {DEMO_PASSWORD}")
            finally:
                conn.close()


if __name__ == "__main__":
    main()
