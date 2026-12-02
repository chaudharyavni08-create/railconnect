from datetime import date, timedelta

from fastapi.testclient import TestClient


def _setup_ndls_cnb_lko_train(client: TestClient, admin_headers: dict[str, str], jdate: str) -> int:
    for st in [
        {"code": "NDLS", "name": "New Delhi", "city": "New Delhi", "state": "Delhi"},
        {"code": "CNB", "name": "Kanpur Central", "city": "Kanpur", "state": "Uttar Pradesh"},
        {"code": "LKO", "name": "Lucknow NR", "city": "Lucknow", "state": "Uttar Pradesh"},
    ]:
        client.post("/admin/stations", headers=admin_headers, json=st)

    resp = client.post(
        "/admin/trains",
        headers=admin_headers,
        json={
            "train_number": "12004",
            "name": "Shatabdi Express",
            "total_seats": 50,
            "base_fare": 900.0,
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
                    "departure_time": "10:35:00",
                    "distance_km": 440,
                    "fare_from_origin": 900.0,
                },
                {
                    "station_code": "LKO",
                    "stop_order": 3,
                    "arrival_time": "12:00:00",
                    "distance_km": 512,
                    "fare_from_origin": 1100.0,
                },
            ],
            "journey_dates": [jdate],
        },
    )
    assert resp.status_code == 201
    return resp.json()["id"]


def test_search_matching_route_and_edge_cases(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    jdate = (date.today() + timedelta(days=3)).isoformat()
    other_date = (date.today() + timedelta(days=10)).isoformat()
    train_id = _setup_ndls_cnb_lko_train(client, admin_headers, jdate)

    # Matching search using codes
    res = client.get(
        "/trains/search",
        params={"origin": "NDLS", "destination": "CNB", "journey_date": jdate},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["count"] == 1
    train_info = data["trains"][0]
    assert train_info["train_number"] == "12004"
    assert train_info["fare_per_seat"] == 900.0
    assert train_info["available_seats"] == 50
    assert train_info["duration_minutes"] == 270
    assert train_info["distance_km"] == 440

    # Matching search using station names
    res_name = client.get(
        "/trains/search",
        params={"origin": "New Delhi", "destination": "Kanpur Central", "journey_date": jdate},
    )
    assert res_name.status_code == 200
    assert res_name.json()["count"] == 1

    # Reverse direction (CNB -> NDLS) must NOT match
    rev = client.get(
        "/trains/search",
        params={"origin": "CNB", "destination": "NDLS", "journey_date": jdate},
    )
    assert rev.status_code == 200
    assert rev.json()["count"] == 0

    # Date with no scheduled journey returns 0 trains
    no_date = client.get(
        "/trains/search",
        params={"origin": "NDLS", "destination": "CNB", "journey_date": other_date},
    )
    assert no_date.status_code == 200
    assert no_date.json()["count"] == 0

    # Invalid station -> 404
    bad_station = client.get(
        "/trains/search",
        params={"origin": "INVALID", "destination": "CNB", "journey_date": jdate},
    )
    assert bad_station.status_code == 404

    # Same origin and destination -> 400
    same_station = client.get(
        "/trains/search",
        params={"origin": "NDLS", "destination": "NDLS", "journey_date": jdate},
    )
    assert same_station.status_code == 400

    # Past date -> 400
    past_date = (date.today() - timedelta(days=1)).isoformat()
    past_res = client.get(
        "/trains/search",
        params={"origin": "NDLS", "destination": "CNB", "journey_date": past_date},
    )
    assert past_res.status_code == 400

    # Deactivated train hidden from search
    client.post(f"/admin/trains/{train_id}/deactivate", headers=admin_headers)
    after_deact = client.get(
        "/trains/search",
        params={"origin": "NDLS", "destination": "CNB", "journey_date": jdate},
    )
    assert after_deact.status_code == 200
    assert after_deact.json()["count"] == 0
