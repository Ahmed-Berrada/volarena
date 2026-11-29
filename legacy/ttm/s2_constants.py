"""Computes the frozen TTM log-variance constants S2 (run once, main env):

    uv run python legacy/ttm/s2_constants.py

For each horizon: the 1h/1d/1w log-RV series of volarena.models.tsfm.context() on BTC
2020-01-01..2025-12-31 (1h: hourly; 1d/1w: non-overlapping 24 h/168 h block sums), then
s2 = var(x_t - mean(x_{t-24..t-1})). The values are hard-coded in models/legacy.py.
"""

import numpy as np
import pandas as pd

from volarena.data.store import load
from volarena.models.tsfm import context
from volarena.windows import Horizon

df = load("BTC")
df = df.loc["2020-01-01":"2025-12-31 23:00"]
for h in (Horizon.H1, Horizon.D1, Horizon.W1):
    if h is Horizon.H1:
        x = context(df, h).astype(float)
        from volarena.models.base import rv_array

        rv = rv_array(df)
        x = np.log(pd.Series(rv).where(lambda s: s > 0)).interpolate(limit_direction="both").to_numpy()
    else:
        from volarena.models import tsfm

        size, mv = tsfm._BLOCK[h]
        x = tsfm._block_sums(tsfm.rv_array(df), size, mv, 10**9)
        x = np.log(pd.Series(x).where(lambda s: s > 0)).interpolate(limit_direction="both").to_numpy()
    s = pd.Series(x)
    r = s - s.shift(1).rolling(24).mean()
    print(h.name, len(s), round(float(r.var()), 4))
