"""Daily collection orchestrator and trip schedule generator."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any

from flight_agent.analytics import build_dashboard_analytics, score_offers
from flight_agent.config import Settings, get_settings
from flight_agent.database import FlightDatabase
from flight_agent.models import FlightOffer, TripPair
from flight_agent.providers import build_provider_chain
from flight_agent.providers.demo_provider import DemoFlightsProvider

logger = logging.getLogger(__name__)


def generate_weekend_trip_pairs(
    *,
    origin: str = "IND",
    destination: str = "PHL",
    start_date: date | None = None,
    weeks_ahead: int = 8,
) -> list[TripPair]:
    """Generate all (Thu|Fri) -> (Sun|Mon) weekend round-trip pairs for upcoming weeks."""
    ref = start_date or date.today()
    # Find next Thursday on or after tomorrow (at least 1 day ahead)
    first_possible = ref + timedelta(days=1)
    days_until_thu = (3 - first_possible.weekday()) % 7
    first_thu = first_possible + timedelta(days=days_until_thu)

    pairs: list[TripPair] = []
    for week_idx in range(weeks_ahead):
        thu = first_thu + timedelta(days=7 * week_idx)
        fri = thu + timedelta(days=1)
        sun = thu + timedelta(days=3)
        mon = thu + timedelta(days=4)

        for outbound in (thu, fri):
            for ret in (sun, mon):
                pairs.append(
                    TripPair(
                        origin=origin,
                        destination=destination,
                        outbound_date=outbound,
                        return_date=ret,
                    )
                )
    return pairs


def run_daily_collection(
    settings: Settings | None = None,
    *,
    provider_override: str | None = None,
    weeks_ahead: int | None = None,
    collected_at: datetime | None = None,
) -> dict[str, Any]:
    """Execute a daily flight price collection sweep across all upcoming Thu/Fri -> Sun/Mon combos."""
    cfg = settings or get_settings()
    db = FlightDatabase(cfg.resolved_db_path)
    now = collected_at or datetime.now(timezone.utc)
    horizon = weeks_ahead or cfg.weeks_ahead

    pairs = generate_weekend_trip_pairs(
        origin=cfg.origin_airport,
        destination=cfg.destination_airport,
        start_date=now.date(),
        weeks_ahead=horizon,
    )

    chain = build_provider_chain(cfg, provider_override=provider_override)
    run_id = db.start_run(provider_used=chain[0].name, started_at=now)

    total_saved = 0
    history_saved = 0
    providers_used: set[str] = set()
    errors: list[str] = []

    for pair in pairs:
        pair_offers: list[FlightOffer] = []
        used_provider = None
        for provider in chain:
            try:
                provider.last_price_history = []
                provider.last_price_insight = None
                fetched = provider.search_round_trip(
                    pair,
                    now,
                    evening_start_hour=cfg.evening_start_hour,
                    evening_end_hour=cfg.evening_end_hour,
                )
                if fetched:
                    pair_offers = fetched
                    used_provider = provider
                    providers_used.add(provider.name)
                    break
            except Exception as exc:
                msg = f"{provider.name} failed for {pair.outbound_date}->{pair.return_date}: {exc}"
                logger.warning(msg)
                errors.append(msg)
                continue

        if pair_offers:
            score_offers(pair_offers)
            total_saved += db.save_offers(pair_offers, run_id=run_id)
        if used_provider is not None:
            if used_provider.last_price_history:
                history_saved += db.save_price_history(used_provider.last_price_history, run_id=run_id)
            if used_provider.last_price_insight is not None:
                db.save_price_insight(used_provider.last_price_insight, run_id=run_id)

    finished_at = datetime.now(timezone.utc)
    used_label = ",".join(sorted(providers_used)) if providers_used else chain[0].name
    if total_saved > 0 and not errors:
        status = "success"
    elif total_saved > 0:
        status = "partial"
    else:
        status = "failed"

    notes = f"Saved {total_saved} offers across {len(pairs)} date pairs."
    if history_saved:
        notes += f" Captured {history_saved} Google 60d history points."
    if errors:
        notes += f" Fallbacks/errors: {len(errors)} (first: {errors[0][:140]})"

    db.finish_run(
        run_id,
        finished_at=finished_at,
        provider_used=used_label,
        status=status,
        pairs_queried=len(pairs),
        offers_saved=total_saved,
        notes=notes,
    )

    # Export summary JSON snapshot for GitHub Actions & quick inspection
    include_syn = used_label == "demo"
    summary = build_dashboard_analytics(db, include_synthetic=include_syn, today=now.date())
    db.export_summary_json(cfg.resolved_summary_json_path, summary)

    return {
        "run_id": run_id,
        "status": status,
        "provider_used": used_label,
        "pairs_queried": len(pairs),
        "offers_saved": total_saved,
        "history_points_saved": history_saved,
        "notes": notes,
    }


def seed_demo_history(
    settings: Settings | None = None,
    *,
    days_back: int = 42,
    weeks_ahead: int = 8,
    end_date: date | None = None,
) -> dict[str, Any]:
    """Backfill realistic daily demo snapshots so all charts & recommendations work immediately."""
    cfg = settings or get_settings()
    db = FlightDatabase(cfg.resolved_db_path)
    demo = DemoFlightsProvider()

    anchor_end = end_date or date.today()
    # Generate target weekend pairs from anchor_end forward (plus 2 recent weekends for richer history)
    target_pairs = generate_weekend_trip_pairs(
        origin=cfg.origin_airport,
        destination=cfg.destination_airport,
        start_date=anchor_end - timedelta(days=14),
        weeks_ahead=weeks_ahead + 2,
    )

    started = datetime.now(timezone.utc)
    run_id = db.start_run(
        provider_used="demo",
        started_at=started,
        notes=f"Seeded {days_back}-day historical demo dataset",
    )

    total_saved = 0
    for day_offset in range(days_back, -1, -1):
        snap_date = anchor_end - timedelta(days=day_offset)
        snap_dt = datetime(snap_date.year, snap_date.month, snap_date.day, 13, 0, tzinfo=timezone.utc)
        day_offers: list[FlightOffer] = []

        for pair in target_pairs:
            days_until = (pair.outbound_date - snap_date).days
            if 1 <= days_until <= 90:
                day_offers.extend(
                    demo.search_round_trip(
                        pair,
                        snap_dt,
                        evening_start_hour=cfg.evening_start_hour,
                        evening_end_hour=cfg.evening_end_hour,
                    )
                )

        if day_offers:
            score_offers(day_offers)
            total_saved += db.save_offers(day_offers, run_id=run_id)

    db.finish_run(
        run_id,
        finished_at=datetime.now(timezone.utc),
        provider_used="demo",
        status="success",
        pairs_queried=len(target_pairs) * (days_back + 1),
        offers_saved=total_saved,
        notes=f"Seeded {days_back + 1} daily snapshots ({total_saved} synthetic offers).",
    )

    summary = build_dashboard_analytics(db, include_synthetic=True, today=anchor_end)
    db.export_summary_json(cfg.resolved_summary_json_path, summary)

    return {
        "run_id": run_id,
        "days_seeded": days_back + 1,
        "offers_saved": total_saved,
        "db_path": str(cfg.resolved_db_path),
        "summary_path": str(cfg.resolved_summary_json_path),
    }
