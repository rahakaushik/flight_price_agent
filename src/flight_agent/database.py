"""SQLite persistence layer for flight price snapshots and collection runs."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterator

from flight_agent.models import CollectionRun, FlightOffer, PriceHistoryPoint, TripPriceInsight

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS collection_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    provider_used TEXT NOT NULL,
    status TEXT NOT NULL,
    pairs_queried INTEGER NOT NULL DEFAULT 0,
    offers_saved INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS flight_offers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER REFERENCES collection_runs(id),
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    outbound_date TEXT NOT NULL,
    return_date TEXT NOT NULL,
    trip_combo TEXT NOT NULL,
    airline TEXT NOT NULL,
    flight_numbers TEXT NOT NULL DEFAULT '',
    price_usd REAL NOT NULL,
    currency TEXT NOT NULL DEFAULT 'USD',
    outbound_departure_time TEXT NOT NULL,
    outbound_arrival_time TEXT NOT NULL DEFAULT '',
    outbound_departure_hour INTEGER NOT NULL,
    outbound_stops INTEGER NOT NULL,
    outbound_duration_minutes INTEGER NOT NULL DEFAULT 0,
    return_departure_time TEXT NOT NULL DEFAULT '',
    return_arrival_time TEXT NOT NULL DEFAULT '',
    return_departure_hour INTEGER,
    return_stops INTEGER NOT NULL DEFAULT 0,
    return_duration_minutes INTEGER NOT NULL DEFAULT 0,
    is_nonstop INTEGER NOT NULL,
    is_evening_outbound INTEGER NOT NULL,
    is_evening_return INTEGER NOT NULL DEFAULT 0,
    is_evening_both INTEGER NOT NULL DEFAULT 0,
    time_bucket TEXT NOT NULL,
    provider TEXT NOT NULL,
    is_synthetic INTEGER NOT NULL DEFAULT 0,
    deep_link TEXT NOT NULL DEFAULT '',
    collected_at TEXT NOT NULL,
    booking_date TEXT NOT NULL,
    booking_day_of_week INTEGER NOT NULL,
    booking_day_name TEXT NOT NULL,
    days_before_departure INTEGER NOT NULL,
    optimization_score REAL NOT NULL DEFAULT 0.0,
    UNIQUE(
        booking_date,
        origin,
        destination,
        outbound_date,
        return_date,
        airline,
        outbound_departure_time,
        outbound_stops,
        provider
    )
);

CREATE INDEX IF NOT EXISTS idx_offers_trip_booking
    ON flight_offers(outbound_date, return_date, booking_date);

CREATE INDEX IF NOT EXISTS idx_offers_criteria
    ON flight_offers(trip_combo, is_nonstop, is_evening_outbound, booking_day_of_week);

CREATE INDEX IF NOT EXISTS idx_offers_booking_date
    ON flight_offers(booking_date, provider, is_synthetic);

CREATE TABLE IF NOT EXISTS price_history_points (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER REFERENCES collection_runs(id),
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    outbound_date TEXT NOT NULL,
    return_date TEXT NOT NULL,
    trip_combo TEXT NOT NULL,
    history_date TEXT NOT NULL,
    booking_day_of_week INTEGER NOT NULL,
    booking_day_name TEXT NOT NULL,
    days_before_departure INTEGER NOT NULL,
    lowest_price_usd REAL NOT NULL,
    provider TEXT NOT NULL DEFAULT 'serpapi',
    collected_at TEXT NOT NULL,
    UNIQUE(origin, destination, outbound_date, return_date, history_date, provider)
);

CREATE INDEX IF NOT EXISTS idx_history_trip_date
    ON price_history_points(outbound_date, return_date, history_date);

CREATE TABLE IF NOT EXISTS trip_price_insights (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER REFERENCES collection_runs(id),
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    outbound_date TEXT NOT NULL,
    return_date TEXT NOT NULL,
    trip_combo TEXT NOT NULL,
    observed_date TEXT NOT NULL,
    lowest_price_usd REAL NOT NULL,
    price_level TEXT NOT NULL DEFAULT '',
    typical_low_usd REAL,
    typical_high_usd REAL,
    provider TEXT NOT NULL DEFAULT 'serpapi',
    collected_at TEXT NOT NULL,
    UNIQUE(origin, destination, outbound_date, return_date, observed_date, provider)
);
"""


class FlightDatabase:
    """Thin SQLite repository for daily price observations and analytics queries."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        # Single-file DELETE journal mode commits cleanly in GitHub Actions without -wal/-shm files
        conn.execute("PRAGMA journal_mode=DELETE;")
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)

    def start_run(self, provider_used: str, started_at: datetime, notes: str = "") -> int:
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO collection_runs (started_at, provider_used, status, notes)
                VALUES (?, ?, 'running', ?)
                """,
                (started_at.isoformat(), provider_used, notes),
            )
            return int(cur.lastrowid)

    def finish_run(
        self,
        run_id: int,
        *,
        finished_at: datetime,
        provider_used: str,
        status: str,
        pairs_queried: int,
        offers_saved: int,
        notes: str = "",
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE collection_runs
                SET finished_at = ?, provider_used = ?, status = ?,
                    pairs_queried = ?, offers_saved = ?, notes = ?
                WHERE id = ?
                """,
                (
                    finished_at.isoformat(),
                    provider_used,
                    status,
                    pairs_queried,
                    offers_saved,
                    notes,
                    run_id,
                ),
            )

    def save_offers(self, offers: list[FlightOffer], run_id: int | None = None) -> int:
        if not offers:
            return 0
        rows = [
            (
                run_id,
                o.origin,
                o.destination,
                o.outbound_date.isoformat(),
                o.return_date.isoformat(),
                o.trip_combo,
                o.airline,
                o.flight_numbers,
                o.price_usd,
                o.currency,
                o.outbound_departure_time,
                o.outbound_arrival_time,
                o.outbound_departure_hour,
                o.outbound_stops,
                o.outbound_duration_minutes,
                o.return_departure_time,
                o.return_arrival_time,
                o.return_departure_hour,
                o.return_stops,
                o.return_duration_minutes,
                int(o.is_nonstop),
                int(o.is_evening_outbound),
                int(o.is_evening_return),
                int(o.is_evening_both),
                o.time_bucket,
                o.provider,
                int(o.is_synthetic),
                o.deep_link,
                o.collected_at.isoformat(),
                o.booking_date.isoformat(),
                o.booking_day_of_week,
                o.booking_day_name,
                o.days_before_departure,
                o.optimization_score,
            )
            for o in offers
        ]
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO flight_offers (
                    run_id, origin, destination, outbound_date, return_date, trip_combo,
                    airline, flight_numbers, price_usd, currency,
                    outbound_departure_time, outbound_arrival_time, outbound_departure_hour,
                    outbound_stops, outbound_duration_minutes,
                    return_departure_time, return_arrival_time, return_departure_hour,
                    return_stops, return_duration_minutes,
                    is_nonstop, is_evening_outbound, is_evening_return, is_evening_both,
                    time_bucket, provider, is_synthetic, deep_link,
                    collected_at, booking_date, booking_day_of_week, booking_day_name,
                    days_before_departure, optimization_score
                ) VALUES (
                    ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?,
                    ?, ?, ?,
                    ?, ?,
                    ?, ?, ?,
                    ?, ?,
                    ?, ?, ?, ?,
                    ?, ?, ?, ?,
                    ?, ?, ?, ?,
                    ?, ?
                )
                """,
                rows,
            )
        return len(rows)

    def clear_synthetic_offers(self) -> int:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM flight_offers WHERE is_synthetic = 1")
            conn.execute("DELETE FROM collection_runs WHERE provider_used = 'demo'")
            return cur.rowcount

    def save_price_history(
        self,
        points: list[PriceHistoryPoint],
        run_id: int | None = None,
    ) -> int:
        if not points:
            return 0
        rows = [
            (
                run_id,
                p.origin,
                p.destination,
                p.outbound_date.isoformat(),
                p.return_date.isoformat(),
                p.trip_combo,
                p.history_date.isoformat(),
                p.booking_day_of_week,
                p.booking_day_name,
                p.days_before_departure,
                p.lowest_price_usd,
                p.provider,
                p.collected_at.isoformat(),
            )
            for p in points
        ]
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO price_history_points (
                    run_id, origin, destination, outbound_date, return_date, trip_combo,
                    history_date, booking_day_of_week, booking_day_name,
                    days_before_departure, lowest_price_usd, provider, collected_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
        return len(rows)

    def save_price_insight(
        self,
        insight: TripPriceInsight | None,
        run_id: int | None = None,
    ) -> int:
        if insight is None:
            return 0
        with self.connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO trip_price_insights (
                    run_id, origin, destination, outbound_date, return_date, trip_combo,
                    observed_date, lowest_price_usd, price_level,
                    typical_low_usd, typical_high_usd, provider, collected_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    insight.origin,
                    insight.destination,
                    insight.outbound_date.isoformat(),
                    insight.return_date.isoformat(),
                    insight.trip_combo,
                    insight.observed_date.isoformat(),
                    insight.lowest_price_usd,
                    insight.price_level,
                    insight.typical_low_usd,
                    insight.typical_high_usd,
                    insight.provider,
                    insight.collected_at.isoformat(),
                ),
            )
        return 1

    def fetch_price_history(
        self,
        *,
        trip_combo: str | None = None,
        outbound_date: str | None = None,
        return_date: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = ["1=1"]
        params: list[Any] = []
        if trip_combo and trip_combo != "ALL":
            clauses.append("trip_combo = ?")
            params.append(trip_combo)
        if outbound_date:
            clauses.append("outbound_date = ?")
            params.append(outbound_date)
        if return_date:
            clauses.append("return_date = ?")
            params.append(return_date)
        sql = f"""
            SELECT *
            FROM price_history_points
            WHERE {' AND '.join(clauses)}
            ORDER BY history_date ASC, outbound_date ASC
        """
        with self.connect() as conn:
            return [dict(row) for row in conn.execute(sql, params).fetchall()]

    def fetch_latest_price_insights(self) -> dict[tuple[str, str], dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT *
                FROM trip_price_insights
                ORDER BY observed_date ASC, id ASC
                """
            ).fetchall()
        latest: dict[tuple[str, str], dict[str, Any]] = {}
        for row in rows:
            d = dict(row)
            latest[(d["outbound_date"], d["return_date"])] = d
        return latest

    def fetch_offers(
        self,
        *,
        origin: str | None = None,
        destination: str | None = None,
        trip_combo: str | None = None,
        airline: str | None = None,
        nonstop_only: bool = False,
        evening_only: bool = False,
        include_synthetic: bool = True,
        outbound_date: str | None = None,
        return_date: str | None = None,
        min_outbound_date: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = ["1=1"]
        params: list[Any] = []

        if origin:
            clauses.append("origin = ?")
            params.append(origin.upper())
        if destination:
            clauses.append("destination = ?")
            params.append(destination.upper())
        if trip_combo and trip_combo != "ALL":
            clauses.append("trip_combo = ?")
            params.append(trip_combo)
        if airline and airline != "ALL":
            clauses.append("airline = ?")
            params.append(airline)
        if nonstop_only:
            clauses.append("is_nonstop = 1")
        if evening_only:
            clauses.append("is_evening_outbound = 1")
        if not include_synthetic:
            clauses.append("is_synthetic = 0")
        if outbound_date:
            clauses.append("outbound_date = ?")
            params.append(outbound_date)
        if return_date:
            clauses.append("return_date = ?")
            params.append(return_date)
        if min_outbound_date:
            clauses.append("outbound_date >= ?")
            params.append(min_outbound_date)

        sql = f"""
            SELECT *
            FROM flight_offers
            WHERE {' AND '.join(clauses)}
            ORDER BY booking_date ASC, outbound_date ASC, price_usd ASC
        """
        with self.connect() as conn:
            return [dict(row) for row in conn.execute(sql, params).fetchall()]

    def fetch_recent_runs(self, limit: int = 15) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM collection_runs
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_metadata(self) -> dict[str, Any]:
        with self.connect() as conn:
            summary = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_offers,
                    COUNT(DISTINCT booking_date) AS days_tracked,
                    MIN(booking_date) AS first_booking_date,
                    MAX(booking_date) AS last_booking_date,
                    SUM(CASE WHEN is_synthetic = 0 THEN 1 ELSE 0 END) AS live_offers,
                    SUM(CASE WHEN is_synthetic = 1 THEN 1 ELSE 0 END) AS synthetic_offers
                FROM flight_offers
                """
            ).fetchone()
            history_summary = conn.execute(
                """
                SELECT
                    COUNT(*) AS history_points,
                    COUNT(DISTINCT history_date) AS history_days,
                    MIN(history_date) AS first_history_date,
                    MAX(history_date) AS last_history_date
                FROM price_history_points
                """
            ).fetchone()
            airlines = [
                r["airline"]
                for r in conn.execute(
                    "SELECT DISTINCT airline FROM flight_offers WHERE is_synthetic = 0 ORDER BY airline ASC"
                ).fetchall()
            ]
            if not airlines:
                airlines = [
                    r["airline"]
                    for r in conn.execute(
                        "SELECT DISTINCT airline FROM flight_offers ORDER BY airline ASC"
                    ).fetchall()
                ]
            upcoming_trips = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT DISTINCT outbound_date, return_date, trip_combo
                    FROM flight_offers
                    WHERE outbound_date >= ?
                    ORDER BY outbound_date ASC, return_date ASC
                    """,
                    (date.today().isoformat(),),
                ).fetchall()
            ]
        return {
            "total_offers": int(summary["total_offers"] or 0),
            "days_tracked": int(summary["days_tracked"] or 0),
            "first_booking_date": summary["first_booking_date"],
            "last_booking_date": summary["last_booking_date"],
            "live_offers": int(summary["live_offers"] or 0),
            "synthetic_offers": int(summary["synthetic_offers"] or 0),
            "history_points": int(history_summary["history_points"] or 0),
            "history_days": int(history_summary["history_days"] or 0),
            "first_history_date": history_summary["first_history_date"],
            "last_history_date": history_summary["last_history_date"],
            "airlines": airlines,
            "upcoming_trips": upcoming_trips,
        }

    def export_summary_json(self, output_path: Path, payload: dict[str, Any]) -> Path:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
        return output_path
