"""Frozen protocol constants (see docs/PROTOCOL.md and docs/PREREGISTRATION.md).

Changing any value here after the live start changes what is measured: it must be
recorded as a dated protocol amendment in docs/PROTOCOL.md, never silently.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROTOCOL_VERSION = "1.0"


@dataclass(frozen=True)
class Asset:
    name: str  # short name used in file paths and on the leaderboard
    symbol: str  # Binance spot symbol


ASSETS: tuple[Asset, ...] = (
    Asset("BTC", "BTCUSDT"),
    Asset("ETH", "ETHUSDT"),
    Asset("SOL", "SOLUSDT"),
)
ASSET_BY_NAME = {a.name: a for a in ASSETS}

# --- Realized-variance construction (docs/PROTOCOL.md section 2) ---------------------------
SUBSAMPLE_STEP_MIN = 5  # return sampling frequency, in minutes
MIN_BARS_PER_HOUR = 54  # an hour with fewer 1-minute bars (90 %) is invalid

# --- Forecast issuance (docs/PROTOCOL.md section 3) ---------------------------------------
# Information set for a window that opens at S: every hour that *ended* at or before
# S - INFO_LAG_HOURS. The same rule is applied in backtests and live.
INFO_LAG_HOURS = 1
# A forecast must be committed (pushed) strictly before the window opens. The job refuses
# to issue a forecast less than MIN_LEAD_MINUTES before the window opens.
MIN_LEAD_MINUTES = 5

# --- Paths ---------------------------------------------------------------------------------
REPO_ROOT = Path(os.environ.get("VOLARENA_ROOT", Path(__file__).resolve().parents[2]))
DATA_DIR = REPO_ROOT / "data" / "hourly"
LIVE_DIR = REPO_ROOT / "live"
SITE_DIR = REPO_ROOT / "site"
# Raw exchange archives are never committed (terms of use); they live outside the repo.
RAW_DIR = Path(os.environ.get("VOLARENA_RAW_DIR", Path.home() / ".cache" / "volarena" / "raw"))

BINANCE_ARCHIVE = "https://data.binance.vision/data/spot"
BINANCE_API = "https://data-api.binance.vision/api/v3"
