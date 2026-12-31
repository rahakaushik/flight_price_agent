"""Pluggable provider registry and fallback resolution."""

from __future__ import annotations

from flight_agent.config import Settings
from flight_agent.providers.amadeus_provider import AmadeusFlightsProvider
from flight_agent.providers.base import FlightProvider
from flight_agent.providers.demo_provider import DemoFlightsProvider
from flight_agent.providers.fastflights_provider import FastFlightsProvider
from flight_agent.providers.serpapi_provider import SerpApiFlightsProvider


def build_provider_chain(
    settings: Settings,
    provider_override: str | None = None,
) -> list[FlightProvider]:
    """Return ordered providers to try based on config and availability."""
    selected = (provider_override or settings.flight_provider).lower()

    registry: dict[str, FlightProvider] = {
        "serpapi": SerpApiFlightsProvider(settings),
        "amadeus": AmadeusFlightsProvider(settings),
        "fast_flights": FastFlightsProvider(),
        "demo": DemoFlightsProvider(),
    }

    if selected != "auto":
        if selected not in registry:
            raise ValueError(f"Unknown flight provider: {selected}")
        provider = registry[selected]
        if not provider.is_available():
            raise RuntimeError(
                f"Provider '{selected}' is not available or missing required credentials."
            )
        return [provider]

    chain: list[FlightProvider] = []
    for name in ("serpapi", "amadeus", "fast_flights"):
        provider = registry[name]
        if provider.is_available():
            chain.append(provider)

    if settings.allow_demo_fallback:
        chain.append(registry["demo"])

    if not chain:
        raise RuntimeError(
            "No live flight provider is configured. Set SERPAPI_API_KEY in .env or GitHub Secrets."
        )

    return chain


def get_provider_status(settings: Settings) -> list[dict[str, object]]:
    """Return configuration status of every supported provider for UI/CLI diagnostics."""
    providers = [
        (SerpApiFlightsProvider(settings), "Google Flights via SerpApi (requires SERPAPI_API_KEY)"),
        (AmadeusFlightsProvider(settings), "Amadeus Self-Service GDS API (requires AMADEUS_CLIENT_ID & SECRET)"),
        (FastFlightsProvider(), "No-API-key Google Flights fetcher (requires fast-flights package)"),
        (DemoFlightsProvider(), "Realistic IND <-> PHL market simulator (always available)"),
    ]
    return [
        {
            "name": p.name,
            "available": p.is_available(),
            "description": desc,
            "is_synthetic": p.name == "demo",
        }
        for p, desc in providers
    ]
