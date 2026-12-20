#!/usr/bin/env python3
"""Command ``bench_run``: benchmark run for early test E1 (plan 5.7, 5.9).

By default a small comparison: candidates A and B, locale de, 40 strings
each (80 requests). --size full runs the round-1 protocol (candidates
A,A0,B, all locales, matrix, full and timing phases). --candidates,
--locales and --phases override either. The request counts are printed before
anything starts; progress is done of total, percent and time elapsed.
Running again with the same --out and flags resumes: finished requests are
not sent again.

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

Usage (dry run of the small comparison):
    py -3 scripts/translate.py bench_run --dry-run
"""
from __future__ import annotations

import argparse
import inspect
import json
import re
import sys
import time
from pathlib import Path

# This file is scripts/.shared/commands/cmd_bench_run.py: .shared is parents[1] and
# the repo root parents[3]. .shared goes on sys.path so ``bench`` imports.
SHARED = Path(__file__).resolve().parents[1]
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SHARED))

from bench import admission, gates, locales, paths, resume, runner, server_settings, testset  # noqa: E402
from bench.adapters import base, resolve  # noqa: E402
from hub import causes  # noqa: E402
from hub.cli._common import progress  # noqa: E402
from hub.l10n import t  # noqa: E402

DEFAULT_SET = REPO / "bench" / "sets" / "round1.jsonl"
# What each --size means for the flags the owner did not type. An empty
# locale list means all of them.
SIZE_DEFAULTS = {
    "small": {"candidates": "A,B", "locales": "de", "phases": "full"},
    "full": {"candidates": "A,A0,B", "locales": "", "phases": "matrix,full,timing"},
}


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
    ap.add_argument("--size", choices=tuple(SIZE_DEFAULTS), default="small",
                    help=f"small (default): {runner.SMALL_ROWS} strings per locale; full: the whole matrix")
    ap.add_argument("--candidates", help="candidate IDs (built: A, A0, B, R, C, C0, C5, D, Q4, H); small: A,B")
    ap.add_argument("--set", default=str(DEFAULT_SET), help="test-set JSONL")
    ap.add_argument("--locales", help="comma list; small: de; full: all 24")
    ap.add_argument("--modes", default="raw,tag,sentinel,native", help="placeholder modes for the matrix phase")
    ap.add_argument("--outputs", default="plain,structured", help="output forms for the matrix phase")
    ap.add_argument("--slots", default="1", help="concurrent requests for the timing phase; above 1 measures "
                    "only queueing on a server with one parallel slot (-np 1)")
    ap.add_argument("--phases", help="any of matrix, full, timing; small: full; full: all three")
    ap.add_argument("--full-combo", default="", help="per candidate full-set combo, e.g. B=native:plain,A=raw:plain")
    ap.add_argument("--quant", action="append", default=[], metavar="ID=SIZE",
                    help="run a llama.cpp candidate at one named size for this run only, e.g. Q4=UD-IQ1_S; "
                    "repeat for more candidates. Never written to the engine settings")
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


def parse_quants(raw: list[str] | None, candidates: list) -> dict[str, dict]:
    """``['Q4=UD-IQ1_S']`` to {candidate ID: {quant, download_gb, model}}; ValueError says what is wrong.

    Checked before anything runs (dry run included): a size the list does not know, or a candidate that
    does not run on llama.cpp, would otherwise only fail after the GPU wait and the model start.
    """
    from hub.engines.llamacpp import catalog  # noqa: PLC0415 - read only when --quant is given

    out: dict[str, dict] = {}
    for item in raw or []:
        cid, sep, quant = item.partition("=")
        cid, quant = cid.strip(), quant.strip()
        if not sep or not cid or not quant:
            raise ValueError(t("bench.quant.bad_syntax", value=repr(item)))
        cand = next((c for c in candidates if c.id == cid), None)
        if cand is None:
            raise ValueError(t("bench.quant.not_in_run", cid=cid))
        # Only the llama.cpp contestant has sizes; an Ollama tag already names its one size.
        if not cand.split:
            raise ValueError(t("bench.quant.not_split", cid=cid))
        entry = catalog.find(cand.model)
        found = entry.quant(quant) if entry else None
        if found is None:
            known = ", ".join(q.quant for q in entry.quants) if entry else ""
            raise ValueError(t("bench.quant.unknown", cid=cid, quant=quant, known=known))
        # The list's own spelling and size, so the report names the size the run really used.
        out[cid] = {"quant": found.quant, "download_gb": found.download_gb, "model": entry.name}
    # The size reaches the run as ONE client-wide override, so with several llama.cpp candidates it would apply
    # to all of them and the report would name a size some of them never used. Refused before anything runs.
    split_ids = [c.id for c in candidates if c.split]
    if out and len(split_ids) > 1:
        raise ValueError(t("bench.quant.several_split", ids=", ".join(split_ids)))
    return out


def make_plan(args) -> tuple[runner.RunPlan, list[dict], list[str]]:
    """Validated plan from the CLI flags; exits with a message on bad input."""
    # Filled here, not as argparse defaults, because they depend on --size.
    for name, value in SIZE_DEFAULTS[args.size].items():
        if getattr(args, name) is None:
            setattr(args, name, value)
    try:
        candidates = resolve(_csv(args.candidates))
        # Validated with the plan so a bad --quant stops before anything is contacted.
        args.quant_map = parse_quants(getattr(args, "quant", None), candidates)
        locale_list = locales.parse_locales(args.locales)
        rows = testset.load(args.set)
        phases = tuple(_csv(args.phases))
        bad = [p for p in phases if p not in ("matrix", "full", "timing")]
        if bad:
            raise ValueError(f"unknown phase(s) {bad}")
        plan = runner.plan_run(candidates, rows, locale_list, _csv(args.modes), _csv(args.outputs),
                               [int(s) for s in _csv(args.slots)], runner.parse_full_combo(args.full_combo),
                               num_ctx=args.num_ctx, phases=phases,
                               full_limit=runner.SMALL_ROWS if args.size == "small" else None)
    except (ValueError, OSError, testset.TestSetError) as exc:
        # Bad flags or a bad set file: say what and stop before anything runs.
        sys.stderr.write(f"bench_run: {exc}\n")
        raise SystemExit(2) from exc
    return plan, rows, locale_list


def full_combos(plan: runner.RunPlan, args) -> dict[str, list[str]]:
    """Candidate ID to its full-set [mode, output], recorded for the report."""
    chosen = runner.parse_full_combo(args.full_combo)
    return {c.id: list(chosen.get(c.id, (c.adapter.default_mode, "plain"))) for c in plan.candidates}


def run_meta(args, plan: runner.RunPlan, locale_list: list[str], parallel) -> dict:
    """The run_meta.json content for these flags."""
    meta = {"round": args.round, "set": str(Path(args.set).resolve()), "set_sha256": testset.file_hash(args.set),
            "size": args.size, "phases": _csv(args.phases),
            "candidates": [c.id for c in plan.candidates], "locales": locale_list, "num_ctx": plan.num_ctx,
            "modes": _csv(args.modes), "outputs": _csv(args.outputs), "slots": plan.slots,
            "full_combo": full_combos(plan, args), "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "requests_planned": len(plan.requests), "argv": sys.argv[1:],
            "ollama_num_parallel": parallel.as_dict(), "wait_gpu_minutes": args.wait_gpu_minutes}
    # Recorded only when a size was fixed, so runs without --quant keep their meta (and resume checks) as before.
    # bench.resume compares it: a resume with another size would mix two sizes in one result file.
    if getattr(args, "quant_map", None):
        meta["quant"] = args.quant_map
    return meta


# The line bench.admission writes when it starts or changes a wait for the GPU, and the reasons it names.
WAIT_PREFIX = "[bench] waiting for the GPU"
_WAIT_VRAM = re.compile(r"free VRAM (-?\d+) MiB, needs (\d+) \+ (\d+) MiB")
_WAIT_LOADED = re.compile(r"another client has (.+) loaded")
_WAIT_LOCK = "is held by another tool"
MIB_PER_GB = 1024


def gpu_holders() -> list | None:
    """The apps holding graphics memory, largest first ((name, bytes)); None when they cannot be read."""
    try:
        from hub.pc_profile.live import real_resources  # noqa: PLC0415 - only a waiting real run reads it

        return real_resources().gpu_apps()
    except Exception as exc:  # noqa: BLE001 - the wait label then names the numbers without the apps
        # Logged with context (was silent): a GPU reading that fails every time would otherwise look like "no apps".
        from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

        crash.note("bench_run gpu_holders (graphics memory app list)", exc)
        return None


def wait_label(message: str, holders=gpu_holders) -> str | None:
    """The run bar's label for a wait line of bench.admission, with numbers; None for any other line.

    Fix: a compare run waiting for the GPU showed only "Comparing models, 0 of 80", so a run held by a game
    or another model looked hung. The label says why it waits, with the free and needed memory and the apps
    holding the card, and changes whenever the wait's reason does (bench.admission logs each change).
    """
    if not str(message).startswith(WAIT_PREFIX):
        return None
    reason = str(message).split("): ", 1)[1] if "): " in str(message) else str(message)
    # The wait line ends with " [waited ...; gives up at ...; ends when ...]" (bench.admission.wait_detail): the run
    # bar shows the reason with its own numbers, so the tail is cut off before the reason is read.
    reason = reason.split(" [waited ", 1)[0]
    vram = _WAIT_VRAM.search(reason)
    if vram:
        free = f"{int(vram.group(1)) / MIB_PER_GB:.1f}"
        need = f"{(int(vram.group(2)) + int(vram.group(3))) / MIB_PER_GB:.1f}"
        apps = holders() if holders else None
        # The three biggest holders are enough to act on; the rest would only lengthen the bar.
        if apps:
            names = ", ".join(name for name, _size in sorted(apps, key=lambda a: -int(a[1] or 0))[:3])
            return t("bench.progress.wait_vram_held", free=free, need=need, apps=names)
        return t("bench.progress.wait_vram", free=free, need=need)
    loaded = _WAIT_LOADED.search(reason)
    if loaded:
        # The runner names the models as a Python list; the tags alone read better.
        models = ", ".join(re.findall(r"'([^']+)'", loaded.group(1))) or loaded.group(1)
        return t("bench.progress.wait_loaded", models=models)
    if _WAIT_LOCK in reason:
        # The holder is named after the colon when its record was readable (bench.gpu); else the general sentence.
        holder = reason.split(_WAIT_LOCK + ": ", 1)[1] if _WAIT_LOCK + ": " in reason else ""
        return t("bench.progress.wait_lock_held", holder=holder) if holder else t("bench.progress.wait_lock")
    # A reason this parser does not know (the runner changed its words) is still shown as it is.
    return t("bench.progress.wait_other", reason=reason)


def wait_logger(log, done=lambda: None, total=lambda: None, holders=gpu_holders):
    """*log* that also puts a GPU wait's reason on the run bar (contract C-A); other lines pass through."""
    def logged(message) -> None:
        """The console line, then the waiting label when the line is a wait."""
        log(message)
        label = wait_label(message, holders)
        if label:
            progress(label, done=done(), total=total(), step="wait")
    return logged


def report_progress(executor: runner.Executor, holders=gpu_holders) -> None:
    """Make every progress line of *executor* also report done of total to a screen (contract C-A).

    The executor already logs one line per finished request, so its log is
    where the count can be read without changing the runner. A wait for the
    GPU (bench.admission writes it to the same log) shows its reason instead.
    """
    log = executor.log

    def both(message) -> None:
        """The usual console line, then the machine-readable count or the waiting reason."""
        log(message)
        label = wait_label(message, holders)
        # A wait keeps the count where it was and says why nothing moves.
        progress(label or t("bench.progress.compare"), done=executor.done, total=executor.total,
                 step="wait" if label else "compare")

    executor.log = both


def _mutex(mutex_factory, wait_s: float, holders=gpu_holders):
    """Take the GPU mutex; while another tool holds it the run bar says so (a factory without ``log`` as before)."""
    try:
        accepts_log = "log" in inspect.signature(mutex_factory).parameters
    except (TypeError, ValueError):
        accepts_log = False
    # Test factories take only wait_s; the real GpuMutex also takes the log its waits are written to.
    if accepts_log:
        return mutex_factory(wait_s=wait_s, log=wait_logger(print, holders=holders))
    return mutex_factory(wait_s=wait_s)


def report_unrunnable(problems: list[dict], before: bool) -> None:
    """Say which models cannot run and why, as a cause the screen words with its fix, and on stderr.

    *before*: True when the run stopped before its first request (preflight), False when models were
    skipped during it. The cause goes out for the first model; every model is named on stderr.
    """
    first = problems[0]
    # Only a model that is not downloaded comes without a refusal object; every other reason has one.
    if first["error"] is not None:
        # A refusal with its own facts (memory needed and free, the smaller size, the program missing).
        causes.report_handled(first["error"].__cause__ if _wrapped(first["error"]) else first["error"])
    else:
        # Not pulled: one cause naming every missing model, so the screen offers Download once.
        causes.report("not_pulled", model=", ".join(p["model"] for p in problems if p["error"] is None))
    lead = t("bench.run.cannot_run") if before else t("bench.run.skipped")
    lines = [f"  {p['candidate']} ({p['model']}): {p['reason']}" for p in problems]
    # The download advice is printed only when a model is in fact missing; memory problems get their own.
    missing = any(p["error"] is None or getattr(p["error"], "code", "") == "not_pulled" for p in problems)
    fix = t("bench.run.cannot_run_fix" if missing else "bench.run.cannot_load_fix")
    sys.stderr.write(f"\n[bench_run] STOPPED: {lead}\n" + "\n".join(lines) + f"\n{fix}\n")


def _wrapped(exc: BaseException) -> bool:
    """True when *exc* is the bench client's wrapper of a hub load refusal (llama.cpp start); the refusal has the facts."""
    inner = exc.__cause__
    return inner is not None and any(c.__name__ == "LoadRefused" for c in type(inner).__mro__)


def execute(plan: runner.RunPlan, meta: dict, out: Path, client, mutex_factory, sampler_factory,
            memory_query, wait_s: float, sizes=None) -> int:
    """Show the counts, then run or resume into *out*; every expected stop is a message, not a traceback.

    Separate from ``main`` so tests drive it with fakes; ``main`` reaches it
    only after every real-run gate has passed. *sizes* is the hub's measured
    loaded sizes (None: file sizes only).
    """
    from bench.gpu import GpuBusy  # noqa: PLC0415 - never loaded by a dry run
    from bench.ollama_client import OllamaError, OllamaTimeout, OllamaUnavailable  # noqa: PLC0415

    resume_hint = f"Run the same command again to resume; finished requests in {out} are not sent again."
    try:
        # Both checks run before anything is contacted.
        previous = resume.previous_meta(out, meta)
        state = resume.scan(out, plan)
        if previous:
            # The first session's start date names the test in quality.v1.json.
            meta = {**meta, "started": previous.get("started"),
                    "resumed": previous.get("resumed", []) + [meta["started"]]}
            print(f"[bench_run] resuming the run in {out}")
        runner.print_counts(plan, done=state.done_per_candidate(plan))
        sys.stdout.flush()
        # Indeterminate: waiting for the GPU and loading a model have no count.
        progress(t("bench.progress.load"), step="load")
        with _mutex(mutex_factory, wait_s):
            meta["ollama_version"] = client.version().get("version")
            (out / "run_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
            executor = runner.Executor(plan, client, out, sampler_factory, wait_s=wait_s, memory_query=memory_query,
                                       sizes=sizes)
            # Before the preflight, so a wait for the card inside it shows its reason on the run bar.
            report_progress(executor)
            # Fix: a model that was not installed (or cannot load) was skipped mid-run and the run still
            # ended as done; now it is named, with its fix, before any request is sent.
            problems = executor.preflight()
            if problems:
                executor.close()
                report_unrunnable(problems, before=True)
                return 3
            executor.run()
    except resume.ResumeError as exc:
        sys.stderr.write(f"\n[bench_run] STOPPED: {exc}\n")
        return 2
    except (GpuBusy, OllamaUnavailable, OllamaError, OllamaTimeout, runner.RunAborted) as exc:
        # A known cause (server down, model missing) also goes to the screen, so it can offer the fix and Run Again.
        causes.report_handled(exc)
        sys.stderr.write(f"\n[bench_run] STOPPED: {exc}\n{resume_hint}\n")
        return 3
    except KeyboardInterrupt:
        sys.stderr.write(f"\n[bench_run] interrupted. {resume_hint}\n")
        return 130
    print(f"[bench_run] done: {executor.done} of {executor.total} requests, {executor.failed} failed; "
          f"results in {out}")
    # Fix (exit 0 with models missing): a model skipped during the run (load failed, spilled to the
    # CPU) makes the comparison incomplete, so it ends with the reason and a non-zero code.
    if executor.skipped:
        report_unrunnable(executor.skipped, before=False)
        sys.stderr.write(f"{resume_hint}\n")
        return 3
    # Failed answers are still owed, and the same command picks them up.
    if executor.failed or executor.done < executor.total:
        print(f"[bench_run] {resume_hint}")
    return 0


def llamacpp_client(ollama, quant: str | None = None):
    """The bench client that sends ``@llama.cpp`` models to the hub's own llama-server (owner's PC only).

    *quant* fixes the size for this run only; it goes to the client, never to the engine settings.
    """
    from bench.llamacpp_client import RoutingClient  # noqa: PLC0415 - only a run with a llama.cpp contestant
    from hub import settings as hub_settings  # noqa: PLC0415
    from hub.engines import route  # noqa: PLC0415
    from hub.engines import settings as engine_settings  # noqa: PLC0415
    from hub.engines.gate import GoAhead  # noqa: PLC0415
    from hub.pc_profile.live import real_resources  # noqa: PLC0415

    # The per-machine hub folder: its engine settings name the llama.cpp folder, port and quant.
    hub_root = hub_settings.paths.hub_root(None)
    make = route.llamacpp_maker(engine_settings.load(hub_root), GoAhead.owner_run(), real_resources(), hub_root)
    return RoutingClient(ollama, make, quant_override=quant)


def main(argv: list[str] | None = None) -> int:
    """Dry run or gated real run."""
    args = build_parser().parse_args(argv)
    plan, _rows, locale_list = make_plan(args)
    # Probed before anything else: reading environment values contacts nothing.
    parallel = server_settings.probe_num_parallel()
    slots_issue = server_settings.slots_problem(plan.slots, parallel) if "timing" in _csv(args.phases) else None
    if args.dry_run:
        runner.print_dry_run(plan, show_prompts=args.show_prompts)
        for cid, q in args.quant_map.items():
            print(t("bench.quant.run_line", cid=cid, model=q["model"], quant=q["quant"], gb=f"{q['download_gb']:.1f}"))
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
    from bench.gpu import GpuMutex, GpuSampler, query_memory  # noqa: PLC0415
    from bench.ollama_client import OllamaClient  # noqa: PLC0415

    from hub import settings as hub_settings  # noqa: PLC0415 - the per-machine hub folder
    from hub.engines.loaded_sizes import LoadedSizes  # noqa: PLC0415

    client = OllamaClient(port=args.port)
    # A llama.cpp contestant (Q4) runs on the hub's own llama-server; the others stay on Ollama.
    if any(c.split for c in plan.candidates):
        # --quant is per candidate; the one llama.cpp contestant's size is the run's override.
        sizes_chosen = [v["quant"] for k, v in args.quant_map.items()]
        client = llamacpp_client(client, sizes_chosen[0] if sizes_chosen else None)
    # The measured loaded sizes a translation run checks against: one record, so both admit the same load.
    sizes = LoadedSizes(hub_settings.paths.hub_root(None))
    return execute(plan, run_meta(args, plan, locale_list, parallel), out, client,
                   GpuMutex, GpuSampler, query_memory, max(0.0, args.wait_gpu_minutes) * 60, sizes=sizes)


if __name__ == "__main__":
    raise SystemExit(main())
