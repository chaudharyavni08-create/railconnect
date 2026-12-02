from datetime import date, datetime, time
from typing import Literal, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator


def _validate_password_strength(value: str) -> str:
    if len(value) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if len(value.encode("utf-8")) > 72:
        raise ValueError("Password cannot exceed 72 UTF-8 bytes.")
    if not any(ch.isalpha() for ch in value) or not any(ch.isdigit() for ch in value):
        raise ValueError("Password must contain at least one letter and one digit.")
    return value


# ---------------------------------------------------------------------------
# Auth & User Schemas
# ---------------------------------------------------------------------------


class UserRegister(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str

    @field_validator("full_name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        cleaned = " ".join(v.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return cleaned

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: EmailStr) -> str:
        return str(v).strip().lower()

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return _validate_password_strength(v)


class UserLogin(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: EmailStr) -> str:
        return str(v).strip().lower()


class UserPublic(BaseModel):
    id: int
    full_name: str
    email: str
    role: str
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class UserUpdate(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)

    @field_validator("full_name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        cleaned = " ".join(v.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return cleaned


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    user: UserPublic


class MessageResponse(BaseModel):
    message: str


class ForgotPasswordRequest(BaseModel):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: EmailStr) -> str:
        return str(v).strip().lower()


class ForgotPasswordResponse(BaseModel):
    message: str
    simulated_email_sent: bool = True
    dev_reset_token: Optional[str] = None


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10, max_length=256)
    new_password: str

    @field_validator("new_password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return _validate_password_strength(v)


# ---------------------------------------------------------------------------
# Station, Train & Route Schemas
# ---------------------------------------------------------------------------


class StationCreate(BaseModel):
    code: str = Field(min_length=2, max_length=10)
    name: str = Field(min_length=2, max_length=120)
    city: str = Field(min_length=2, max_length=100)
    state: str = Field(min_length=2, max_length=100)

    @field_validator("code")
    @classmethod
    def upper_code(cls, v: str) -> str:
        cleaned = v.strip().upper()
        if not cleaned.isalnum():
            raise ValueError("Station code must be alphanumeric.")
        return cleaned

    @field_validator("name", "city", "state")
    @classmethod
    def trim_text(cls, v: str) -> str:
        return " ".join(v.strip().split())


class StationPublic(BaseModel):
    id: int
    code: str
    name: str
    city: str
    state: str
    created_at: datetime

    model_config = {"from_attributes": True}


class RouteStopInput(BaseModel):
    station_code: str = Field(min_length=2, max_length=10)
    stop_order: int = Field(ge=1)
    arrival_time: Optional[time] = None
    departure_time: Optional[time] = None
    day_offset: int = Field(default=0, ge=0)
    distance_km: int = Field(default=0, ge=0)
    fare_from_origin: float = Field(default=0.0, ge=0.0)

    @field_validator("station_code")
    @classmethod
    def upper_code(cls, v: str) -> str:
        return v.strip().upper()


class RouteStopPublic(BaseModel):
    id: int
    station_id: int
    station_code: str
    station_name: str
    stop_order: int
    arrival_time: Optional[time]
    departure_time: Optional[time]
    day_offset: int
    distance_km: int
    fare_from_origin: float


class RouteStopsReplace(BaseModel):
    stops: list[RouteStopInput] = Field(min_length=2)


class TrainCreate(BaseModel):
    train_number: str = Field(min_length=2, max_length=16)
    name: str = Field(min_length=2, max_length=150)
    total_seats: int = Field(gt=0, le=2000)
    base_fare: float = Field(ge=0.0)
    stops: Optional[list[RouteStopInput]] = None
    journey_dates: Optional[list[date]] = None

    @field_validator("train_number")
    @classmethod
    def clean_train_number(cls, v: str) -> str:
        cleaned = v.strip().upper()
        if not cleaned.isalnum():
            raise ValueError("Train number must be alphanumeric.")
        return cleaned

    @field_validator("name")
    @classmethod
    def clean_train_name(cls, v: str) -> str:
        return " ".join(v.strip().split())


class TrainUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    total_seats: Optional[int] = Field(default=None, gt=0, le=2000)
    base_fare: Optional[float] = Field(default=None, ge=0.0)
    is_active: Optional[bool] = None

    @field_validator("name")
    @classmethod
    def clean_train_name(cls, v: Optional[str]) -> Optional[str]:
        return " ".join(v.strip().split()) if v is not None else None


class TrainPublic(BaseModel):
    id: int
    train_number: str
    name: str
    total_seats: int
    base_fare: float
    is_active: bool
    created_at: datetime
    updated_at: datetime
    stops: list[RouteStopPublic] = []


class JourneyCreate(BaseModel):
    journey_dates: list[date] = Field(min_length=1, max_length=60)
    total_seats: Optional[int] = Field(default=None, gt=0, le=2000)
    available_seats: Optional[int] = Field(default=None, ge=0, le=2000)
    fare_override: Optional[float] = Field(default=None, ge=0.0)

    @model_validator(mode="after")
    def check_seat_bounds(self) -> "JourneyCreate":
        if (
            self.total_seats is not None
            and self.available_seats is not None
            and self.available_seats > self.total_seats
        ):
            raise ValueError("available_seats cannot exceed total_seats.")
        return self


class JourneyUpdate(BaseModel):
    total_seats: Optional[int] = Field(default=None, gt=0, le=2000)
    available_seats: Optional[int] = Field(default=None, ge=0, le=2000)
    fare_override: Optional[float] = Field(default=None, ge=0.0)
    is_cancelled: Optional[bool] = None


class JourneyPublic(BaseModel):
    id: int
    train_id: int
    train_number: str
    train_name: str
    journey_date: date
    total_seats: int
    available_seats: int
    fare_override: Optional[float]
    is_cancelled: bool


# ---------------------------------------------------------------------------
# Train Search Schemas
# ---------------------------------------------------------------------------


class TrainSearchResult(BaseModel):
    journey_id: int
    train_id: int
    train_number: str
    train_name: str
    journey_date: date
    origin_code: str
    origin_name: str
    departure_time: Optional[time]
    destination_code: str
    destination_name: str
    arrival_time: Optional[time]
    arrival_day_offset: int
    duration_minutes: Optional[int]
    distance_km: int
    fare_per_seat: float
    total_seats: int
    available_seats: int


class TrainSearchResponse(BaseModel):
    origin: StationPublic
    destination: StationPublic
    journey_date: date
    count: int
    trains: list[TrainSearchResult]
    message: str


# ---------------------------------------------------------------------------
# Booking Schemas
# ---------------------------------------------------------------------------


class PassengerInput(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    age: int = Field(ge=1, le=120)
    gender: Literal["M", "F", "OTHER"]

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        return " ".join(v.strip().split())

    @field_validator("gender", mode="before")
    @classmethod
    def normalize_gender(cls, v: str) -> str:
        if isinstance(v, str):
            val = v.strip().upper()
            mapping = {"MALE": "M", "FEMALE": "F", "M": "M", "F": "F", "OTHER": "OTHER", "O": "OTHER"}
            if val in mapping:
                return mapping[val]
        return v


class BookingCreate(BaseModel):
    journey_id: int = Field(gt=0)
    origin_code: str = Field(min_length=2, max_length=10)
    destination_code: str = Field(min_length=2, max_length=10)
    passengers: list[PassengerInput] = Field(min_length=1, max_length=6)
    preferred_seats: Optional[list[int]] = None
    simulate_payment_fail: bool = False

    @field_validator("origin_code", "destination_code")
    @classmethod
    def upper_station(cls, v: str) -> str:
        return v.strip().upper()

    @model_validator(mode="after")
    def validate_booking_inputs(self) -> "BookingCreate":
        if self.origin_code == self.destination_code:
            raise ValueError("Origin and destination stations cannot be the same.")
        if self.preferred_seats is not None:
            if len(self.preferred_seats) != len(self.passengers):
                raise ValueError("preferred_seats count must match the number of passengers.")
            if len(set(self.preferred_seats)) != len(self.preferred_seats):
                raise ValueError("preferred_seats cannot contain duplicate seat numbers.")
            if any(seat <= 0 for seat in self.preferred_seats):
                raise ValueError("Seat numbers must be positive integers.")
        return self


class BookingPassengerPublic(BaseModel):
    name: str
    age: int
    gender: str
    seat_number: int

    model_config = {"from_attributes": True}


class BookingPublic(BaseModel):
    id: int
    pnr: str
    journey_id: int
    train_number: str
    train_name: str
    journey_date: date
    origin_code: str
    origin_name: str
    departure_time: Optional[time]
    destination_code: str
    destination_name: str
    arrival_time: Optional[time]
    arrival_day_offset: int
    num_seats: int
    total_fare: float
    status: str
    payment_status: str
    payment_reference: str
    booked_at: datetime
    cancelled_at: Optional[datetime]
    passengers: list[BookingPassengerPublic]
