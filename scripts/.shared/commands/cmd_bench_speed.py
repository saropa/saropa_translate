#!/usr/bin/env python3
"""Command ``bench_speed``: compare requests at once (1, 2, 4) and texts per request (1, 4) on one model.

Default: qwen3.5:9b, French, 40 texts, every combination of requests at once
1,2,4 and texts per request 1,4, one pass each. --size full takes every test
text of the language; --repeats 3 times each setting three times. Reports
texts per minute, failed texts and changed texts per setting, and writes
speed_report.md plus results.jsonl for blind judging (bench_blind_export).

--dry-run prints the settings and request counts and contacts nothing.

--report DIR rewrites the report of a finished test (offline), with
--judgments judgments.csv adding the wrong-meaning count; --json prints it
and writes nothing.

A real run has the same gates as bench_run (owner's terminal or click only:
no agent variables, --i-said-run-it, SAROPA_TRANSLATE_OWNER_GO=run-it), never
downloads, takes the GPU lock, waits for a busy card and unloads at the end.
Requests at once above 1 needs OLLAMA_NUM_PARALLEL at least that high and an
Ollama restart; the run refuses otherwise and says so.

Usage (dry run):
    D:\\Tools\\Python\\Python314\\python.exe d:\\src\\saropa_translate\\scripts\\translate.py bench_speed --dry-run
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

# This file is scripts/.shared/commands/cmd_bench_speed.py: .shared is parents[1] and
# the repo root parents[3]. .shared goes on sys.path so ``bench`` imports.
SHARED = Path(__file__).resolve().parents[1]
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SHARED))

from bench import admission, gates, locales, paths, report, server_settings, speed, testset  # noqa: E402
from hub import causes  # noqa: E402
from hub import settings as hub_settings  # noqa: E402
from hub.cli._common import progress  # noqa: E402
from hub.engines import settings as engine_settings  # noqa: E402
from hub.l10n import t  # noqa: E402

DEFAULT_SET = REPO / "bench" / "sets" / "round1.jsonl"


def build_parser() -> argparse.ArgumentParser:
    """CLI flags; the names shared with bench_run mean the same."""
    # prog is explicit: runpy sets argv[0] to this file while it runs.
    ap = argparse.ArgumentParser(prog="translate.py bench_speed", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--slots", default="1,2,4", help="requests at once, comma list from 1,2,4")
    ap.add_argument("--batch-sizes", default="1,4", help="texts per request (setting batch_size), from 1,4")
    ap.add_argument("--locale", default=speed.DEFAULT_LOCALE, help="target language (default fr)")
    ap.add_argument("--size", choices=("small", "full"), default="small",
                    help=f"small (default): {speed.SMALL_ROWS} texts; full: every test text of the language")
    ap.add_argument("--repeats", type=int, default=1, help="timed passes per setting; the median is reported")
    ap.add_argument("--set", default=str(DEFAULT_SET), help="test-set JSONL")
    ap.add_argument("--out", default="", help="new result folder (reports\\, temp, or outside any git repo)")
    ap.add_argument("--port", type=int, default=None, help="Ollama port on 127.0.0.1 (default: the engine setting)")
    ap.add_argument("--wait-gpu-minutes", type=float, default=admission.DEFAULT_WAIT_MINUTES,
                    help="how long to wait for a busy graphics card before stopping (0: stop at once)")
    ap.add_argument("--dry-run", action="store_true", help="print the settings and counts; contact nothing")
    ap.add_argument("--report", default="", help="result folder to report on (offline)")
    ap.add_argument("--judgments", default="", help="with --report: filled judgments.csv")
    ap.add_argument("--json", action="store_true", help="with --report: print the result as JSON, write nothing")
    ap.add_argument(gates.RUN_IT_FLAG, dest="run_it", action="store_true",
                    help="owner only: confirms the owner said 'run it' for this run")
    return ap


def _numbers(raw: str) -> list[int]:
    """Comma list of whole numbers; ValueError for anything else."""
    return [int(x) for x in raw.split(",") if x.strip()]


def make_plan(args, engine=None) -> speed.Plan:
    """Validated plan from the flags; exits with a message on bad input."""
    try:
        # The owner's engine settings, so the prompts are the ones a run sends.
        engine = engine or engine_settings.load(hub_settings.hub_root(None))
        locale = locales.parse_locales(args.locale)
        # An empty value parses as every language; one test is one language.
        if len(locale) != 1:
            raise ValueError("--locale takes one language")
        return speed.make_plan(testset.load(args.set), locale[0], args.size, _numbers(args.slots),
                               _numbers(args.batch_sizes), args.repeats, engine)
    except (ValueError, OSError, testset.TestSetError) as exc:
        sys.stderr.write(f"bench_speed: {exc}\n")
        raise SystemExit(2) from exc


def print_plan(plan: speed.Plan) -> None:
    """Settings, sample and request counts, printed before anything starts."""
    print(f"{plan.model}, language {plan.locale}, {len(plan.rows)} texts, {plan.repeats} pass(es) per setting")
    print("Requests (first attempts; a retry after a failed check is extra, warm-up is not counted):")
    found = speed.counts(plan)
    for setting in plan.settings:
        print(f"   requests at once {setting.slots}, texts per request {setting.batch}: "
              f"{found[setting.name]} requests")
    # The screen reads this line's number before it asks to run.
    print(f"   total: {sum(found.values())} requests")


def show_report(args) -> int:
    """Offline: the report of a finished test."""
    folder = Path(args.report)
    if not (folder / speed.META).is_file():
        sys.stderr.write(f"bench_speed: no speed test in {folder}\n")
        return 2
    judgments = Path(args.judgments) if args.judgments else None
    progress(t("bench.progress.read"), step="read")
    try:
        # --json only reads, so a screen's own check never writes.
        if args.json:
            verdicts = report.load_judgments(judgments) if judgments else None
            print(json.dumps(speed.summary(folder, verdicts), ensure_ascii=False, indent=2))
            return 0
        paths.require_out_dir(folder, "bench_speed --report")
        progress(t("bench.progress.write"), step="write")
        _doc, target = speed.write_report(folder, judgments)
    except (OSError, ValueError, KeyError) as exc:
        sys.stderr.write(f"bench_speed: cannot read the test: {exc}\n")
        return 2
    print(f"wrote {target}")
    return 0


def execute(plan: speed.Plan, meta: dict, out: Path, client, mutex_factory, sampler_factory, memory_query,
            wait_s: float, **speed_kw) -> int:
    """Show the counts, then run into *out*; every expected stop is a message with its fix.

    Separate from ``main`` so tests drive it with fakes; ``main`` reaches it
    only after every real-run gate has passed.
    """
    from bench.gpu import GpuBusy  # noqa: PLC0415 - never loaded by a dry run

    print_plan(plan)
    sys.stdout.flush()
    # Indeterminate: waiting for the card and loading the model have no count.
    progress(t("bench.progress.load"), step="load")

    def count(done: int, total: int) -> None:
        """Report X of N texts to a screen."""
        progress(t("bench.progress.speed"), done=done, total=total, step="speed")

    try:
        with mutex_factory(wait_s=wait_s):
            meta = {**meta, "ollama_version": client.version().get("version")}
            speed.execute(plan, client, out, meta, sampler_factory, memory_query=memory_query, wait_s=wait_s,
                          on_progress=count, **speed_kw)
    except KeyboardInterrupt:
        sys.stderr.write(f"\n[bench_speed] interrupted; finished settings are in {out}\n")
        return 130
    except (GpuBusy, RuntimeError) as exc:
        # SpeedAborted and the client's errors are RuntimeErrors: a message, not a traceback.
        # A known cause (server down, model missing) also goes to the screen, with its fix; any
        # other stop keeps the message below, which already names the fix.
        causes.report_handled(exc)
        sys.stderr.write(f"\n[bench_speed] STOPPED: {exc}\n")
        return 3
    _doc, target = speed.write_report(out)
    print(f"[bench_speed] done; report in {target}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Report, dry run or gated real run."""
    args = build_parser().parse_args(argv)
    if args.report:
        return show_report(args)
    plan = make_plan(args)
    # Probed before anything else: reading environment values contacts nothing.
    parallel = server_settings.probe_num_parallel()
    # Each slot count once, so the refusal names them the way they were asked for.
    issue = server_settings.slots_problem(sorted({c.slots for c in plan.settings}), parallel)
    if args.dry_run:
        print("DRY RUN: nothing is contacted (no Ollama, no GPU, no network).")
        print_plan(plan)
        print(f"Server {server_settings.NAME}: {parallel.value} ({parallel.source})")
        if issue:
            # The preview shows what a real run would refuse, so it is fixed first.
            print(f"WARNING: a real run would refuse: {issue}")
        return 0

    # Real run: every gate before the first socket.
    gates.require_real_run(args.run_it, "bench_speed")
    if not args.out:
        gates.refuse("bench_speed: a real run needs --out (a new folder under reports\\, temp, or outside any repo).")
    if issue:
        gates.refuse(f"bench_speed: {issue}.")
    out = paths.require_out_dir(args.out, "bench_speed")
    # Imported only now: a dry run never loads the socket or GPU modules.
    from bench.gpu import GpuMutex, GpuSampler, query_memory  # noqa: PLC0415
    from bench.ollama_client import OllamaClient  # noqa: PLC0415

    meta = {"started": time.strftime("%Y-%m-%dT%H:%M:%S"), "argv": sys.argv[1:], "set": str(Path(args.set).resolve()),
            "set_sha256": testset.file_hash(args.set), "size": args.size, "ollama_num_parallel": parallel.as_dict()}
    return execute(plan, meta, out, OllamaClient(port=args.port or plan.engine.port), GpuMutex, GpuSampler,
                   query_memory, max(0.0, args.wait_gpu_minutes) * 60)


if __name__ == "__main__":
    raise SystemExit(main())
