"""FastAPI backend for the IND <-> PHL Airline Ticket Price Agent dashboard."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from flight_agent.analytics import build_dashboard_analytics
from flight_agent.collector import run_daily_collection, seed_demo_history
from flight_agent.config import Settings, get_settings
from flight_agent.database import FlightDatabase
from flight_agent.providers import get_provider_status

STATIC_DIR = Path(__file__).resolve().parent / "static"


class CollectRequest(BaseModel):
    provider: str | None = None
    weeks_ahead: int | None = None


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    app = FastAPI(
        title="IND <-> PHL Airline Ticket Price Agent",
        description="Daily flight price tracking and booking optimization dashboard for Indianapolis to Philadelphia weekend evening nonstop flights.",
        version="0.1.0",
    )

    def _cfg() -> Settings:
        return settings or get_settings()

    def _db() -> FlightDatabase:
        return FlightDatabase(_cfg().resolved_db_path)

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        cfg = _cfg()
        db = _db()
        return {
            "status": "ok",
            "route": f"{cfg.origin_airport} -> {cfg.destination_airport}",
            "db_path": str(cfg.resolved_db_path),
            "metadata": db.get_metadata(),
        }

    @app.get("/api/providers")
    def providers() -> dict[str, Any]:
        cfg = _cfg()
        return {
            "configured_mode": cfg.flight_provider,
            "allow_demo_fallback": cfg.allow_demo_fallback,
            "providers": get_provider_status(cfg),
        }

    @app.get("/api/runs")
    def recent_runs(limit: int = Query(default=15, ge=1, le=100)) -> dict[str, Any]:
        db = _db()
        return {"runs": db.fetch_recent_runs(limit=limit)}

    @app.get("/api/analytics")
    def analytics(
        trip_combo: str = Query(default="ALL"),
        airline: str = Query(default="ALL"),
        nonstop_only: bool = Query(default=True),
        evening_only: bool = Query(default=True),
        include_synthetic: bool = Query(default=False),
        selected_trip: str | None = Query(default=None),
    ) -> dict[str, Any]:
        db = _db()
        return build_dashboard_analytics(
            db,
            trip_combo=trip_combo,
            airline=airline,
            nonstop_only=nonstop_only,
            evening_only=evening_only,
            include_synthetic=include_synthetic,
            selected_trip=selected_trip,
        )

    @app.get("/api/offers")
    def offers(
        trip_combo: str = Query(default="ALL"),
        airline: str = Query(default="ALL"),
        nonstop_only: bool = Query(default=False),
        evening_only: bool = Query(default=False),
        include_synthetic: bool = Query(default=False),
        outbound_date: str | None = Query(default=None),
        return_date: str | None = Query(default=None),
        limit: int = Query(default=200, ge=1, le=2000),
    ) -> dict[str, Any]:
        db = _db()
        rows = db.fetch_offers(
            trip_combo=trip_combo,
            airline=airline,
            nonstop_only=nonstop_only,
            evening_only=evening_only,
            include_synthetic=include_synthetic,
            outbound_date=outbound_date,
            return_date=return_date,
        )
        rows.reverse()  # most recent first
        return {"count": len(rows), "offers": rows[:limit]}

    @app.post("/api/collect")
    def trigger_collect(body: CollectRequest | None = None) -> dict[str, Any]:
        cfg = _cfg()
        req = body or CollectRequest()
        try:
            return run_daily_collection(
                cfg,
                provider_override=req.provider,
                weeks_ahead=req.weeks_ahead,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/seed-demo")
    def trigger_seed_demo(days: int = Query(default=42, ge=7, le=120)) -> dict[str, Any]:
        cfg = _cfg()
        return seed_demo_history(cfg, days_back=days, weeks_ahead=cfg.weeks_ahead)

    return app


app = create_app()
