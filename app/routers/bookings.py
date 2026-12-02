import secrets
import string
import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import update
from sqlmodel import Session, select

from app.database import get_session, immediate_write_session
from app.dependencies import get_current_user
from app.models import (
    Booking,
    BookingPassenger,
    SeatAllocation,
    Train,
    TrainJourney,
    TrainRouteStop,
    User,
    utcnow,
)
from app.schemas import BookingCreate, BookingPublic
from app.services import build_booking_public, compute_segment_fare, resolve_station

router = APIRouter(prefix="/bookings", tags=["Bookings"])

_PNR_CHARS = string.ascii_uppercase + string.digits


def _generate_unique_pnr(session: Session) -> str:
    """Generate a unique 10-character alphanumeric PNR prefixed with 'RC'."""
    for _ in range(10):
        candidate = "RC" + "".join(secrets.choice(_PNR_CHARS) for _ in range(8))
        exists = session.exec(select(Booking.id).where(Booking.pnr == candidate)).first()
        if exists is None:
            return candidate
    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Could not generate a unique PNR. Please retry.",
    )


@router.post("", response_model=BookingPublic, status_code=status.HTTP_201_CREATED)
def create_booking(
    payload: BookingCreate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> BookingPublic:
    """
    Book one or more tickets for a scheduled journey inside an atomic database transaction.
    Prevents double booking and overbooking under concurrent requests.
    """
    if payload.simulate_payment_fail:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail="Simulated payment failed. No seats were reserved.",
        )

    num_seats = len(payload.passengers)

    with immediate_write_session(session):
        origin_station = resolve_station(session, payload.origin_code, label="Origin station")
        dest_station = resolve_station(
            session, payload.destination_code, label="Destination station"
        )

        journey = session.get(TrainJourney, payload.journey_id)
        if journey is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Journey {payload.journey_id} not found.",
            )

        train = session.get(Train, journey.train_id)
        if train is None or not train.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This train is inactive and cannot be booked.",
            )

        if journey.is_cancelled:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This scheduled journey has been cancelled.",
            )

        if journey.journey_date < date.today():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot book tickets for a past journey date.",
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

        if origin_stop is None or dest_stop is None or origin_stop.stop_order >= dest_stop.stop_order:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid route segment for this train.",
            )

        if payload.preferred_seats is not None and any(
            s > journey.total_seats for s in payload.preferred_seats
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Seat numbers must be between 1 and {journey.total_seats}.",
            )

        # Atomic conditional decrement prevents overbooking
        dec_result = session.exec(
            update(TrainJourney)
            .where(
                TrainJourney.id == journey.id,
                TrainJourney.available_seats >= num_seats,
                TrainJourney.is_cancelled == False,  # noqa: E712
            )
            .values(available_seats=TrainJourney.available_seats - num_seats)
        )
        if dec_result.rowcount != 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Not enough seats available for this journey.",
            )

        booked_seat_numbers = set(
            session.exec(
                select(SeatAllocation.seat_number).where(
                    SeatAllocation.journey_id == journey.id,
                    SeatAllocation.status == "BOOKED",
                )
            ).all()
        )

        if payload.preferred_seats is not None:
            conflicts = [s for s in payload.preferred_seats if s in booked_seat_numbers]
            if conflicts:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Requested seat(s) {conflicts} are already booked.",
                )
            assigned_seats = list(payload.preferred_seats)
        else:
            assigned_seats = [
                seat
                for seat in range(1, journey.total_seats + 1)
                if seat not in booked_seat_numbers
            ][:num_seats]
            if len(assigned_seats) < num_seats:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Unable to allocate contiguous seat inventory.",
                )

        fare_per_seat = compute_segment_fare(session, train, journey, origin_stop, dest_stop)
        total_fare = round(fare_per_seat * num_seats, 2)
        pnr = _generate_unique_pnr(session)

        booking = Booking(
            pnr=pnr,
            user_id=current_user.id,  # type: ignore[arg-type]
            journey_id=journey.id,  # type: ignore[arg-type]
            origin_station_id=origin_station.id,  # type: ignore[arg-type]
            destination_station_id=dest_station.id,  # type: ignore[arg-type]
            num_seats=num_seats,
            total_fare=total_fare,
            status="CONFIRMED",
            payment_status="PAID",
            payment_reference=f"PAY-{uuid.uuid4().hex[:10].upper()}",
        )
        session.add(booking)
        session.flush()

        for passenger_input, seat_num in zip(payload.passengers, assigned_seats):
            session.add(
                BookingPassenger(
                    booking_id=booking.id,  # type: ignore[arg-type]
                    name=passenger_input.name,
                    age=passenger_input.age,
                    gender=passenger_input.gender,
                    seat_number=seat_num,
                )
            )
            session.add(
                SeatAllocation(
                    journey_id=journey.id,  # type: ignore[arg-type]
                    booking_id=booking.id,  # type: ignore[arg-type]
                    seat_number=seat_num,
                    status="BOOKED",
                )
            )

        booking_id = booking.id

    created_booking = session.get(Booking, booking_id)
    assert created_booking is not None
    return build_booking_public(session, created_booking)


@router.get("", response_model=list[BookingPublic])
def list_my_bookings(
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[BookingPublic]:
    """View booking history for the currently authenticated user only."""
    bookings = session.exec(
        select(Booking)
        .where(Booking.user_id == current_user.id)
        .order_by(Booking.booked_at.desc(), Booking.id.desc())
    ).all()
    return [build_booking_public(session, b) for b in bookings]


@router.get("/{pnr}", response_model=BookingPublic)
def get_booking_by_pnr(
    pnr: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> BookingPublic:
    """View a specific booking by PNR (accessible only to the booking owner)."""
    normalized_pnr = pnr.strip().upper()
    booking = session.exec(select(Booking).where(Booking.pnr == normalized_pnr)).first()
    if booking is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Booking with PNR '{normalized_pnr}' not found.",
        )
    if booking.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view this booking.",
        )
    return build_booking_public(session, booking)


@router.post("/{pnr}/cancel", response_model=BookingPublic)
def cancel_booking(
    pnr: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> BookingPublic:
    """
    Cancel an eligible confirmed ticket inside an atomic transaction,
    releasing allocated seats and restoring journey seat availability once.
    """
    normalized_pnr = pnr.strip().upper()

    with immediate_write_session(session):
        booking = session.exec(select(Booking).where(Booking.pnr == normalized_pnr)).first()
        if booking is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Booking with PNR '{normalized_pnr}' not found.",
            )
        if booking.user_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to cancel this booking.",
            )

        journey = session.get(TrainJourney, booking.journey_id)
        if journey is not None and journey.journey_date < date.today():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot cancel a booking after the journey date has passed.",
            )

        now = utcnow()
        # Atomic status guard prevents repeated seat release under concurrent cancellation
        cancel_result = session.exec(
            update(Booking)
            .where(
                Booking.id == booking.id,
                Booking.user_id == current_user.id,
                Booking.status == "CONFIRMED",
            )
            .values(status="CANCELLED", payment_status="REFUNDED", cancelled_at=now)
        )
        if cancel_result.rowcount != 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Ticket is already cancelled and cannot be cancelled again.",
            )

        session.exec(
            update(SeatAllocation)
            .where(
                SeatAllocation.booking_id == booking.id,
                SeatAllocation.status == "BOOKED",
            )
            .values(status="RELEASED", released_at=now)
        )

        if journey is not None:
            session.refresh(journey)
            journey.available_seats = min(
                journey.total_seats,
                journey.available_seats + booking.num_seats,
            )
            session.add(journey)

        booking_id = booking.id

    session.expire_all()
    updated_booking = session.get(Booking, booking_id)
    assert updated_booking is not None
    return build_booking_public(session, updated_booking)
