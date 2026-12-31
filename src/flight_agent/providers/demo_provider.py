"""Realistic IND <-> PHL market simulation provider for immediate previews and testing."""

from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass
from datetime import datetime

from flight_agent.models import FlightOffer, TripPair
from flight_agent.providers.base import FlightProvider, build_flight_offer


@dataclass(frozen=True)
class _RouteTemplate:
    airline: str
    flight_numbers: str
    out_dep: str
    out_arr: str
    ret_dep: str
    ret_arr: str
    stops: int
    duration_min: int
    base_price: float
    volatility: float


# Grounded in typical IND <-> PHL schedules (American hub at PHL + Frontier nonstop + 1-stop majors)
_IND_PHL_TEMPLATES: tuple[_RouteTemplate, ...] = (
    _RouteTemplate("American Airlines", "AA4412,AA4419", "07:15", "09:08", "08:20", "10:22", 0, 113, 252.0, 0.10),
    _RouteTemplate("American Airlines", "AA4508,AA4511", "13:20", "15:14", "14:40", "16:42", 0, 114, 268.0, 0.11),
    _RouteTemplate("American Airlines", "AA4621,AA4628", "17:45", "19:38", "18:35", "20:39", 0, 113, 274.0, 0.12),
    _RouteTemplate("American Airlines", "AA4705,AA4712", "19:55", "21:47", "20:45", "22:48", 0, 112, 246.0, 0.12),
    _RouteTemplate("Frontier Airlines", "F92184,F92185", "18:20", "20:16", "19:15", "21:20", 0, 116, 178.0, 0.20),
    _RouteTemplate("Frontier Airlines", "F92290,F92291", "20:35", "22:30", "21:10", "23:14", 0, 115, 164.0, 0.22),
    _RouteTemplate("Delta Air Lines", "DL5102,DL5118", "14:10", "17:58", "15:05", "18:55", 1, 228, 229.0, 0.10),
    _RouteTemplate("Delta Air Lines", "DL5310,DL5329", "17:30", "21:22", "18:10", "22:02", 1, 232, 236.0, 0.11),
    _RouteTemplate("United Airlines", "UA3614,UA3621", "08:30", "12:15", "09:15", "13:05", 1, 225, 222.0, 0.10),
    _RouteTemplate("United Airlines", "UA3892,UA3899", "18:10", "21:55", "18:50", "22:40", 1, 225, 238.0, 0.11),
)

# Realistic booking-day multipliers (0=Mon .. 6=Sun)
# Empirically Sunday & Tuesday tend to dip slightly; Thu/Fri business-booking peaks rise.
_BOOKING_DOW_FACTOR = {
    0: 0.98,  # Monday
    1: 0.92,  # Tuesday (strong dip)
    2: 0.95,  # Wednesday
    3: 1.05,  # Thursday
    4: 1.09,  # Friday (highest average booking price)
    5: 1.01,  # Saturday
    6: 0.91,  # Sunday (best booking day)
}

# Weekend combo demand multipliers
_COMBO_FACTOR = {
    "Thu-Sun": 0.97,
    "Thu-Mon": 0.93,
    "Fri-Sun": 1.08,
    "Fri-Mon": 1.02,
}


def _advance_purchase_factor(days_out: int) -> float:
    """Curve reflecting airline fare buckets: sweet spot 24-45 days out, steep <14 days."""
    if days_out <= 3:
        return 1.72
    if days_out <= 7:
        return 1.48
    if days_out <= 14:
        return 1.28
    if days_out <= 21:
        return 1.11
    if days_out <= 45:
        # Sweet spot with gentle minimum around 32 days out
        return 0.90 + 0.04 * abs(days_out - 32) / 14.0
    if days_out <= 65:
        return 0.97
    return 1.06


def _deterministic_rng(*parts: object) -> random.Random:
    digest = hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()
    return random.Random(int(digest[:16], 16))


class DemoFlightsProvider(FlightProvider):
    """Generates realistic, reproducible IND <-> PHL weekend flight fares."""

    name = "demo"

    def is_available(self) -> bool:
        return True

    def search_round_trip(
        self,
        trip: TripPair,
        collected_at: datetime,
        *,
        evening_start_hour: int = 17,
        evening_end_hour: int = 23,
    ) -> list[FlightOffer]:
        booking_date = collected_at.date()
        days_out = max(0, (trip.outbound_date - booking_date).days)
        dow_factor = _BOOKING_DOW_FACTOR[booking_date.weekday()]
        combo_factor = _COMBO_FACTOR.get(trip.trip_combo, 1.0)
        advance_factor = _advance_purchase_factor(days_out)

        # Seasonal demand wave across the calendar year
        day_of_year = trip.outbound_date.timetuple().tm_yday
        seasonal_factor = 1.0 + 0.08 * math.sin(2 * math.pi * (day_of_year - 75) / 365.0)

        # Weekend-specific demand shock (e.g. conferences, Eagles games, holidays)
        weekend_rng = _deterministic_rng("weekend", trip.weekend_id)
        weekend_demand = weekend_rng.uniform(0.92, 1.14)

        offers: list[FlightOffer] = []
        for tmpl in _IND_PHL_TEMPLATES:
            rng = _deterministic_rng(
                trip.outbound_date.isoformat(),
                trip.return_date.isoformat(),
                booking_date.isoformat(),
                tmpl.flight_numbers,
            )

            # Frontier flies fewer frequencies; occasionally skips late flight on Thu-Mon
            if tmpl.airline == "Frontier Airlines" and tmpl.out_dep == "20:35" and trip.trip_combo == "Thu-Mon":
                continue

            noise = rng.gauss(1.0, tmpl.volatility * 0.45)
            # Occasional flash sale (~7% chance when >14 days out)
            sale_discount = 0.84 if (days_out >= 14 and rng.random() < 0.07) else 1.0

            raw_price = (
                tmpl.base_price
                * dow_factor
                * combo_factor
                * advance_factor
                * seasonal_factor
                * weekend_demand
                * max(0.78, min(1.26, noise))
                * sale_discount
            )
            price = max(98.0, round(raw_price))

            offers.append(
                build_flight_offer(
                    trip=trip,
                    airline=tmpl.airline,
                    flight_numbers=tmpl.flight_numbers,
                    price_usd=price,
                    outbound_departure_time=tmpl.out_dep,
                    outbound_arrival_time=tmpl.out_arr,
                    outbound_stops=tmpl.stops,
                    outbound_duration_minutes=tmpl.duration_min,
                    return_departure_time=tmpl.ret_dep,
                    return_arrival_time=tmpl.ret_arr,
                    return_stops=tmpl.stops,
                    return_duration_minutes=tmpl.duration_min + 5,
                    provider=self.name,
                    collected_at=collected_at,
                    evening_start_hour=evening_start_hour,
                    evening_end_hour=evening_end_hour,
                    is_synthetic=True,
                )
            )

        return offers
