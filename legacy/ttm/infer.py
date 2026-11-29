"""TinyTimeMixer r2 inference script (runs inside legacy/ttm, torch 2.11 + granite-tsfm).

Usage: python infer.py IN.npz OUT.npz
IN : flat, lens, steps (int), meta (json: repo, revisions {"512": sha, "1024": sha,
     "1536": sha}). Branch = largest of 1536/1024/512 <= len (min 512; shorter contexts
     are left-padded with the first value and masked as unobserved, the last 512 are used
     when longer). OUT: mu (N, steps) point forecasts of the log value.
"""

import json
import os
import sys

import numpy as np
import torch

SIZES = (1536, 1024, 512)


def branch(n: int) -> int:
    return next((s for s in SIZES if s <= n), 512)


def main(src: str, dst: str) -> None:
    torch.set_num_threads(int(os.environ.get("OMP_NUM_THREADS", "2")))
    z = np.load(src, allow_pickle=False)
    meta = json.loads(str(z["meta"]))
    flat, lens, steps = z["flat"], z["lens"], int(z["steps"])
    ctxs = np.split(flat, np.cumsum(lens)[:-1])
    from tsfm_public.models.tinytimemixer import TinyTimeMixerForPrediction

    mu = np.full((len(ctxs), steps), np.nan)
    groups: dict[int, list[int]] = {}
    for i, c in enumerate(ctxs):
        groups.setdefault(branch(len(c)), []).append(i)
    for size, idx in groups.items():
        model = TinyTimeMixerForPrediction.from_pretrained(
            meta["repo"], revision=meta["revisions"][str(size)]
        ).eval()
        x = np.zeros((len(idx), size, 1), dtype=np.float32)
        m = np.zeros((len(idx), size, 1), dtype=np.float32)
        for k, i in enumerate(idx):
            c = ctxs[i][-size:]
            x[k, size - len(c) :, 0] = c
            x[k, : size - len(c), 0] = c[0]
            m[k, size - len(c) :, 0] = 1.0
        for j in range(0, len(idx), 32):
            with torch.inference_mode():
                o = model(
                    past_values=torch.from_numpy(x[j : j + 32]),
                    past_observed_mask=torch.from_numpy(m[j : j + 32]),
                )
            p = o.prediction_outputs[:, :steps, 0].numpy()
            mu[idx[j : j + 32]] = p
    np.savez(dst, mu=mu)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
