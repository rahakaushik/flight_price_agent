# IND ↔ PHL Airline Ticket Price Agent

An automated daily flight price tracking and booking optimization agent for round-trip flights between **Indianapolis (`IND`)** and **Philadelphia (`PHL`)**:

- **Schedule tracked**: Outbound on **Thursday or Friday**, return on **Sunday or Monday** (`Thu-Sun`, `Thu-Mon`, `Fri-Sun`, `Fri-Mon`) across upcoming weekends.
- **Optimization criteria**: **Lowest price** (50 pts) + **Nonstop** (30 pts) + **Evening departures 5pm–11pm** (20 pts).
- **Daily automation**: GitHub Actions cron workflow runs every day of the week, appends snapshots to SQLite (`data/flights.db`), exports `data/latest_summary.json`, and posts a daily recommendation report.
- **Interactive Dashboard**: FastAPI + responsive Chart.js UI showing:
  - Price variation over time (overall or zoomed to any specific weekend)
  - Price by day of booking (Monday–Sunday)
  - Price by time of flight (Morning / Afternoon / Evening / Late Evening + Hourly breakdown, Nonstop vs. Connecting)
  - Price vs. days before departure (advance booking window curve)
  - Weekend combo breakdown (`Thu-Sun`, `Thu-Mon`, `Fri-Sun`, `Fri-Mon`)
  - Actionable `BOOK NOW` / `GOOD DEAL` / `WATCH` / `WAIT` recommendations per upcoming weekend

## Quick Start

```bash
cd /Users/kaushikraha/Projects/flight_price_agent
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# Optional: seed 42 days of realistic IND <-> PHL demo history for immediate visualization
flight-agent seed-demo --days 42 --weeks 8

# Start the interactive web dashboard
flight-agent serve --port 8000
```

Then open `http://127.0.0.1:8000` in your browser.

## Connecting Live Flight Data Providers

Copy `.env.example` to `.env` and configure any of the supported providers. When `FLIGHT_PROVIDER=auto`, the agent tries providers in order: `serpapi` → `amadeus` → `fast_flights` → `demo`.

1. **SerpApi (Google Flights)** — easiest setup:
   - Set `SERPAPI_API_KEY` in `.env` (or GitHub Repository Secrets).
2. **Amadeus Self-Service Flight Offers API** — returns both outbound and return leg timestamps:
   - Set `AMADEUS_CLIENT_ID`, `AMADEUS_CLIENT_SECRET`, and `AMADEUS_ENV` (`test` or `production`).
3. **No-API-Key Google Flights (`fast-flights`)**:
   - Install optional dependency: `pip install -e ".[fast-flights]"` and set `FLIGHT_PROVIDER=fast_flights` (or `auto`).
4. **Demo Market Simulator**:
   - Built-in fallback (`is_synthetic=True`) so you can test and inspect every chart immediately. Use the **"Include demo data"** toggle on the dashboard to view live-only data once your keys are connected.

## CLI Commands

```bash
flight-agent collect                    # Run today's scan across upcoming Thu/Fri -> Sun/Mon pairs
flight-agent collect --provider serpapi # Force a specific provider
flight-agent seed-demo --days 42        # Seed realistic historical data
flight-agent recommend                  # Print booking advice in the terminal
flight-agent export-json                # Refresh data/latest_summary.json
flight-agent serve --port 8000          # Run the FastAPI dashboard server
```

## GitHub Actions Daily Schedule

Push this repository to GitHub and configure your optional provider secrets under **Settings → Secrets and variables → Actions**:
- Secrets: `SERPAPI_API_KEY` or `AMADEUS_CLIENT_ID` + `AMADEUS_CLIENT_SECRET`
- Optional Variables: `FLIGHT_PROVIDER` (`auto`), `ALLOW_DEMO_FALLBACK` (`false` once live keys are added), `WEEKS_AHEAD` (`8`)

The workflow at `.github/workflows/daily_flight_tracker.yml` runs every day at `13:00 UTC` (8:00 AM EST / 9:00 AM EDT) and commits updated `data/flights.db` and `data/latest_summary.json`.
