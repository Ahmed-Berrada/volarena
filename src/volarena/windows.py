"""Forecast windows: alignment, information cutoff, issuance eligibility.

All times are UTC. A window is the half-open interval [start, start + hours).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

import pandas as pd

from volarena.config import INFO_LAG_HOURS, MIN_LEAD_MINUTES

HOUR = pd.Timedelta(hours=1)


class Horizon(Enum):
    H1 = "1h"
    D1 = "1d"
    W1 = "1w"

    @property
    def hours(self) -> int:
        return {"1h": 1, "1d": 24, "1w": 168}[self.value]

    def floor(self, ts: pd.Timestamp) -> pd.Timestamp:
        """Start of the aligned window that contains ``ts``."""
        ts = to_utc(ts)
        if self is Horizon.H1:
            return ts.floor("h")
        day = ts.floor("D")
        if self is Horizon.D1:
            return day
        return day - pd.Timedelta(days=day.day_of_week)  # Monday 00:00 UTC

    def next_start(self, ts: pd.Timestamp) -> pd.Timestamp:
        """First aligned window start strictly after ``ts``."""
        return self.floor(ts) + pd.Timedelta(hours=self.hours)

    def starts(self, first: pd.Timestamp, last: pd.Timestamp) -> pd.DatetimeIndex:
        """Aligned window starts in [first, last]."""
        s = self.floor(first)
        if s < to_utc(first):
            s += pd.Timedelta(hours=self.hours)
        return pd.date_range(s, to_utc(last), freq=pd.Timedelta(hours=self.hours))


@dataclass(frozen=True)
class Window:
    horizon: Horizon
    start: pd.Timestamp

    @property
    def end(self) -> pd.Timestamp:
        return self.start + pd.Timedelta(hours=self.horizon.hours)

    @property
    def info_cutoff(self) -> pd.Timestamp:
        """Hourly rows whose *end* is <= this instant form the information set,
        i.e. rows with start <= info_cutoff - 1h (see :func:`last_info_row`)."""
        return info_cutoff(self.start)


def info_cutoff(window_start: pd.Timestamp) -> pd.Timestamp:
    return to_utc(window_start) - INFO_LAG_HOURS * HOUR


def last_info_row(window_start: pd.Timestamp) -> pd.Timestamp:
    """Start timestamp of the last hourly row a model may see for this window."""
    return info_cutoff(window_start) - HOUR


def to_utc(ts) -> pd.Timestamp:
    ts = pd.Timestamp(ts)
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


def issuable_window(horizon: Horizon, now: pd.Timestamp) -> Window | None:
    """The window a run at ``now`` may issue a forecast for, if any.

    A run may forecast window S only when (a) the information set is complete, i.e.
    now >= info_cutoff(S) and (b) at least MIN_LEAD_MINUTES remain before S opens.
    With INFO_LAG_HOURS = 1 and a 15-minute lead this gives every window a 45-minute slot,
    [S - 1h, S - 15 min), covered by three scheduled runs per hour (:08, :23, :38).
    """
    now = to_utc(now)
    start = horizon.next_start(now)
    if now < info_cutoff(start):
        return None
    if start - now < pd.Timedelta(minutes=MIN_LEAD_MINUTES):
        return None
    return Window(horizon, start)
