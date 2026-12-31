"""Tests for weekend trip generation, daily collection, and SQLite persistence."""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

from flight_agent.collector import generate_weekend_trip_pairs, run_daily_collection, seed_demo_history
from flight_agent.config import Settings
from flight_agent.database import FlightDatabase


def test_generate_weekend_trip_pairs_days_and_count() -> None:
    pairs = generate_weekend_trip_pairs(
        origin="IND",
        destination="PHL",
        start_date=date(2026, 12, 31),
        weeks_ahead=4,
    )
    assert len(pairs) == 16  # 4 weeks * 4 combinations (Thu/Fri -> Sun/Mon)
    combos = {p.trip_combo for p in pairs}
    assert combos == {"Thu-Sun", "Thu-Mon", "Fri-Sun", "Fri-Mon"}
    for p in pairs:
        assert p.outbound_date.weekday() in (3, 4)  # Thu or Fri
        assert p.return_date.weekday() in (6, 0)    # Sun or Mon
        assert 2 <= (p.return_date - p.outbound_date).days <= 4


def test_daily_collection_is_idempotent_same_day(tmp_path: Path) -> None:
    settings = Settings(
        flight_provider="demo",
        db_path=str(tmp_path / "flights.db"),
        summary_json_path=str(tmp_path / "latest_summary.json"),
        weeks_ahead=3,
    )
    snap = datetime(2026, 12, 31, 13, 0, tzinfo=timezone.utc)

    first = run_daily_collection(settings, collected_at=snap)
    assert first["status"] == "success"
    assert first["pairs_queried"] == 12
    assert first["offers_saved"] > 0

    db = FlightDatabase(settings.resolved_db_path)
    count_after_first = db.get_metadata()["total_offers"]

    # Re-running on the same booking date should upsert cleanly without doubling rows
    second = run_daily_collection(settings, collected_at=snap)
    assert second["status"] == "success"
    assert db.get_metadata()["total_offers"] == count_after_first
    assert settings.resolved_summary_json_path.exists()


def test_seed_demo_history_populates_multi_day_data(tmp_path: Path) -> None:
    settings = Settings(
        flight_provider="demo",
        db_path=str(tmp_path / "flights.db"),
        summary_json_path=str(tmp_path / "latest_summary.json"),
        weeks_ahead=4,
    )
    result = seed_demo_history(
        settings,
        days_back=21,
        weeks_ahead=4,
        end_date=date(2026, 12, 31),
    )
    assert result["days_seeded"] == 22
    assert result["offers_saved"] > 500
    db = FlightDatabase(settings.resolved_db_path)
    meta = db.get_metadata()
    assert meta["days_tracked"] == 22
    assert len(meta["airlines"]) >= 4
