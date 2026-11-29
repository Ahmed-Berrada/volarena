"""RFC 3161 timestamping of ledger entry hashes (ADR-005), via `openssl ts`."""

from __future__ import annotations

import re
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

import pandas as pd

TSAS: dict[str, str] = {
    "freetsa": "https://freetsa.org/tsr",
    "digicert": "http://timestamp.digicert.com",
}
TSA_DIR = Path(__file__).resolve().parents[2] / "docs" / "tsa"
TIMEOUT = 20
RETRIES = 2
_HEX64 = re.compile(r"[0-9a-f]{64}")


def _check_digest(digest_hex: str) -> str:
    d = digest_hex.lower()
    if not _HEX64.fullmatch(d):
        raise ValueError("digest must be 64 hex chars (SHA-256)")
    return d


def _openssl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["openssl", *args], capture_output=True, text=True, check=False)


def build_query(digest_hex: str) -> bytes:
    d = _check_digest(digest_hex)
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "q.tsq"
        r = _openssl("ts", "-query", "-digest", d, "-sha256", "-cert", "-out", str(out))
        if r.returncode != 0:
            raise RuntimeError(f"openssl ts -query failed: {r.stderr.strip()}")
        return out.read_bytes()


def request_token(digest_hex: str, tsa: str) -> bytes:
    """POST an RFC 3161 query for the digest to the TSA; return the DER reply (.tsr)."""
    url = TSAS[tsa]
    query = build_query(digest_hex)
    last: Exception | None = None
    for attempt in range(RETRIES + 1):
        try:
            req = urllib.request.Request(
                url, data=query, headers={"Content-Type": "application/timestamp-query"}
            )
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:  # noqa: S310
                body = resp.read()
            gen_time(body)  # parses and checks status Granted
            return body
        except Exception as e:  # noqa: BLE001
            last = e
            if attempt < RETRIES:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{tsa}: token request failed: {last}") from last


def gen_time(token_bytes: bytes) -> pd.Timestamp:
    """genTime of a timestamp reply (UTC). Raises if the reply is not 'Granted'."""
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "t.tsr"
        p.write_bytes(token_bytes)
        r = _openssl("ts", "-reply", "-in", str(p), "-text")
    if r.returncode != 0:
        raise ValueError(f"unparseable timestamp reply: {r.stderr.strip()}")
    if not re.search(r"^Status: (Granted|Granted with Mods)", r.stdout, re.M):
        raise ValueError("timestamp reply not granted")
    m = re.search(r"^Time stamp: (.+)$", r.stdout, re.M)
    if not m:
        raise ValueError("no genTime in reply")
    ts = pd.to_datetime(m.group(1).replace("GMT", "").strip(), utc=True)
    return pd.Timestamp(ts)


def verify_token(
    token_path: str | Path, digest_hex: str, tsa: str, tsa_dir: Path | None = None
) -> bool:
    """True iff the token is a valid TSA signature over digest, chaining to the pinned CA."""
    d = _check_digest(digest_hex)
    base = Path(tsa_dir) if tsa_dir else TSA_DIR
    cmd = [
        "ts", "-verify", "-digest", d,
        "-in", str(token_path), "-CAfile", str(base / f"{tsa}-ca.pem"),
    ]  # fmt: skip
    cert = base / f"{tsa}-tsa.crt"
    if cert.exists():
        cmd += ["-untrusted", str(cert)]
    r = _openssl(*cmd)
    return r.returncode == 0 and "Verification: OK" in r.stdout + r.stderr


def stamp_entry(live_dir: str | Path, entry: dict) -> dict[str, str]:
    """Request tokens from every TSA independently; write live/tsa/<seq>.<tsa>.tsr.

    Returns {tsa: path} on success or {tsa: "error: ..."} on failure.
    """
    out_dir = Path(live_dir) / "tsa"
    out_dir.mkdir(parents=True, exist_ok=True)
    seq, digest = entry["seq"], entry["hash"]
    result: dict[str, str] = {}
    for tsa in TSAS:
        try:
            token = request_token(digest, tsa)
            path = out_dir / f"{seq}.{tsa}.tsr"
            path.write_bytes(token)
            result[tsa] = str(path)
        except Exception as e:  # noqa: BLE001
            result[tsa] = f"error: {e}"
    return result


def proof_time(live_dir: str | Path, entry: dict) -> pd.Timestamp | None:
    """Earliest genTime among tokens that verify against the entry hash, else None."""
    times = []
    for tsa in TSAS:
        path = Path(live_dir) / "tsa" / f"{entry['seq']}.{tsa}.tsr"
        if not path.exists():
            continue
        try:
            if verify_token(path, entry["hash"], tsa):
                times.append(gen_time(path.read_bytes()))
        except (ValueError, OSError):
            continue
    return min(times) if times else None
