"""Zero-shot TSFMs that cannot share the main environment (isolated uv projects).

- ``Moirai2``: uni2ts==2.0.0 needs torch<2.5          -> legacy/moirai
- ``TTM``    : granite-tsfm==0.3.12 needs torch>=2.10,<2.12 with a different transformers
               stack                                      -> legacy/ttm
Each ``_quantiles``/``predict_many`` call writes the contexts to a temporary .npz and runs
``uv run --project legacy/<x> python legacy/<x>/infer.py IN OUT``. Install:
``uv sync --project legacy/moirai`` and ``uv sync --project legacy/ttm``.

Licences: Moirai-2 weights CC-BY-NC-4.0 (non-commercial research benchmark: allowed,
attribution to Salesforce); TTM r2 Apache-2.0.

Spec deviations forced by the models (ADR-009 otherwise applies):
- TTM is a point forecaster of log-RV: forecast = exp(mu + S2[h]/2) with FIXED per-horizon
  S2 (legacy/ttm/s2_constants.py, BTC 2020-2025); the record field ``q`` is None.
- TTM has fixed contexts (branches 512/1024/1536): the largest branch <= len(context); a
  shorter context (1w: <=256 blocks) is left-padded with its first value and masked.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from volarena.models.tsfm import _TSFM, NATIVE_Q, steps
from volarena.windows import Horizon

LEGACY_DIR = Path(__file__).resolve().parents[3] / "legacy"


LEGACY_TIMEOUT_S = 180  # per call; a Sunday-night run makes up to ~18 calls
# Circuit breaker: after one timeout, every later legacy call in this process fails at once,
# so a hung environment costs at most one timeout per run, not one per call.
_TRIPPED: set[str] = set()


def env_ready(name: str) -> bool:
    return (LEGACY_DIR / name / ".venv").exists()


def run_infer(
    name: str, contexts: list[np.ndarray], n_steps: int, meta: dict
) -> np.lib.npyio.NpzFile:
    """Serialise, run legacy/<name>/infer.py in its own env, return the output arrays."""
    if name in _TRIPPED:
        raise RuntimeError(f"legacy/{name} skipped: it timed out earlier in this run")
    with tempfile.TemporaryDirectory() as d:
        src, dst = Path(d, "in.npz"), Path(d, "out.npz")
        np.savez(
            src,
            flat=np.concatenate([np.asarray(c, dtype=np.float32) for c in contexts]),
            lens=np.array([len(c) for c in contexts], dtype=np.int64),
            steps=np.array(n_steps),
            meta=np.array(json.dumps(meta)),
        )
        env = {**os.environ, "OMP_NUM_THREADS": os.environ.get("OMP_NUM_THREADS", "4")}
        cmd = [
            "uv",
            "run",
            "--frozen",
            "--project",
            str(LEGACY_DIR / name),
            "python",
            str(LEGACY_DIR / name / "infer.py"),
            str(src),
            str(dst),
        ]
        try:
            r = subprocess.run(
                cmd, env=env, capture_output=True, text=True, timeout=LEGACY_TIMEOUT_S
            )
        except subprocess.TimeoutExpired as exc:
            # A hung secondary model must never cost the primary models their slot.
            _TRIPPED.add(name)
            raise RuntimeError(f"legacy/{name} infer timed out after {LEGACY_TIMEOUT_S} s") from exc
        if r.returncode:
            raise RuntimeError(f"legacy/{name} infer failed: {r.stderr[-1500:]}")
        return {k: v for k, v in np.load(dst).items()}


class Moirai2(_TSFM):
    name = "moirai-2"
    checkpoint = "Salesforce/moirai-2.0-R-small"
    revision = "30f43ff08c8494f4943ae1521e9d4e94a0fbb389"
    released = "2025-11-04"  # uni2ts 2.0.0 on PyPI (conservative)
    pip_version = "uni2ts==2.0.0"
    license = "CC-BY-NC-4.0"
    LEVELS = NATIVE_Q

    def _quantiles(self, contexts, horizon: Horizon):
        out = run_infer(
            "moirai",
            contexts,
            steps(horizon),
            {"repo": self.checkpoint, "revision": self.revision, "max_context": 2048},
        )
        return self.LEVELS, out["q"]


class TTM(_TSFM):
    name = "ttm"
    checkpoint = "ibm-granite/granite-timeseries-ttm-r2"
    # branch revisions (commit shas): 512-96-r2 = main
    revisions = {
        "512": "d6a79570cac0f33d526601cd3a0fc7c80a8f9a2f",
        "1024": "1a382618f3c5b63836281ad632e54724e55e85a5",
        "1536": "f6ed09d67cf42e4877f7fa33d98326911385693d",
    }
    released = "2024-10-08"
    pip_version = "granite-tsfm==0.3.12"
    license = "Apache-2.0"
    # Var(log RV_t - mean of previous 24 log RV), BTC 2020-2025 (legacy/ttm/s2_constants.py)
    S2 = {Horizon.H1: 0.8575, Horizon.D1: 0.7353, Horizon.W1: 0.5649}

    def _quantiles(self, contexts, horizon):
        raise NotImplementedError("TTM is a point forecaster")

    def _mu(self, contexts, horizon: Horizon) -> np.ndarray:
        out = run_infer(
            "ttm",
            contexts,
            steps(horizon),
            {"repo": self.checkpoint, "revisions": self.revisions},
        )
        return out["mu"][:, steps(horizon) - 1]

    def predict_many_with_q(self, contexts, horizon):
        mu = self._mu(contexts, horizon)
        return [(float(np.exp(m + self.S2[horizon] / 2)), None) for m in mu]
