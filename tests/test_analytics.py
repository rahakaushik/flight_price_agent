"""Tests for optimization scoring and booking recommendation analytics."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from flight_agent.analytics import build_dashboard_analytics, compute_optimization_score
from flight_agent.collector import seed_demo_history
from flight_agent.config import Settings
from flight_agent.database import FlightDatabase


def test_optimization_score_rewards_low_price_nonstop_evening() -> None:
    ideal = compute_optimization_score(
        price_usd=165.0,
        is_nonstop=True,
        outbound_stops=0,
        is_evening_outbound=True,
        is_evening_both=True,
        outbound_departure_hour=18,
    )
    connecting_morning_expensive = compute_optimization_score(
        price_usd=390.0,
        is_nonstop=False,
        outbound_stops=1,
        is_evening_outbound=False,
        is_evening_both=False,
        outbound_departure_hour=8,
    )
    assert ideal > 90.0
    assert connecting_morning_expensive < 30.0
    assert ideal > connecting_morning_expensive


def test_dashboard_analytics_produces_all_dimensions(tmp_path: Path) -> None:
    settings = Settings(
        flight_provider="demo",
        db_path=str(tmp_path / "flights.db"),
        summary_json_path=str(tmp_path / "latest_summary.json"),
        weeks_ahead=6,
    )
    anchor = date(2026, 12, 31)
    seed_demo_history(settings, days_back=28, weeks_ahead=6, end_date=anchor)

    db = FlightDatabase(settings.resolved_db_path)
    analytics = build_dashboard_analytics(
        db,
        nonstop_only=True,
        evening_only=True,
        include_synthetic=True,
        today=anchor,
    )

    assert len(analytics["by_booking_day"]) == 7
    assert all(d["sample_count"] > 0 for d in analytics["by_booking_day"])
    assert len(analytics["by_time_bucket"]) == 4
    assert len(analytics["by_departure_hour"]) >= 5
    assert len(analytics["by_trip_combo"]) == 4
    assert len(analytics["price_over_time"]) == 29
    assert len(analytics["upcoming_recommendations"]) > 0

    headline = analytics["headline"]
    assert headline["best_booking_day"] in ("Sunday", "Tuesday", "Wednesday", "Monday")
    assert headline["best_current_deal"] is not None
    assert headline["best_current_deal"]["is_nonstop"] is True
    assert headline["best_current_deal"]["is_evening"] is True


def test_live_only_analytics_uses_60d_google_price_history(tmp_path: Path) -> None:
    from datetime import datetime, timedelta, timezone
    from flight_agent.models import WEEKDAY_FULL, PriceHistoryPoint, TripPair, TripPriceInsight
    from flight_agent.providers.base import build_flight_offer

    db = FlightDatabase(tmp_path / "live.db")
    anchor = date(2026, 12, 31)
    trip = TripPair(origin="IND", destination="PHL", outbound_date=date(2027, 1, 7), return_date=date(2027, 1, 10))
    now = datetime(2026, 12, 31, 13, 0, tzinfo=timezone.utc)

    live_offer = build_flight_offer(
        trip=trip,
        airline="American",
        price_usd=655.0,
        outbound_departure_time="17:13",
        outbound_stops=0,
        provider="serpapi",
        collected_at=now,
        is_synthetic=False,
    )
    db.save_offers([live_offer])

    # Add 60 days of real Google Flights lookback history points
    points = []
    for days_ago in range(60, -1, -1):
        hdate = anchor - timedelta(days=days_ago)
        dow = hdate.weekday()
        points.append(
            PriceHistoryPoint(
                origin="IND",
                destination="PHL",
                outbound_date=trip.outbound_date,
                return_date=trip.return_date,
                trip_combo=trip.trip_combo,
                history_date=hdate,
                booking_day_of_week=dow,
                booking_day_name=WEEKDAY_FULL[dow],
                days_before_departure=(trip.outbound_date - hdate).days,
                lowest_price_usd=220.0 + (dow * 10),
                provider="serpapi",
                collected_at=now,
            )
        )
    db.save_price_history(points)
    db.save_price_insight(
        TripPriceInsight(
            origin="IND",
            destination="PHL",
            outbound_date=trip.outbound_date,
            return_date=trip.return_date,
            trip_combo=trip.trip_combo,
            observed_date=anchor,
            lowest_price_usd=317.0,
            price_level="typical",
            typical_low_usd=185.0,
            typical_high_usd=360.0,
            provider="serpapi",
            collected_at=now,
        )
    )

    data = build_dashboard_analytics(db, nonstop_only=True, evening_only=True, today=anchor)
    assert data["filters"]["include_synthetic"] is False
    assert len(data["price_over_time"]) == 61
    assert data["headline"]["best_booking_day"] == "Monday"
    assert data["headline"]["best_booking_day_source"] == "google_60d_history"
    assert len(data["upcoming_recommendations"]) == 1
    rec = data["upcoming_recommendations"][0]
    assert rec["google_60d_min"] == 220.0
    assert rec["google_typical_low"] == 185.0
    assert rec["google_typical_high"] == 360.0
