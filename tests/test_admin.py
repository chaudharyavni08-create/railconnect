from datetime import date, timedelta

from fastapi.testclient import TestClient

from tests.conftest import register_and_login


def test_passenger_cannot_access_admin_endpoints(client: TestClient) -> None:
    passenger_headers, _ = register_and_login(client)

    res1 = client.post(
        "/admin/stations",
        headers=passenger_headers,
        json={"code": "NDLS", "name": "New Delhi", "city": "New Delhi", "state": "Delhi"},
    )
    assert res1.status_code == 403

    res2 = client.get("/admin/trains", headers=passenger_headers)
    assert res2.status_code == 403


def test_admin_manage_stations_trains_routes_and_journeys(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    # Create stations
    for st in [
        {"code": "NDLS", "name": "New Delhi", "city": "New Delhi", "state": "Delhi"},
        {"code": "CNB", "name": "Kanpur Central", "city": "Kanpur", "state": "Uttar Pradesh"},
        {"code": "LKO", "name": "Lucknow NR", "city": "Lucknow", "state": "Uttar Pradesh"},
    ]:
        r = client.post("/admin/stations", headers=admin_headers, json=st)
        assert r.status_code == 201, r.text

    # Duplicate station rejected
    dup_st = client.post(
        "/admin/stations",
        headers=admin_headers,
        json={"code": "NDLS", "name": "New Delhi", "city": "New Delhi", "state": "Delhi"},
    )
    assert dup_st.status_code == 409

    jdate = (date.today() + timedelta(days=5)).isoformat()
    create_train = client.post(
        "/admin/trains",
        headers=admin_headers,
        json={
            "train_number": "12004",
            "name": "Lucknow Swarna Shatabdi",
            "total_seats": 100,
            "base_fare": 950.0,
            "stops": [
                {
                    "station_code": "NDLS",
                    "stop_order": 1,
                    "departure_time": "06:10:00",
                    "distance_km": 0,
                    "fare_from_origin": 0.0,
                },
                {
                    "station_code": "CNB",
                    "stop_order": 2,
                    "arrival_time": "11:20:00",
                    "departure_time": "11:25:00",
                    "distance_km": 440,
                    "fare_from_origin": 950.0,
                },
                {
                    "station_code": "LKO",
                    "stop_order": 3,
                    "arrival_time": "12:50:00",
                    "distance_km": 512,
                    "fare_from_origin": 1150.0,
                },
            ],
            "journey_dates": [jdate],
        },
    )
    assert create_train.status_code == 201, create_train.text
    train = create_train.json()
    train_id = train["id"]
    assert len(train["stops"]) == 3

    # Update train details
    upd = client.patch(
        f"/admin/trains/{train_id}",
        headers=admin_headers,
        json={"name": "Swarna Shatabdi Express", "base_fare": 990.0},
    )
    assert upd.status_code == 200
    assert upd.json()["name"] == "Swarna Shatabdi Express"

    # Update journey seat count and fare override
    journeys = client.get(f"/admin/trains/{train_id}/journeys", headers=admin_headers).json()
    assert len(journeys) == 1
    journey_id = journeys[0]["id"]

    j_upd = client.patch(
        f"/admin/journeys/{journey_id}",
        headers=admin_headers,
        json={"available_seats": 80, "fare_override": 1200.0},
    )
    assert j_upd.status_code == 200
    assert j_upd.json()["available_seats"] == 80
    assert j_upd.json()["fare_override"] == 1200.0

    # Invalid stops (arrival before previous departure) rejected
    bad_stops = client.put(
        f"/admin/trains/{train_id}/stops",
        headers=admin_headers,
        json={
            "stops": [
                {
                    "station_code": "NDLS",
                    "stop_order": 1,
                    "departure_time": "10:00:00",
                    "distance_km": 0,
                    "fare_from_origin": 0,
                },
                {
                    "station_code": "CNB",
                    "stop_order": 2,
                    "arrival_time": "08:00:00",
                    "distance_km": 440,
                    "fare_from_origin": 900,
                },
            ]
        },
    )
    assert bad_stops.status_code == 400

    # Deactivate train
    deact = client.post(f"/admin/trains/{train_id}/deactivate", headers=admin_headers)
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False
