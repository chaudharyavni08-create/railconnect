"""Idempotent CLI seeder for fictional railway stations, trains, routes, and journeys."""

from datetime import date, time, timedelta

from sqlmodel import Session, select

from app.database import engine, init_db
from app.models import Station, Train, TrainJourney, TrainRouteStop
from app.schemas import RouteStopInput
from app.services import replace_train_stops

FICTIONAL_STATIONS = [
    {"code": "NDLS", "name": "New Delhi", "city": "New Delhi", "state": "Delhi"},
    {"code": "CNB", "name": "Kanpur Central", "city": "Kanpur", "state": "Uttar Pradesh"},
    {"code": "LKO", "name": "Lucknow NR", "city": "Lucknow", "state": "Uttar Pradesh"},
    {"code": "PRYJ", "name": "Prayagraj Jn", "city": "Prayagraj", "state": "Uttar Pradesh"},
]

FICTIONAL_TRAINS = [
    {
        "train_number": "12004",
        "name": "New Delhi - Lucknow Swarna Shatabdi",
        "total_seats": 60,
        "base_fare": 950.0,
        "stops": [
            RouteStopInput(
                station_code="NDLS",
                stop_order=1,
                departure_time=time(6, 10),
                distance_km=0,
                fare_from_origin=0.0,
            ),
            RouteStopInput(
                station_code="CNB",
                stop_order=2,
                arrival_time=time(10, 40),
                departure_time=time(10, 45),
                distance_km=440,
                fare_from_origin=950.0,
            ),
            RouteStopInput(
                station_code="LKO",
                stop_order=3,
                arrival_time=time(12, 15),
                distance_km=512,
                fare_from_origin=1150.0,
            ),
        ],
    },
    {
        "train_number": "12418",
        "name": "Prayagraj Express",
        "total_seats": 80,
        "base_fare": 820.0,
        "stops": [
            RouteStopInput(
                station_code="NDLS",
                stop_order=1,
                departure_time=time(22, 10),
                day_offset=0,
                distance_km=0,
                fare_from_origin=0.0,
            ),
            RouteStopInput(
                station_code="CNB",
                stop_order=2,
                arrival_time=time(4, 15),
                departure_time=time(4, 20),
                day_offset=1,
                distance_km=440,
                fare_from_origin=820.0,
            ),
            RouteStopInput(
                station_code="PRYJ",
                stop_order=3,
                arrival_time=time(7, 0),
                day_offset=1,
                distance_km=634,
                fare_from_origin=1080.0,
            ),
        ],
    },
]


def seed_fictional_data(days_ahead: int = 7) -> None:
    """Populate fictional stations, trains, route stops, and upcoming journeys."""
    init_db()
    with Session(engine) as session:
        for st_data in FICTIONAL_STATIONS:
            existing = session.exec(
                select(Station).where(Station.code == st_data["code"])
            ).first()
            if existing is None:
                session.add(Station(**st_data))
        session.commit()

        today = date.today()
        journey_dates = [today + timedelta(days=offset) for offset in range(1, days_ahead + 1)]

        for t_data in FICTIONAL_TRAINS:
            train = session.exec(
                select(Train).where(Train.train_number == t_data["train_number"])
            ).first()
            if train is None:
                train = Train(
                    train_number=t_data["train_number"],
                    name=t_data["name"],
                    total_seats=t_data["total_seats"],
                    base_fare=t_data["base_fare"],
                    is_active=True,
                )
                session.add(train)
                session.flush()

            has_stops = session.exec(
                select(TrainRouteStop.id).where(TrainRouteStop.train_id == train.id)
            ).first()
            if has_stops is None:
                replace_train_stops(session, train, t_data["stops"])

            for jdate in journey_dates:
                exists_j = session.exec(
                    select(TrainJourney.id).where(
                        TrainJourney.train_id == train.id,
                        TrainJourney.journey_date == jdate,
                    )
                ).first()
                if exists_j is None:
                    session.add(
                        TrainJourney(
                            train_id=train.id,  # type: ignore[arg-type]
                            journey_date=jdate,
                            total_seats=train.total_seats,
                            available_seats=train.total_seats,
                        )
                    )

        session.commit()
        print("Fictional railway sample data seeded successfully.")


if __name__ == "__main__":
    seed_fictional_data()
