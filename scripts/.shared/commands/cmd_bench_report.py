#!/usr/bin/env python3
"""Command ``bench_report``: benchmark report against the E1 pass criteria (plan 5.7).

Reads a run folder and, optionally, a filled judgments.csv (blind_key.json is
read from the same folder unless --key is given). Writes one Markdown file
and, next to it, quality.v1.json (contract C11) for the model registry.
Contacts nothing; no model runs.

Usage:
    D:\\Tools\\Python\\Python314\\python.exe d:\\src\\saropa_translate\\scripts\\translate.py bench_report --in D:\\tmp\\bench_round1 --judgments D:\\tmp\\bench_round1_blind\\judgments.csv --out D:\\tmp\\bench_round1\\report.md --judge "blind model judge <name>"
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

# This file is scripts/.shared/commands/cmd_bench_report.py: .shared is parents[1] and
# the repo root parents[3]. .shared goes on sys.path so ``bench`` imports.
SHARED = Path(__file__).resolve().parents[1]
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SHARED))

from bench import paths, report  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    """Summarize and write the report; the output file's folder passes the run-folder rules."""
    # prog is explicit: runpy sets argv[0] to this file while it runs, so argparse
    # would print cmd_bench_report.py instead of the command as the owner types it.
    ap = argparse.ArgumentParser(prog="translate.py bench_report", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="run_dir", required=True, help="run folder")
    ap.add_argument("--judgments", default="", help="filled judgments.csv (optional)")
    ap.add_argument("--key", default="", help="blind_key.json (default: next to judgments.csv)")
    ap.add_argument("--out", required=True, help="Markdown file to write")
    ap.add_argument("--judge", default="", help="who judged W/A/G, recorded in quality.v1.json")
    args = ap.parse_args(argv)
    out_file = Path(args.out)
    folder = paths.require_out_dir(out_file.parent, "bench_report")
    verdicts = None
    if args.judgments:
        verdicts = report.load_judgments(Path(args.judgments), Path(args.key) if args.key else None)
    summary = report.summarize(Path(args.run_dir), verdicts)
    target = folder / out_file.name
    target.write_text(report.render(summary), encoding="utf-8")
    print(f"wrote {target}")
    # Same folder as the Markdown, so the pair travels together (C11).
    print(f"wrote {report.write_quality(summary, folder, args.judge)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
