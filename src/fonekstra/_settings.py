"""Settings loader for fonekstra (env vars > ./fonekstra.toml > ~/.fonekstra/config.toml)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from pydantic_settings import BaseSettings, SettingsConfigDict

if sys.version_info >= (3, 11):
    import tomllib
else:
    try:
        import tomli as tomllib  # type: ignore[import-not-found,no-redef]
    except ImportError:
        tomllib = None  # type: ignore[assignment]


class FonekstraSettings(BaseSettings):
    """Runtime settings for fonekstra core, SQLite portfolio DB, and embedded fon-mcp."""

    model_config = SettingsConfigDict(env_prefix="FONEKSTRA_", extra="ignore")

    portfolio_db: str = "~/.fonekstra/portfolio.sqlite"
    market_db: str = "~/.fonekstra/market.duckdb"
    attachments_dir: str = "~/.fonekstra/attachments"

    host: str = "127.0.0.1"
    port: int = 8780
    allowed_hosts: list[str] = []

    sync_enabled: bool = True
    sync_backfill_days: int = 1825
    tefas_min_interval_seconds: float = 10.5
    kap_min_interval_seconds: float = 1.0
    # Arka plan işlerinin KAP istekleri arasındaki bekleme (ekrandan yapılanları etkilemez).
    kap_background_interval_seconds: float = 5.0

    evds_api_key: str = ""
    default_tax_rate_pct: float = 17.5


def _load_toml(path: Path) -> dict[str, Any]:
    if not path.is_file() or tomllib is None:
        return {}
    with path.open("rb") as fh:
        data = tomllib.load(fh)
    return data if isinstance(data, dict) else {}


def load_settings(config_path: str | Path | None = None) -> FonekstraSettings:
    """Load settings merging TOML file defaults with ``FONEKSTRA_*`` env overrides."""
    merged: dict[str, Any] = {}
    candidates = (
        [Path(config_path)]
        if config_path is not None
        else [
            Path("~/.fonekstra/config.toml").expanduser(),
            Path("fonekstra.toml"),
        ]
    )
    for cand in candidates:
        merged.update(_load_toml(cand))
    return FonekstraSettings(**merged)


_cached_settings: FonekstraSettings | None = None


def get_settings() -> FonekstraSettings:
    global _cached_settings
    if _cached_settings is None:
        _cached_settings = load_settings()
    return _cached_settings


def reset_settings(cfg: FonekstraSettings | None = None) -> None:
    global _cached_settings
    _cached_settings = cfg
