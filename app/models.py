from datetime import date, datetime, time, timezone
from typing import Optional

from sqlalchemy import Index, UniqueConstraint, text
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    """Return timezone-aware UTC datetime for consistent storage & comparison."""
    return datetime.now(timezone.utc)


class User(SQLModel, table=True):
    __tablename__ = "users"

    id: Optional[int] = Field(default=None, primary_key=True)
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(index=True, unique=True, max_length=255)
    hashed_password: str = Field(max_length=255)
    role: str = Field(default="passenger", max_length=20)
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utcnow)


class RevokedToken(SQLModel, table=True):
    __tablename__ = "revoked_tokens"

    id: Optional[int] = Field(default=None, primary_key=True)
    jti: str = Field(index=True, unique=True, max_length=64)
    expires_at: datetime
    revoked_at: datetime = Field(default_factory=utcnow)


class PasswordResetToken(SQLModel, table=True):
    __tablename__ = "password_reset_tokens"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    token_hash: str = Field(index=True, unique=True, max_length=64)
    expires_at: datetime
    is_used: bool = Field(default=False)
    used_at: Optional[datetime] = Field(default=None)
    created_at: datetime = Field(default_factory=utcnow)


class Station(SQLModel, table=True):
    __tablename__ = "stations"

    id: Optional[int] = Field(default=None, primary_key=True)
    code: str = Field(index=True, unique=True, max_length=10)
    name: str = Field(index=True, max_length=120)
    city: str = Field(max_length=100)
    state: str = Field(max_length=100)
    created_at: datetime = Field(default_factory=utcnow)


class Train(SQLModel, table=True):
    __tablename__ = "trains"

    id: Optional[int] = Field(default=None, primary_key=True)
    train_number: str = Field(index=True, unique=True, max_length=16)
    name: str = Field(max_length=150)
    total_seats: int = Field(gt=0)
    base_fare: float = Field(ge=0.0)
    is_active: bool = Field(default=True, index=True)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class TrainRouteStop(SQLModel, table=True):
    __tablename__ = "train_route_stops"
    __table_args__ = (
        UniqueConstraint("train_id", "stop_order", name="uq_train_stop_order"),
        UniqueConstraint("train_id", "station_id", name="uq_train_station"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    train_id: int = Field(foreign_key="trains.id", index=True)
    station_id: int = Field(foreign_key="stations.id", index=True)
    stop_order: int = Field(ge=1)
    arrival_time: Optional[time] = Field(default=None)
    departure_time: Optional[time] = Field(default=None)
    day_offset: int = Field(default=0, ge=0)
    distance_km: int = Field(default=0, ge=0)
    fare_from_origin: float = Field(default=0.0, ge=0.0)


class TrainJourney(SQLModel, table=True):
    __tablename__ = "train_journeys"
    __table_args__ = (
        UniqueConstraint("train_id", "journey_date", name="uq_train_journey_date"),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    train_id: int = Field(foreign_key="trains.id", index=True)
    journey_date: date = Field(index=True)
    total_seats: int = Field(gt=0)
    available_seats: int = Field(ge=0)
    fare_override: Optional[float] = Field(default=None, ge=0.0)
    is_cancelled: bool = Field(default=False)
    created_at: datetime = Field(default_factory=utcnow)


class Booking(SQLModel, table=True):
    __tablename__ = "bookings"

    id: Optional[int] = Field(default=None, primary_key=True)
    pnr: str = Field(index=True, unique=True, max_length=16)
    user_id: int = Field(foreign_key="users.id", index=True)
    journey_id: int = Field(foreign_key="train_journeys.id", index=True)
    origin_station_id: int = Field(foreign_key="stations.id")
    destination_station_id: int = Field(foreign_key="stations.id")
    num_seats: int = Field(gt=0)
    total_fare: float = Field(ge=0.0)
    status: str = Field(default="CONFIRMED", max_length=20)
    payment_status: str = Field(default="PAID", max_length=20)
    payment_reference: str = Field(max_length=64)
    booked_at: datetime = Field(default_factory=utcnow)
    cancelled_at: Optional[datetime] = Field(default=None)


class BookingPassenger(SQLModel, table=True):
    __tablename__ = "booking_passengers"

    id: Optional[int] = Field(default=None, primary_key=True)
    booking_id: int = Field(foreign_key="bookings.id", index=True)
    name: str = Field(max_length=120)
    age: int = Field(ge=1, le=120)
    gender: str = Field(max_length=20)
    seat_number: int = Field(ge=1)


class SeatAllocation(SQLModel, table=True):
    __tablename__ = "seat_allocations"
    __table_args__ = (
        Index(
            "uq_active_journey_seat",
            "journey_id",
            "seat_number",
            unique=True,
            sqlite_where=text("status = 'BOOKED'"),
        ),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    journey_id: int = Field(foreign_key="train_journeys.id", index=True)
    booking_id: int = Field(foreign_key="bookings.id", index=True)
    seat_number: int = Field(ge=1)
    status: str = Field(default="BOOKED", max_length=20)
    allocated_at: datetime = Field(default_factory=utcnow)
    released_at: Optional[datetime] = Field(default=None)
