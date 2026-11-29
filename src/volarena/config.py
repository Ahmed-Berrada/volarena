"""Frozen protocol constants (see docs/PROTOCOL.md and docs/PREREGISTRATION.md).

Changing any value here after the live start changes what is measured: it must be
recorded as a dated protocol amendment in docs/PROTOCOL.md, never silently.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROTOCOL_VERSION = "1.0"

# Single venue for every series (ADR-002). Changing it is a full migration by amendment.
SOURCE = "binance-spot"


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
RV_FLOOR = 1e-12  # a window with realized variance below this is void (QLIKE undefined)
FINAL_AFTER_HOURS = 72  # scores become final this long after the window closes (ADR-003)

# --- Forecast issuance (docs/PROTOCOL.md section 3) ---------------------------------------
# Information set for a window that opens at S: every hour that *ended* at or before
# S - INFO_LAG_HOURS. The same rule is applied in backtests and live.
INFO_LAG_HOURS = 1
# A forecast must be committed (pushed) strictly before the window opens. The job refuses
# to issue a forecast less than MIN_LEAD_MINUTES before the window opens.
MIN_LEAD_MINUTES = 15
# A record is dropped if the clock is within this margin of its window start at append time.
APPEND_GUARD_MINUTES = 2
# If more than this many trailing hours of the information set are missing, the window is
# skipped for every model (ADR-004).
STALE_MAX_HOURS = 3
# Refit grid shared by backtest and live (ADR-008): models are refitted at origins
# REFIT_ANCHOR + k * REFIT_HOURS, on the information set of that origin.
REFIT_ANCHOR = "2021-01-01T00:00:00Z"
REFIT_HOURS = 168
RECONCILE_HOUR_UTC = 2  # runs in this UTC hour reconcile the last 3 days with the archive

# --- Paths ---------------------------------------------------------------------------------
REPO_ROOT = Path(os.environ.get("VOLARENA_ROOT", Path(__file__).resolve().parents[2]))
DATA_DIR = REPO_ROOT / "data" / "hourly"
LIVE_DIR = REPO_ROOT / "live"
SITE_DIR = REPO_ROOT / "site"
# Raw exchange archives are never committed (terms of use); they live outside the repo.
RAW_DIR = Path(os.environ.get("VOLARENA_RAW_DIR", Path.home() / ".cache" / "volarena" / "raw"))

BINANCE_ARCHIVE = "https://data.binance.vision/data/spot"
BINANCE_API = "https://data-api.binance.vision/api/v3"
