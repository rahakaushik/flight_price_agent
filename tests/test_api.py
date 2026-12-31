"""Tests for the FastAPI dashboard and REST endpoints."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from flight_agent.collector import seed_demo_history
from flight_agent.config import Settings
from flight_agent.web.app import create_app


def test_api_endpoints_and_dashboard_html(tmp_path: Path) -> None:
    settings = Settings(
        flight_provider="demo",
        db_path=str(tmp_path / "flights.db"),
        summary_json_path=str(tmp_path / "latest_summary.json"),
        weeks_ahead=4,
    )
    seed_demo_history(settings, days_back=14, weeks_ahead=4, end_date=date(2026, 12, 31))

    app = create_app(settings)
    client = TestClient(app)

    # Root HTML page
    home = client.get("/")
    assert home.status_code == 200
    assert "IND" in home.text and "PHL" in home.text

    # Health & providers
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["metadata"]["total_offers"] > 0

    providers = client.get("/api/providers")
    assert providers.status_code == 200
    names = {p["name"] for p in providers.json()["providers"]}
    assert names == {"serpapi", "amadeus", "fast_flights", "demo"}

    # Analytics & filters (explicitly request synthetic for seeded test DB)
    analytics = client.get(
        "/api/analytics?nonstop_only=true&evening_only=true&trip_combo=Thu-Mon&include_synthetic=true"
    )
    assert analytics.status_code == 200
    payload = analytics.json()
    assert payload["filters"]["trip_combo"] == "Thu-Mon"
    assert len(payload["by_booking_day"]) == 7
    assert len(payload["price_over_time"]) >= 14

    # Default analytics call excludes synthetic data
    live_only = client.get("/api/analytics")
    assert live_only.status_code == 200
    assert live_only.json()["filters"]["include_synthetic"] is False
    assert live_only.json()["upcoming_recommendations"] == []

    # On-demand collection endpoint
    collect = client.post("/api/collect", json={"provider": "demo", "weeks_ahead": 2})
    assert collect.status_code == 200
    assert collect.json()["status"] == "success"
