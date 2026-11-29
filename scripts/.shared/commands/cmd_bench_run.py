#!/usr/bin/env python3
"""Command ``bench_run``: benchmark run for early test E1 (plan 5.7, 5.9).

--dry-run prints every request (model, options, prompt hash) and the model
lifecycle steps, and contacts nothing: no Ollama, no GPU tool, no network.

A real run sends those requests to Ollama on 127.0.0.1 only. It refuses
unless ALL of these hold for that run:
  1. no agent environment variables are present (CLAUDECODE, CLAUDE_CODE_*, ...);
  2. the owner typed --i-said-run-it;
  3. SAROPA_TRANSLATE_OWNER_GO=run-it is set (repo convention, target_paths).
It never starts `ollama serve`, never pulls, never writes a translation
cache, takes the Local\\saropa-gpu-llm mutex, verifies size_vram == size
after each load and unloads with keep_alive 0. When the GPU is busy (mutex
held, another model loaded, too little free VRAM) it waits up to
--wait-gpu-minutes, then stops. A timing phase with more than one slot is
refused unless OLLAMA_NUM_PARALLEL is known and covers every slot count.

Usage (dry run):
    D:\\Tools\\Python\\Python314\\python.exe d:\\src\\saropa_translate\\scripts\\translate.py bench_run --dry-run --candidates A,B --locales de
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

# This file is scripts/.shared/commands/cmd_bench_run.py: .shared is parents[1] and
# the repo root parents[3]. .shared goes on sys.path so ``bench`` imports.
SHARED = Path(__file__).resolve().parents[1]
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SHARED))

from bench import admission, gates, locales, paths, runner, server_settings, testset  # noqa: E402
from bench.adapters import base, resolve  # noqa: E402

DEFAULT_SET = REPO / "bench" / "sets" / "round1.jsonl"


def _csv(raw: str) -> list[str]:
    """Comma list without blanks."""
    return [x.strip() for x in raw.split(",") if x.strip()]


def build_parser() -> argparse.ArgumentParser:
    """CLI flags; names match the round-1 command fixed in plan 5.8."""
    # prog is explicit: runpy sets argv[0] to this file while it runs, so argparse
    # would print cmd_bench_run.py instead of the command as the owner types it.
    ap = argparse.ArgumentParser(prog="translate.py bench_run", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--round", type=int, default=1, help="benchmark round, recorded in run_meta.json")
    ap.add_argument("--candidates", default="A,A0,B", help="candidate IDs (built: A, A0, B, R, C, C0, C5, D)")
    ap.add_argument("--set", default=str(DEFAULT_SET), help="test-set JSONL")
    ap.add_argument("--locales", default="", help="comma list; default all 24")
    ap.add_argument("--modes", default="raw,tag,sentinel,native", help="placeholder modes for the matrix phase")
    ap.add_argument("--outputs", default="plain,structured", help="output forms for the matrix phase")
    ap.add_argument("--slots", default="1,2,4", help="concurrent requests for the timing phase")
    ap.add_argument("--phases", default="matrix,full,timing", help="any of matrix, full, timing")
    ap.add_argument("--full-combo", default="", help="per candidate full-set combo, e.g. B=native:plain,A=raw:plain")
    ap.add_argument("--num-ctx", type=int, default=base.DEFAULT_NUM_CTX, help="sent on every request")
    ap.add_argument("--out", default="", help="run folder (reports\\, temp, or outside any git repo)")
    ap.add_argument("--port", type=int, default=11434, help="Ollama port on 127.0.0.1")
    ap.add_argument("--wait-gpu-minutes", type=float, default=admission.DEFAULT_WAIT_MINUTES,
                    help="how long to wait for a busy GPU before stopping (0: stop at once)")
    ap.add_argument("--dry-run", action="store_true", help="print every request; contact nothing")
    ap.add_argument("--show-prompts", type=int, default=0, help="dry run: also print the full text of the first N prompts")
    ap.add_argument(gates.RUN_IT_FLAG, dest="run_it", action="store_true",
                    help="owner only: confirms the owner said 'run it' for this run")
    return ap


def make_plan(args) -> tuple[runner.RunPlan, list[dict], list[str]]:
    """Validated plan from the CLI flags; exits with a message on bad input."""
    try:
        candidates = resolve(_csv(args.candidates))
        locale_list = locales.parse_locales(args.locales)
        rows = testset.load(args.set)
        phases = tuple(_csv(args.phases))
        bad = [p for p in phases if p not in ("matrix", "full", "timing")]
        if bad:
            raise ValueError(f"unknown phase(s) {bad}")
        plan = runner.plan_run(candidates, rows, locale_list, _csv(args.modes), _csv(args.outputs),
                               [int(s) for s in _csv(args.slots)], runner.parse_full_combo(args.full_combo),
                               num_ctx=args.num_ctx, phases=phases)
    except (ValueError, OSError, testset.TestSetError) as exc:
        # Bad flags or a bad set file: say what and stop before anything runs.
        sys.stderr.write(f"bench_run: {exc}\n")
        raise SystemExit(2) from exc
    return plan, rows, locale_list


def full_combos(plan: runner.RunPlan, args) -> dict[str, list[str]]:
    """Candidate ID to its full-set [mode, output], recorded for the report."""
    chosen = runner.parse_full_combo(args.full_combo)
    return {c.id: list(chosen.get(c.id, (c.adapter.default_mode, "plain"))) for c in plan.candidates}


def main(argv: list[str] | None = None) -> int:
    """Dry run or gated real run."""
    args = build_parser().parse_args(argv)
    plan, _rows, locale_list = make_plan(args)
    # Probed before anything else: reading environment values contacts nothing.
    parallel = server_settings.probe_num_parallel()
    slots_issue = server_settings.slots_problem(plan.slots, parallel) if "timing" in _csv(args.phases) else None
    if args.dry_run:
        runner.print_dry_run(plan, show_prompts=args.show_prompts)
        print(f"Server {server_settings.NAME}: {parallel.value} ({parallel.source})")
        if slots_issue:
            # The dry run shows what a real run would refuse, so the owner fixes it first.
            print(f"WARNING: a real run would refuse: {slots_issue}")
        if args.out:
            out = paths.require_out_dir(args.out, "bench_run --dry-run")
            with open(out / "dry_run_requests.jsonl", "w", encoding="utf-8") as handle:
                for p in plan.requests:
                    handle.write(json.dumps({"candidate": p.candidate.id, "phase": p.phase, "locale": p.locale,
                                             "row_id": p.row["id"], "mode": p.mode, "output": p.output,
                                             "slots": p.slots, "repeat": p.repeat, "prompt_hash": p.built.hash,
                                             "body": p.built.body}, ensure_ascii=False) + "\n")
            print(f"wrote {out / 'dry_run_requests.jsonl'}")
        return 0

    # Real run: every gate before the first socket.
    gates.require_real_run(args.run_it, "bench_run")
    if not args.out:
        gates.refuse("bench_run: a real run needs --out (a folder under reports\\, temp, or outside any repo).")
    if slots_issue:
        gates.refuse(f"bench_run: {slots_issue}.")
    out = paths.require_out_dir(args.out, "bench_run")
    # Imported only now: a dry run never loads the socket or GPU modules.
    from bench.gpu import GpuBusy, GpuMutex, GpuSampler, query_memory  # noqa: PLC0415
    from bench.ollama_client import OllamaClient, OllamaUnavailable  # noqa: PLC0415

    client = OllamaClient(port=args.port)
    meta = {"round": args.round, "set": str(Path(args.set).resolve()), "set_sha256": testset.file_hash(args.set),
            "candidates": [c.id for c in plan.candidates], "locales": locale_list, "num_ctx": plan.num_ctx,
            "modes": _csv(args.modes), "outputs": _csv(args.outputs), "slots": plan.slots,
            "full_combo": full_combos(plan, args), "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "requests_planned": len(plan.requests), "argv": sys.argv[1:],
            "ollama_num_parallel": parallel.as_dict(), "wait_gpu_minutes": args.wait_gpu_minutes}
    try:
        wait_s = max(0.0, args.wait_gpu_minutes) * 60
        with GpuMutex(wait_s=wait_s):
            meta["ollama_version"] = client.version().get("version")
            (out / "run_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
            runner.Executor(plan, client, out, GpuSampler, wait_s=wait_s, memory_query=query_memory).run()
    except (GpuBusy, OllamaUnavailable, runner.RunAborted) as exc:
        sys.stderr.write(f"\n[bench_run] STOPPED: {exc}\n")
        return 3
    print(f"[bench_run] done; results in {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
