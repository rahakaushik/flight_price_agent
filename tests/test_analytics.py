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
