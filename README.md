# RailConnect

A mini railway ticket booking backend built with **FastAPI**, **SQLModel**, and **SQLite**. It connects railway administrators (who configure stations, trains, routes, fares, and schedules) with passengers (who search for trains, book tickets, receive PNRs, and cancel eligible bookings).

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

## Packages & Installation

Packages in [requirements.txt](requirements.txt):

- `fastapi`
- `uvicorn[standard]`
- `sqlmodel`
- `pydantic-settings`
- `python-jose[cryptography]`
- `bcrypt`
- `email-validator`
- `httpx`
- `pytest`

Install dependencies and configure environment variables:

```bash
pip install -r requirements.txt
copy .env.example .env
```

Set a strong random `SECRET_KEY` in `.env` (you can generate one with `python -c "import secrets; print(secrets.token_urlsafe(32))"`).

Create an administrator account:

```bash
python -m app.cli create-admin --email admin@railconnect.com --name "Railway Admin"
```

## Running the Server & Tests

Start the API server:

```bash
uvicorn app.main:app --reload
```

Interactive API docs are available at: `http://127.0.0.1:8000/docs`

Run the automated test suite:

```bash
python -m pytest -v
```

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
