"""Moirai-2 inference server script (runs inside legacy/moirai, torch 2.4 + uni2ts 2.0.0).

Usage: python infer.py IN.npz OUT.npz
IN : flat (float32 contexts concatenated), lens (int64), steps (int), meta (json str with
     repo, revision, max_context). OUT: q (N, steps, 9) float64 log-quantiles at 0.1..0.9.
"""

import json
import sys

import numpy as np
import torch


def main(src: str, dst: str) -> None:
    torch.set_num_threads(int(__import__("os").environ.get("OMP_NUM_THREADS", "2")))
    z = np.load(src, allow_pickle=False)
    meta = json.loads(str(z["meta"]))
    flat, lens, steps = z["flat"], z["lens"], int(z["steps"])
    ctxs = np.split(flat, np.cumsum(lens)[:-1])
    from uni2ts.model.moirai2 import Moirai2Forecast, Moirai2Module

    module = Moirai2Module.from_pretrained(meta["repo"], revision=meta["revision"])
    model = Moirai2Forecast(
        module=module,
        prediction_length=steps,
        context_length=min(int(lens.max()), int(meta["max_context"])),
        target_dim=1,
        feat_dynamic_real_dim=0,
        past_feat_dynamic_real_dim=0,
    )
    model.eval()
    out = []
    for i in range(0, len(ctxs), 16):
        batch = [c.astype(np.float32)[:, None] for c in ctxs[i : i + 16]]
        with torch.inference_mode():
            p = model.predict(batch)  # (B, 9 quantiles, steps)
        out.append(np.asarray(p, dtype=np.float64).reshape(len(batch), 9, steps))
    q = np.concatenate(out).transpose(0, 2, 1)  # (N, steps, 9)
    np.savez(dst, q=q)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
