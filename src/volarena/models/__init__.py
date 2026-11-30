"""Model registry. A model enters the live benchmark only through this list, and only on a
dated protocol amendment (docs/PROTOCOL.md section 7)."""

from __future__ import annotations

import logging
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


def legacy_tsfm_models() -> list[Model]:
    """Moirai-2 and TTM run in isolated uv projects under legacy/ (amendment A6). They are
    a secondary family: the primary H1 family of amendment A4 stays at 3 TSFMs x 3 assets."""
    from volarena.models.legacy import TTM, Moirai2, env_ready

    out: list[Model] = []
    for cls, env in ((Moirai2, "moirai"), (TTM, "ttm")):
        if env_ready(env):
            out.append(cls())
        else:
            # Secondary family: a missing env is logged, never fatal (it must not stop the
            # primary models; VOLARENA_REQUIRE_TSFM applies to the primary group only).
            logging.getLogger("volarena.models").error(
                "legacy env %s is not installed (uv sync --project legacy/%s)", env, env
            )
    return out


def all_models() -> list[Model]:
    models = baseline_models() + market_models()
    try:  # TSFMs are an optional dependency group (uv sync --group tsfm)
        from volarena.models.tsfm import tsfm_models

        models += tsfm_models()
        models += legacy_tsfm_models()
    except ImportError:
        # The live job sets VOLARENA_REQUIRE_TSFM=1: a missing group must fail, not
        # silently shrink the benchmark.
        if os.environ.get("VOLARENA_REQUIRE_TSFM") == "1":
            raise
    return models
