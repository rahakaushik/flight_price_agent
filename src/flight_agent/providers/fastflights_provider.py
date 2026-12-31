"""No-API-key Google Flights fetcher using the optional `fast-flights` library."""

from __future__ import annotations

import logging
import re
from datetime import datetime

from flight_agent.models import FlightOffer, TripPair
from flight_agent.providers.base import FlightProvider, build_flight_offer

logger = logging.getLogger(__name__)


def _parse_price(raw_price: str | int | float | None) -> float | None:
    if raw_price is None:
        return None
    if isinstance(raw_price, (int, float)):
        return float(raw_price) if raw_price > 0 else None
    cleaned = re.sub(r"[^\d.]", "", str(raw_price))
    try:
        value = float(cleaned)
        return value if value > 0 else None
    except ValueError:
        return None


def _parse_duration_text(raw: str) -> int:
    hours = re.search(r"(\d+)\s*hr", raw or "", re.IGNORECASE)
    mins = re.search(r"(\d+)\s*min", raw or "", re.IGNORECASE)
    return (int(hours.group(1)) * 60 if hours else 0) + (int(mins.group(1)) if mins else 0)


def _parse_stops(raw: str | int | None) -> int:
    if isinstance(raw, int):
        return max(0, raw)
    text = str(raw or "").lower()
    if "nonstop" in text or text == "0":
        return 0
    match = re.search(r"(\d+)", text)
    return int(match.group(1)) if match else 1


class FastFlightsProvider(FlightProvider):
    """Queries Google Flights directly without requiring an API key via `fast-flights`."""

    name = "fast_flights"

    def is_available(self) -> bool:
        try:
            import fast_flights  # noqa: F401
            return True
        except ImportError:
            return False

    def search_round_trip(
        self,
        trip: TripPair,
        collected_at: datetime,
        *,
        evening_start_hour: int = 17,
        evening_end_hour: int = 23,
    ) -> list[FlightOffer]:
        try:
            from fast_flights import FlightData, Passengers, get_flights
        except ImportError as exc:
            raise RuntimeError("fast-flights package is not installed.") from exc

        result = get_flights(
            flight_data=[
                FlightData(
                    date=trip.outbound_date.isoformat(),
                    from_airport=trip.origin,
                    to_airport=trip.destination,
                ),
                FlightData(
                    date=trip.return_date.isoformat(),
                    from_airport=trip.destination,
                    to_airport=trip.origin,
                ),
            ],
            trip="round-trip",
            seat="economy",
            passengers=Passengers(adults=1),
            fetch_mode="fallback",
        )

        offers: list[FlightOffer] = []
        for item in getattr(result, "flights", []) or []:
            price = _parse_price(getattr(item, "price", None))
            if not price:
                continue

            airline = getattr(item, "name", None) or "Unknown Airline"
            dep_time = getattr(item, "departure", "") or ""
            arr_time = getattr(item, "arrival", "") or ""
            stops = _parse_stops(getattr(item, "stops", None))
            duration = _parse_duration_text(getattr(item, "duration", "") or "")

            offers.append(
                build_flight_offer(
                    trip=trip,
                    airline=airline,
                    price_usd=price,
                    outbound_departure_time=dep_time,
                    outbound_arrival_time=arr_time,
                    outbound_stops=stops,
                    outbound_duration_minutes=duration or 115,
                    return_stops=stops,
                    provider=self.name,
                    collected_at=collected_at,
                    evening_start_hour=evening_start_hour,
                    evening_end_hour=evening_end_hour,
                )
            )

        logger.info("fast-flights fetched %d offers for %s -> %s (%s to %s)", len(offers), trip.origin, trip.destination, trip.outbound_date, trip.return_date)
        return offers
