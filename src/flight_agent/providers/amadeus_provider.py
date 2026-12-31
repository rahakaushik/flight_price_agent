"""Amadeus Self-Service Flight Offers Search API v2 provider."""

from __future__ import annotations

import logging
import time
from datetime import datetime

import httpx

from flight_agent.config import Settings
from flight_agent.models import FlightOffer, TripPair
from flight_agent.providers.base import (
    FlightProvider,
    build_flight_offer,
    parse_iso_duration_minutes,
)

logger = logging.getLogger(__name__)


class AmadeusFlightsProvider(FlightProvider):
    """Fetches airline GDS round-trip flight offers from Amadeus Self-Service API."""

    name = "amadeus"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._access_token: str | None = None
        self._token_expires_at: float = 0.0

    @property
    def base_url(self) -> str:
        if self.settings.amadeus_env == "production":
            return "https://api.amadeus.com"
        return "https://test.api.amadeus.com"

    def is_available(self) -> bool:
        return bool(
            self.settings.amadeus_client_id.strip()
            and self.settings.amadeus_client_secret.strip()
        )

    def _get_token(self, client: httpx.Client) -> str:
        now = time.time()
        if self._access_token and now < self._token_expires_at - 30:
            return self._access_token

        resp = client.post(
            f"{self.base_url}/v1/security/oauth2/token",
            data={
                "grant_type": "client_credentials",
                "client_id": self.settings.amadeus_client_id,
                "client_secret": self.settings.amadeus_client_secret,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        resp.raise_for_status()
        token_data = resp.json()
        self._access_token = token_data["access_token"]
        self._token_expires_at = now + float(token_data.get("expires_in", 1700))
        return self._access_token

    def search_round_trip(
        self,
        trip: TripPair,
        collected_at: datetime,
        *,
        evening_start_hour: int = 17,
        evening_end_hour: int = 23,
    ) -> list[FlightOffer]:
        if not self.is_available():
            raise RuntimeError("AMADEUS_CLIENT_ID and AMADEUS_CLIENT_SECRET are not configured.")

        with httpx.Client(timeout=self.settings.http_timeout_seconds) as client:
            token = self._get_token(client)
            resp = client.get(
                f"{self.base_url}/v2/shopping/flight-offers",
                params={
                    "originLocationCode": trip.origin,
                    "destinationLocationCode": trip.destination,
                    "departureDate": trip.outbound_date.isoformat(),
                    "returnDate": trip.return_date.isoformat(),
                    "adults": 1,
                    "currencyCode": "USD",
                    "max": 25,
                },
                headers={"Authorization": f"Bearer {token}"},
            )
            resp.raise_for_status()
            payload = resp.json()

        carriers = payload.get("dictionaries", {}).get("carriers", {})
        offers: list[FlightOffer] = []

        for item in payload.get("data", []):
            price_total = item.get("price", {}).get("grandTotal") or item.get("price", {}).get("total")
            itineraries = item.get("itineraries") or []
            if not price_total or len(itineraries) < 2:
                continue

            outbound_it = itineraries[0]
            return_it = itineraries[1]
            out_segs = outbound_it.get("segments") or []
            ret_segs = return_it.get("segments") or []
            if not out_segs or not ret_segs:
                continue

            carrier_code = out_segs[0].get("carrierCode", "")
            airline = carriers.get(carrier_code, carrier_code or "Unknown Airline").title()
            flight_nums = ",".join(
                f"{s.get('carrierCode', '')}{s.get('number', '')}" for s in (out_segs + ret_segs)
            )

            out_dep = out_segs[0].get("departure", {}).get("at", "")
            out_arr = out_segs[-1].get("arrival", {}).get("at", "")
            ret_dep = ret_segs[0].get("departure", {}).get("at", "")
            ret_arr = ret_segs[-1].get("arrival", {}).get("at", "")

            offers.append(
                build_flight_offer(
                    trip=trip,
                    airline=airline,
                    flight_numbers=flight_nums,
                    price_usd=float(price_total),
                    outbound_departure_time=out_dep,
                    outbound_arrival_time=out_arr[11:16] if len(out_arr) >= 16 else "",
                    outbound_stops=max(0, len(out_segs) - 1),
                    outbound_duration_minutes=parse_iso_duration_minutes(outbound_it.get("duration", "")),
                    return_departure_time=ret_dep,
                    return_arrival_time=ret_arr[11:16] if len(ret_arr) >= 16 else "",
                    return_stops=max(0, len(ret_segs) - 1),
                    return_duration_minutes=parse_iso_duration_minutes(return_it.get("duration", "")),
                    provider=self.name,
                    collected_at=collected_at,
                    evening_start_hour=evening_start_hour,
                    evening_end_hour=evening_end_hour,
                )
            )

        logger.info("Amadeus fetched %d offers for %s -> %s (%s to %s)", len(offers), trip.origin, trip.destination, trip.outbound_date, trip.return_date)
        return offers
