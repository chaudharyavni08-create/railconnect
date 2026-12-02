from datetime import datetime, time
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import delete
from sqlmodel import Session, select

from app.models import (
    Booking,
    BookingPassenger,
    Station,
    Train,
    TrainJourney,
    TrainRouteStop,
)
from app.schemas import (
    BookingPassengerPublic,
    BookingPublic,
    JourneyPublic,
    RouteStopInput,
    RouteStopPublic,
    TrainPublic,
)


def resolve_station(session: Session, identifier: str, label: str = "Station") -> Station:
    """Resolve a station by exact code (case-insensitive) or exact name (case-insensitive)."""
    cleaned = " ".join(identifier.strip().split())
    code_candidate = cleaned.upper()

    station = session.exec(select(Station).where(Station.code == code_candidate)).first()
    if station is not None:
        return station

    # Fallback: case-insensitive name match
    all_stations = session.exec(select(Station)).all()
    lowered = cleaned.lower()
    for st in all_stations:
        if st.name.lower() == lowered:
            return st

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"{label} '{identifier}' not found.",
    )


def _minutes_since_start(day_offset: int, t: time) -> int:
    return day_offset * 1440 + t.hour * 60 + t.minute


def replace_train_stops(
    session: Session,
    train: Train,
    stops_input: list[RouteStopInput],
) -> list[TrainRouteStop]:
    """Validate and replace the ordered route stops for a train."""
    if len(stops_input) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A train route must have at least 2 stops (origin and destination).",
        )

    ordered = sorted(stops_input, key=lambda s: s.stop_order)
    orders = [s.stop_order for s in ordered]
    if len(set(orders)) != len(orders):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Duplicate stop_order values are not allowed.",
        )

    seen_codes: set[str] = set()
    station_map: dict[str, Station] = {}
    for stop in ordered:
        if stop.station_code in seen_codes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Station '{stop.station_code}' appears more than once in the route.",
            )
        seen_codes.add(stop.station_code)
        station_map[stop.station_code] = resolve_station(
            session, stop.station_code, label="Station"
        )

    for idx, stop in enumerate(ordered):
        if idx == 0 and stop.departure_time is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Origin stop must specify a departure_time.",
            )
        if idx == len(ordered) - 1 and stop.arrival_time is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Destination stop must specify an arrival_time.",
            )
        if stop.arrival_time is not None and stop.departure_time is not None:
            if stop.departure_time < stop.arrival_time:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"At stop {stop.station_code}, departure_time cannot be earlier than arrival_time.",
                )

        if idx > 0:
            prev = ordered[idx - 1]
            if stop.day_offset < prev.day_offset:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="day_offset must be non-decreasing along the route.",
                )
            if stop.distance_km < prev.distance_km:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="distance_km must be non-decreasing along the route.",
                )
            if stop.fare_from_origin < prev.fare_from_origin:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="fare_from_origin must be non-decreasing along the route.",
                )
            if prev.departure_time is not None and stop.arrival_time is not None:
                prev_dep = _minutes_since_start(prev.day_offset, prev.departure_time)
                curr_arr = _minutes_since_start(stop.day_offset, stop.arrival_time)
                if curr_arr <= prev_dep:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            f"Arrival at {stop.station_code} must be after departure from "
                            f"{prev.station_code}."
                        ),
                    )

    # Delete existing stops and insert new ordered stops
    session.exec(delete(TrainRouteStop).where(TrainRouteStop.train_id == train.id))
    session.flush()

    created: list[TrainRouteStop] = []
    for idx, stop in enumerate(ordered, start=1):
        station = station_map[stop.station_code]
        row = TrainRouteStop(
            train_id=train.id,  # type: ignore[arg-type]
            station_id=station.id,  # type: ignore[arg-type]
            stop_order=idx,
            arrival_time=stop.arrival_time,
            departure_time=stop.departure_time,
            day_offset=stop.day_offset,
            distance_km=stop.distance_km,
            fare_from_origin=round(stop.fare_from_origin, 2),
        )
        session.add(row)
        created.append(row)

    session.flush()
    return created


def build_train_public(session: Session, train: Train) -> TrainPublic:
    """Serialize a Train along with its ordered route stops."""
    rows = session.exec(
        select(TrainRouteStop, Station)
        .join(Station, TrainRouteStop.station_id == Station.id)
        .where(TrainRouteStop.train_id == train.id)
        .order_by(TrainRouteStop.stop_order)
    ).all()

    stops = [
        RouteStopPublic(
            id=stop.id,  # type: ignore[arg-type]
            station_id=station.id,  # type: ignore[arg-type]
            station_code=station.code,
            station_name=station.name,
            stop_order=stop.stop_order,
            arrival_time=stop.arrival_time,
            departure_time=stop.departure_time,
            day_offset=stop.day_offset,
            distance_km=stop.distance_km,
            fare_from_origin=stop.fare_from_origin,
        )
        for stop, station in rows
    ]

    return TrainPublic(
        id=train.id,  # type: ignore[arg-type]
        train_number=train.train_number,
        name=train.name,
        total_seats=train.total_seats,
        base_fare=train.base_fare,
        is_active=train.is_active,
        created_at=train.created_at,
        updated_at=train.updated_at,
        stops=stops,
    )


def build_journey_public(journey: TrainJourney, train: Train) -> JourneyPublic:
    return JourneyPublic(
        id=journey.id,  # type: ignore[arg-type]
        train_id=train.id,  # type: ignore[arg-type]
        train_number=train.train_number,
        train_name=train.name,
        journey_date=journey.journey_date,
        total_seats=journey.total_seats,
        available_seats=journey.available_seats,
        fare_override=journey.fare_override,
        is_cancelled=journey.is_cancelled,
    )


def compute_segment_fare(
    session: Session,
    train: Train,
    journey: TrainJourney,
    origin_stop: TrainRouteStop,
    dest_stop: TrainRouteStop,
) -> float:
    """Calculate per-seat fare for a route segment, honoring journey fare overrides."""
    raw_segment_fare = dest_stop.fare_from_origin - origin_stop.fare_from_origin
    if journey.fare_override is not None:
        all_stops = session.exec(
            select(TrainRouteStop)
            .where(TrainRouteStop.train_id == train.id)
            .order_by(TrainRouteStop.stop_order)
        ).all()
        if all_stops:
            total_route_fare = all_stops[-1].fare_from_origin - all_stops[0].fare_from_origin
            if total_route_fare > 0 and raw_segment_fare > 0:
                return round(journey.fare_override * (raw_segment_fare / total_route_fare), 2)
        return round(journey.fare_override, 2)

    if raw_segment_fare > 0:
        return round(raw_segment_fare, 2)
    return round(train.base_fare, 2)


def compute_duration_minutes(
    origin_stop: TrainRouteStop,
    dest_stop: TrainRouteStop,
) -> Optional[int]:
    """Compute travel duration in minutes between origin departure and destination arrival."""
    if origin_stop.departure_time is None or dest_stop.arrival_time is None:
        return None
    dep = _minutes_since_start(origin_stop.day_offset, origin_stop.departure_time)
    arr = _minutes_since_start(dest_stop.day_offset, dest_stop.arrival_time)
    return arr - dep if arr >= dep else None


def build_booking_public(session: Session, booking: Booking) -> BookingPublic:
    """Serialize a Booking with train, station, timing, and passenger details."""
    journey = session.get(TrainJourney, booking.journey_id)
    train = session.get(Train, journey.train_id) if journey else None
    origin_station = session.get(Station, booking.origin_station_id)
    dest_station = session.get(Station, booking.destination_station_id)

    if not journey or not train or not origin_station or not dest_station:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Booking references missing journey or station records.",
        )

    origin_stop = session.exec(
        select(TrainRouteStop).where(
            TrainRouteStop.train_id == train.id,
            TrainRouteStop.station_id == origin_station.id,
        )
    ).first()
    dest_stop = session.exec(
        select(TrainRouteStop).where(
            TrainRouteStop.train_id == train.id,
            TrainRouteStop.station_id == dest_station.id,
        )
    ).first()

    passengers = session.exec(
        select(BookingPassenger)
        .where(BookingPassenger.booking_id == booking.id)
        .order_by(BookingPassenger.seat_number)
    ).all()

    arrival_offset = 0
    if origin_stop and dest_stop:
        arrival_offset = dest_stop.day_offset - origin_stop.day_offset

    return BookingPublic(
        id=booking.id,  # type: ignore[arg-type]
        pnr=booking.pnr,
        journey_id=journey.id,  # type: ignore[arg-type]
        train_number=train.train_number,
        train_name=train.name,
        journey_date=journey.journey_date,
        origin_code=origin_station.code,
        origin_name=origin_station.name,
        departure_time=origin_stop.departure_time if origin_stop else None,
        destination_code=dest_station.code,
        destination_name=dest_station.name,
        arrival_time=dest_stop.arrival_time if dest_stop else None,
        arrival_day_offset=arrival_offset,
        num_seats=booking.num_seats,
        total_fare=booking.total_fare,
        status=booking.status,
        payment_status=booking.payment_status,
        payment_reference=booking.payment_reference,
        booked_at=booking.booked_at,
        cancelled_at=booking.cancelled_at,
        passengers=[BookingPassengerPublic.model_validate(p) for p in passengers],
    )
