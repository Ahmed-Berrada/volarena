"""Tamper-evident forecast ledger (docs/PROTOCOL.md section 5).

Each live run writes one *batch*: the forecasts it issued, as canonical JSON lines in
``live/forecasts/<YYYY-MM-DD>.jsonl``. It then appends one entry to ``live/ledger.jsonl``:

    {"seq", "issued_at", "file", "first_line", "n_lines", "batch_sha256", "prev", "hash"}

``hash`` = SHA-256 of the canonical entry without ``hash``; ``prev`` = previous entry's
hash. Rewriting any forecast changes its batch hash; rewriting any entry breaks every
later ``prev`` link. Git history (pushed before the window opens) proves *when*; the hash
chain proves *what*, independently of Git, and its head can be anchored externally
(OpenTimestamps) for proof that does not rely on GitHub.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from volarena import config

GENESIS = "0" * 64
PROTOCOL_DOCS = ("docs/PROTOCOL.md", "docs/PREREGISTRATION.md", "docs/DECISIONS.md")


def protocol_fingerprint(code_root: Path | None = None) -> dict:
    """SHA-256 of each frozen protocol document, recorded in the genesis entry (ADR-006)."""
    root = code_root or Path(__file__).resolve().parents[2]
    out = {"version": config.PROTOCOL_VERSION}
    for rel in PROTOCOL_DOCS:
        p = root / rel
        out[rel] = hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None
    return out


def canonical(obj) -> str:
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    )


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


@dataclass
class Ledger:
    root: Path  # the ``live`` directory

    @property
    def path(self) -> Path:
        return self.root / "ledger.jsonl"

    def entries(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text().splitlines() if line]

    def append_batch(self, records: list[dict], issued_at: str, meta: dict | None = None) -> dict:
        """Write ``records`` as one batch and chain a ledger entry. Returns the entry."""
        if not records:
            raise ValueError("empty batch")
        day = issued_at[:10]
        rel = f"forecasts/{day}.jsonl"
        fpath = self.root / rel
        fpath.parent.mkdir(parents=True, exist_ok=True)
        existing = fpath.read_text().splitlines() if fpath.exists() else []
        lines = [canonical(r) for r in records]
        with fpath.open("a") as f:
            f.write("".join(line + "\n" for line in lines))
        prior = self.entries()
        entry = {
            "seq": len(prior),
            "issued_at": issued_at,
            "file": rel,
            "first_line": len(existing),
            "n_lines": len(lines),
            "batch_sha256": sha256("\n".join(lines)),
            "prev": prior[-1]["hash"] if prior else GENESIS,
        }
        if not prior:  # genesis: bind the chain to the frozen protocol documents
            entry["protocol"] = meta if meta is not None else protocol_fingerprint()
        entry["hash"] = sha256(canonical(entry))
        with self.path.open("a") as f:
            f.write(canonical(entry) + "\n")
        return entry

    def verify(self) -> list[str]:
        """Return a list of problems; empty means the ledger and every batch are intact."""
        problems: list[str] = []
        prev = GENESIS
        cache: dict[str, list[str]] = {}
        for i, e in enumerate(self.entries()):
            body = {k: v for k, v in e.items() if k != "hash"}
            if e.get("seq") != i:
                problems.append(f"entry {i}: seq is {e.get('seq')}")
            if e.get("prev") != prev:
                problems.append(f"entry {i}: broken chain (prev does not match)")
            if sha256(canonical(body)) != e.get("hash"):
                problems.append(f"entry {i}: entry hash mismatch")
            lines = cache.setdefault(e["file"], _lines(self.root / e["file"]))
            batch = lines[e["first_line"] : e["first_line"] + e["n_lines"]]
            if len(batch) != e["n_lines"] or sha256("\n".join(batch)) != e["batch_sha256"]:
                problems.append(f"entry {i}: batch {e['file']}:{e['first_line']} altered")
            prev = e.get("hash")
        # Batches must tile each file contiguously: an orphan line (crash between the
        # forecast append and the ledger append) or an overlap is a problem.
        ends: dict[str, int] = {}
        for i, e in enumerate(self.entries()):
            if e["first_line"] != ends.get(e["file"], 0):
                problems.append(
                    f"entry {i}: {e['file']} starts at line {e['first_line']}, "
                    f"expected {ends.get(e['file'], 0)}"
                )
            ends[e["file"]] = e["first_line"] + e["n_lines"]
        for f, n in ends.items():
            if len(cache.get(f, [])) != n:
                problems.append(f"{f}: {len(cache.get(f, []))} lines, ledger covers {n}")
        problems += self._check_records()
        return problems

    def _check_records(self) -> list[str]:
        problems, keys = [], set()
        required = {
            "source",
            "symbol",
            "model",
            "asset",
            "horizon",
            "window_start",
            "window_end",
            "forecast",
            "issued_at",
        }
        for r in self.records():
            missing = required - r.keys()
            if missing:
                problems.append(f"record {r.get('model')}: missing {sorted(missing)}")
                continue
            k = (r["model"], r["asset"], r["horizon"], r["window_start"])
            if k in keys:
                problems.append(f"duplicate forecast {k}")
            keys.add(k)
            if r["source"] != config.SOURCE:
                problems.append(f"forecast {k}: source {r.get('source')} != {config.SOURCE}")
            lead = pd.Timestamp(r["window_start"]) - pd.Timestamp(r["issued_at"])
            if lead < pd.Timedelta(minutes=config.MIN_LEAD_MINUTES):
                problems.append(
                    f"forecast {k} issued at {r['issued_at']}, "
                    f"less than {config.MIN_LEAD_MINUTES} min before its window"
                )
        return problems

    def batches(self) -> list[tuple[dict, list[dict]]]:
        """(entry, records) for every ledger entry."""
        out = []
        for e in self.entries():
            lines = _lines(self.root / e["file"])
            batch = lines[e["first_line"] : e["first_line"] + e["n_lines"]]
            out.append((e, [json.loads(x) for x in batch]))
        return out

    def records(self) -> list[dict]:
        out = []
        for e in self.entries():
            lines = _lines(self.root / e["file"])
            out += [json.loads(x) for x in lines[e["first_line"] : e["first_line"] + e["n_lines"]]]
        return out


def _lines(path: Path) -> list[str]:
    return path.read_text().splitlines() if path.exists() else []


def verify_timing(root: Path, repo: Path) -> list[str]:
    """Check that each ledger entry first appeared in a commit dated before the earliest
    window its batch forecasts. Uses the committer date, which on GitHub Actions is set by
    the runner; the push time recorded by GitHub (and the OpenTimestamps anchor, if any)
    are the independent confirmations described in docs/PROTOCOL.md section 5."""
    import subprocess

    import pandas as pd

    rel = (root / "ledger.jsonl").relative_to(repo).as_posix()

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=repo, capture_output=True, text=True, check=True
        ).stdout

    # Topological order: commit dates are not trusted to order history.
    log = git("log", "--topo-order", "--reverse", "--format=%H %cI", "--", rel).split("\n")
    entries = Ledger(root).entries()
    problems: list[str] = []
    seen = 0
    for line in filter(None, log):
        sha, date = line.split()
        past = [json.loads(x) for x in git("show", f"{sha}:{rel}").splitlines() if x]
        # History may only append: every entry that existed then must be unchanged now.
        for i, e in enumerate(past):
            if i >= len(entries) or e.get("hash") != entries[i].get("hash"):
                problems.append(f"commit {sha[:10]}: entry {i} differs from the current ledger")
                break
        committed = pd.Timestamp(date).tz_convert("UTC")
        for e in entries[seen : len(past)]:
            lines = _lines(root / e["file"])[e["first_line"] : e["first_line"] + e["n_lines"]]
            first = min(pd.Timestamp(json.loads(x)["window_start"]) for x in lines)
            if committed >= first:
                problems.append(f"entry {e['seq']}: committed {committed} >= window {first}")
        seen = max(seen, len(past))
    if seen < len(entries):
        problems.append(f"{len(entries) - seen} ledger entries are not committed yet")
    return problems


def late_unpushed(root: Path, n_pushed: int, now, margin_minutes: float) -> list[str]:
    """Entries after the first ``n_pushed`` whose earliest window opens less than
    ``margin_minutes`` after ``now``. The workflow calls this right before ``git push`` and
    drops the commit if anything is returned: a forecast that cannot be published in time
    is not issued at all."""
    import pandas as pd

    led = Ledger(root)
    out = []
    for e in led.entries()[n_pushed:]:
        lines = _lines(root / e["file"])[e["first_line"] : e["first_line"] + e["n_lines"]]
        first = min(pd.Timestamp(json.loads(x)["window_start"]) for x in lines)
        if first - pd.Timestamp(now) < pd.Timedelta(minutes=margin_minutes):
            out.append(f"entry {e['seq']}: window {first} opens too soon after {now}")
    return out
