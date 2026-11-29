"""Model registry. A model enters the live benchmark only through this list, and only on a
dated protocol amendment (docs/PROTOCOL.md section 7)."""

from __future__ import annotations

import os

from volarena.models.base import Model
from volarena.models.classic import Ewma, Garch, Har, RandomWalk
from volarena.models.dvol import Dvol


def baseline_models() -> list[Model]:
    return [
        RandomWalk(),
        Ewma(),
        Har("har"),
        Har("log-har", log=True),
        Har("log-har-s", log=True, seasonal=True),
        Har("harq", quarticity=True),
        Garch("garch"),
        Garch("gjr-garch", gjr=True),
    ]


def market_models() -> list[Model]:
    """Implied-volatility benchmarks (ADR-014): Deribit DVOL, BTC and ETH only."""
    return [Dvol()]


def all_models() -> list[Model]:
    models = baseline_models() + market_models()
    try:  # TSFMs are an optional dependency group (uv sync --group tsfm)
        from volarena.models.tsfm import tsfm_models

        models += tsfm_models()
    except ImportError:
        # The live job sets VOLARENA_REQUIRE_TSFM=1: a missing group must fail, not
        # silently shrink the benchmark.
        if os.environ.get("VOLARENA_REQUIRE_TSFM") == "1":
            raise
    return models
