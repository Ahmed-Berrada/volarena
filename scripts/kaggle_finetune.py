"""Self-contained H2 fine-tuning for a Kaggle GPU notebook (amendment A5).

How to run (about 15 minutes):
  1. kaggle.com -> New Notebook -> Settings: Accelerator "GPU T4 x2" (or P100), Internet ON.
  2. First cell:  !pip install -q "chronos-forecasting==2.3.2" peft
  3. Second cell: paste this whole file and run it.
  4. Download /kaggle/working/chronos-2-ft.tar.gz (Output panel) and give it to the
     VolArena operator, with the printed SHA-256.

It downloads the public derived hourly statistics from the `live` branch of the VolArena
repository and applies the frozen recipe of amendment A5. Nothing here may be changed: the
recipe was committed before any fine-tuning run (see PREREGISTRATION.md, A5).
"""

import hashlib
import io
import json
import tarfile
import time
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from chronos import Chronos2Pipeline

RAW = "https://raw.githubusercontent.com/Ahmed-Berrada/volarena/live/data/hourly"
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
OUT = Path("/kaggle/working") if Path("/kaggle/working").exists() else Path("ft-out")


def month_csv(asset: str, month: str) -> pd.DataFrame | None:
    try:
        with urllib.request.urlopen(f"{RAW}/{asset}/{month}.csv", timeout=60) as r:
            return pd.read_csv(io.BytesIO(r.read()), parse_dates=["ts"], index_col="ts")
    except urllib.error.HTTPError:
        return None


def training_series(asset: str) -> np.ndarray:
    """Log hourly RV, invalid hours interpolated in log space (ADR-009), 2020-2025 only."""
    months = pd.period_range("2020-01", "2025-12", freq="M").astype(str)
    df = pd.concat([d for m in months if (d := month_csv(asset, m)) is not None]).sort_index()
    df = df[~df.index.duplicated(keep="last")]
    grid = pd.date_range(df.index[0], df.index[-1], freq="h")
    df = df.reindex(grid).loc[TRAIN_START:TRAIN_END]
    rv = df["rv"].to_numpy(dtype=float, copy=True)
    rv[~df["valid"].fillna(False).astype(bool).to_numpy()] = np.nan
    with np.errstate(divide="ignore"):
        lx = np.log(np.where(rv > 0, rv, np.nan))
    return pd.Series(lx).interpolate(limit_direction="both").to_numpy(np.float32)


torch.manual_seed(RECIPE["seed"])
np.random.seed(RECIPE["seed"])
inputs = [training_series(a) for a in ("BTC", "ETH", "SOL")]
print("training series lengths:", [len(x) for x in inputs])  # expect 52607, 52607, 47249
device = "cuda" if torch.cuda.is_available() else "cpu"
pipe = Chronos2Pipeline.from_pretrained(BASE, revision=REVISION, device_map=device)
t0 = time.time()
ft = pipe.fit(
    inputs,
    prediction_length=RECIPE["prediction_length"],
    finetune_mode=RECIPE["finetune_mode"],
    learning_rate=RECIPE["learning_rate"],
    num_steps=RECIPE["num_steps"],
    batch_size=RECIPE["batch_size"],
    context_length=RECIPE["context_length"],
    output_dir=OUT / "trainer",
    seed=RECIPE["seed"],
    report_to=[],
)
elapsed = time.time() - t0
model_dir = OUT / "chronos-2-ft"
ft.save_pretrained(model_dir)
meta = RECIPE | {
    "base": BASE,
    "revision": REVISION,
    "train": [TRAIN_START, TRAIN_END],
    "device": device,
    "torch": torch.__version__,
    "seconds": round(elapsed),
    "series_lengths": [len(x) for x in inputs],
}
(model_dir / "volarena_recipe.json").write_text(json.dumps(meta, indent=1))
tarball = OUT / "chronos-2-ft.tar.gz"
with tarfile.open(tarball, "w:gz") as tf:
    tf.add(model_dir, arcname="chronos-2-ft")
print(json.dumps(meta, indent=1))
print("SHA-256", hashlib.sha256(tarball.read_bytes()).hexdigest(), tarball)
