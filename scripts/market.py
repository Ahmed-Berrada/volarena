"""Model vs market: Deribit implied volatility (dvol) against the econometric benchmark.

Descriptive extension C (DECISIONS.md section 1, ADR-014). Implied variance contains a
volatility risk premium, so a raw loss comparison is unfair to it. Three questions:

1. Loss: mean QLIKE ratio dvol / benchmark, and the VRP sign (share of windows where the
   implied variance exceeds the realized one).
2. Information: Mincer-Zarnowitz regression log RV = a + b log F. The intercept absorbs the
   premium; b and R^2 measure information content.
3. Encompassing: log RV = a + b1 log F_dvol + b2 log F_bench. If b1 is significant, implied
   volatility carries information the benchmark does not.
Standard errors: Newey-West (HAC) with lag max(4(n/100)^(2/9), h_obs - 1).

    uv run python scripts/market.py results/v1/bt_market > market.md
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm

BENCH = {"1h": "log-har-s@1", "1d": "log-har@1", "1w": "log-har@1"}


def hac_fit(y: np.ndarray, x: np.ndarray) -> sm.regression.linear_model.RegressionResultsWrapper:
    n = len(y)
    lag = int(np.floor(4 * (n / 100) ** (2 / 9)))
    return sm.OLS(y, sm.add_constant(x)).fit(cov_type="HAC", cov_kwds={"maxlags": lag})


def main(root: str) -> None:
    d = Path(root)
    print("## Model vs market: Deribit implied volatility (descriptive, extension C)\n")
    print(
        "Implied variance F = (DVOL/100)² · H/8760, known at S − 1 h. Sample: 2021-03-25 to "
        "2026-11-27 (1h: every 7th window). `VRP>0` = share of windows where implied variance "
        "exceeds realized variance. MZ: log RV = a + b·log F (HAC s.e.). Encompassing: "
        "log RV = a + b₁·log F_dvol + b₂·log F_bench.\n"
    )
    print(
        "| horizon | asset | n | QLIKE ratio dvol/bench | VRP>0 | MZ a | MZ b | MZ R² | "
        "bench R² | enc. b₁ (dvol) | p(b₁) | enc. b₂ (bench) | p(b₂) |"
    )
    print("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for h in ("1h", "1d", "1w"):
        for a in ("BTC", "ETH"):
            f = d / f"bt_{a}_{h}.csv"
            if not f.exists():
                continue
            df = pd.read_csv(f)
            w = df.pivot_table(
                index="window_start", columns="model", values=["forecast", "qlike", "realized"]
            )
            need = ["dvol@1", BENCH[h]]
            if not all(m in w["forecast"] for m in need):
                continue
            x = pd.DataFrame(
                {
                    "fd": w["forecast"]["dvol@1"],
                    "fb": w["forecast"][BENCH[h]],
                    "qd": w["qlike"]["dvol@1"],
                    "qb": w["qlike"][BENCH[h]],
                    "rv": w["realized"][BENCH[h]],
                }
            ).dropna()
            x = x[(x[["fd", "fb", "rv"]] > 0).all(axis=1)]
            ly, ld, lb = np.log(x["rv"]), np.log(x["fd"]), np.log(x["fb"])
            mz = hac_fit(ly.to_numpy(), ld.to_numpy())
            mzb = hac_fit(ly.to_numpy(), lb.to_numpy())
            enc = hac_fit(ly.to_numpy(), np.column_stack([ld, lb]))
            print(
                f"| {h} | {a} | {len(x)} | {x['qd'].mean() / x['qb'].mean():.3f} | "
                f"{(x['fd'] > x['rv']).mean():.2f} | {mz.params[0]:.2f} | {mz.params[1]:.2f} | "
                f"{mz.rsquared:.3f} | {mzb.rsquared:.3f} | {enc.params[1]:.2f} | "
                f"{enc.pvalues[1]:.3g} | {enc.params[2]:.2f} | {enc.pvalues[2]:.3g} |"
            )


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "results/v1/bt_market")
