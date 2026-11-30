"""Zero-shot time-series foundation models (optional group: ``uv sync --group tsfm``).

Specification: ADR-009 / ADR-010 (docs/DECISIONS.md), frozen in PREREGISTRATION.md section 3.

- 1h: log hourly RV, the last 2048 hours of the information set; 2 steps (the gap hour,
  then the target hour), step 2 is used.
- 1d: log of non-overlapping 24 h RV sums ending at the cutoff (the last row of ``hist``),
  the last 1024 blocks; 1 step.
- 1w: DIRECT; log of non-overlapping 168 h sums ending at the cutoff, the last <= 256 blocks
  (minimum 52); 1 step.
- A block with >= 20/24 (resp. >= 140/168) valid hours is rescaled from its observed hours,
  otherwise NaN. Invalid values are linearly interpolated in log space (every model).
- Forecast = mean of exp(Q(u_i)) on the grid u_i = (i - 0.5)/1000, Q interpolating the
  model's native log-quantiles linearly with normal tails beyond the outermost native levels
  (``mean_from_quantiles``). QLIKE is minimised by the conditional mean, not the median.
- Each model also exposes its native log-quantiles at 0.1..0.9 (``predict_many_with_q``).

TiRex licence (checked 2026-11-29 on huggingface.co/NX-AI/TiRex, LICENSE at the pinned
revision): NXAI Community License, derived from the Llama 3 community licence. It grants a
royalty-free worldwide right to use, reproduce and distribute; the only commercial condition
(section 2) applies to licensees with > EUR 100 M annual revenue who embed it in a commercial
product or service. It places no restriction on publishing model outputs. Publishing the
forecasts in a non-commercial research benchmark is therefore allowed, so TiRex is in
``tsfm_models()``. Obligations if the weights/code are redistributed or a service built on
them is offered: ship the licence, show "Built with technology from NXAI", keep the NOTICE
text. We only download the weights from Hugging Face, so we add the attribution to the
published report anyway.
"""

from __future__ import annotations

from statistics import NormalDist

import numpy as np
import pandas as pd

from volarena.models.base import Model, rv_array
from volarena.windows import Horizon

NATIVE_Q = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]  # stored in the record field `q`
GRID = (np.arange(1, 1001) - 0.5) / 1000
_PPF = np.vectorize(NormalDist().inv_cdf)

H1_ROWS = 2048
D1_BLOCKS = 1024
W1_MAX_BLOCKS, W1_MIN_BLOCKS = 256, 52
# (block hours, min valid hours) per horizon
_BLOCK = {Horizon.D1: (24, 20), Horizon.W1: (168, 140)}


def _block_sums(rv: np.ndarray, size: int, min_valid: int, max_blocks: int) -> np.ndarray:
    n = (len(rv) // size) * size
    blocks = rv[len(rv) - n :].reshape(-1, size)  # last block ends at the cutoff
    ok = ~np.isnan(blocks)
    cnt = ok.sum(1)
    sums = np.where(cnt >= min_valid, np.nansum(blocks, 1) * size / np.maximum(cnt, 1), np.nan)
    return sums[-max_blocks:]


def context(hist: pd.DataFrame, horizon: Horizon) -> np.ndarray:
    """1-D float32 log-RV context ending at the last row of ``hist``."""
    rv = rv_array(hist)
    if horizon is Horizon.H1:
        x = rv[-H1_ROWS:]
    elif horizon is Horizon.D1:
        x = _block_sums(rv, 24, 20, D1_BLOCKS)
    else:
        x = _block_sums(rv, 168, 140, W1_MAX_BLOCKS)
        if len(x) < W1_MIN_BLOCKS:
            raise ValueError(f"1w context needs >= {W1_MIN_BLOCKS} weekly blocks, got {len(x)}")
    with np.errstate(divide="ignore"):
        lx = np.log(np.where(x > 0, x, np.nan))
    s = pd.Series(lx).interpolate(limit_direction="both")
    return s.to_numpy(dtype=np.float32)


def steps(horizon: Horizon) -> int:
    return 2 if horizon is Horizon.H1 else 1


def mean_from_quantiles(levels, q) -> float:
    """Mean of exp(Q(u)) on the grid u_i=(i-0.5)/1000. ``q`` are native log-quantiles at
    ``levels``; interpolation linear in Phi^-1(u) inside, normal tails outside the
    outermost levels."""
    lv = np.asarray(levels, dtype=float)
    qv = np.maximum.accumulate(np.asarray(q, dtype=float))  # repair quantile crossing
    lo, hi = lv[0], lv[-1]
    z_lo, z_hi = _PPF(lo), _PPF(hi)
    s = (qv[-1] - qv[0]) / (z_hi - z_lo)
    # Interpolate linearly in z = Phi^-1(u), not in u: exact when log-RV is normal,
    # monotone in general (linear-in-u overshoots the convex quantile function).
    out = np.interp(_PPF(GRID), _PPF(lv), qv)
    below, above = (lo > GRID), (hi < GRID)
    out[below] = qv[0] + s * (_PPF(GRID[below]) - z_lo)
    out[above] = qv[-1] + s * (_PPF(GRID[above]) - z_hi)
    return float(np.exp(out).mean())


class _TSFM(Model):
    family = "tsfm-zero-shot"
    version = "1"
    batched = True
    pip_version: str

    def _quantiles(self, contexts: list[np.ndarray], horizon: Horizon):
        """-> (levels, array (N, steps(horizon), len(levels)) of log-quantiles)."""
        raise NotImplementedError

    def predict_many_with_q(
        self, contexts: list[np.ndarray], horizon: Horizon
    ) -> list[tuple[float, list[float]]]:
        import torch

        torch.set_num_threads(4)
        levels, arr = self._quantiles(contexts, horizon)
        out = []
        for a in arr:
            qs = a[steps(horizon) - 1]  # step 2 for 1h, the single step otherwise
            q9 = np.interp(NATIVE_Q, levels, qs)
            out.append((mean_from_quantiles(levels, qs), [float(v) for v in q9]))
        return out

    def predict_many(self, contexts: list[np.ndarray], horizon: Horizon) -> list[float]:
        return [f for f, _ in self.predict_many_with_q(contexts, horizon)]

    def predict(self, hist, state, horizon):
        return self.predict_many([context(hist, horizon)], horizon)[0]


class Chronos2(_TSFM):
    name = "chronos-2"
    checkpoint = "amazon/chronos-2"
    # Weights added 2025-10-30 (commit 95a9710e); later commits only touch docs. Pinned.
    revision = "29ec3766d36d6f73f0696f85560a422f50e8498c"
    released = "2025-10-30"
    LEVELS = [0.01, 0.05, *NATIVE_Q, 0.95, 0.99]

    def __init__(self):
        self._pipe = None

    @property
    def pipe(self):
        if self._pipe is None:
            import torch
            from chronos import Chronos2Pipeline

            torch.set_num_threads(4)
            self._pipe = Chronos2Pipeline.from_pretrained(
                self.checkpoint, revision=self.revision, device_map="cpu"
            )
        return self._pipe

    def _quantiles(self, contexts, horizon):
        import torch

        with torch.inference_mode():
            qs, _ = self.pipe.predict_quantiles(
                [torch.from_numpy(c) for c in contexts],
                prediction_length=steps(horizon),
                quantile_levels=self.LEVELS,
            )
        return self.LEVELS, np.stack([q[0].float().numpy() for q in qs])


class TimesFM25(_TSFM):
    name = "timesfm-2.5"
    checkpoint = "google/timesfm-2.5-200m-pytorch"
    revision = "1d952420fba87f3c6dee4f240de0f1a0fbc790e3"
    released = "2025-10-01"
    BATCH = 16

    def __init__(self):
        self._model = None

    @property
    def model(self):
        if self._model is None:
            import timesfm
            import torch

            torch.set_num_threads(4)
            m = timesfm.TimesFM_2p5_200M_torch.from_pretrained(
                self.checkpoint, revision=self.revision
            )
            m.compile(
                timesfm.ForecastConfig(
                    max_context=H1_ROWS,
                    max_horizon=128,
                    normalize_inputs=True,
                    per_core_batch_size=self.BATCH,
                    use_continuous_quantile_head=True,
                    force_flip_invariance=True,
                    infer_is_positive=False,  # log values are negative
                    fix_quantile_crossing=True,
                )
            )
            self._model = m
        return self._model

    def _quantiles(self, contexts, horizon):
        # forecast() appends padding to the list it is given: pass a copy.
        inputs = [np.array(c, dtype=np.float32, copy=True) for c in contexts]
        _, qf = self.model.forecast(horizon=steps(horizon), inputs=inputs)
        # qf: (N, horizon, 10) = [mean, q0.1 .. q0.9]
        return NATIVE_Q, np.asarray(qf)[:, :, 1:10]


class TiRex(_TSFM):
    name = "tirex"
    checkpoint = "NX-AI/TiRex"
    revision = "43ebaaff068c1390785c387b3e5178df3f4c92ca"
    released = "2025-05-26"

    def __init__(self):
        self._model = None

    @property
    def model(self):
        if self._model is None:
            import torch
            from tirex import load_model

            torch.set_num_threads(4)
            self._model = load_model(
                self.checkpoint,
                device="cpu",
                backend="torch",
                hf_kwargs={"revision": self.revision},
            )
        return self._model

    def _quantiles(self, contexts, horizon):
        import torch

        with torch.inference_mode():
            q, _ = self.model.forecast(
                [torch.from_numpy(c) for c in contexts],
                prediction_length=steps(horizon),
                output_type="numpy",
                batch_size=64,
            )
        return NATIVE_Q, np.asarray(q)


class Chronos2FT(Chronos2):
    """Chronos-2 fine-tuned with LoRA for H2 (amendment A5; scripts/kaggle_finetune.py).

    The checkpoint is a GitHub Release asset. It is loaded only if its SHA-256 equals
    FT_SHA256, so the live job can only ever run the exact weights that were trained under
    the frozen recipe. 1h only. Registered once FT_SHA256 is set.
    """

    name = "chronos-2-ft"
    family = "tsfm-finetuned"
    horizons = (Horizon.H1,)
    FT_URL = "https://github.com/Ahmed-Berrada/volarena/releases/download/chronos-2-ft-v1/chronos-2-ft.tar.gz"
    FT_SHA256: str | None = None  # set when the Kaggle run of A5 is published
    released = None  # trained on 2020-2025; holdout 2026-01-01 onwards (A5)

    @property
    def pipe(self):
        if self._pipe is None:
            import hashlib
            import os
            import tarfile
            import urllib.request
            from pathlib import Path

            import torch
            from chronos import Chronos2Pipeline

            if not self.FT_SHA256:
                raise RuntimeError("chronos-2-ft checkpoint not published yet")
            cache = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface"))
            root = cache / "volarena" / f"chronos-2-ft-{self.FT_SHA256[:12]}"
            tarball = root.with_suffix(".tar.gz")
            if not (root / "chronos-2-ft").exists():
                root.parent.mkdir(parents=True, exist_ok=True)
                if not tarball.exists():
                    part = tarball.with_suffix(".part")
                    with urllib.request.urlopen(self.FT_URL, timeout=120) as r:
                        part.write_bytes(r.read())
                    part.rename(tarball)
                digest = hashlib.sha256(tarball.read_bytes()).hexdigest()
                if digest != self.FT_SHA256:
                    tarball.unlink()
                    raise RuntimeError(f"chronos-2-ft checksum mismatch: {digest}")
                import shutil
                import tempfile

                tmp = Path(tempfile.mkdtemp(dir=root.parent))  # extract, then rename: atomic
                with tarfile.open(tarball) as tf:
                    tf.extractall(tmp, filter="data")
                shutil.rmtree(root, ignore_errors=True)
                tmp.rename(root)
            torch.set_num_threads(4)
            self._pipe = Chronos2Pipeline.from_pretrained(root / "chronos-2-ft", device_map="cpu")
        return self._pipe


def tsfm_models() -> list[Model]:
    import chronos  # noqa: F401 - fail fast if the optional group is not installed
    import timesfm  # noqa: F401
    import tirex  # noqa: F401

    models: list[Model] = [Chronos2(), TimesFM25(), TiRex()]
    if Chronos2FT.FT_SHA256:
        models.append(Chronos2FT())
    return models
