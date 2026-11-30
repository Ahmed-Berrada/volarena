"""Daily check of the pinned model revisions on Hugging Face (`volarena check-pins`).

Every TSFM is loaded at a pinned revision. If a publisher deletes or rewrites that revision,
loading fails as soon as the GitHub Actions weight cache expires, and the model silently
drops out of the live benchmark. This check fails (exit 1) if a pinned revision no longer
resolves, and reports, for information, when a repository's main branch has moved: that is
a new version, which may enter the benchmark only by a dated amendment.
"""

from __future__ import annotations

import argparse
import json
import urllib.error
import urllib.request

PINS: dict[str, tuple[str, str]] = {
    # model id: (repository, pinned revision)
    "chronos-2": ("amazon/chronos-2", "29ec3766d36d6f73f0696f85560a422f50e8498c"),
    "timesfm-2.5": ("google/timesfm-2.5-200m-pytorch", "1d952420fba87f3c6dee4f240de0f1a0fbc790e3"),
    "tirex": ("NX-AI/TiRex", "43ebaaff068c1390785c387b3e5178df3f4c92ca"),
    "moirai-2": ("Salesforce/moirai-2.0-R-small", "30f43ff08c8494f4943ae1521e9d4e94a0fbb389"),
    "ttm": ("ibm-granite/granite-timeseries-ttm-r2", "d6a79570cac0f33d526601cd3a0fc7c80a8f9a2f"),
}
API = "https://huggingface.co/api/models"


def _get(url: str) -> dict | None:
    req = urllib.request.Request(url, headers={"User-Agent": "volarena-pin-check"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as exc:
        if exc.code in (404, 401):
            return None
        raise


def check() -> list[dict]:
    rows = []
    for model, (repo, rev) in PINS.items():
        pinned = _get(f"{API}/{repo}/revision/{rev}")
        main = _get(f"{API}/{repo}")
        rows.append(
            {
                "model": model,
                "repo": repo,
                "pinned": rev[:12],
                "pinned_resolves": pinned is not None,
                "main": (main or {}).get("sha", "")[:12],
                "main_moved": bool(main) and main.get("sha") != rev,
            }
        )
    return rows


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(prog="volarena check-pins").parse_args(argv)
    rows = check()
    for r in rows:
        flag = "OK " if r["pinned_resolves"] else "MISSING"
        moved = " (main moved: new version available, amendment needed)" if r["main_moved"] else ""
        print(f"{flag} {r['model']:12s} {r['repo']} @ {r['pinned']}{moved}")
    return 0 if all(r["pinned_resolves"] for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
