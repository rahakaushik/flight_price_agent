"""Command-line interface for the Airline Ticket Price Agent."""

from __future__ import annotations

import argparse
import json
import logging
import sys

import uvicorn

from flight_agent.analytics import build_dashboard_analytics
from flight_agent.collector import run_daily_collection, seed_demo_history
from flight_agent.config import get_settings
from flight_agent.database import FlightDatabase


def _configure_logging(verbose: bool = False) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    # Prevent httpx from logging full request URLs containing query-param API keys
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="flight-agent",
        description="IND <-> PHL Airline Ticket Price Tracking & Booking Optimization Agent",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging")
    sub = parser.add_subparsers(dest="command", required=True)

    p_collect = sub.add_parser("collect", help="Run today's flight price collection sweep")
    p_collect.add_argument(
        "--provider",
        choices=["auto", "serpapi", "amadeus", "fast_flights", "demo"],
        default=None,
        help="Override configured flight provider",
    )
    p_collect.add_argument("--weeks", type=int, default=None, help="Weeks ahead to scan")

    p_seed = sub.add_parser("seed-demo", help="Seed historical demo data for immediate dashboard previews")
    p_seed.add_argument("--days", type=int, default=42, help="Number of historical days to generate")
    p_seed.add_argument("--weeks", type=int, default=8, help="Number of upcoming weekends to track")

    p_rec = sub.add_parser("recommend", help="Print current booking recommendations to stdout")
    p_rec.add_argument("--all-stops", action="store_true", help="Include connecting flights")
    p_rec.add_argument("--all-times", action="store_true", help="Include non-evening flights")
    p_rec.add_argument("--json", action="store_true", dest="as_json", help="Output raw JSON")

    sub.add_parser("export-json", help="Export latest analytics summary JSON")

    p_serve = sub.add_parser("serve", help="Start the FastAPI interactive dashboard server")
    p_serve.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    p_serve.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    p_serve.add_argument("--reload", action="store_true", help="Enable auto-reload")

    args = parser.parse_args(argv)
    _configure_logging(args.verbose)
    settings = get_settings()

    if args.command == "collect":
        result = run_daily_collection(
            settings,
            provider_override=args.provider,
            weeks_ahead=args.weeks,
        )
        print(json.dumps(result, indent=2))
        return 0 if result["status"] in ("success", "partial") else 1

    if args.command == "seed-demo":
        result = seed_demo_history(settings, days_back=args.days, weeks_ahead=args.weeks)
        print(json.dumps(result, indent=2))
        return 0

    if args.command == "recommend":
        db = FlightDatabase(settings.resolved_db_path)
        data = build_dashboard_analytics(
            db,
            nonstop_only=not args.all_stops,
            evening_only=not args.all_times,
        )
        if args.as_json:
            print(json.dumps(data["headline"], indent=2))
            return 0
        h = data["headline"]
        print("=== IND <-> PHL Booking Optimization Summary ===")
        print(f"Recommendation:      {h['summary']}")
        print(f"Best Booking Day:    {h['best_booking_day']}")
        print(f"Best Advance Window: {h['best_advance_window']}")
        print(f"Best Trip Combo:     {h['best_trip_combo']}")
        print("\nTop Upcoming Weekend Deals:")
        for rec in data["upcoming_recommendations"][:8]:
            print(
                f"  [{rec['action']:9s}] {rec['outbound_date']} -> {rec['return_date']} ({rec['trip_combo']}) | "
                f"${rec['current_best_price']:6.0f} | {rec['current_best_airline']} @ {rec['current_best_departure_time']} | "
                f"Score {rec['optimization_score']:.0f}"
            )
        return 0

    if args.command == "export-json":
        db = FlightDatabase(settings.resolved_db_path)
        data = build_dashboard_analytics(db)
        out = db.export_summary_json(settings.resolved_summary_json_path, data)
        print(f"Exported summary to {out}")
        return 0

    if args.command == "serve":
        uvicorn.run(
            "flight_agent.web.app:app",
            host=args.host,
            port=args.port,
            reload=args.reload,
        )
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
