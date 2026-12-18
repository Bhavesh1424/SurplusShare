# SurplusShare

**Live Site:** [https://surplusshare-9xkl.onrender.com](https://surplusshare-9xkl.onrender.com)

A full-stack surplus cooked-food rescue platform built for a city-level pilot in **Kalyan-Dombivli & the Mumbai Metropolitan Region (MMR)**, supporting **UN SDG 12 (Target 12.3: Halve Food Waste)** and **UN SDG 2 (Zero Hunger)**.

Donors (restaurants, caterers, hostel messes, households) post surplus cooked food with a prepared time and best-before window. Admin-verified NGOs, shelters, and volunteers browse an expiring live board, atomically claim and lock listings, receive private pickup details, and confirm handoff so impact is tracked reliably.

---

## Tech Stack

* **Backend:** Python 3.12, Flask 3.1, Flask-WTF (CSRF protection), Werkzeug password hashing, PyMySQL
* **Database:** MySQL 8.0 (`InnoDB`, `utf8mb4`)
* **Frontend:** Server-rendered Jinja2 templates, custom responsive CSS (`#F5F1E7`, `#214D32`, `#163B28`, `#F2A11B`, `#24221F`), local Three.js (`0.147.0`) 3D hero & WebGL liquid logo shader, vanilla JS countdowns & live filtering, and offline-ready SVG charts.

---

## Key Features

* **Interactive 3D & Liquid-Logo Hero (`/` & `/how-it-works`):** WebGL shader liquid distortion on the supplied brand wordmark plus a studio-lit Three.js ceramic bowl & sculptural ribbon composition, with automatic `prefers-reduced-motion` and static fallbacks.
* **Role-Based Access Control (`/signup`, `/login`, `/logout`):**
  * **Donor:** Post, edit, and cancel `Available` listings; confirm pickups on `Claimed` listings; view saved meals.
  * **Receiver:** Filter the live board in-page (`GET /api/listings`) by area, food type, time left, and keyword; atomically claim & lock listings; view private pickup addresses on `/claims`; release unexpired claims if unable to collect.
  * **Admin:** Verify or revoke NGO/receiver accounts (`/admin`), remove unsafe listings, deactivate/reactivate user accounts, and monitor platform totals.
* **Concurrency & Food Safety:**
  * Claims run inside a single MySQL transaction using an atomic conditional `UPDATE` (`status = 'Available' AND expiry_time > now`) plus a `UNIQUE` constraint on `claims.listing_id`.
  * Automatic expiry marks both `Available` and `Claimed` listings past `expiry_time` as `Expired` at read time, via a 60-second background thread, and via `flask expire-listings`.
  * Exact pickup addresses and donor phone numbers stay hidden on `/board` and `/api/listings` until claimed.
* **Non-Blocking Email Alerts & Impact Dashboard (`/impact`):**
  * Optional SMTP notifications on claim and collection run asynchronously without blocking or rolling back transactions.
  * Impact metrics, 6-week SVG bar chart, and Top Donors leaderboard count `Collected` listings only.

---

## Project Structure

```text
SurplusShare/
├── app.py                 # Flask app factory, dashboard routes, expiry scheduler
├── auth.py                # Registration, login, logout, RBAC decorators
├── listings.py            # Post/edit/cancel, live board, /api/listings, claim/release/collect
├── admin.py               # Admin NGO verification & user/listing moderation
├── impact.py              # Impact aggregation (Collected listings only)
├── notifications.py       # Non-blocking SMTP notifications
├── db.py                  # PyMySQL connection & schema runner
├── time_utils.py          # Consistent Asia/Kolkata (+05:30) datetime helpers
├── config.py              # Environment configuration & MMR localities
├── schema.sql             # MySQL schema (users, listings, claims)
├── seed.py                # Schema init, Admin seeder, and --demo data seeder
├── templates/             # Jinja2 templates (home, how-it-works, impact, auth, role views)
├── static/
│   ├── css/site.css
│   ├── img/surplusshare-logo.png
│   └── js/                # three.min.js, liquid-logo.js, hero-scene.js, countdown.js, board-filter.js
└── tests/                 # Automated pytest suite
```

---

## Local Setup

1. **Create virtual environment & install dependencies** (already created in `.venv`):
   ```powershell
   uv venv .venv --python 3.12
   uv pip install --python .venv\Scripts\python.exe -r requirements.txt
   ```

2. **Configure environment variables:**
   ```powershell
   Copy-Item .env.example .env
   ```
   Edit `.env` with your `MYSQL_PASSWORD`, `SECRET_KEY`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`, and optional `SMTP_*` credentials.

3. **Initialize MySQL database & seed accounts:**
   ```powershell
   # Admin only:
   .venv\Scripts\python.exe seed.py

   # Admin + realistic Kalyan-Dombivli / MMR demo donors, NGOs, and listings:
   .venv\Scripts\python.exe seed.py --demo
   ```

4. **Run the Flask application:**
   ```powershell
   .venv\Scripts\python.exe app.py
   ```
   Open **http://127.0.0.1:5000** in your browser.

---

## Demo Accounts (created by `seed.py --demo`)

All seeded demo donor and receiver accounts use password **`DemoUser@123`**:

| Role | Email | Status |
| :--- | :--- | :--- |
| Donor | `donor.kalyan@surplusshare.local` | Active (Spice Garden Kitchen) |
| Donor | `donor.dombivli@surplusshare.local` | Active (Metro Hostel Mess) |
| Donor | `donor.thane@surplusshare.local` | Active (Royal Caterers) |
| Receiver | `ngo.hope@surplusshare.local` | Verified (Hope Shelter Kalyan) |
| Receiver | `ngo.seva@surplusshare.local` | Verified (Dombivli Seva Trust) |
| Receiver | `ngo.pending@surplusshare.local` | Pending Admin Verification |
| Admin | *(Configured via `ADMIN_EMAIL` in `.env`)* | Active Admin |

---

## Running Tests

```powershell
.venv\Scripts\python.exe -m pytest -v
```

---

## Deploying to Render + Cloud MySQL

1. Create a free MySQL database on **Aiven** or **TiDB Cloud** and copy the Host, Port, User, Password, and Database name.
2. In **Render**, choose **New → Blueprint** (uses `render.yaml`) and connect this GitHub repository, OR create a **Web Service** with:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `python seed.py --bootstrap && gunicorn app:app --workers 1 --threads 4 --timeout 120 --bind 0.0.0.0:$PORT`
   - **Health Check Path:** `/health`
3. Set `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_DB`, `MYSQL_SSL=true`, `ADMIN_EMAIL`, and `ADMIN_PASSWORD` in Render's Environment variables.

---

## Running with Docker

### Full Stack (App + MySQL 8.4)
```powershell
docker compose up --build
```
Open **http://localhost:8000** in your browser. MySQL data persists in the `mysql_data` Docker volume, and the app automatically creates tables, the initial admin account, and demo listings on first boot.

### App Container Only (connecting to Aiven / external MySQL)
```powershell
docker build -t surplusshare .
docker run -p 8000:8000 `
  -e SECRET_KEY="replace-with-random-secret" `
  -e MYSQL_HOST="your-mysql-host" `
  -e MYSQL_PORT="26131" `
  -e MYSQL_USER="avnadmin" `
  -e MYSQL_PASSWORD="your-password" `
  -e MYSQL_DB="defaultdb" `
  -e MYSQL_SSL="true" `
  -e ADMIN_EMAIL="admin@surplusshare.local" `
  -e ADMIN_PASSWORD="ChangeMeAdmin123!" `
  surplusshare
```


