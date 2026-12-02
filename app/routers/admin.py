from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlmodel import Session, select

from app.database import get_session
from app.dependencies import require_admin
from app.models import (
    Booking,
    Station,
    Train,
    TrainJourney,
    User,
    utcnow,
)
from app.schemas import (
    JourneyCreate,
    JourneyPublic,
    JourneyUpdate,
    RouteStopsReplace,
    StationCreate,
    StationPublic,
    TrainCreate,
    TrainPublic,
    TrainUpdate,
)
from app.services import (
    build_journey_public,
    build_train_public,
    replace_train_stops,
)

router = APIRouter(
    prefix="/admin",
    tags=["Admin Control"],
    dependencies=[Depends(require_admin)],
)


# ---------------------------------------------------------------------------
# Stations
# ---------------------------------------------------------------------------


@router.post("/stations", response_model=StationPublic, status_code=status.HTTP_201_CREATED)
def create_station(
    payload: StationCreate,
    session: Session = Depends(get_session),
) -> Station:
    """Add a new railway station (Admin only)."""
    existing = session.exec(select(Station).where(Station.code == payload.code)).first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Station with code '{payload.code}' already exists.",
        )

    station = Station(
        code=payload.code,
        name=payload.name,
        city=payload.city,
        state=payload.state,
    )
    session.add(station)
    session.commit()
    session.refresh(station)
    return station


@router.get("/stations", response_model=list[StationPublic])
def list_stations_admin(session: Session = Depends(get_session)) -> list[Station]:
    """List all stations (Admin view)."""
    return list(session.exec(select(Station).order_by(Station.code)).all())


# ---------------------------------------------------------------------------
# Trains & Routes
# ---------------------------------------------------------------------------


@router.post("/trains", response_model=TrainPublic, status_code=status.HTTP_201_CREATED)
def create_train(
    payload: TrainCreate,
    session: Session = Depends(get_session),
) -> TrainPublic:
    """
    Add a new train with capacity, fare, and optional route stops and journey dates (Admin only).
    """
    existing = session.exec(
        select(Train).where(Train.train_number == payload.train_number)
    ).first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Train '{payload.train_number}' already exists.",
        )

    train = Train(
        train_number=payload.train_number,
        name=payload.name,
        total_seats=payload.total_seats,
        base_fare=round(payload.base_fare, 2),
        is_active=True,
    )
    session.add(train)
    session.flush()

    if payload.stops is not None:
        replace_train_stops(session, train, payload.stops)

    if payload.journey_dates:
        today = date.today()
        for jdate in sorted(set(payload.journey_dates)):
            if jdate < today:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot schedule journey for past date {jdate}.",
                )
            session.add(
                TrainJourney(
                    train_id=train.id,  # type: ignore[arg-type]
                    journey_date=jdate,
                    total_seats=train.total_seats,
                    available_seats=train.total_seats,
                )
            )

    session.commit()
    session.refresh(train)
    return build_train_public(session, train)


@router.get("/trains", response_model=list[TrainPublic])
def list_trains_admin(session: Session = Depends(get_session)) -> list[TrainPublic]:
    """List all trains including inactive ones (Admin only)."""
    trains = session.exec(select(Train).order_by(Train.train_number)).all()
    return [build_train_public(session, t) for t in trains]


@router.patch("/trains/{train_id}", response_model=TrainPublic)
def update_train(
    train_id: int,
    payload: TrainUpdate,
    session: Session = Depends(get_session),
) -> TrainPublic:
    """Update train name, seat capacity, base fare, or active status (Admin only)."""
    train = session.get(Train, train_id)
    if train is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Train {train_id} not found.",
        )

    if payload.name is not None:
        train.name = payload.name
    if payload.total_seats is not None:
        train.total_seats = payload.total_seats
    if payload.base_fare is not None:
        train.base_fare = round(payload.base_fare, 2)
    if payload.is_active is not None:
        train.is_active = payload.is_active

    train.updated_at = utcnow()
    session.add(train)
    session.commit()
    session.refresh(train)
    return build_train_public(session, train)


@router.post("/trains/{train_id}/deactivate", response_model=TrainPublic)
def deactivate_train(
    train_id: int,
    session: Session = Depends(get_session),
) -> TrainPublic:
    """Deactivate a train so it no longer appears in search or accepts bookings (Admin only)."""
    train = session.get(Train, train_id)
    if train is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Train {train_id} not found.",
        )
    train.is_active = False
    train.updated_at = utcnow()
    session.add(train)
    session.commit()
    session.refresh(train)
    return build_train_public(session, train)


@router.put("/trains/{train_id}/stops", response_model=TrainPublic)
def set_train_stops(
    train_id: int,
    payload: RouteStopsReplace,
    session: Session = Depends(get_session),
) -> TrainPublic:
    """Set or replace a train's ordered route stops, timings, distances, and fares (Admin only)."""
    train = session.get(Train, train_id)
    if train is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Train {train_id} not found.",
        )

    replace_train_stops(session, train, payload.stops)
    train.updated_at = utcnow()
    session.add(train)
    session.commit()
    session.refresh(train)
    return build_train_public(session, train)


# ---------------------------------------------------------------------------
# Train Journeys (Date-specific Schedules, Seat Inventory & Fare Overrides)
# ---------------------------------------------------------------------------


@router.post(
    "/trains/{train_id}/journeys",
    response_model=list[JourneyPublic],
    status_code=status.HTTP_201_CREATED,
)
def schedule_train_journeys(
    train_id: int,
    payload: JourneyCreate,
    session: Session = Depends(get_session),
) -> list[JourneyPublic]:
    """Schedule a train to run on one or more dates with seat availability and optional fare override."""
    train = session.get(Train, train_id)
    if train is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Train {train_id} not found.",
        )
    if not train.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot schedule journeys for an inactive train.",
        )

    total_seats = payload.total_seats if payload.total_seats is not None else train.total_seats
    available_seats = (
        payload.available_seats if payload.available_seats is not None else total_seats
    )
    if available_seats > total_seats:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="available_seats cannot exceed total_seats.",
        )

    today = date.today()
    unique_dates = sorted(set(payload.journey_dates))
    created_journeys: list[TrainJourney] = []

    for jdate in unique_dates:
        if jdate < today:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot schedule journey for past date {jdate}.",
            )
        existing = session.exec(
            select(TrainJourney).where(
                TrainJourney.train_id == train.id,
                TrainJourney.journey_date == jdate,
            )
        ).first()
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Journey already scheduled for train {train.train_number} on {jdate}.",
            )

        journey = TrainJourney(
            train_id=train.id,  # type: ignore[arg-type]
            journey_date=jdate,
            total_seats=total_seats,
            available_seats=available_seats,
            fare_override=(
                round(payload.fare_override, 2) if payload.fare_override is not None else None
            ),
        )
        session.add(journey)
        created_journeys.append(journey)

    session.commit()
    for j in created_journeys:
        session.refresh(j)
    return [build_journey_public(j, train) for j in created_journeys]


@router.get("/trains/{train_id}/journeys", response_model=list[JourneyPublic])
def list_train_journeys(
    train_id: int,
    session: Session = Depends(get_session),
) -> list[JourneyPublic]:
    """List all scheduled journeys for a train (Admin only)."""
    train = session.get(Train, train_id)
    if train is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Train {train_id} not found.",
        )
    journeys = session.exec(
        select(TrainJourney)
        .where(TrainJourney.train_id == train_id)
        .order_by(TrainJourney.journey_date)
    ).all()
    return [build_journey_public(j, train) for j in journeys]


@router.patch("/journeys/{journey_id}", response_model=JourneyPublic)
def update_journey(
    journey_id: int,
    payload: JourneyUpdate,
    session: Session = Depends(get_session),
) -> JourneyPublic:
    """
    Update seat availability, total seats, fare override, or cancellation status for a journey.
    Guards against setting seat capacity below already-confirmed bookings.
    """
    journey = session.get(TrainJourney, journey_id)
    if journey is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Journey {journey_id} not found.",
        )
    train = session.get(Train, journey.train_id)
    if train is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Associated train not found.")

    booked_seats = session.exec(
        select(func.coalesce(func.sum(Booking.num_seats), 0)).where(
            Booking.journey_id == journey_id,
            Booking.status == "CONFIRMED",
        )
    ).one()

    new_total = payload.total_seats if payload.total_seats is not None else journey.total_seats
    if new_total < booked_seats:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Cannot reduce total_seats to {new_total}; "
                f"{booked_seats} seats are already confirmed."
            ),
        )

    if payload.available_seats is not None:
        new_available = payload.available_seats
    elif payload.total_seats is not None:
        new_available = new_total - booked_seats
    else:
        new_available = journey.available_seats

    if new_available > new_total - booked_seats:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"available_seats ({new_available}) cannot exceed "
                f"unbooked capacity ({new_total - booked_seats})."
            ),
        )

    journey.total_seats = new_total
    journey.available_seats = new_available
    if payload.fare_override is not None:
        journey.fare_override = round(payload.fare_override, 2)
    if payload.is_cancelled is not None:
        journey.is_cancelled = payload.is_cancelled

    session.add(journey)
    session.commit()
    session.refresh(journey)
    return build_journey_public(journey, train)
