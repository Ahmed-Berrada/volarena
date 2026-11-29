"""Fine-tune Chronos-2 with LoRA for hypothesis H2 (amendment A5 of PREREGISTRATION.md).

Every setting below is fixed by amendment A5. Do not tune them: the holdout (2026) and the
live sample must stay unseen by any choice made here.

    uv run --group tsfm python scripts/finetune_chronos.py --out ckpt/chronos-2-ft
    uv run --group tsfm python scripts/finetune_chronos.py --steps 5 --out /tmp/x   # timing

Writes the fine-tuned pipeline to --out, a tarball next to it and its SHA-256.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import tarfile
import time
from pathlib import Path

import numpy as np
import pandas as pd

from volarena.data import store
from volarena.models.base import rv_array

BASE = "amazon/chronos-2"
REVISION = "29ec3766d36d6f73f0696f85560a422f50e8498c"
TRAIN_START, TRAIN_END = "2020-01-01", "2025-12-31 23:00"
RECIPE = {
    "finetune_mode": "lora",
    "learning_rate": 1e-5,
    "num_steps": 1000,
    "batch_size": 64,
    "context_length": 2048,
    "prediction_length": 2,
    "seed": 20261130,
}


def training_series(asset: str) -> np.ndarray:
    """Log hourly RV, invalid hours interpolated in log space (ADR-009), 2020-2025 only."""
    full = store.load(asset).loc[TRAIN_START:TRAIN_END]
    rv = rv_array(full)
    with np.errstate(divide="ignore"):
        lx = np.log(np.where(rv > 0, rv, np.nan))
    return pd.Series(lx).interpolate(limit_direction="both").to_numpy(np.float32)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument(
        "--steps", type=int, default=RECIPE["num_steps"], help="only for timing; A5 fixes 1000"
    )
    args = ap.parse_args(argv)

    import torch
    from chronos import Chronos2Pipeline

    torch.manual_seed(RECIPE["seed"])
    np.random.seed(RECIPE["seed"])
    torch.set_num_threads(4)
    inputs = [training_series(a) for a in ("BTC", "ETH", "SOL")]
    print("training series lengths:", [len(x) for x in inputs])
    pipe = Chronos2Pipeline.from_pretrained(BASE, revision=REVISION, device_map="cpu")
    out = Path(args.out)
    t0 = time.time()
    ft = pipe.fit(
        inputs,
        prediction_length=RECIPE["prediction_length"],
        finetune_mode=RECIPE["finetune_mode"],
        learning_rate=RECIPE["learning_rate"],
        num_steps=args.steps,
        batch_size=RECIPE["batch_size"],
        context_length=RECIPE["context_length"],
        output_dir=out.parent / (out.name + "-trainer"),
        seed=RECIPE["seed"],
        report_to=[],
    )
    elapsed = time.time() - t0
    print(f"{args.steps} steps in {elapsed:.0f} s ({elapsed / args.steps:.2f} s/step)")
    ft.save_pretrained(out)
    meta = RECIPE | {
        "num_steps": args.steps,
        "base": BASE,
        "revision": REVISION,
        "train": [TRAIN_START, TRAIN_END],
        "seconds": round(elapsed),
    }
    (out / "volarena_recipe.json").write_text(json.dumps(meta, indent=1))
    tarball = out.parent / (out.name + ".tar.gz")
    with tarfile.open(tarball, "w:gz") as tf:
        tf.add(out, arcname=out.name)
    digest = hashlib.sha256(tarball.read_bytes()).hexdigest()
    print("tarball", tarball, "sha256", digest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
