from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlmodel import Session, select

from app.database import get_session
from app.models import Station, Train, TrainJourney, TrainRouteStop
from app.schemas import (
    StationPublic,
    TrainPublic,
    TrainSearchResponse,
    TrainSearchResult,
)
from app.services import (
    build_train_public,
    compute_duration_minutes,
    compute_segment_fare,
    resolve_station,
)

router = APIRouter(tags=["Trains & Search"])


@router.get("/stations", response_model=list[StationPublic])
def list_stations(session: Session = Depends(get_session)) -> list[Station]:
    """List all available railway stations."""
    return list(session.exec(select(Station).order_by(Station.code)).all())


@router.get("/trains/search", response_model=TrainSearchResponse)
def search_trains(
    origin: str = Query(..., min_length=2, description="Origin station code or name (e.g. NDLS)"),
    destination: str = Query(
        ..., min_length=2, description="Destination station code or name (e.g. CNB)"
    ),
    journey_date: date = Query(..., description="Journey date (YYYY-MM-DD)"),
    session: Session = Depends(get_session),
) -> TrainSearchResponse:
    """Search active trains running from origin to destination on a given journey date."""
    origin_station = resolve_station(session, origin, label="Origin station")
    dest_station = resolve_station(session, destination, label="Destination station")

    if origin_station.id == dest_station.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Origin and destination stations cannot be the same.",
        )

    if journey_date < date.today():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Journey date cannot be in the past.",
        )

    journeys = session.exec(
        select(TrainJourney, Train)
        .join(Train, TrainJourney.train_id == Train.id)
        .where(
            Train.is_active == True,  # noqa: E712
            TrainJourney.journey_date == journey_date,
            TrainJourney.is_cancelled == False,  # noqa: E712
        )
    ).all()

    results: list[TrainSearchResult] = []
    for journey, train in journeys:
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

        if origin_stop is None or dest_stop is None:
            continue
        if origin_stop.stop_order >= dest_stop.stop_order:
            continue

        fare_per_seat = compute_segment_fare(session, train, journey, origin_stop, dest_stop)
        duration_minutes = compute_duration_minutes(origin_stop, dest_stop)

        results.append(
            TrainSearchResult(
                journey_id=journey.id,  # type: ignore[arg-type]
                train_id=train.id,  # type: ignore[arg-type]
                train_number=train.train_number,
                train_name=train.name,
                journey_date=journey.journey_date,
                origin_code=origin_station.code,
                origin_name=origin_station.name,
                departure_time=origin_stop.departure_time,
                destination_code=dest_station.code,
                destination_name=dest_station.name,
                arrival_time=dest_stop.arrival_time,
                arrival_day_offset=dest_stop.day_offset - origin_stop.day_offset,
                duration_minutes=duration_minutes,
                distance_km=dest_stop.distance_km - origin_stop.distance_km,
                fare_per_seat=fare_per_seat,
                total_seats=journey.total_seats,
                available_seats=journey.available_seats,
            )
        )

    results.sort(key=lambda r: (r.departure_time is None, r.departure_time, r.train_number))

    message = (
        f"Found {len(results)} matching train(s)."
        if results
        else "No trains found for this route on the selected date."
    )

    return TrainSearchResponse(
        origin=StationPublic.model_validate(origin_station),
        destination=StationPublic.model_validate(dest_station),
        journey_date=journey_date,
        count=len(results),
        trains=results,
        message=message,
    )


@router.get("/trains/{train_number}", response_model=TrainPublic)
def get_train_details(
    train_number: str,
    session: Session = Depends(get_session),
) -> TrainPublic:
    """Retrieve details and route stops for an active train by train number."""
    code = train_number.strip().upper()
    train = session.exec(
        select(Train).where(Train.train_number == code, Train.is_active == True)  # noqa: E712
    ).first()
    if train is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Active train '{code}' not found.",
        )
    return build_train_public(session, train)
