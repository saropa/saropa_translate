"""Plan, print (dry run) and execute a benchmark run (plan 5.7 and 5.9).

``plan_run`` builds every first-attempt request up front from the test set,
the candidates, the modes and the outputs. The dry run prints exactly those
bodies (model, options, prompt hash); the real run sends exactly those
bodies, so what the owner inspected is what runs. Retries cannot be planned:
each one names the defect of the answer it follows.

Phases per candidate, in order:
1. ``matrix``: placeholder and markup rows x every mode the adapter supports
   x every output (plan 5.7 "Dimensions per candidate");
2. ``full``: every row of each locale with the candidate's full-set
   combination (default: the adapter's default mode, plain output);
3. ``timing``: the 30-row timing subset in one locale, repeated at each
   slot count (plan 5.7: "3 repeats of a 30-string timing subset;
   throughput at 1, 2 and 4 slots").

Before the first load, ``preflight`` lists every candidate that cannot run
(not pulled; a ``@llama.cpp`` model its backend refuses), so the command
stops with the reason instead of skipping it mid-run. The free graphics
memory a candidate waits for is its measured loaded size when the hub has
one (``hub.engines.loaded_sizes``, the record a translation run uses), else
its file size, plus the same 0.5 GiB headroom.

Execution, per candidate: refuse if it is not pulled or another model is
loaded; load once at the run's num_ctx; require ``size_vram == size``;
sample GPU memory every second; run; unload with keep_alive 0; confirm the
unload. Results are appended and flushed per request, so an interrupted run
keeps everything it finished, and running again into the same folder sends
only what is missing (``resume``). Progress is done of total, percent and time
elapsed; no remaining time is ever estimated. The command's default (small)
run caps the ``full`` phase at ``SMALL_ROWS`` strings per locale.
"""
from __future__ import annotations

import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from bench import admission, checks, codec, resume, testset
from bench.rescore import profile_for
from bench.adapters import Candidate, base
from hub.validate.edge_repair import REPAIRED_FINDING, UNREPAIRED_HARD_FINDING, repair_output

# Plan 5.7 timing protocol.
TIMING_LOCALE = "de"
TIMING_REPEATS = 3
# Strings per locale in the small (default) comparison.
SMALL_ROWS = 40
# One timeout is recorded and the run goes on; this many in a row means the
# server is hung, and waiting out every remaining request would take hours.
MAX_CONSECUTIVE_TIMEOUTS = 3


@dataclass
class Planned:
    """One first-attempt request and where it belongs in the run."""
    candidate: Candidate
    phase: str
    locale: str
    row: dict
    mode: str
    output: str
    built: base.BuiltRequest
    slots: int = 1
    repeat: int = 0


@dataclass
class RunPlan:
    """Everything a run will send, grouped by candidate in run order."""
    candidates: list[Candidate]
    requests: list[Planned] = field(default_factory=list)
    num_ctx: int = base.DEFAULT_NUM_CTX
    slots: list[int] = field(default_factory=lambda: [1])

    def for_candidate(self, cand: Candidate) -> list[Planned]:
        """This candidate's requests in planned order."""
        return [p for p in self.requests if p.candidate.id == cand.id]


def parse_full_combo(raw: str | None) -> dict[str, tuple[str, str]]:
    """'B=native:plain,A=raw:structured' to {id: (mode, output)}; ValueError on bad syntax."""
    combos: dict[str, tuple[str, str]] = {}
    for part in (raw or "").split(","):
        if not part.strip():
            continue
        cid, _, combo = part.partition("=")
        mode, _, output = combo.partition(":")
        if not cid.strip() or not mode.strip() or not output.strip():
            raise ValueError(f"bad --full-combo entry {part!r}; expected ID=mode:output")
        combos[cid.strip()] = (mode.strip(), output.strip())
    return combos


def plan_run(candidates: list[Candidate], rows: list[dict], locale_list: list[str],
             modes: list[str], outputs: list[str], slots: list[int],
             full_combo: dict[str, tuple[str, str]] | None = None,
             num_ctx: int = base.DEFAULT_NUM_CTX, phases: tuple[str, ...] = ("matrix", "full", "timing"),
             full_limit: int | None = None) -> RunPlan:
    """Every first-attempt request of the run, deterministic for identical inputs.

    *full_limit* caps the full phase's strings per locale (the small comparison).
    """
    plan = RunPlan(candidates, num_ctx=num_ctx, slots=list(slots))
    combos = full_combo or {}
    for cand in candidates:
        adapter = cand.adapter
        # Modes the owner asked for that this adapter supports; "native" means
        # the model's own format and exists only where the card defines one.
        cand_modes = [m for m in modes if m in adapter.modes]
        # Same for outputs: a fixed message format may allow plain only.
        cand_outputs = [o for o in outputs if o in adapter.outputs]
        # Locales the model does not support are left out, not sent.
        cand_locales = [loc for loc in locale_list if loc not in adapter.excluded_locales]
        mode_full, out_full = combos.get(cand.id, (adapter.default_mode, "plain"))
        if mode_full not in adapter.modes:
            raise ValueError(f"--full-combo {cand.id}: {adapter.name} has no mode {mode_full!r}")
        if out_full not in adapter.outputs:
            raise ValueError(f"--full-combo {cand.id}: {adapter.name} has no output {out_full!r}")
        done: set[tuple] = set()

        def add(phase: str, locale: str, row: dict, mode: str, output: str, slots_n: int = 1, repeat: int = 0):
            """Append one request; the full phase skips pairs the matrix already ran."""
            ident = (locale, row["id"], mode, output)
            if phase == "full" and ident in done:
                return
            if phase != "timing":
                done.add(ident)
            built = adapter.build(cand.model, cand.options, row, locale, mode, output, num_ctx=num_ctx)
            plan.requests.append(Planned(cand, phase, locale, row, mode, output, built, slots_n, repeat))

        if "matrix" in phases:
            for locale in cand_locales:
                for row in testset.matrix_rows(rows, locale):
                    for mode in cand_modes:
                        for output in cand_outputs:
                            add("matrix", locale, row, mode, output)
        if "full" in phases:
            for locale in cand_locales:
                for row in testset.sample_rows(testset.rows_for(rows, locale), full_limit):
                    add("full", locale, row, mode_full, out_full)
        if "timing" in phases:
            for slots_n in slots:
                # Repeats at 1 slot give the variance; higher slot counts measure throughput.
                for repeat in range(TIMING_REPEATS if slots_n == 1 else 1):
                    for row in testset.timing_rows(rows):
                        add("timing", TIMING_LOCALE, row, mode_full, out_full, slots_n, repeat)
    return plan


def print_counts(plan: RunPlan, done: dict[str, int] | None = None, out=None) -> dict:
    """Requests per candidate and in total, shown before anything starts. Returns the per-candidate counts."""
    w = (out or sys.stdout).write
    finished = done or {}
    totals = {cand.id: len(plan.for_candidate(cand)) for cand in plan.candidates}
    w("Requests (first attempts; a retry after a hard finding is extra):\n")
    for cid, n in totals.items():
        # "already done" appears only on a resume, so a fresh run reads cleanly.
        had = f", {finished[cid]} already done" if finished.get(cid) else ""
        w(f"   {cid}: {n} requests{had}\n")
    total, had_all = sum(totals.values()), sum(finished.values())
    w(f"   total: {total} requests" + (f", {had_all} already done, {total - had_all} to send" if had_all else "")
      + "\n")
    if any(p.phase == "timing" and p.slots > 1 for p in plan.requests):
        # With llama-server -np 1 the extra requests only wait in line.
        w("Note: timing rows with 2 or more slots measure only queueing if the server runs one parallel "
          "slot (-np 1).\n")
    return totals


def elapsed_text(seconds: float) -> str:
    """Time elapsed as h:mm:ss."""
    minutes, secs = divmod(int(max(0.0, seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}"


def _say(message: str) -> None:
    """Print and flush, so progress shows at once when output is piped."""
    print(message, flush=True)


def print_dry_run(plan: RunPlan, out=None, show_prompts: int = 0) -> dict:
    """Print every planned request and the lifecycle steps; contacts nothing. Returns totals."""
    # Resolved at call time, not definition time, so redirected stdout is honored.
    w = (out or sys.stdout).write
    w("DRY RUN: nothing is contacted (no Ollama, no GPU, no network).\n")
    w(f"num_ctx {plan.num_ctx} on every request; host 127.0.0.1; GPU mutex Local\\saropa-gpu-llm.\n\n")
    # Counts first as well as last: the list between them can run to thousands of lines.
    print_counts(plan, out=out)
    w("\n")
    shown = 0
    for cand in plan.candidates:
        reqs = plan.for_candidate(cand)
        w(f"== candidate {cand.id}: {cand.model} ({cand.adapter.name}) -- {cand.note}\n")
        if cand.adapter.excluded_locales:
            # Said up front, so a missing locale in the list is not a surprise.
            w(f"   note: locales not supported, left out: {', '.join(sorted(cand.adapter.excluded_locales))}\n")
        if cand.split:
            # The hub's own llama-server (bench.llamacpp_client), not Ollama.
            w(f"   step: refuse if llama.cpp or the files of {cand.model} are not on this PC (never downloads)\n")
            w("   step: GET /api/ps; while another client's model is loaded, wait up to "
              "--wait-gpu-minutes, then stop (never unloads it)\n")
            w(f"   step: start llama-server on 127.0.0.1 with the quant and expert split for this PC, context "
              f"{plan.num_ctx} or more\n")
            w("   step: runs split across card and system memory (not skipped for size_vram != size)\n")
        else:
            w(f"   step: GET /api/tags, refuse if {cand.model} is not pulled (never pulls)\n")
            w("   step: GET /api/ps; while another client's model is loaded (or free VRAM is short), wait up to "
              "--wait-gpu-minutes, then stop (never unloads it)\n")
            w(f"   step: POST /api/generate load, keep_alive {base.RUN_KEEP_ALIVE}, options {{\"num_ctx\": {cand.adapter.num_ctx_for(plan.num_ctx)}}}\n")
            w("   step: GET /api/ps, require size_vram == size, else unload and skip the candidate\n")
        w("   step: sample nvidia-smi memory.used every 1 s while the candidate runs\n")
        for p in reqs:
            opts = json.dumps(p.built.body["options"], sort_keys=True)
            fmt = " format=json-schema" if "format" in p.built.body else ""
            warn = f"  WARNING: {'; '.join(p.built.warnings)}" if p.built.warnings else ""
            w(f"   {p.phase:6} {p.locale:3} {p.row['id']:28} {p.mode:8} {p.output:10} slots={p.slots} "
              f"rep={p.repeat} hash={p.built.hash[:16]} est_prompt={p.built.est_prompt_tokens} "
              f"options={opts}{fmt}{warn}\n")
            if shown < show_prompts:
                shown += 1
                for msg in p.built.body["messages"]:
                    w(f"      [{msg['role']}]\n")
                    for line in msg["content"].splitlines():
                        w(f"        {line}\n")
        w(f"   step: on any hard finding, one retry naming the defect, temperature {base.RETRY_TEMPERATURE} "
          "(not listed above: it depends on the first answer)\n")
        # A split candidate's server is stopped; an Ollama model is unloaded.
        w("   step: stop llama-server\n\n" if cand.split else "   step: POST /api/generate unload, keep_alive 0; GET /api/ps to confirm\n\n")
    return print_counts(plan, out=out)


class RunAborted(RuntimeError):
    """A condition that stops the whole run (server gone, GPU busy, other client)."""


def _timings(resp: dict) -> dict:
    """Ollama's own timing and count fields, in nanoseconds and tokens, as reported."""
    keys = ("total_duration", "load_duration", "prompt_eval_count", "prompt_eval_duration",
            "eval_count", "eval_duration")
    return {k: resp.get(k) for k in keys}


class Executor:
    """Runs a RunPlan against an injected client; writes JSONL into the run folder."""

    def __init__(self, plan: RunPlan, client, out_dir: Path, sampler_factory, clock=time.monotonic,
                 log=_say, wait_s: float = 0.0, memory_query=None, sleep=time.sleep,
                 poll_s: float = admission.POLL_SECONDS, sizes=None):
        """*client* is an OllamaClient or a test fake; *sampler_factory* returns a GpuSampler-like object.

        *wait_s* is how long a candidate waits for a busy GPU before the run
        stops (0: stop at once). *memory_query* returns (used, total) MiB or
        None; None (the default) skips the free-VRAM signal.

        *sizes* is the hub's measured loaded sizes (``hub.engines.loaded_sizes.LoadedSizes``),
        the same record a translation run checks against; None sizes the need by file size only.

        *out_dir* may hold an earlier run of the same plan: what it finished is
        not sent again. Raises ``resume.ResumeError`` when it holds another plan.
        """
        self.plan = plan
        self.client = client
        self.out_dir = Path(out_dir)
        self.sampler_factory = sampler_factory
        self.clock = clock
        self.log = log
        self.wait_s = wait_s
        self.memory_query = memory_query
        self.sleep = sleep
        self.poll_s = poll_s
        self.sizes = sizes
        # Candidates that did not run (load failed, spilled to the CPU): the command reports them, so a
        # comparison that skipped a model never ends as a plain success.
        self.skipped: list[dict] = []
        # Read (and refuse a mismatch) before touching any file, then remove
        # what will be redone so a rerun never leaves two rows for one request.
        self.state = resume.scan(self.out_dir, plan)
        resume.clean(self.out_dir)
        # Progress counters; *done* starts at what the folder already holds.
        self.total = len(plan.requests)
        self.done = sum(self.state.done_per_candidate(plan).values())
        self.failed = 0
        self._timeouts_in_a_row = 0
        self._started = clock()
        self._results = open(self.out_dir / "results.jsonl", "a", encoding="utf-8")
        self._timing = open(self.out_dir / "timing.jsonl", "a", encoding="utf-8")

    def close(self) -> None:
        """Flush and close every output file."""
        for handle in (self._results, self._timing):
            handle.close()

    @staticmethod
    def _write(handle, record: dict) -> None:
        """Append one JSON line and flush, so a crash loses at most this line."""
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        handle.flush()

    def run(self) -> None:
        """Every candidate in order; each is unloaded before the next loads."""
        # Imported here so a dry run never loads the socket module.
        from bench.ollama_client import OllamaError, OllamaTimeout  # noqa: PLC0415
        self._started = self.clock()
        try:
            for cand in self.plan.candidates:
                # A finished candidate is not loaded again; its load record stays as measured.
                if not self._pending(cand):
                    self.log(f"[bench] {cand.id}: already done; not loaded")
                    continue
                self._run_candidate(cand)
        except (OllamaError, OllamaTimeout) as exc:
            # /api/tags or /api/ps failed: nothing can be verified, so stop with a message.
            raise RunAborted(str(exc)) from exc
        finally:
            self.close()

    def _pending(self, cand: Candidate) -> list[Planned]:
        """This candidate's requests that the folder does not already hold."""
        return [p for p in self.plan.for_candidate(cand) if not self.state.is_done(p)]

    def _progress(self, p: Planned) -> None:
        """One line per finished request: done of total, percent, elapsed. Never a remaining time."""
        self.done += 1
        failed = f", {self.failed} failed" if self.failed else ""
        self.log(f"[bench] {self.done} of {self.total} ({100 * self.done // max(1, self.total)}%), "
                 f"elapsed {elapsed_text(self.clock() - self._started)}, {p.candidate.id} {p.phase} "
                 f"{p.locale} {p.row['id']}{failed}")

    def _count_timeout(self, exc: Exception | None) -> None:
        """Track consecutive timeouts; any other outcome resets the count."""
        from bench.ollama_client import OllamaTimeout  # noqa: PLC0415
        self._timeouts_in_a_row = self._timeouts_in_a_row + 1 if isinstance(exc, OllamaTimeout) else 0
        if self._timeouts_in_a_row >= MAX_CONSECUTIVE_TIMEOUTS:
            raise RunAborted(f"{self._timeouts_in_a_row} requests in a row timed out ({exc})")

    def preflight(self) -> list[dict]:
        """Every candidate with work left that cannot run on this PC, before anything is loaded.

        Fix (owner: "I cannot do a model compare"): a model that was not installed was skipped in the
        middle of the run and the run still ended as done, so the comparison silently lacked it. Each
        problem is ``{candidate, model, reason, error}``; *error* is the refusal (None for not pulled).
        A ``@llama.cpp`` model is checked by its backend (program, files, free memory) without starting it.
        """
        from hub.engines.ollama import LoadRefused  # noqa: PLC0415 - the llama.cpp refusals share this base
        problems: list[dict] = []
        pulled = {m.get("name") for m in self.client.models()}
        check = getattr(self.client, "check_fits", None)
        # Fix: a llama.cpp model's memory need depends on the free card memory (what does not fit on the card
        # goes to system memory), so checking while another client's model held the card refused the run at
        # once instead of waiting. The card is waited for first, only when such a check is going to be made.
        if check is not None and any(c.split and self._pending(c) for c in self.plan.candidates):
            self._wait_for_card([admission.other_models_probe(self.client.ps)])
        for cand in self.plan.candidates:
            # A finished candidate is not loaded again, so its fit does not matter now.
            if not self._pending(cand):
                continue
            if cand.split and check is not None:
                try:
                    check(cand.model)
                except LoadRefused as exc:
                    problems.append({"candidate": cand.id, "model": cand.model, "reason": str(exc), "error": exc})
                continue
            if cand.model not in pulled:
                problems.append({"candidate": cand.id, "model": cand.model, "reason": "not pulled", "error": None})
        return problems

    def _skip(self, cand: Candidate, record: dict, reason: str, error: Exception | None = None) -> None:
        """Record a candidate that did not run, in loads.jsonl (by the caller) and for the command's report."""
        record["skipped"] = reason
        self.skipped.append({"candidate": cand.id, "model": cand.model, "reason": reason, "error": error})

    @staticmethod
    def _spilled(model: str, entry: dict, measured_dropped: bool) -> Exception:
        """The refusal for a load that is not fully on the card; a load /api/ps does not list is a failed load."""
        from hub.engines.ollama import LoadRefused, NotResident  # noqa: PLC0415 - only a skip needs them
        # Not listed at all: "did not fit" would be a guess, so it is said as what is known.
        if not entry:
            return LoadRefused(f"{model} is not listed as loaded after the load", model=model)
        return NotResident(model, need_bytes=entry.get("size"), card_bytes=entry.get("size_vram"),
                           measured_dropped=measured_dropped)

    def _need_mib(self, cand: Candidate, row: dict) -> tuple[int | None, str]:
        """The free graphics memory *cand* needs, in MiB, and where the figure comes from.

        Fix: the need was the model FILE size (qwen3.5:9b: 6248 MiB + 512), while the model loads at about
        5281 MiB, so a run waited 17 minutes at 6100-6460 MiB free and did 0 of 80. A translation run uses
        the size measured when the model was last fully on the card (``loaded_sizes``); the comparison now
        reads the same record, and falls back to the file size only when nothing was measured.
        """
        if self.sizes is not None:
            measured = self.sizes.get(cand.model, row.get("digest"), cand.adapter.num_ctx_for(self.plan.num_ctx))
            if measured:
                return admission.need_mib_from_size(measured), "measured"
        return admission.need_mib_from_size(row.get("size")), "file"

    def _wait_for_card(self, probes: list) -> float:
        """Wait until every probe is clear; seconds waited. Past the time limit the run stops with the reason."""
        try:
            return admission.wait_until_clear(probes, self.wait_s, self.poll_s, self.clock, self.sleep, self.log)
        except admission.AdmissionTimeout as exc:
            raise RunAborted(f"{exc}; rerun when it is free, or raise --wait-gpu-minutes") from exc

    def _loaded(self, model: str) -> dict | None:
        """The /api/ps entry for *model*, if loaded."""
        return next((m for m in self.client.ps() if m.get("name") == model or m.get("model") == model), None)

    def _run_candidate(self, cand: Candidate) -> None:
        """Load, verify fit, run, unload; one loads.jsonl record whatever happens."""
        from bench.ollama_client import OllamaError, OllamaTimeout  # noqa: PLC0415
        # A family with its own floor (Hy-MT3) loads, records and requests at that window.
        num_ctx = cand.adapter.num_ctx_for(self.plan.num_ctx)
        record = {"candidate": cand.id, "model": cand.model, "num_ctx": num_ctx}
        pulled = {m.get("name"): m for m in self.client.models()}
        if cand.model not in pulled:
            # preflight() normally stops the run before this; kept for a model removed while the run goes.
            self._skip(cand, record, "not pulled (the harness never pulls)")
            resume.put_load(self.out_dir, record)
            self.log(f"[bench] {cand.id}: {cand.model} is not pulled; skipped")
            return
        # The digest names the exact weights in the quality records (C11).
        record["digest"] = pulled[cand.model].get("digest")
        # A resume must not mix answers from two different sets of weights.
        earlier = self.state.digests.get(cand.id)
        if earlier and earlier != record["digest"] and any(self.state.is_done(p) for p in self.plan.for_candidate(cand)):
            raise RunAborted(f"{cand.model} changed since this folder's earlier run; use a new --out")
        # Plan 6.2: a model loaded by something outside the lock means another
        # client is active; never unload someone else's model. Task 3: wait for
        # it (and for enough free VRAM) up to the time limit instead of stopping.
        probes = [admission.other_models_probe(self.client.ps)]
        admitted_by_measure = False
        if self.memory_query is not None:
            need, source = self._need_mib(cand, pulled[cand.model])
            record["need_mib"], record["need_source"] = need, source
            admitted_by_measure = source == "measured"
            probes.append(admission.free_vram_probe(self.memory_query, need))
        record["admission_wait_s"] = self._wait_for_card(probes)
        sampler = self.sampler_factory()
        sampler.start()
        try:
            started = self.clock()
            try:
                resp = self.client.load(cand.model, num_ctx, base.RUN_KEEP_ALIVE)
            except (OllamaError, OllamaTimeout) as exc:
                # One model that will not load must not take the other candidates with it; the command
                # still reports it (self.skipped), so the run does not end as a plain success.
                self._skip(cand, record, f"load failed: {exc}", exc)
                self.log(f"[bench] {cand.id}: load failed; skipped ({exc})")
                return
            record["load_wall_s"] = self.clock() - started
            record["load_duration_ns"] = resp.get("load_duration")
            entry = self._loaded(cand.model) or {}
            record["size"] = entry.get("size")
            record["size_vram"] = entry.get("size_vram")
            record["context_length"] = entry.get("context_length")
            record["fits_gpu"] = bool(entry) and entry.get("size") == entry.get("size_vram")
            # Keep the measured size for the next check (comparison and translation share the record);
            # a load admitted by a measured size that then spilled drops it, as a translation run does.
            if self.sizes is not None and not cand.split:
                if record["fits_gpu"]:
                    self.sizes.record(cand.model, record.get("digest"), num_ctx, entry)
                elif admitted_by_measure:
                    self.sizes.failed(cand.model, record.get("digest"), num_ctx)
            if cand.split:
                # A split model (llama.cpp) is not on the card alone by design; record that and run it.
                record["fits_gpu"] = False
                record["split"] = True
                # Less free system memory than its experts need: it runs, slower (the file is memory-mapped).
                short = getattr(self.client, "memory_short", None)
                short = short() if callable(short) else None
                if short:
                    record["memory_short"] = {"need_bytes": short[0], "free_bytes": short[1]}
                    self.log(f"[bench] {cand.id}: {short[1] / 1e9:.1f} GB of system memory free, "
                             f"{short[0] / 1e9:.1f} GB wanted; it runs, slower, while other apps hold memory")
            elif not record["fits_gpu"]:
                # Plan 5.6: otherwise unload and step down; for the benchmark,
                # the candidate fails the GPU criterion and is not run.
                # Fix: the skip carried no error object, so the command reported it as "not downloaded" and
                # advised a download. It now carries the real refusal with needed and free memory.
                refused = self._spilled(cand.model, entry, admitted_by_measure and self.sizes is not None)
                self._skip(cand, record, str(refused), refused)
                self.log(f"[bench] {cand.id}: not fully on GPU ({entry}); skipped")
                return
            for p in self._pending(cand):
                if p.phase != "timing":
                    self._run_one(p)
            self._run_timing(cand)
        finally:
            record["gpu"] = sampler.stop()
            try:
                self.client.unload(cand.model)
                record["unloaded"] = self._loaded(cand.model) is None
            except Exception as exc:  # noqa: BLE001
                # Raising here would hide the error that ended the candidate; record it instead.
                record["unloaded"] = False
                record["unload_error"] = f"{type(exc).__name__}: {exc}"
                self.log(f"[bench] {cand.id}: unload not confirmed ({exc})")
            finally:
                resume.put_load(self.out_dir, record)

    def _ask(self, p: Planned, built: base.BuiltRequest) -> tuple[dict, float]:
        """Send one body; returns the response and wall seconds."""
        started = self.clock()
        resp = self.client.chat(built.body)
        return resp, self.clock() - started

    def _score(self, p: Planned, built: base.BuiltRequest, resp: dict) -> tuple[str | None, list]:
        """Parse, decode, repair edge whitespace and line breaks, and check one answer."""
        content = (resp.get("message") or {}).get("content", "")
        text, parse_error = p.candidate.adapter.parse(content, p.output)
        restored = codec.decode(text, built.encoded) if text is not None else None
        # The same post-processing step the hub runs before it judges an answer (owner ruling: whitespace and
        # line-break problems are repaired, not failed). The checks below are unchanged and see the repaired text.
        repaired = None
        unrepaired_text = restored
        if restored is not None:
            repaired = repair_output(p.row["english"], restored, profile_for(p.row.get("source") or {}))
            restored = repaired.text
        # ARB rows are judged by Flutter's plural rules, the same ones their prompt was built with.
        findings = checks.check(p.row["english"], restored, p.locale, flutter=checks.is_arb_row(p.row))
        # A soft finding, so the hard count never moves because of it, and the report can show repairs apart.
        if repaired is not None and repaired.repaired:
            findings.append(checks.Finding(REPAIRED_FINDING, checks.SOFT, ",".join(repaired.kinds)))
        if parse_error:
            findings.append(checks.Finding("structured_parse", checks.HARD, parse_error))
        if resp.get("done_reason") == "length":
            # Plan 5.6: truncation is detected by done_reason.
            findings.append(checks.Finding("truncated", checks.HARD, "done_reason=length"))
        if repaired is not None and repaired.repaired:
            # Fix: the record stores only the repaired text, so the verdict before the repair was lost and the
            # report's "passed before the automatic fixes" equaled the repaired count. Judge the raw answer
            # with the same checks and keep its hard count (run-level hard findings count in both verdicts).
            raw = checks.check(p.row["english"], unrepaired_text, p.locale, flutter=checks.is_arb_row(p.row))
            run_hard = sum(1 for f in findings if f.id in ("structured_parse", "truncated"))
            findings.append(checks.Finding(UNREPAIRED_HARD_FINDING, checks.SOFT,
                                           str(len(checks.hard(raw)) + run_hard)))
        return restored, findings

    def _record(self, p: Planned, built, attempt: int, resp: dict, wall: float, restored, findings) -> None:
        """One results.jsonl line with everything needed to re-score without rerunning."""
        msg = resp.get("message") or {}
        # Present only when the repair changed the answer; rating.py treats a record without it as never repaired.
        before = {"hard_unrepaired": int(f.detail) for f in findings if f.id == UNREPAIRED_HARD_FINDING}
        self._write(self._results, {
            "candidate": p.candidate.id, "model": p.candidate.model, "adapter": p.candidate.adapter.name,
            "phase": p.phase, "locale": p.locale, "row_id": p.row["id"], "key": p.row["key"],
            "category": p.row["category"], "mode": p.mode, "output": p.output, "attempt": attempt,
            "prompt_hash": built.hash, "options": built.body["options"],
            "content": msg.get("content"), "thinking": msg.get("thinking"),
            "translation": restored, "findings": [f.as_dict() for f in findings],
            "hard": len(checks.hard(findings)), "done_reason": resp.get("done_reason"),
            "wall_s": wall, "timings": _timings(resp), **before,
        })

    def _run_one(self, p: Planned) -> None:
        """First attempt, then at most one retry naming the defect (plan 5.7 metrics)."""
        # Set when an earlier run stored a failing first answer but no retry:
        # only the retry is owed, so the first attempt is not sent or written again.
        stored = self.state.retry_owed.get(resume.ident(p))
        if stored is None:
            try:
                resp, wall = self._ask(p, p.built)
            except Exception as exc:  # noqa: BLE001 - classified below
                self._transient(p, exc)
                return
            restored, findings = self._score(p, p.built, resp)
            self._record(p, p.built, 1, resp, wall, restored, findings)
            hard_ids = [f.id for f in checks.hard(findings)]
            # The exact-form findings' own sentences, so the retry names the number rule (base.defect_lines).
            shared = [f.detail for f in checks.hard(findings) if f.id == "icu_exact_form_shared"]
            content = (resp.get("message") or {}).get("content", "") or ""
        else:
            hard_ids = [f["id"] for f in stored.get("findings", []) if f["severity"] == checks.HARD]
            # A resumed retry reads the same details from the stored first attempt.
            shared = [f.get("detail", "") for f in stored.get("findings", [])
                      if f["severity"] == checks.HARD and f["id"] == "icu_exact_form_shared"]
            content = stored.get("content") or ""
        if hard_ids:
            hints = base.defect_lines(p.built.encoded, content, hard_ids, shared)
            retry = p.candidate.adapter.build(p.candidate.model, p.candidate.options, p.row, p.locale, p.mode,
                                              p.output, num_ctx=self.plan.num_ctx, defect_lines=hints, retry=True)
            try:
                resp2, wall2 = self._ask(p, retry)
            except Exception as exc:  # noqa: BLE001
                self._transient(p, exc)
                return
            restored2, findings2 = self._score(p, retry, resp2)
            self._record(p, retry, 2, resp2, wall2, restored2, findings2)
        self._count_timeout(None)
        self._progress(p)

    def _transient(self, p: Planned, exc: Exception) -> None:
        """Plan 3.9: a transient failure is never recorded as an attempt; server loss stops the run."""
        from bench.ollama_client import OllamaUnavailable  # noqa: PLC0415 - avoids import at dry run
        if isinstance(exc, OllamaUnavailable):
            raise RunAborted(str(exc)) from exc
        # attempt 0 rows are dropped and redone by the next run into this folder.
        self._write(self._results, {
            "candidate": p.candidate.id, "phase": p.phase, "locale": p.locale, "row_id": p.row["id"],
            "mode": p.mode, "output": p.output, "attempt": 0, "error": f"{type(exc).__name__}: {exc}",
        })
        self.failed += 1
        self._progress(p)
        self._count_timeout(exc)

    def _run_timing(self, cand: Candidate) -> None:
        """Timing subset per slot count; requests run concurrently up to the slot count."""
        # A group is one measurement: it is either already recorded or redone whole.
        reqs = [p for p in self._pending(cand) if p.phase == "timing"]
        groups: dict[tuple[int, int], list[Planned]] = {}
        for p in reqs:
            groups.setdefault((p.slots, p.repeat), []).append(p)
        for (slots_n, repeat), group in groups.items():
            started = self.clock()
            walls: list[float] = []
            errors = 0
            pool = ThreadPoolExecutor(max_workers=slots_n)
            try:
                futures = [pool.submit(self._timed, q) for q in group]
                for p, future in zip(group, futures):
                    wall, exc = future.result()
                    if exc is None:
                        walls.append(wall)
                    else:
                        errors += 1
                        self.failed += 1
                    self._progress(p)
                    self._count_timeout(exc)
            finally:
                # On an abort or Ctrl-C, queued requests are dropped instead of sent.
                pool.shutdown(wait=True, cancel_futures=True)
            elapsed = self.clock() - started
            self._write(self._timing, {
                "candidate": cand.id, "model": cand.model, "slots": slots_n, "repeat": repeat,
                "requests": len(group), "errors": errors, "elapsed_s": elapsed,
                "strings_per_s": (len(walls) / elapsed) if elapsed > 0 else None,
                "median_s": statistics.median(walls) if walls else None,
            })

    def _timed(self, p: Planned) -> tuple[float | None, Exception | None]:
        """One timing request: (wall seconds, None), or (None, the non-fatal error)."""
        try:
            _resp, wall = self._ask(p, p.built)
            return wall, None
        except Exception as exc:  # noqa: BLE001
            from bench.ollama_client import OllamaUnavailable  # noqa: PLC0415
            if isinstance(exc, OllamaUnavailable):
                raise RunAborted(str(exc)) from exc
            return None, exc
