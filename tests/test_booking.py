from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import threading

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.main import app
from app.models import SeatAllocation, TrainJourney
from tests.conftest import register_and_login


def _create_ndls_cnb_journey(
    client: TestClient,
    admin_headers: dict[str, str],
    total_seats: int = 5,
    fare: float = 850.0,
) -> tuple[int, str]:
    for st in [
        {"code": "NDLS", "name": "New Delhi", "city": "New Delhi", "state": "Delhi"},
        {"code": "CNB", "name": "Kanpur Central", "city": "Kanpur", "state": "Uttar Pradesh"},
    ]:
        client.post("/admin/stations", headers=admin_headers, json=st)

    jdate = (date.today() + timedelta(days=7)).isoformat()
    t_resp = client.post(
        "/admin/trains",
        headers=admin_headers,
        json={
            "train_number": "12004",
            "name": "NDLS-CNB Express",
            "total_seats": total_seats,
            "base_fare": fare,
            "stops": [
                {
                    "station_code": "NDLS",
                    "stop_order": 1,
                    "departure_time": "06:00:00",
                    "distance_km": 0,
                    "fare_from_origin": 0.0,
                },
                {
                    "station_code": "CNB",
                    "stop_order": 2,
                    "arrival_time": "10:30:00",
                    "distance_km": 440,
                    "fare_from_origin": fare,
                },
            ],
            "journey_dates": [jdate],
        },
    )
    assert t_resp.status_code == 201, t_resp.text
    train_id = t_resp.json()["id"]
    journeys = client.get(f"/admin/trains/{train_id}/journeys", headers=admin_headers).json()
    return journeys[0]["id"], jdate


def test_end_to_end_challenge_booking_and_cancellation(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    journey_id, jdate = _create_ndls_cnb_journey(client, admin_headers, total_seats=3, fare=850.0)

    # Passenger registers & logs in
    p1_headers, _ = register_and_login(client, email="alice@example.com", full_name="Alice")
    p2_headers, _ = register_and_login(client, email="bob@example.com", full_name="Bob")

    # Search train
    search = client.get(
        "/trains/search",
        params={"origin": "NDLS", "destination": "CNB", "journey_date": jdate},
    )
    assert search.status_code == 200
    assert search.json()["trains"][0]["available_seats"] == 3

    # Simulated payment failure does not reserve seats
    failed_pay = client.post(
        "/bookings",
        headers=p1_headers,
        json={
            "journey_id": journey_id,
            "origin_code": "NDLS",
            "destination_code": "CNB",
            "passengers": [{"name": "Alice", "age": 28, "gender": "F"}],
            "simulate_payment_fail": True,
        },
    )
    assert failed_pay.status_code == 402

    # Alice books 2 seats
    book = client.post(
        "/bookings",
        headers=p1_headers,
        json={
            "journey_id": journey_id,
            "origin_code": "NDLS",
            "destination_code": "CNB",
            "passengers": [
                {"name": "Alice", "age": 28, "gender": "F"},
                {"name": "Charlie", "age": 30, "gender": "M"},
            ],
        },
    )
    assert book.status_code == 201, book.text
    booking_data = book.json()
    pnr = booking_data["pnr"]
    assert pnr.startswith("RC")
    assert booking_data["status"] == "CONFIRMED"
    assert booking_data["payment_status"] == "PAID"
    assert booking_data["total_fare"] == 1700.0
    assert [p["seat_number"] for p in booking_data["passengers"]] == [1, 2]

    # Seat availability updated to 1
    search2 = client.get(
        "/trains/search",
        params={"origin": "NDLS", "destination": "CNB", "journey_date": jdate},
    )
    assert search2.json()["trains"][0]["available_seats"] == 1

    # Bob tries to book 2 seats when only 1 remains -> 409 Conflict
    overbook = client.post(
        "/bookings",
        headers=p2_headers,
        json={
            "journey_id": journey_id,
            "origin_code": "NDLS",
            "destination_code": "CNB",
            "passengers": [
                {"name": "Bob", "age": 31, "gender": "M"},
                {"name": "Dan", "age": 32, "gender": "M"},
            ],
        },
    )
    assert overbook.status_code == 409

    # Bob cannot view or cancel Alice's PNR -> 403 Forbidden
    assert client.get(f"/bookings/{pnr}", headers=p2_headers).status_code == 403
    assert client.post(f"/bookings/{pnr}/cancel", headers=p2_headers).status_code == 403
    assert client.get("/bookings", headers=p2_headers).json() == []

    # Alice views her own booking history
    history = client.get("/bookings", headers=p1_headers)
    assert history.status_code == 200
    assert len(history.json()) == 1
    assert history.json()[0]["pnr"] == pnr

    # Alice cancels ticket -> seats released (1 -> 3)
    cancel = client.post(f"/bookings/{pnr}/cancel", headers=p1_headers)
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "CANCELLED"
    assert cancel.json()["payment_status"] == "REFUNDED"

    # Repeated cancellation must fail (409) and NOT double-release seats
    cancel_again = client.post(f"/bookings/{pnr}/cancel", headers=p1_headers)
    assert cancel_again.status_code == 409

    search3 = client.get(
        "/trains/search",
        params={"origin": "NDLS", "destination": "CNB", "journey_date": jdate},
    )
    assert search3.json()["trains"][0]["available_seats"] == 3

    # Released seats (1 and 2) can now be booked again
    rebook = client.post(
        "/bookings",
        headers=p2_headers,
        json={
            "journey_id": journey_id,
            "origin_code": "NDLS",
            "destination_code": "CNB",
            "passengers": [{"name": "Bob", "age": 31, "gender": "M"}],
            "preferred_seats": [1],
        },
    )
    assert rebook.status_code == 201
    assert rebook.json()["passengers"][0]["seat_number"] == 1


def test_concurrent_booking_for_last_available_seat(
    client: TestClient, admin_headers: dict[str, str], test_db
) -> None:
    """
    Simulate 8 passengers simultaneously attempting to book the single remaining seat.
    Exactly 1 must succeed (201) and 7 must fail (409), leaving available_seats == 0.
    """
    journey_id, _ = _create_ndls_cnb_journey(client, admin_headers, total_seats=1, fare=500.0)

    user_tokens = [
        register_and_login(
            client,
            email=f"racer{i}@example.com",
            full_name=f"Racer {i}",
        )[0]
        for i in range(8)
    ]

    barrier = threading.Barrier(len(user_tokens))

    def _attempt_book(idx: int) -> int:
        with TestClient(app) as local_client:
            barrier.wait()
            resp = local_client.post(
                "/bookings",
                headers=user_tokens[idx],
                json={
                    "journey_id": journey_id,
                    "origin_code": "NDLS",
                    "destination_code": "CNB",
                    "passengers": [{"name": f"Racer {idx}", "age": 25, "gender": "M"}],
                },
            )
            return resp.status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = list(pool.map(_attempt_book, range(8)))

    assert statuses.count(201) == 1, f"Expected exactly 1 success, got {statuses}"
    assert statuses.count(409) == 7, f"Expected 7 conflicts, got {statuses}"

    with Session(test_db) as session:
        journey = session.get(TrainJourney, journey_id)
        assert journey is not None
        assert journey.available_seats == 0
        active_allocs = session.exec(
            select(SeatAllocation).where(
                SeatAllocation.journey_id == journey_id,
                SeatAllocation.status == "BOOKED",
            )
        ).all()
        assert len(active_allocs) == 1


def test_concurrent_cancellation_releases_seat_only_once(
    client: TestClient, admin_headers: dict[str, str], test_db
) -> None:
    """
    Simulate 5 concurrent cancellation calls for the same PNR.
    Exactly 1 must succeed (200) and 4 must fail (409), restoring seats only once.
    """
    journey_id, _ = _create_ndls_cnb_journey(client, admin_headers, total_seats=4, fare=600.0)
    headers, _ = register_and_login(client, email="canceler@example.com")

    book_resp = client.post(
        "/bookings",
        headers=headers,
        json={
            "journey_id": journey_id,
            "origin_code": "NDLS",
            "destination_code": "CNB",
            "passengers": [
                {"name": "User One", "age": 29, "gender": "M"},
                {"name": "User Two", "age": 27, "gender": "F"},
            ],
        },
    )
    assert book_resp.status_code == 201
    pnr = book_resp.json()["pnr"]

    barrier = threading.Barrier(5)

    def _attempt_cancel(_idx: int) -> int:
        with TestClient(app) as local_client:
            barrier.wait()
            resp = local_client.post(f"/bookings/{pnr}/cancel", headers=headers)
            return resp.status_code

    with ThreadPoolExecutor(max_workers=5) as pool:
        statuses = list(pool.map(_attempt_cancel, range(5)))

    assert statuses.count(200) == 1, f"Expected 1 cancel success, got {statuses}"
    assert statuses.count(409) == 4, f"Expected 4 cancel conflicts, got {statuses}"

    with Session(test_db) as session:
        journey = session.get(TrainJourney, journey_id)
        assert journey is not None
        assert journey.available_seats == 4
