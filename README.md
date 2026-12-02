# RailConnect

A mini railway ticket booking backend built with **FastAPI**, **SQLModel**, and **SQLite**. It connects railway administrators (who configure stations, trains, routes, fares, and schedules) with passengers (who search for trains, book tickets, receive PNRs, and cancel eligible bookings).

## Tech Stack

| Layer | Technology |
| --- | --- |
| Language | Python 3.11+ |
| Web Framework | FastAPI |
| ASGI Server | Uvicorn (`uvicorn[standard]`) |
| ORM & Models | SQLModel (SQLAlchemy 2.x + Pydantic v2) |
| Database | SQLite (WAL mode + foreign keys enabled) |
| Configuration | `pydantic-settings` + `.env` |
| Authentication | JWT (`python-jose[cryptography]`) |
| Password Hashing | `bcrypt` |
| Validation & Testing | `email-validator`, `httpx`, `pytest` |

## Project Structure

```text
RailConnect/
├── app/
│   ├── __init__.py
│   ├── main.py              # FastAPI app, lifespan startup, router registration
│   ├── config.py            # Environment settings via pydantic-settings
│   ├── database.py          # SQLite WAL engine & BEGIN IMMEDIATE transaction helper
│   ├── models.py            # SQLModel database tables
│   ├── schemas.py           # Pydantic request/response schemas & validators
│   ├── security.py          # bcrypt hashing, JWT create/decode, reset token digests
│   ├── dependencies.py      # Auth context, revoked-token check & admin RBAC guard
│   ├── services.py          # Shared station, route, fare & booking serializers
│   ├── cli.py               # Admin creation CLI (`python -m app.cli create-admin`)
│   ├── seed.py              # Fictional railway sample data seeder (`python -m app.seed`)
│   └── routers/
│       ├── __init__.py
│       ├── auth.py          # Register, login, logout, forgot-password, reset-password
│       ├── users.py         # Own profile endpoints (`/users/me`)
│       ├── admin.py         # Admin stations, trains, routes, schedules & seats
│       ├── trains.py        # Public station list, train search & train details
│       └── bookings.py      # Transactional ticket booking, history & cancellation
├── tests/
│   ├── conftest.py          # Isolated temp SQLite WAL database & auth fixtures
│   ├── test_auth.py         # Registration, bcrypt, JWT logout revocation, reset password
│   ├── test_admin.py        # Admin RBAC, stations, trains, stops, journeys & deactivation
│   ├── test_search.py       # Route search, reverse route, invalid/past date edge cases
│   └── test_booking.py      # E2E flow, isolation, sold-out & multi-thread race condition tests
├── screenshots/             # Live request, response & pytest screenshots
├── .env.example             # Sample environment variables template
├── .gitignore               # Excludes .env, *.db*, __pycache__, .pytest_cache
├── requirements.txt         # Python dependencies
└── README.md
```

## Features Built

- **User Accounts & Authentication**
  - Passenger registration and login with `bcrypt` password hashing.
  - JWT protection using `python-jose` with unique `jti` claims.
  - Logout with server-side token revocation (`revoked_tokens` table).
  - Forgot-password (simulated email delivery) and single-use, expiring reset-password tokens.
  - Private profile and booking isolation so users only view/manage their own data.
- **Admin Control**
  - Role-based protection (`admin` role required for all `/admin/*` endpoints).
  - Add stations, trains, ordered route stops with timings/distances/fares, and date-specific journeys.
  - Update train details, seat availability, fares, or deactivate trains.
- **Train Search**
  - Search by origin station, destination station, and journey date.
  - Displays train details, timings, duration, distance, fare, and available seats.
  - Validates unknown stations, identical origin/destination, past dates, route direction, and inactive trains.
- **Ticket Booking & Cancellation**
  - Transactional booking (`BEGIN IMMEDIATE` on SQLite WAL mode) with unique PNR generation (`RC...`) and simulated payment status (`PAID`, `FAILED`, `REFUNDED`).
  - Prevents double-booking and overbooking under concurrent requests using atomic seat decrements and a partial unique seat index.
  - Prevents repeated seat release on duplicate/concurrent cancellations.

## Sample Data (Fictional)

All railway records used in this project and in [seed.py](app/seed.py) are completely fictional (no real IRCTC integration):

### Fictional Stations
| Code | Station Name | City | State |
| --- | --- | --- | --- |
| `NDLS` | New Delhi | New Delhi | Delhi |
| `CNB` | Kanpur Central | Kanpur | Uttar Pradesh |
| `LKO` | Lucknow NR | Lucknow | Uttar Pradesh |
| `PRYJ` | Prayagraj Jn | Prayagraj | Uttar Pradesh |

### Fictional Trains & Route Timings
| Train No. | Train Name | Seats | Route Stops (Order → Timings → Distance → Cumulative Fare) |
| --- | --- | --- | --- |
| `12004` | New Delhi - Lucknow Swarna Shatabdi | 60 | `NDLS` (Dep `06:10`, 0 km, ₹0) → `CNB` (Arr `10:40` / Dep `10:45`, 440 km, ₹950) → `LKO` (Arr `12:15`, 512 km, ₹1150) |
| `12418` | Prayagraj Express | 80 | `NDLS` (Dep `22:10` Day 0, 0 km, ₹0) → `CNB` (Arr `04:15` / Dep `04:20` Day 1, 440 km, ₹820) → `PRYJ` (Arr `07:00` Day 1, 634 km, ₹1080) |

### Sample Passenger & Booking Record (Fictional)
- **Passenger**: `Aarav Sharma` (Age `27`, Gender `M`)
- **Journey**: `NDLS` → `CNB` on train `12579` (`New Delhi - Kanpur Shatabdi`), Fare `₹950.0`
- **Generated PNR**: `RCSZ0UZ2MH` (`status: "CONFIRMED"`, `payment_status: "PAID"`, `seat_number: 1`)

## Proper Installation

1. **Clone the repository**
   ```bash
   git clone https://github.com/chaudharyavni08-create/railconnect.git
   cd railconnect
   ```

2. **Create and activate a virtual environment**
   - Windows (PowerShell):
     ```powershell
     python -m venv .venv
     .\.venv\Scripts\Activate.ps1
     ```
   - macOS / Linux:
     ```bash
     python3 -m venv .venv
     source .venv/bin/activate
     ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure environment variables**
   - Windows:
     ```powershell
     copy .env.example .env
     ```
   - macOS / Linux:
     ```bash
     cp .env.example .env
     ```
   Generate a secure `SECRET_KEY` and set it in `.env`:
   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

5. **Create an administrator account**
   ```bash
   python -m app.cli create-admin --email admin@railconnect.com --name "Railway Admin"
   ```

6. **(Optional) Seed fictional stations, trains & upcoming journeys**
   ```bash
   python -m app.seed
   ```

## Running the Server & Tests

Start the backend server:

```bash
uvicorn app.main:app --reload
```

Once the server is running, open these links in your browser:
- Swagger UI (Interactive API Docs): [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- ReDoc API Reference: [http://127.0.0.1:8000/redoc](http://127.0.0.1:8000/redoc)
- Health Check Endpoint: [http://127.0.0.1:8000/](http://127.0.0.1:8000/)

Run the full automated test suite:

```bash
python -m pytest -v
```

## How the Important Rules Work

1. **Password Security (`bcrypt`)**: Passwords must be at least 8 characters (including at least one letter and one digit) and at most 72 UTF-8 bytes. Only the `bcrypt` hash is stored; plaintext passwords are never saved or returned.
2. **JWT Authentication & Logout Revocation**: Login issues an HS256 JWT containing `sub`, `role`, `jti`, `iat`, and `exp`. Calling `POST /auth/logout` inserts the token's `jti` into `revoked_tokens` and prunes expired records. Every private endpoint checks `revoked_tokens` so logged-out tokens are immediately rejected (`401 Unauthorized`).
3. **Expiring, Single-Use Password Reset**: `POST /auth/forgot-password` invalidates prior unused reset tokens for that user, stores only the SHA-256 digest of a new random token with an expiry (`RESET_TOKEN_EXPIRE_MINUTES=15`), and returns a generic `200` message to prevent email enumeration. `POST /auth/reset-password` atomically claims the token (`UPDATE ... WHERE is_used = False`) so it works only once and never after expiry.
4. **Role-Based Access & Data Isolation**: Public signup (`/auth/register`) always assigns `role="passenger"`. Every `/admin/*` endpoint enforces `role == "admin"` (`403 Forbidden` for passengers). Passengers can only read/update `/users/me` and view/cancel their own PNRs (`403 Forbidden` when accessing another user's PNR).
5. **Route Direction & Journey Validation**: Trains only match searches where `origin_stop.stop_order < dest_stop.stop_order`, the train is active (`is_active == True`), the journey is not cancelled, and `journey_date >= today`. Segment fares are derived from `dest_stop.fare_from_origin - origin_stop.fare_from_origin` (with optional `fare_override` scaling).
6. **Booking & Cancellation Rules**: Each booking simulates payment first (`simulate_payment_fail=true` returns `402 Payment Required` without reserving seats), assigns seats within `1..total_seats`, generates a unique `RC...` PNR, and marks payment as `PAID`. Cancellation is allowed only for `CONFIRMED` bookings owned by the caller on or after today's date, marks payment `REFUNDED`, and frees seats back to the journey.

## Reliability in Features

- **SQLite WAL Mode & Foreign Keys**: [database.py](app/database.py) configures `PRAGMA journal_mode=WAL`, `PRAGMA synchronous=NORMAL`, `PRAGMA foreign_keys=ON`, and `PRAGMA busy_timeout=10000` on every connection.
- **Immediate Write Locking (`BEGIN IMMEDIATE`)**: Booking, cancellation, and password reset run inside `immediate_write_session`, acquiring a SQLite write lock before reading availability so concurrent requests serialize cleanly without lost updates.
- **No Double Booking or Overbooking**:
  - Atomic inventory guard: `UPDATE train_journeys SET available_seats = available_seats - n WHERE id = :id AND available_seats >= n AND is_cancelled = 0`. If `rowcount != 1`, the request fails with `409 Conflict`.
  - Database-level seat uniqueness: `seat_allocations` enforces a partial unique index `uq_active_journey_seat` on `(journey_id, seat_number) WHERE status = 'BOOKED'`, making double seat allocation impossible even at the storage layer.
- **No Repeated Seat Release**: Cancellation uses an atomic status transition (`UPDATE bookings SET status = 'CANCELLED' ... WHERE id = :id AND status = 'CONFIRMED'`). Duplicate or concurrent cancel requests see `rowcount == 0`, roll back, and return `409 Conflict`.
- **Admin Capacity Guard**: Updating a journey via `PATCH /admin/journeys/{journey_id}` prevents reducing `total_seats` below already-confirmed seats.
- **Concurrency & Edge-Case Verification**: Verified in [tests/test_booking.py](tests/test_booking.py) using `ThreadPoolExecutor` + `threading.Barrier` (8 simultaneous last-seat booking attempts → exactly 1 `201`, 7 `409`; 5 simultaneous cancellation attempts → exactly 1 `200`, 4 `409`).

## Important API Endpoints

| Area | Method | Endpoint | Description |
| --- | --- | --- | --- |
| Auth | `POST` | `/auth/register` | Register a passenger account |
| Auth | `POST` | `/auth/login` | Log in and receive a JWT access token |
| Auth | `POST` | `/auth/logout` | Revoke the current JWT token |
| Auth | `POST` | `/auth/forgot-password` | Generate an expiring reset token (simulated email) |
| Auth | `POST` | `/auth/reset-password` | Reset password with a single-use token |
| User | `GET` | `/users/me` | View own profile |
| Admin | `POST` | `/admin/stations` | Add a railway station (Admin only) |
| Admin | `POST` | `/admin/trains` | Add a train with stops and journey dates (Admin only) |
| Admin | `PATCH` | `/admin/trains/{train_id}` | Update train details or active status (Admin only) |
| Admin | `POST` | `/admin/trains/{train_id}/deactivate` | Deactivate a train (Admin only) |
| Admin | `PUT` | `/admin/trains/{train_id}/stops` | Set/replace ordered route stops (Admin only) |
| Admin | `POST` | `/admin/trains/{train_id}/journeys` | Schedule journeys for specific dates (Admin only) |
| Admin | `PATCH` | `/admin/journeys/{journey_id}` | Update journey seats, fare override, or cancellation (Admin only) |
| Search | `GET` | `/trains/search` | Search trains by `origin`, `destination`, and `journey_date` |
| Bookings | `POST` | `/bookings` | Book tickets and receive a PNR |
| Bookings | `GET` | `/bookings` | View own booking history |
| Bookings | `GET` | `/bookings/{pnr}` | View a specific booking by PNR |
| Bookings | `POST` | `/bookings/{pnr}/cancel` | Cancel an eligible booking and release seats |

## Screenshots (Live Requests, Responses & Tests)

*(All passwords, JWT tokens, and password-reset tokens are redacted.)*

### 1. Signup and Login
![Signup and Login](screenshots/01-signup-and-login.png)

### 2. Failed Login and Unauthorized Access
![Failed Login and Unauthorized Access](screenshots/02-failed-login-and-unauthorized.png)

### 3. Forgot-Password and Reset-Password Results
![Forgot and Reset Password](screenshots/03-forgot-and-reset-password.png)

### 4. Admin Adding a Train
![Admin Adding a Train](screenshots/04-admin-add-train.png)

### 5. Searching for a Train and Checking Seats
![Searching for a Train and Checking Seats](screenshots/05-search-train-and-seats.png)

### 6. Booking a Ticket and Receiving a PNR
![Booking a Ticket and Receiving a PNR](screenshots/06-book-ticket-pnr.png)

### 7. Viewing and Cancelling a Booking
![Viewing and Cancelling a Booking](screenshots/07-view-and-cancel-booking.png)

### 8. Tests Running Successfully
![Tests Passing](screenshots/08-tests-passing.png)
