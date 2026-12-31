"""Base interface and normalization helpers for flight price providers."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from datetime import datetime
from urllib.parse import quote_plus

from flight_agent.models import (
    WEEKDAY_FULL,
    FlightOffer,
    PriceHistoryPoint,
    TripPair,
    TripPriceInsight,
    classify_time_bucket,
    is_evening_hour,
)


def parse_hour_and_hhmm(raw_time: str) -> tuple[int, str]:
    """Extract (hour_24, 'HH:MM') from common API time strings."""
    text = (raw_time or "").strip()
    if not text:
        return 12, "12:00"

    # ISO timestamp e.g. 2027-01-15T18:45:00 or 2027-01-15 18:45
    iso_match = re.search(r"(\d{1,2}):(\d{2})(?::\d{2})?(?:\s*([AaPp][Mm]))?", text)
    if iso_match:
        hour = int(iso_match.group(1))
        minute = int(iso_match.group(2))
        ampm = (iso_match.group(3) or "").lower()
        if ampm == "pm" and hour < 12:
            hour += 12
        elif ampm == "am" and hour == 12:
            hour = 0
        hour = max(0, min(23, hour))
        minute = max(0, min(59, minute))
        return hour, f"{hour:02d}:{minute:02d}"

    return 12, "12:00"


def parse_iso_duration_minutes(duration: str) -> int:
    """Parse ISO-8601 duration like 'PT1H55M' into total minutes."""
    if not duration:
        return 0
    hours = re.search(r"(\d+)H", duration)
    mins = re.search(r"(\d+)M", duration)
    total = (int(hours.group(1)) * 60 if hours else 0) + (int(mins.group(1)) if mins else 0)
    return total


def build_google_flights_url(trip: TripPair) -> str:
    """Build a direct Google Flights search link for manual booking verification."""
    query = (
        f"Flights from {trip.origin} to {trip.destination} "
        f"on {trip.outbound_date.isoformat()} through {trip.return_date.isoformat()}"
    )
    return f"https://www.google.com/travel/flights?q={quote_plus(query)}"


def build_flight_offer(
    *,
    trip: TripPair,
    airline: str,
    price_usd: float,
    outbound_departure_time: str,
    outbound_stops: int,
    provider: str,
    collected_at: datetime,
    evening_start_hour: int = 17,
    evening_end_hour: int = 23,
    flight_numbers: str = "",
    outbound_arrival_time: str = "",
    outbound_duration_minutes: int = 115,
    return_departure_time: str = "",
    return_arrival_time: str = "",
    return_stops: int = 0,
    return_duration_minutes: int = 120,
    is_synthetic: bool = False,
    deep_link: str = "",
) -> FlightOffer:
    """Construct a normalized FlightOffer with derived evening/nonstop/booking fields."""
    out_hour, out_hhmm = parse_hour_and_hhmm(outbound_departure_time)
    ret_hour: int | None = None
    ret_hhmm = ""
    if return_departure_time:
        ret_hour, ret_hhmm = parse_hour_and_hhmm(return_departure_time)

    booking_date = collected_at.date()
    booking_dow = booking_date.weekday()
    days_before = (trip.outbound_date - booking_date).days
    evening_out = is_evening_hour(out_hour, evening_start_hour, evening_end_hour)
    evening_ret = (
        is_evening_hour(ret_hour, evening_start_hour, evening_end_hour)
        if ret_hour is not None
        else evening_out
    )

    return FlightOffer(
        origin=trip.origin,
        destination=trip.destination,
        outbound_date=trip.outbound_date,
        return_date=trip.return_date,
        trip_combo=trip.trip_combo,
        airline=airline.strip() or "Unknown Airline",
        flight_numbers=flight_numbers.strip(),
        price_usd=round(float(price_usd), 2),
        currency="USD",
        outbound_departure_time=out_hhmm,
        outbound_arrival_time=outbound_arrival_time,
        outbound_departure_hour=out_hour,
        outbound_stops=max(0, int(outbound_stops)),
        outbound_duration_minutes=max(0, int(outbound_duration_minutes)),
        return_departure_time=ret_hhmm,
        return_arrival_time=return_arrival_time,
        return_departure_hour=ret_hour,
        return_stops=max(0, int(return_stops)),
        return_duration_minutes=max(0, int(return_duration_minutes)),
        is_nonstop=(outbound_stops == 0 and return_stops == 0),
        is_evening_outbound=evening_out,
        is_evening_return=evening_ret,
        is_evening_both=(evening_out and evening_ret),
        time_bucket=classify_time_bucket(out_hour),
        provider=provider,
        is_synthetic=is_synthetic,
        deep_link=deep_link or build_google_flights_url(trip),
        collected_at=collected_at,
        booking_date=booking_date,
        booking_day_of_week=booking_dow,
        booking_day_name=WEEKDAY_FULL[booking_dow],
        days_before_departure=days_before,
    )


class FlightProvider(ABC):
    """Abstract base class for pluggable flight search data sources."""

    name: str = "base"
    last_price_history: list[PriceHistoryPoint] = []
    last_price_insight: TripPriceInsight | None = None

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if this provider is configured and ready to query."""

    @abstractmethod
    def search_round_trip(
        self,
        trip: TripPair,
        collected_at: datetime,
        *,
        evening_start_hour: int = 17,
        evening_end_hour: int = 23,
    ) -> list[FlightOffer]:
        """Fetch round-trip offers for a given outbound/return date pair."""
