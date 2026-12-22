#!/usr/bin/env python3
"""Command ``bench_blind_export``: blind export of a benchmark run for the judge and native reviewers (plan 4.1, 5.7).

Reads results.jsonl from --in; writes judgments.csv (random labels, rows
shuffled per locale, blank verdict and reason columns), native_<locale>.csv
(20 rows per locale with the plan 4.1 error scheme) and blind_key.json (the
label map: keep it away from the judge). Contacts nothing; no model runs.

Usage (from the repository root; <scratch> is any folder outside a repository, such as the
``SAROPA_TRANSLATE_SCRATCH_DIR`` folder or the system temp folder):
    py -3 scripts/translate.py bench_blind_export --in <scratch>/bench_round1 --out <scratch>/bench_round1_blind
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

# This file is scripts/.shared/commands/cmd_bench_blind_export.py: .shared is parents[1] and
# the repo root parents[3]. .shared goes on sys.path so ``bench`` imports.
SHARED = Path(__file__).resolve().parents[1]
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SHARED))

from bench import blind, paths, testset  # noqa: E402
from hub.cli._common import progress  # noqa: E402
from hub.l10n import t  # noqa: E402

DEFAULT_SET = REPO / "bench" / "sets" / "round1.jsonl"


def main(argv: list[str] | None = None) -> int:
    """Export; the output folder passes the same location rules as a run folder."""
    # prog is explicit: runpy sets argv[0] to this file while it runs, so argparse
    # would print cmd_bench_blind_export.py instead of the command as the owner types it.
    ap = argparse.ArgumentParser(prog="translate.py bench_blind_export", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="run_dir", required=True, help="run folder holding results.jsonl")
    ap.add_argument("--out", required=True, help="output folder")
    ap.add_argument("--set", default=str(DEFAULT_SET), help="test set, for English and context")
    ap.add_argument("--seed", type=int, default=None, help="fix the shuffle (default: random, recorded in the key)")
    args = ap.parse_args(argv)
    run_dir = Path(args.run_dir)
    if not (run_dir / "results.jsonl").is_file():
        sys.stderr.write(f"bench_blind_export: no results.jsonl in {run_dir}\n")
        return 2
    # Check the run has something to judge BEFORE creating the output folder, so a useless run leaves no empty
    # sheet folder behind for the owner to open.
    try:
        blind.check_judgeable(run_dir, {r["id"]: r for r in testset.load(args.set)})
    except blind.NothingToJudge as exc:
        # Plain words with the fix; the dashboard shows this text in the card where the owner pressed the button.
        sys.stderr.write(t(exc.key, **exc.params) + "\n")
        return 3
    out = paths.require_out_dir(args.out, "bench_blind_export")
    # Indeterminate steps: the export reads and writes in one call.
    progress(t("bench.progress.read"), step="read")
    rows = {r["id"]: r for r in testset.load(args.set)}
    progress(t("bench.progress.write"), step="write")
    counts = blind.export(run_dir, out, rows, seed=args.seed)
    print(f"wrote {out / 'judgments.csv'} ({counts['items']} items, {counts['systems']} systems, "
          f"{counts['locales']} locales); key in {out / 'blind_key.json'} (do not show it to the judge)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
