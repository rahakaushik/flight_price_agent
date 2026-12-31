"""Optimization scoring and booking recommendation analytics for IND <-> PHL."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from statistics import mean, median
from typing import Any

from flight_agent.database import FlightDatabase
from flight_agent.models import WEEKDAY_FULL, FlightOffer, WeekendRecommendation

ADVANCE_BUCKETS: tuple[tuple[str, int, int], ...] = (
    ("0-7d", 0, 7),
    ("8-14d", 8, 14),
    ("15-21d", 15, 21),
    ("22-35d", 22, 35),
    ("36-50d", 36, 50),
    ("51-70d", 51, 70),
    ("71+d", 71, 999),
)

TIME_BUCKET_ORDER = [
    "Morning (5am-12pm)",
    "Afternoon (12pm-5pm)",
    "Evening (5pm-9pm)",
    "Late Evening (9pm-5am)",
]

TRIP_COMBO_ORDER = ["Thu-Sun", "Thu-Mon", "Fri-Sun", "Fri-Mon"]


def compute_optimization_score(
    *,
    price_usd: float,
    is_nonstop: bool,
    outbound_stops: int,
    is_evening_outbound: bool,
    is_evening_both: bool,
    outbound_departure_hour: int,
    min_benchmark_price: float = 140.0,
    max_benchmark_price: float = 460.0,
) -> float:
    """Compute a 0-100 optimization score balancing lowest price, nonstop, and evening preference.

    Weights:
      - Price competitiveness: 50 points
      - Nonstop preference:    30 points
      - Evening departure:     20 points
    """
    span = max(1.0, max_benchmark_price - min_benchmark_price)
    clamped = max(min_benchmark_price, min(max_benchmark_price, price_usd))
    price_score = 50.0 * (1.0 - (clamped - min_benchmark_price) / span)

    if is_nonstop:
        nonstop_score = 30.0
    elif outbound_stops == 1:
        nonstop_score = 8.0
    else:
        nonstop_score = 0.0

    if is_evening_both:
        evening_score = 20.0
    elif is_evening_outbound:
        evening_score = 16.0
    elif 14 <= outbound_departure_hour < 17:
        evening_score = 6.0
    else:
        evening_score = 2.0

    return round(price_score + nonstop_score + evening_score, 1)


def score_offers(offers: list[FlightOffer]) -> list[FlightOffer]:
    """Attach optimization scores to a batch of offers using route-grounded bounds."""
    if not offers:
        return offers
    prices = [o.price_usd for o in offers]
    low = min(140.0, min(prices))
    high = max(440.0, max(prices))
    for offer in offers:
        offer.optimization_score = compute_optimization_score(
            price_usd=offer.price_usd,
            is_nonstop=offer.is_nonstop,
            outbound_stops=offer.outbound_stops,
            is_evening_outbound=offer.is_evening_outbound,
            is_evening_both=offer.is_evening_both,
            outbound_departure_hour=offer.outbound_departure_hour,
            min_benchmark_price=low,
            max_benchmark_price=high,
        )
    return offers


def _percentile_rank(value: float, population: list[float]) -> float:
    if not population:
        return 50.0
    less_or_eq = sum(1 for x in population if x <= value)
    return round(100.0 * (less_or_eq - 1) / max(1, len(population) - 1), 1) if len(population) > 1 else 50.0


def build_dashboard_analytics(
    db: FlightDatabase,
    *,
    trip_combo: str = "ALL",
    airline: str = "ALL",
    nonstop_only: bool = True,
    evening_only: bool = True,
    include_synthetic: bool = False,
    selected_trip: str | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """Compute all dashboard series, breakdowns, and booking recommendations."""
    ref_today = today or date.today()
    meta = db.get_metadata()

    # All offers (unfiltered on nonstop/evening) for flight-time & nonstop comparison charts
    broad_offers = db.fetch_offers(
        trip_combo=trip_combo,
        airline=airline,
        nonstop_only=False,
        evening_only=False,
        include_synthetic=include_synthetic,
    )

    # Filtered offers honoring user's nonstop/evening selection
    filtered_offers = [
        row
        for row in broad_offers
        if (not nonstop_only or row["is_nonstop"] == 1)
        and (not evening_only or row["is_evening_outbound"] == 1)
    ]

    # Real ~60-day Google Flights round-trip price lookback & route insights (from SerpApi)
    history_rows = db.fetch_price_history(trip_combo=trip_combo)
    all_history_rows = db.fetch_price_history()
    insights_map = db.fetch_latest_price_insights()

    # 1. Price by Day of Booking (Monday .. Sunday)
    by_dow_map: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in filtered_offers:
        by_dow_map[int(row["booking_day_of_week"])].append(row)

    hist_dow_map: dict[int, list[float]] = defaultdict(list)
    for hrow in history_rows:
        hist_dow_map[int(hrow["booking_day_of_week"])].append(float(hrow["lowest_price_usd"]))

    by_booking_day: list[dict[str, Any]] = []
    for dow_idx, day_name in enumerate(WEEKDAY_FULL):
        rows = by_dow_map.get(dow_idx, [])
        prices = [float(r["price_usd"]) for r in rows]
        # Best (lowest) daily fare per booking date + trip so averages aren't diluted by expensive cabins
        daily_best_map: dict[tuple[str, str, str], float] = {}
        for r in rows:
            key = (r["booking_date"], r["outbound_date"], r["return_date"])
            p = float(r["price_usd"])
            if key not in daily_best_map or p < daily_best_map[key]:
                daily_best_map[key] = p
        daily_best_prices = list(daily_best_map.values())
        hist_prices = hist_dow_map.get(dow_idx, [])

        by_booking_day.append(
            {
                "day_index": dow_idx,
                "day_name": day_name,
                "short_name": day_name[:3],
                "avg_price": round(mean(prices), 2) if prices else None,
                "best_fare_avg": round(mean(daily_best_prices), 2) if daily_best_prices else None,
                "median_price": round(median(prices), 2) if prices else None,
                "min_price": round(min(prices), 2) if prices else None,
                "google_60d_avg": round(mean(hist_prices), 2) if hist_prices else None,
                "google_60d_min": round(min(hist_prices), 2) if hist_prices else None,
                "sample_count": len(rows),
                "history_sample_count": len(hist_prices),
            }
        )

    valid_booking_days = [d for d in by_booking_day if d["best_fare_avg"] is not None]
    valid_hist_booking_days = [d for d in by_booking_day if d["google_60d_avg"] is not None]
    booking_day_source = "daily_snapshots"
    if len(valid_booking_days) >= 5:
        best_booking_day = min(valid_booking_days, key=lambda d: d["best_fare_avg"])
        worst_booking_day = max(valid_booking_days, key=lambda d: d["best_fare_avg"])
        best_booking_day_val = best_booking_day["best_fare_avg"]
        worst_booking_day_val = worst_booking_day["best_fare_avg"]
    elif valid_hist_booking_days:
        booking_day_source = "google_60d_history"
        best_booking_day = min(valid_hist_booking_days, key=lambda d: d["google_60d_avg"])
        worst_booking_day = max(valid_hist_booking_days, key=lambda d: d["google_60d_avg"])
        best_booking_day_val = best_booking_day["google_60d_avg"]
        worst_booking_day_val = worst_booking_day["google_60d_avg"]
    elif valid_booking_days:
        best_booking_day = min(valid_booking_days, key=lambda d: d["best_fare_avg"])
        worst_booking_day = max(valid_booking_days, key=lambda d: d["best_fare_avg"])
        best_booking_day_val = best_booking_day["best_fare_avg"]
        worst_booking_day_val = worst_booking_day["best_fare_avg"]
    else:
        best_booking_day = None
        worst_booking_day = None
        best_booking_day_val = None
        worst_booking_day_val = None

    # 2. Price by Time of Flight (use broad_offers so Morning/Afternoon/Evening & Nonstop vs 1-stop are always visible)
    bucket_nonstop: dict[str, list[float]] = defaultdict(list)
    bucket_connecting: dict[str, list[float]] = defaultdict(list)
    hour_nonstop: dict[int, list[float]] = defaultdict(list)
    hour_connecting: dict[int, list[float]] = defaultdict(list)

    for row in broad_offers:
        bucket = row["time_bucket"]
        hour = int(row["outbound_departure_hour"])
        price = float(row["price_usd"])
        if row["is_nonstop"] == 1:
            bucket_nonstop[bucket].append(price)
            hour_nonstop[hour].append(price)
        else:
            bucket_connecting[bucket].append(price)
            hour_connecting[hour].append(price)

    by_time_bucket = []
    for bucket in TIME_BUCKET_ORDER:
        ns = bucket_nonstop.get(bucket, [])
        conn = bucket_connecting.get(bucket, [])
        all_p = ns + conn
        by_time_bucket.append(
            {
                "time_bucket": bucket,
                "is_evening": bucket.startswith("Evening") or bucket.startswith("Late Evening"),
                "nonstop_avg": round(mean(ns), 2) if ns else None,
                "nonstop_min": round(min(ns), 2) if ns else None,
                "connecting_avg": round(mean(conn), 2) if conn else None,
                "connecting_min": round(min(conn), 2) if conn else None,
                "overall_avg": round(mean(all_p), 2) if all_p else None,
                "sample_count": len(all_p),
            }
        )

    hours_present = sorted(set(hour_nonstop.keys()) | set(hour_connecting.keys()))
    by_departure_hour = [
        {
            "hour": h,
            "label": f"{h:02d}:00",
            "is_evening": h >= 17,
            "nonstop_avg": round(mean(hour_nonstop[h]), 2) if hour_nonstop[h] else None,
            "nonstop_min": round(min(hour_nonstop[h]), 2) if hour_nonstop[h] else None,
            "connecting_avg": round(mean(hour_connecting[h]), 2) if hour_connecting[h] else None,
            "sample_count": len(hour_nonstop[h]) + len(hour_connecting[h]),
        }
        for h in hours_present
    ]

    # 3. Price by Trip Combo (Thu-Sun, Thu-Mon, Fri-Sun, Fri-Mon)
    combo_source = db.fetch_offers(
        airline=airline,
        nonstop_only=nonstop_only,
        evening_only=evening_only,
        include_synthetic=include_synthetic,
    )
    combo_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in combo_source:
        combo_map[row["trip_combo"]].append(row)

    combo_hist_map: dict[str, list[float]] = defaultdict(list)
    for hrow in all_history_rows:
        combo_hist_map[hrow["trip_combo"]].append(float(hrow["lowest_price_usd"]))

    by_trip_combo = []
    for combo in TRIP_COMBO_ORDER:
        rows = combo_map.get(combo, [])
        prices = [float(r["price_usd"]) for r in rows]
        hist_p = combo_hist_map.get(combo, [])
        best_row = min(rows, key=lambda r: float(r["price_usd"])) if rows else None
        by_trip_combo.append(
            {
                "trip_combo": combo,
                "avg_price": round(mean(prices), 2) if prices else None,
                "min_price": round(min(prices), 2) if prices else None,
                "median_price": round(median(prices), 2) if prices else None,
                "google_60d_avg": round(mean(hist_p), 2) if hist_p else None,
                "google_60d_min": round(min(hist_p), 2) if hist_p else None,
                "best_airline": best_row["airline"] if best_row else None,
                "sample_count": len(rows),
                "history_sample_count": len(hist_p),
            }
        )
    valid_combos = [c for c in by_trip_combo if c["avg_price"] is not None]
    best_combo = min(valid_combos, key=lambda c: c["avg_price"]) if valid_combos else None

    # 4. Price Variation Over Time (by booking_date + Google Flights 60-day lookback)
    # If selected_trip="YYYY-MM-DD|YYYY-MM-DD", scope time-series to that specific weekend; else aggregate all upcoming
    trip_series_source = filtered_offers
    history_series_source = history_rows
    if selected_trip and "|" in selected_trip:
        sel_out, sel_ret = selected_trip.split("|", 1)
        scoped = [
            r
            for r in filtered_offers
            if r["outbound_date"] == sel_out and r["return_date"] == sel_ret
        ]
        if scoped:
            trip_series_source = scoped
        scoped_hist = [
            h
            for h in history_rows
            if h["outbound_date"] == sel_out and h["return_date"] == sel_ret
        ]
        if scoped_hist:
            history_series_source = scoped_hist

    date_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in trip_series_source:
        date_map[row["booking_date"]].append(row)

    hist_date_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for hrow in history_series_source:
        hist_date_map[hrow["history_date"]].append(hrow)

    all_series_dates = sorted(set(date_map.keys()) | set(hist_date_map.keys()))
    price_over_time = []
    for bdate in all_series_dates:
        rows = date_map.get(bdate, [])
        hrows = hist_date_map.get(bdate, [])
        prices = [float(r["price_usd"]) for r in rows]
        hprices = [float(h["lowest_price_usd"]) for h in hrows]

        per_trip_min: dict[tuple[str, str], float] = {}
        for r in rows:
            k = (r["outbound_date"], r["return_date"])
            p = float(r["price_usd"])
            if k not in per_trip_min or p < per_trip_min[k]:
                per_trip_min[k] = p
        best_avg = mean(per_trip_min.values()) if per_trip_min else (mean(prices) if prices else None)
        day_label = (
            rows[0]["booking_day_name"][:3]
            if rows
            else hrows[0]["booking_day_name"][:3]
        )
        price_over_time.append(
            {
                "booking_date": bdate,
                "booking_day": day_label,
                "min_price": round(min(prices), 2) if prices else None,
                "best_trip_avg": round(best_avg, 2) if best_avg is not None else None,
                "avg_price": round(mean(prices), 2) if prices else None,
                "max_price": round(max(prices), 2) if prices else None,
                "google_60d_min": round(min(hprices), 2) if hprices else None,
                "google_60d_avg": round(mean(hprices), 2) if hprices else None,
                "sample_count": len(rows) + len(hrows),
            }
        )

    # 5. Advance Purchase Curve (Price vs Days Before Departure)
    adv_buckets: dict[str, list[float]] = defaultdict(list)
    for row in filtered_offers:
        days_out = int(row["days_before_departure"])
        if days_out < 0:
            continue
        for label, lo, hi in ADVANCE_BUCKETS:
            if lo <= days_out <= hi:
                adv_buckets[label].append(float(row["price_usd"]))
                break

    hist_adv_buckets: dict[str, list[float]] = defaultdict(list)
    for hrow in history_rows:
        days_out = int(hrow["days_before_departure"])
        if days_out < 0:
            continue
        for label, lo, hi in ADVANCE_BUCKETS:
            if lo <= days_out <= hi:
                hist_adv_buckets[label].append(float(hrow["lowest_price_usd"]))
                break

    by_advance_window = []
    for label, lo, hi in ADVANCE_BUCKETS:
        vals = adv_buckets.get(label, [])
        hvals = hist_adv_buckets.get(label, [])
        by_advance_window.append(
            {
                "window": label,
                "min_days": lo,
                "max_days": hi,
                "avg_price": round(mean(vals), 2) if vals else None,
                "min_price": round(min(vals), 2) if vals else None,
                "google_60d_avg": round(mean(hvals), 2) if hvals else None,
                "google_60d_min": round(min(hvals), 2) if hvals else None,
                "sample_count": len(vals),
                "history_sample_count": len(hvals),
            }
        )
    valid_windows = [w for w in by_advance_window if w["avg_price"] is not None]
    valid_hist_windows = [w for w in by_advance_window if w["google_60d_avg"] is not None]
    advance_window_source = "daily_snapshots"
    if len(date_map) >= 7 and len(valid_windows) >= 3:
        best_advance_window = min(valid_windows, key=lambda w: w["avg_price"])
        best_advance_window_val = best_advance_window["avg_price"]
    elif valid_hist_windows:
        advance_window_source = "google_60d_history"
        best_advance_window = min(valid_hist_windows, key=lambda w: w["google_60d_avg"])
        best_advance_window_val = best_advance_window["google_60d_avg"]
    elif valid_windows:
        best_advance_window = min(valid_windows, key=lambda w: w["avg_price"])
        best_advance_window_val = best_advance_window["avg_price"]
    else:
        best_advance_window = None
        best_advance_window_val = None

    # 6. Upcoming Weekend Trip Recommendations
    upcoming_by_trip: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in filtered_offers:
        if row["outbound_date"] >= ref_today.isoformat():
            upcoming_by_trip[(row["outbound_date"], row["return_date"])].append(row)

    history_by_trip: dict[tuple[str, str], dict[str, float]] = defaultdict(dict)
    for hrow in all_history_rows:
        tk = (hrow["outbound_date"], hrow["return_date"])
        hdate = hrow["history_date"]
        hp = float(hrow["lowest_price_usd"])
        if hdate not in history_by_trip[tk] or hp < history_by_trip[tk][hdate]:
            history_by_trip[tk][hdate] = hp

    recommendations: list[dict[str, Any]] = []
    for (out_str, ret_str), rows in sorted(upcoming_by_trip.items()):
        latest_date = max(r["booking_date"] for r in rows)
        latest_rows = [r for r in rows if r["booking_date"] == latest_date]

        # Best current offer prioritizes highest optimization score, breaking ties by lowest price
        current_best = sorted(
            latest_rows,
            key=lambda r: (-float(r["optimization_score"]), float(r["price_usd"])),
        )[0]

        # Build historical daily minimum series for this specific trip
        daily_mins: dict[str, float] = {}
        for r in rows:
            bd = r["booking_date"]
            p = float(r["price_usd"])
            if bd not in daily_mins or p < daily_mins[bd]:
                daily_mins[bd] = p

        trip_hist_map = history_by_trip.get((out_str, ret_str), {})
        trip_insight = insights_map.get((out_str, ret_str))
        google_60d_vals = list(trip_hist_map.values())
        google_60d_min = round(min(google_60d_vals), 2) if google_60d_vals else None
        google_60d_avg = round(mean(google_60d_vals), 2) if google_60d_vals else None

        # When viewing unfiltered all round-trip fares, merge Google's 60-day history directly into daily_mins
        if not nonstop_only and not evening_only and trip_hist_map:
            merged_mins = dict(trip_hist_map)
            merged_mins.update(daily_mins)
            daily_mins = merged_mins

        hist_values = list(daily_mins.values())
        curr_price = float(current_best["price_usd"])
        hist_min = min(hist_values)
        hist_avg = mean(hist_values)
        hist_max = max(hist_values)
        pct = _percentile_rank(curr_price, hist_values)

        # 7-day trend delta (use filtered daily_mins if multi-day, else fall back to Google 60d route trend)
        trend_series = daily_mins if len(daily_mins) >= 2 else trip_hist_map
        sorted_dates = sorted(trend_series.keys())
        cutoff_7d = (date.fromisoformat(latest_date) - timedelta(days=7)).isoformat()
        older_dates = [d for d in sorted_dates if d <= cutoff_7d]
        if older_dates and sorted_dates:
            ref_old_price = trend_series[older_dates[-1]]
            ref_new_price = curr_price if trend_series is daily_mins else trend_series[sorted_dates[-1]]
            trend_7d = round(ref_new_price - ref_old_price, 2)
        elif len(sorted_dates) >= 2:
            ref_new_price = curr_price if trend_series is daily_mins else trend_series[sorted_dates[-1]]
            trend_7d = round(ref_new_price - trend_series[sorted_dates[0]], 2)
        else:
            trend_7d = 0.0

        days_out = (date.fromisoformat(out_str) - ref_today).days

        # Decision rules
        if days_out <= 14 and curr_price <= hist_avg * 1.05:
            action = "BOOK NOW"
            rationale = (
                f"Only {days_out} days until departure and fares typically surge inside 2 weeks; "
                f"current ${curr_price:.0f} round-trip fare is at or below the ${hist_avg:.0f} observed average."
            )
        elif pct <= 22.0 or curr_price <= hist_min * 1.03:
            action = "BOOK NOW"
            rationale = (
                f"At ${curr_price:.0f} round-trip, this is in the bottom {pct:.0f}% of observed fares "
                f"(${hist_avg - curr_price:.0f} below avg ${hist_avg:.0f})."
            )
        elif pct <= 45.0 or (20 <= days_out <= 42 and curr_price <= hist_avg):
            action = "GOOD DEAL"
            rationale = (
                f"Priced ${hist_avg - curr_price:.0f} under historical avg (${hist_avg:.0f}) "
                f"at {days_out} days out."
            )
        elif days_out > 32 and (pct >= 65.0 or curr_price > hist_avg * 1.06):
            action = "WAIT"
            rationale = (
                f"Currently ${curr_price - hist_avg:.0f} above average (${hist_avg:.0f}) with "
                f"{days_out} days left—wait for a dip."
            )
        else:
            action = "WATCH"
            rationale = (
                f"Mid-range fare (${curr_price:.0f} vs avg ${hist_avg:.0f}); monitor for a drop "
                f"{'— 7d trend rising' if trend_7d > 8 else '— 7d trend easing' if trend_7d < -8 else '— stable recently'}."
            )

        if trip_insight and trip_insight.get("typical_low_usd") and trip_insight.get("typical_high_usd"):
            level_txt = trip_insight.get("price_level") or "typical"
            rationale += (
                f" Google Flights route benchmark: {level_txt} "
                f"(typical RT ${trip_insight['typical_low_usd']:.0f}–${trip_insight['typical_high_usd']:.0f})."
            )

        sample_days = len(daily_mins)
        confidence = "High" if sample_days >= 14 else ("Medium" if sample_days >= 5 or len(google_60d_vals) >= 30 else "Low")

        rec = WeekendRecommendation(
            outbound_date=out_str,
            return_date=ret_str,
            trip_combo=current_best["trip_combo"],
            days_before_departure=days_out,
            current_best_price=round(curr_price, 2),
            current_best_airline=current_best["airline"],
            current_best_departure_time=current_best["outbound_departure_time"],
            current_best_return_time=current_best["return_departure_time"] or "—",
            is_nonstop=bool(current_best["is_nonstop"]),
            is_evening=bool(current_best["is_evening_outbound"]),
            historical_min_price=round(hist_min, 2),
            historical_avg_price=round(hist_avg, 2),
            historical_max_price=round(hist_max, 2),
            google_typical_low=trip_insight["typical_low_usd"] if trip_insight else None,
            google_typical_high=trip_insight["typical_high_usd"] if trip_insight else None,
            google_price_level=trip_insight["price_level"] if trip_insight else "",
            google_60d_min=google_60d_min,
            google_60d_avg=google_60d_avg,
            price_percentile=pct,
            trend_7d_delta=trend_7d,
            action=action,
            confidence=confidence,
            rationale=rationale,
            optimization_score=float(current_best["optimization_score"]),
        )
        recommendations.append(rec.model_dump())

    # 7. Headline Summary Recommendation
    best_upcoming = (
        sorted(recommendations, key=lambda r: (-r["optimization_score"], r["current_best_price"]))[0]
        if recommendations
        else None
    )

    savings_vs_worst_day = 0.0
    if best_booking_day_val is not None and worst_booking_day_val is not None:
        savings_vs_worst_day = round(worst_booking_day_val - best_booking_day_val, 2)

    headline_parts: list[str] = []
    if best_booking_day and best_booking_day_val is not None:
        src_note = " via 60d Google RT history" if booking_day_source == "google_60d_history" else ""
        headline_parts.append(
            f"Book on {best_booking_day['day_name']}s (avg round-trip ${best_booking_day_val:.0f}{src_note}, "
            f"saving ~${savings_vs_worst_day:.0f} vs {worst_booking_day['day_name']}s)"
        )
    if best_advance_window and best_advance_window_val is not None:
        headline_parts.append(
            f"target {best_advance_window['window']} before departure (avg ${best_advance_window_val:.0f})"
        )
    if best_combo:
        headline_parts.append(
            f"prefer {best_combo['trip_combo']} trips (avg ${best_combo['avg_price']:.0f} RT)"
        )

    headline = {
        "best_booking_day": best_booking_day["day_name"] if best_booking_day else "Not enough data",
        "best_booking_day_avg": best_booking_day_val,
        "best_booking_day_source": booking_day_source,
        "worst_booking_day": worst_booking_day["day_name"] if worst_booking_day else None,
        "booking_day_savings_usd": savings_vs_worst_day,
        "best_advance_window": best_advance_window["window"] if best_advance_window else "Not enough data",
        "best_advance_window_avg": best_advance_window_val,
        "best_advance_window_source": advance_window_source,
        "best_trip_combo": best_combo["trip_combo"] if best_combo else "Not enough data",
        "best_trip_combo_avg": best_combo["avg_price"] if best_combo else None,
        "best_current_deal": best_upcoming,
        "summary": "; ".join(headline_parts) + "." if headline_parts else "Run a live collection scan to start generating recommendations.",
    }

    return {
        "generated_at": ref_today.isoformat(),
        "route": "IND <-> PHL (Round-Trip USD)",
        "filters": {
            "trip_combo": trip_combo,
            "airline": airline,
            "nonstop_only": nonstop_only,
            "evening_only": evening_only,
            "include_synthetic": include_synthetic,
            "selected_trip": selected_trip,
        },
        "metadata": meta,
        "headline": headline,
        "by_booking_day": by_booking_day,
        "by_time_bucket": by_time_bucket,
        "by_departure_hour": by_departure_hour,
        "by_trip_combo": by_trip_combo,
        "price_over_time": price_over_time,
        "by_advance_window": by_advance_window,
        "upcoming_recommendations": recommendations,
    }
