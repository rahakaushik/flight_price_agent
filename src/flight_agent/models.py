"""Domain models for flight searches, offers, runs, and recommendations."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
WEEKDAY_FULL = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]


def classify_time_bucket(hour: int) -> str:
    """Classify local departure hour (0-23) into a human-friendly flight window."""
    if 5 <= hour < 12:
        return "Morning (5am-12pm)"
    if 12 <= hour < 17:
        return "Afternoon (12pm-5pm)"
    if 17 <= hour < 21:
        return "Evening (5pm-9pm)"
    return "Late Evening (9pm-5am)"


def is_evening_hour(hour: int, start_hour: int = 17, end_hour: int = 23) -> bool:
    """Return True if departure hour falls within the configured evening window."""
    return start_hour <= hour <= end_hour


class TripPair(BaseModel):
    """A single outbound/return date combination for a weekend trip."""

    origin: str = "IND"
    destination: str = "PHL"
    outbound_date: date
    return_date: date

    @property
    def trip_combo(self) -> str:
        out_day = WEEKDAY_NAMES[self.outbound_date.weekday()]
        ret_day = WEEKDAY_NAMES[self.return_date.weekday()]
        return f"{out_day}-{ret_day}"

    @property
    def weekend_id(self) -> str:
        """Canonical Friday ISO date identifying the weekend bucket."""
        # Thursday -> +1 day = Friday; Friday -> +0 days = Friday
        offset = 4 - self.outbound_date.weekday()
        friday = date.fromordinal(self.outbound_date.toordinal() + offset)
        return friday.isoformat()


class FlightOffer(BaseModel):
    """Normalized round-trip flight price observation."""

    origin: str
    destination: str
    outbound_date: date
    return_date: date
    trip_combo: str
    airline: str
    flight_numbers: str = ""
    price_usd: float = Field(gt=0)
    currency: str = "USD"

    outbound_departure_time: str  # HH:MM local
    outbound_arrival_time: str = ""
    outbound_departure_hour: int = Field(ge=0, le=23)
    outbound_stops: int = Field(ge=0)
    outbound_duration_minutes: int = Field(default=115, ge=0)

    return_departure_time: str = ""  # HH:MM local
    return_arrival_time: str = ""
    return_departure_hour: int | None = Field(default=None, ge=0, le=23)
    return_stops: int = Field(default=0, ge=0)
    return_duration_minutes: int = Field(default=120, ge=0)

    is_nonstop: bool
    is_evening_outbound: bool
    is_evening_return: bool = False
    is_evening_both: bool = False
    time_bucket: str

    provider: str
    is_synthetic: bool = False
    deep_link: str = ""
    collected_at: datetime
    booking_date: date
    booking_day_of_week: int = Field(ge=0, le=6)
    booking_day_name: str
    days_before_departure: int
    optimization_score: float = 0.0


class CollectionRun(BaseModel):
    """Metadata for a single scheduled or manual collection run."""

    id: int | None = None
    started_at: datetime
    finished_at: datetime | None = None
    provider_used: str
    status: Literal["running", "success", "partial", "failed"] = "running"
    pairs_queried: int = 0
    offers_saved: int = 0
    notes: str = ""


class PriceHistoryPoint(BaseModel):
    """Historical round-trip lowest price observation from provider lookback (e.g., Google Flights 60d history)."""

    origin: str
    destination: str
    outbound_date: date
    return_date: date
    trip_combo: str
    history_date: date
    booking_day_of_week: int = Field(ge=0, le=6)
    booking_day_name: str
    days_before_departure: int
    lowest_price_usd: float = Field(gt=0)
    provider: str = "serpapi"
    collected_at: datetime


class TripPriceInsight(BaseModel):
    """Provider-supplied route pricing summary (typical range, price level, lowest fare)."""

    origin: str
    destination: str
    outbound_date: date
    return_date: date
    trip_combo: str
    observed_date: date
    lowest_price_usd: float = Field(gt=0)
    price_level: str = ""
    typical_low_usd: float | None = None
    typical_high_usd: float | None = None
    provider: str = "serpapi"
    collected_at: datetime


class WeekendRecommendation(BaseModel):
    """Actionable booking advice for a specific upcoming weekend trip."""

    outbound_date: str
    return_date: str
    trip_combo: str
    days_before_departure: int
    current_best_price: float
    current_best_airline: str
    current_best_departure_time: str
    current_best_return_time: str
    is_nonstop: bool
    is_evening: bool
    historical_min_price: float
    historical_avg_price: float
    historical_max_price: float
    google_typical_low: float | None = None
    google_typical_high: float | None = None
    google_price_level: str = ""
    google_60d_min: float | None = None
    google_60d_avg: float | None = None
    price_percentile: float  # 0 = cheapest ever seen, 100 = most expensive
    trend_7d_delta: float  # positive = rising, negative = dropping
    action: Literal["BOOK NOW", "GOOD DEAL", "WATCH", "WAIT"]
    confidence: Literal["High", "Medium", "Low"]
    rationale: str
    optimization_score: float
