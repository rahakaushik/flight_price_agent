"""SerpApi Google Flights provider."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

import httpx

from flight_agent.config import Settings
from flight_agent.models import WEEKDAY_FULL, FlightOffer, PriceHistoryPoint, TripPair, TripPriceInsight
from flight_agent.providers.base import FlightProvider, build_flight_offer, build_google_flights_url

logger = logging.getLogger(__name__)


class SerpApiFlightsProvider(FlightProvider):
    """Fetches real-time Google Flights round-trip offers via SerpApi."""

    name = "serpapi"
    endpoint = "https://serpapi.com/search.json"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def is_available(self) -> bool:
        return bool(self.settings.serpapi_api_key.strip())

    def search_round_trip(
        self,
        trip: TripPair,
        collected_at: datetime,
        *,
        evening_start_hour: int = 17,
        evening_end_hour: int = 23,
    ) -> list[FlightOffer]:
        if not self.is_available():
            raise RuntimeError("SERPAPI_API_KEY is not configured.")

        params = {
            "engine": "google_flights",
            "departure_id": trip.origin,
            "arrival_id": trip.destination,
            "outbound_date": trip.outbound_date.isoformat(),
            "return_date": trip.return_date.isoformat(),
            "type": "1",  # Round trip
            "currency": "USD",
            "hl": "en",
            "api_key": self.settings.serpapi_api_key,
        }

        with httpx.Client(timeout=self.settings.http_timeout_seconds) as client:
            resp = client.get(self.endpoint, params=params)
            try:
                resp.raise_for_status()
            except httpx.HTTPStatusError as exc:
                # Never include the request URL (which contains api_key) in error messages or DB notes
                err_msg = ""
                try:
                    err_msg = str(resp.json().get("error") or "")
                except Exception:
                    err_msg = resp.text[:120]
                raise RuntimeError(
                    f"SerpApi HTTP {exc.response.status_code}: {err_msg or 'request failed'}"
                ) from None
            payload = resp.json()

        raw_groups = list(payload.get("best_flights") or []) + list(payload.get("other_flights") or [])
        search_url = payload.get("search_metadata", {}).get("google_flights_url") or build_google_flights_url(trip)

        # Extract Google Flights ~60-day round-trip price history & insights (included at zero extra cost)
        self.last_price_history = []
        self.last_price_insight = None
        insights = payload.get("price_insights") or {}
        if isinstance(insights, dict):
            lowest_val = insights.get("lowest_price")
            typical_range = insights.get("typical_price_range") or []
            typical_low = float(typical_range[0]) if len(typical_range) >= 1 else None
            typical_high = float(typical_range[1]) if len(typical_range) >= 2 else None
            if lowest_val:
                self.last_price_insight = TripPriceInsight(
                    origin=trip.origin,
                    destination=trip.destination,
                    outbound_date=trip.outbound_date,
                    return_date=trip.return_date,
                    trip_combo=trip.trip_combo,
                    observed_date=collected_at.date(),
                    lowest_price_usd=round(float(lowest_val), 2),
                    price_level=str(insights.get("price_level") or ""),
                    typical_low_usd=round(typical_low, 2) if typical_low is not None else None,
                    typical_high_usd=round(typical_high, 2) if typical_high is not None else None,
                    provider=self.name,
                    collected_at=collected_at,
                )

            raw_history = insights.get("price_history") or []
            for entry in raw_history:
                if not isinstance(entry, (list, tuple)) or len(entry) < 2:
                    continue
                try:
                    ts = int(entry[0])
                    hist_price = float(entry[1])
                    if hist_price <= 0:
                        continue
                    hist_date = datetime.fromtimestamp(ts, tz=timezone.utc).date()
                except (ValueError, TypeError, OSError):
                    continue
                dow = hist_date.weekday()
                self.last_price_history.append(
                    PriceHistoryPoint(
                        origin=trip.origin,
                        destination=trip.destination,
                        outbound_date=trip.outbound_date,
                        return_date=trip.return_date,
                        trip_combo=trip.trip_combo,
                        history_date=hist_date,
                        booking_day_of_week=dow,
                        booking_day_name=WEEKDAY_FULL[dow],
                        days_before_departure=(trip.outbound_date - hist_date).days,
                        lowest_price_usd=round(hist_price, 2),
                        provider=self.name,
                        collected_at=collected_at,
                    )
                )

        offers: list[FlightOffer] = []
        for item in raw_groups:
            price = item.get("price")
            segments = item.get("flights") or []
            if not price or not segments:
                continue

            first_seg = segments[0]
            last_seg = segments[-1]
            dep_time = first_seg.get("departure_airport", {}).get("time", "")
            arr_time = last_seg.get("arrival_airport", {}).get("time", "")
            airline = first_seg.get("airline") or "Unknown Airline"
            flight_nums = ",".join(
                seg.get("flight_number", "") for seg in segments if seg.get("flight_number")
            )
            stops = max(0, len(segments) - 1)
            duration = int(item.get("total_duration") or 0)

            offers.append(
                build_flight_offer(
                    trip=trip,
                    airline=airline,
                    flight_numbers=flight_nums,
                    price_usd=float(price),
                    outbound_departure_time=dep_time,
                    outbound_arrival_time=arr_time.split(" ")[-1] if arr_time else "",
                    outbound_stops=stops,
                    outbound_duration_minutes=duration,
                    # Top-level Google Flights round-trip results include round-trip total price;
                    # return leg timing requires a follow-up departure_token query.
                    return_stops=stops,
                    provider=self.name,
                    collected_at=collected_at,
                    evening_start_hour=evening_start_hour,
                    evening_end_hour=evening_end_hour,
                    deep_link=search_url,
                )
            )

        logger.info("SerpApi fetched %d offers for %s -> %s (%s to %s)", len(offers), trip.origin, trip.destination, trip.outbound_date, trip.return_date)
        return offers
