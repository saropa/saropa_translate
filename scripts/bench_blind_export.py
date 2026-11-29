#!/usr/bin/env python3
"""Entry point: blind export of a benchmark run for the judge and native reviewers (plan 4.1, 5.7).

Reads results.jsonl from --in; writes judgments.csv (random labels, rows
shuffled per locale, blank verdict and reason columns), native_<locale>.csv
(20 rows per locale with the plan 4.1 error scheme) and blind_key.json (the
label map: keep it away from the judge). Contacts nothing; no model runs.

Usage:
    D:\\Tools\\Python\\Python314\\python.exe d:\\src\\saropa_translate\\scripts\\bench_blind_export.py --in D:\\tmp\\bench_round1 --out D:\\tmp\\bench_round1_blind
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS / ".shared"))

from bench import blind, paths, testset  # noqa: E402

DEFAULT_SET = SCRIPTS.parent / "bench" / "sets" / "round1.jsonl"


def main(argv: list[str] | None = None) -> int:
    """Export; the output folder passes the same location rules as a run folder."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="run_dir", required=True, help="run folder holding results.jsonl")
    ap.add_argument("--out", required=True, help="output folder")
    ap.add_argument("--set", default=str(DEFAULT_SET), help="test set, for English and context")
    ap.add_argument("--seed", type=int, default=None, help="fix the shuffle (default: random, recorded in the key)")
    args = ap.parse_args(argv)
    run_dir = Path(args.run_dir)
    if not (run_dir / "results.jsonl").is_file():
        sys.stderr.write(f"bench_blind_export: no results.jsonl in {run_dir}\n")
        return 2
    out = paths.require_out_dir(args.out, "bench_blind_export")
    rows = {r["id"]: r for r in testset.load(args.set)}
    counts = blind.export(run_dir, out, rows, seed=args.seed)
    print(f"wrote {out / 'judgments.csv'} ({counts['items']} items, {counts['systems']} systems, "
          f"{counts['locales']} locales); key in {out / 'blind_key.json'} (do not show it to the judge)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
