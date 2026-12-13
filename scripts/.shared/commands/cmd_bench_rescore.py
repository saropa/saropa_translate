#!/usr/bin/env python3
"""Command ``bench_rescore``: re-score a run folder with the hub validators (WS15 task 7, plan 5.9).

Reads the run folder and the test set it used, re-checks every stored answer
with ``hub.validate`` and writes a new run folder that ``bench_report`` and
``bench_blind_export`` read as usual, plus rescore_changes.jsonl (answers
whose hard verdict changed). Contacts nothing; no model runs; the original
folder is never changed.

Usage (from the repository root; <scratch> is any folder outside a repository, such as the
``SAROPA_TRANSLATE_SCRATCH_DIR`` folder or the system temp folder):
    py -3 scripts/translate.py bench_rescore --in <scratch>/bench_round1 --out <scratch>/bench_round1_rescored
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

# This file is scripts/.shared/commands/cmd_bench_rescore.py: .shared is parents[1] and
# the repo root parents[3]. .shared goes on sys.path so ``bench`` and ``hub`` import.
SHARED = Path(__file__).resolve().parents[1]
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SHARED))

from bench import paths, rescore, testset  # noqa: E402
from hub.cli._common import progress  # noqa: E402
from hub.l10n import t  # noqa: E402

DEFAULT_SET = REPO / "bench" / "sets" / "round1.jsonl"


def main(argv: list[str] | None = None) -> int:
    """Re-score into the output folder, which passes the run-folder rules."""
    # prog is explicit: runpy sets argv[0] to this file while it runs.
    ap = argparse.ArgumentParser(prog="translate.py bench_rescore", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="run_dir", required=True, help="run folder to re-score (read only)")
    ap.add_argument("--set", default=str(DEFAULT_SET), help="test-set JSONL the run used")
    ap.add_argument("--out", required=True, help="new run folder for the re-scored results")
    args = ap.parse_args(argv)
    out = paths.require_out_dir(args.out, "bench_rescore")
    try:
        # Both steps are indeterminate: rescore reads and writes in one pass.
        progress(t("bench.progress.read"), step="read")
        rows = {r["id"]: r for r in testset.load(args.set)}
        progress(t("bench.progress.write"), step="write")
        counts = rescore.rescore(Path(args.run_dir), out, rows)
    except (OSError, ValueError) as exc:
        # A missing run folder, a bad set or in-place output: say what and stop.
        sys.stderr.write(f"bench_rescore: {exc}\n")
        return 2
    print(f"re-scored {counts['answers']} answers into {out}; hard verdict changed: "
          f"{counts['now_hard']} now hard, {counts['now_clean']} now clean; skipped {counts['skipped']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
