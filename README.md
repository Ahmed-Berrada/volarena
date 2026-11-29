# VolArena live state

This orphan branch holds the live state of [VolArena](https://github.com/Ahmed-Berrada/volarena): it is written only by the `live` workflow (bot commits), never by hand.

- `data/hourly/<ASSET>/<YYYY-MM>.csv`: derived hourly statistics (RV, RQ, log return, bar count), no prices.
- `live/forecasts/<date>.jsonl`: forecasts, canonical JSON, one batch per run.
- `live/ledger.jsonl`: hash chain over the batches (genesis entry fingerprints the protocol).
- `live/tsa/<seq>.<tsa>.tsr`: RFC 3161 timestamp tokens for each ledger entry.
- `live/proofs.csv`, `live/scores.csv`, `live/reconcile.csv`.

Protocol: https://github.com/Ahmed-Berrada/volarena/blob/main/docs/PROTOCOL.md
