# VolArena data API

Every number on the [leaderboard](https://ahmed-berrada.github.io/volarena/) comes from
plain files on the orphan branch `live` of
[Ahmed-Berrada/volarena](https://github.com/Ahmed-Berrada/volarena). There is no server:
the branch is the API, served by GitHub's raw file host. It is written only by the `live`
workflow, about four times an hour.

Schema version: **1** (see [Stability](#stability)). Protocol: [PROTOCOL.md](PROTOCOL.md) v1.0.

## Base URL and index

```
https://raw.githubusercontent.com/Ahmed-Berrada/volarena/live/
```

| Resource | Path (relative to the base URL) | Format |
|---|---|---|
| Hourly statistics | `data/hourly/<ASSET>/<YYYY-MM>.csv` | CSV |
| Forecasts of a UTC day | `live/forecasts/<YYYY-MM-DD>.jsonl` | JSON lines |
| Ledger | `live/ledger.jsonl` | JSON lines |
| Timestamp tokens | `live/tsa/<seq>.<tsa>.tsr` | DER (RFC 3161 `TimeStampResp`) |
| Verified proof times | `live/proofs.csv` | CSV |
| Scores | `live/scores.csv` | CSV |
| Reconciliation log | `live/reconcile.csv` | CSV |

`<ASSET>` is `BTC`, `ETH` or `SOL`. `<tsa>` is `freetsa` or `digicert`. `<seq>` is a ledger
entry number.

The site publishes two derived JSON files on each run:

- <https://ahmed-berrada.github.io/volarena/api.json>: index of the URLs above, the schema
  version, the list of forecast dates, the ledger `seq` range and the current chain head.
- <https://ahmed-berrada.github.io/volarena/leaderboard.json>: the leaderboard rows
  (descriptive; see [leaderboard.json](#leaderboardjson)).

Raw files are cached by GitHub for up to about five minutes. For an exact snapshot, clone
the branch (`git clone --branch live --single-branch ...`) or pin a commit SHA in place of
`live` in the URL.

## Conventions

- Times are UTC, ISO 8601, second precision, with a `Z` suffix (`2026-11-29T17:00:00Z`).
- A window is the half-open interval `[window_start, window_end)`. `1h` windows start on the
  hour, `1d` windows at 00:00, `1w` windows on Monday 00:00.
- **Variance unit.** `rv`, `forecast` and `realized` are variances of the log price over the
  stated span (squared log returns, not percent, not annualised). To convert a window
  variance `F` over `H` hours into annualised volatility in percent:
  `sqrt(F * 8760 / H) * 100` (`H` = 1, 24 or 168).
- CSV: comma-separated, header row, `\n` line endings, floats in `%.10e`, empty cell = missing.
- Booleans in CSV are `True` / `False`.
- Model identifiers are `name@version` (`log-har-s@1`). A new version is a new model.

## Schemas

### `data/hourly/<ASSET>/<YYYY-MM>.csv`

One row per UTC hour, derived from Binance spot 1-minute bars ([PROTOCOL.md § 2](PROTOCOL.md#2-data-and-target-volarenadata-volarenascoring)).
No price is published.

| Field | Type | Unit | Meaning |
|---|---|---|---|
| `ts` | timestamp | UTC | Start of the hour |
| `rv` | float | log-return² | Realized variance: 5-minute squared log returns, averaged over the 5 grid offsets |
| `rq` | float | log-return⁴ | Realized quarticity (M/3)·Σr⁴, 5-minute grid, M = 12 |
| `ret` | float | log-return | Log return over the hour |
| `n_bars` | int | bars | 1-minute bars received (60 = complete) |
| `valid` | bool | | `n_bars ≥ 54`; a window containing an invalid hour is void |

Rows of the last 3 days can change: late bars fill in, and the daily reconciliation
overwrites them with the exchange archive (logged in `reconcile.csv`).

### `live/forecasts/<YYYY-MM-DD>.jsonl`

One canonical JSON object per line (sorted keys, no spaces). The file is named after the
UTC day of `issued_at`. Lines are append-only; the ledger fixes which lines belong to which
batch.

| Field | Type | Unit | Meaning |
|---|---|---|---|
| `model` | string | | `name@version` |
| `family` | string | | `naive`, `econometric`, `tsfm-zero-shot`, `tsfm-finetuned`, `implied` |
| `asset` | string | | `BTC`, `ETH`, `SOL` |
| `symbol` | string | | Binance symbol (`BTCUSDT`, ...) |
| `source` | string | | Always `binance-spot` in protocol 1.0 |
| `horizon` | string | | `1h`, `1d`, `1w` |
| `window_start` | timestamp | UTC | Window open, S |
| `window_end` | timestamp | UTC | Window close |
| `issued_at` | timestamp | UTC | Time the run issued the batch (before S − 15 min) |
| `info_last_row` | timestamp | UTC | Last hourly row of the information set (S − 2 h) |
| `stale_hours` | int | hours | Trailing invalid hours in the information set (≤ 3) |
| `forecast` | float | log-return² | Forecast of total realized variance over the window |
| `q` | float[9] | log(log-return²) | TSFMs only: native quantiles 0.1 … 0.9 of log variance |
| `protocol` | string | | Protocol version (`"1.0"`) |
| `code` | string | | Short commit of `main` that produced the forecast |

### `live/ledger.jsonl`

One canonical JSON entry per batch ([PROTOCOL.md § 5.1](PROTOCOL.md#51-ledger-volarenaledger)).

| Field | Type | Meaning |
|---|---|---|
| `seq` | int | Entry number, contiguous from 0 |
| `issued_at` | timestamp | Batch issue time |
| `file` | string | Forecast file, relative to `live/` (`forecasts/2026-11-29.jsonl`) |
| `first_line` | int | 0-based first line of the batch in `file` |
| `n_lines` | int | Number of lines in the batch |
| `batch_sha256` | hex | SHA-256 of the batch lines joined by `\n` (no trailing newline) |
| `prev` | hex | `hash` of the previous entry (64 zeros for seq 0) |
| `protocol` | object | Genesis entry only: version and SHA-256 of PROTOCOL.md, PREREGISTRATION.md, DECISIONS.md |
| `hash` | hex | SHA-256 of the canonical JSON of the entry without `hash` |

Canonical JSON: `json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)`.

### `live/tsa/<seq>.<tsa>.tsr`

RFC 3161 timestamp reply (DER) over the SHA-256 digest `hash` of ledger entry `seq`, from
FreeTSA (`freetsa`) or DigiCert (`digicert`). Verify against the CA certificates pinned in
[docs/tsa/](tsa/README.md) on `main`. The proof time is the token's `genTime`. A token can be
missing if the authority was unreachable; the other one usually covers the entry.

### `live/proofs.csv`

Cache of verified proof times, one row per entry with at least one verified token.

| Field | Type | Meaning |
|---|---|---|
| `seq` | int | Ledger entry |
| `proof_time` | timestamp | Earliest verified `genTime` among the entry's tokens |

A forecast is **valid** iff its entry's `proof_time` is earlier than its `window_start`.

### `live/scores.csv`

One row per scored forecast, sorted by `window_start`, `horizon`, `asset`, `model`.

| Field | Type | Unit | Meaning |
|---|---|---|---|
| `model`, `family`, `asset`, `horizon` | string | | As in the forecast record |
| `window_start`, `window_end`, `issued_at` | timestamp | UTC | As in the forecast record |
| `forecast` | float | log-return² | Forecast variance |
| `realized` | float | log-return² | Sum of hourly `rv` over the window; empty if void |
| `qlike` | float | | `realized/forecast − log(realized/forecast) − 1`; empty unless `ok`/`unproven` |
| `mse` | float | log-return⁴ | `(realized − forecast)²`; empty unless `ok`/`unproven` |
| `status` | string | | `ok`, `unproven` (no timestamp before S), `void` (missing data), `late` |
| `final` | bool | | `False` for 72 h after `window_end` (row may still change), then `True` (never changes) |

Only `ok` rows with `final = True` enter the pre-registered tests.

### `live/reconcile.csv`

Every hourly row changed by the daily reconciliation with the Binance archive.

| Field | Type | Unit | Meaning |
|---|---|---|---|
| `asset` | string | | Asset |
| `ts` | timestamp | UTC | Hour that changed |
| `reconciled_at` | timestamp | UTC | Run time |
| `rv_live`, `rv_archive` | float | log-return² | RV before and after |
| `bars_live`, `bars_archive` | int | bars | Bar count before and after |

The file does not exist until the first change.

### `leaderboard.json`

`{"schema_version", "updated", "rows": [...]}`. Each row: `asset`, `horizon`, `model`,
`family`, `n` (common windows), `qlike` and `mse` (means over the common windows),
`benchmark`, `ratio` (QLIKE / benchmark QLIKE), `vs_har_p` (two-sided Diebold–Mariano p
against the benchmark, `null` for the benchmark or below 10 windows), `provisional` (share
of the model's common windows not yet final), `rank`. Descriptive only: it uses provisional
scores and is not a pre-registered test.

## Stability

- Within schema version 1, fields are only ever **added**, never renamed, removed or
  re-typed, and units never change. Parse by column name, not position.
- Final scores (`final = True`), ledger entries, forecast lines and tokens never change once
  pushed; `volarena verify-timing` checks that the ledger history is append-only.
- Provisional scores, the last 3 days of hourly rows and `leaderboard.json` can change on
  any run.
- A breaking change bumps `schema_version` in `api.json` and is recorded as a dated
  amendment in [PROTOCOL.md § 8](PROTOCOL.md#8-amendments).

## Examples

### Python (pandas)

```python
import hashlib, json
import numpy as np
import pandas as pd
import requests

BASE = "https://raw.githubusercontent.com/Ahmed-Berrada/volarena/live"

scores = pd.read_csv(f"{BASE}/live/scores.csv", parse_dates=["window_start", "window_end"])
ok = scores[(scores.status == "ok") & scores.final]
print(ok.groupby(["horizon", "asset", "model"]).qlike.mean().unstack(["horizon", "asset"]))

hourly = pd.read_csv(f"{BASE}/data/hourly/BTC/2026-11.csv", parse_dates=["ts"])
hourly["vol_pct"] = np.sqrt(hourly.rv * 8760) * 100  # annualised, per hour

# Check the hash chain and every batch.
def canonical(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=True)

ledger = [json.loads(x) for x in requests.get(f"{BASE}/live/ledger.jsonl").text.splitlines()]
files, prev = {}, "0" * 64
for e in ledger:
    body = {k: v for k, v in e.items() if k != "hash"}
    assert e["prev"] == prev and hashlib.sha256(canonical(body).encode()).hexdigest() == e["hash"]
    lines = files.setdefault(e["file"], requests.get(f"{BASE}/live/{e['file']}").text.splitlines())
    batch = "\n".join(lines[e["first_line"] : e["first_line"] + e["n_lines"]])
    assert hashlib.sha256(batch.encode()).hexdigest() == e["batch_sha256"]
    prev = e["hash"]
print("chain OK, head", prev)
```

### curl and jq

```bash
BASE=https://raw.githubusercontent.com/Ahmed-Berrada/volarena/live

# Chain head and number of entries
curl -s $BASE/live/ledger.jsonl | jq -s '{entries: length, head: .[-1].hash}'

# Forecasts committed for windows that have not opened yet, as annualised vol %
NOW=$(date -u +%Y-%m-%dT%H:%M:%SZ)
curl -s $BASE/live/forecasts/$(date -u +%F).jsonl | jq -r --arg now "$NOW" '
  select(.window_start > $now)
  | [.window_start, .horizon, .asset, .model,
     ((.forecast * 8760 / ({"1h":1,"1d":24,"1w":168}[.horizon])) | sqrt * 100 | . * 10 | round / 10)]
  | @tsv'

# Verify one RFC 3161 token (needs the pinned certificates from main: docs/tsa/)
SEQ=0
H=$(curl -s $BASE/live/ledger.jsonl | jq -r "select(.seq==$SEQ).hash")
curl -s -o $SEQ.freetsa.tsr $BASE/live/tsa/$SEQ.freetsa.tsr
openssl ts -verify -digest $H -in $SEQ.freetsa.tsr \
  -CAfile docs/tsa/freetsa-ca.pem -untrusted docs/tsa/freetsa-tsa.crt
openssl ts -reply -in $SEQ.freetsa.tsr -text | grep 'Time stamp'
```

The full check (chain, batches, schema, append-only history, every token) is
`uv run volarena verify`, `verify-timing` and `verify-tsa` on a checkout of both branches;
see the [README](../README.md#quick-start).
