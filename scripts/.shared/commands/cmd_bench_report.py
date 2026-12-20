#!/usr/bin/env python3
"""Command ``bench_report``: benchmark report against the E1 pass criteria (plan 5.7).

Reads a run folder and, optionally, a filled judgments.csv (blind_key.json is
read from the same folder unless --key is given). Writes one Markdown file
and, next to it, quality.v1.json (contract C11) for the model registry.
Contacts nothing; no model runs.

With --json one bench-report.v1 document is printed
(docs/contracts/bench-report.v1.md); without --out nothing is written.

With --out the check ratings (n/10, per language, with their notes) are also written to rating.v1.json next
to the report. Nothing is imported: import it later with ``translate.py models quality-import <folder>/rating.v1.json``
(add --dry-run to preview). Contract: docs/contracts/bench-rating.v1.md.

Usage (from the repository root; <scratch> is any folder outside a repository, such as the
``SAROPA_TRANSLATE_SCRATCH_DIR`` folder or the system temp folder):
    py -3 scripts/translate.py bench_report --in <scratch>/bench_round1 --judgments <scratch>/bench_round1_blind/judgments.csv --out <scratch>/bench_round1/report.md --judge "blind model judge <name>"
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# This file is scripts/.shared/commands/cmd_bench_report.py: .shared is parents[1] and
# the repo root parents[3]. .shared goes on sys.path so ``bench`` imports.
SHARED = Path(__file__).resolve().parents[1]
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SHARED))

from bench import paths, report  # noqa: E402
from hub.cli._common import progress  # noqa: E402
from hub.l10n import t  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    """Summarize and write the report; the output file's folder passes the run-folder rules."""
    # prog is explicit: runpy sets argv[0] to this file while it runs, so argparse
    # would print cmd_bench_report.py instead of the command as the owner types it.
    ap = argparse.ArgumentParser(prog="translate.py bench_report", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="run_dir", required=True, help="run folder")
    ap.add_argument("--judgments", default="", help="filled judgments.csv (optional)")
    ap.add_argument("--key", default="", help="blind_key.json (default: next to judgments.csv)")
    ap.add_argument("--out", default="", help="Markdown file to write (required without --json)")
    ap.add_argument("--judge", default="", help="who judged W/A/G, recorded in quality.v1.json")
    ap.add_argument("--json", action="store_true", help="print the result as one JSON document")
    ap.add_argument("--default", default=report.BASELINE, help=t("bench.rating.help_default"))
    args = ap.parse_args(argv)
    # The text form has nothing to show without a file to write.
    if not args.out and not args.json:
        ap.error("--out is required without --json")
    run_dir = Path(args.run_dir)
    # A missing folder would otherwise summarize as an empty run, which reads as a result.
    if args.json and not run_dir.is_dir():
        sys.stderr.write(f"bench_report: no run folder {run_dir}\n")
        return 2
    out_file = Path(args.out) if args.out else None
    folder = paths.require_out_dir(out_file.parent, "bench_report") if out_file else None
    progress(t("bench.progress.read"), step="read")
    try:
        verdicts = None
        if args.judgments:
            verdicts = report.load_judgments(Path(args.judgments), Path(args.key) if args.key else None)
        summary = report.summarize(run_dir, verdicts)
        # The ratings compare every model with this one on the same rows.
        summary["default_id"] = args.default
    except (OSError, ValueError, KeyError) as exc:
        # The text form keeps its traceback; a screen gets exit 2 and nothing on stdout.
        if not args.json:
            raise
        sys.stderr.write(f"bench_report: cannot read the run: {exc}\n")
        return 2
    target = quality = None
    if out_file:
        progress(t("bench.progress.write"), step="write")
        target = folder / out_file.name
        target.write_text(report.render(summary), encoding="utf-8")
        # Same folder as the Markdown, so the pair travels together (C11).
        quality = report.write_quality(summary, folder, args.judge)
        # The check ratings as importable records, written next to the others; importing them is a separate step.
        report.write_rating(summary, folder)
    if args.json:
        doc = report.json_view(summary)
        # Absolute, so the caller can open the files from any working directory.
        doc["report"] = str(target.resolve()) if target else None
        doc["quality"] = str(quality.resolve()) if quality else None
        print(json.dumps(doc, indent=2, ensure_ascii=False))
        return 0
    print(f"wrote {target}")
    print(f"wrote {quality}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
