"""Configuration settings for the Airline Ticket Price Agent."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Provider chain: auto tries serpapi -> amadeus -> fast_flights (demo only when explicitly enabled)
    flight_provider: Literal["auto", "serpapi", "amadeus", "fast_flights", "demo"] = "auto"
    allow_demo_fallback: bool = False

    # Route and schedule constraints
    origin_airport: str = "IND"
    destination_airport: str = "PHL"
    # Outbound: Thursday (3), Friday (4); Return: Sunday (6), Monday (0)
    outbound_weekdays: tuple[int, ...] = (3, 4)
    return_weekdays: tuple[int, ...] = (6, 0)
    weeks_ahead: int = Field(default=8, ge=1, le=26)

    # Optimization criteria
    evening_start_hour: int = Field(default=17, ge=0, le=23)
    evening_end_hour: int = Field(default=23, ge=0, le=23)
    prefer_nonstop: bool = True

    # Storage paths
    db_path: str = "data/flights.db"
    summary_json_path: str = "data/latest_summary.json"

    # External provider credentials
    serpapi_api_key: str = ""
    amadeus_client_id: str = ""
    amadeus_client_secret: str = ""
    amadeus_env: Literal["test", "production"] = "test"

    # Networking
    http_timeout_seconds: float = 25.0

    @property
    def resolved_db_path(self) -> Path:
        path = Path(self.db_path)
        return path if path.is_absolute() else PROJECT_ROOT / path

    @property
    def resolved_summary_json_path(self) -> Path:
        path = Path(self.summary_json_path)
        return path if path.is_absolute() else PROJECT_ROOT / path


def get_settings() -> Settings:
    """Return a fresh Settings instance."""
    return Settings()
