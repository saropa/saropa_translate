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

Execution, per candidate: refuse if it is not pulled or another model is
loaded; load once at the run's num_ctx; require ``size_vram == size``;
sample GPU memory every second; run; unload with keep_alive 0; confirm the
unload. Results are appended and flushed per request, so an interrupted run
keeps everything it finished.
"""
from __future__ import annotations

import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from bench import admission, checks, codec, testset
from bench.adapters import Candidate, base

# Plan 5.7 timing protocol.
TIMING_LOCALE = "de"
TIMING_REPEATS = 3
# Plan E1 pass criterion "median at most 3 s per string" doubles as the
# planning rate for the dry run's duration estimate (an estimate, not measured).
EST_SECONDS_PER_REQUEST = 3.0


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
             num_ctx: int = base.DEFAULT_NUM_CTX, phases: tuple[str, ...] = ("matrix", "full", "timing")) -> RunPlan:
    """Every first-attempt request of the run, deterministic for identical inputs."""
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
                for row in testset.rows_for(rows, locale):
                    add("full", locale, row, mode_full, out_full)
        if "timing" in phases:
            for slots_n in slots:
                # Repeats at 1 slot give the variance; higher slot counts measure throughput.
                for repeat in range(TIMING_REPEATS if slots_n == 1 else 1):
                    for row in testset.timing_rows(rows):
                        add("timing", TIMING_LOCALE, row, mode_full, out_full, slots_n, repeat)
    return plan


def print_dry_run(plan: RunPlan, out=None, show_prompts: int = 0) -> dict:
    """Print every planned request and the lifecycle steps; contacts nothing. Returns totals."""
    # Resolved at call time, not definition time, so redirected stdout is honored.
    w = (out or sys.stdout).write
    w("DRY RUN: nothing is contacted (no Ollama, no GPU, no network).\n")
    w(f"num_ctx {plan.num_ctx} on every request; host 127.0.0.1; GPU mutex Local\\saropa-gpu-llm.\n\n")
    totals: dict[str, int] = {}
    shown = 0
    for cand in plan.candidates:
        reqs = plan.for_candidate(cand)
        totals[cand.id] = len(reqs)
        w(f"== candidate {cand.id}: {cand.model} ({cand.adapter.name}) -- {cand.note}\n")
        if cand.adapter.excluded_locales:
            # Said up front, so a missing locale in the list is not a surprise.
            w(f"   note: locales not supported, left out: {', '.join(sorted(cand.adapter.excluded_locales))}\n")
        w(f"   step: GET /api/tags, refuse if {cand.model} is not pulled (never pulls)\n")
        w("   step: GET /api/ps; while another client's model is loaded (or free VRAM is short), wait up to "
          "--wait-gpu-minutes, then stop (never unloads it)\n")
        w(f"   step: POST /api/generate load, keep_alive {base.RUN_KEEP_ALIVE}, options {{\"num_ctx\": {plan.num_ctx}}}\n")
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
        w(f"   step: POST /api/generate unload, keep_alive 0; GET /api/ps to confirm\n\n")
    grand = sum(totals.values())
    w("Totals (first attempts, before retries):\n")
    for cid, n in totals.items():
        w(f"   {cid}: {n} requests, about {n * EST_SECONDS_PER_REQUEST / 3600:.1f} h at "
          f"{EST_SECONDS_PER_REQUEST:.0f} s each (estimate)\n")
    w(f"   all: {grand} requests\n")
    return totals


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
                 log=print, wait_s: float = 0.0, memory_query=None, sleep=time.sleep,
                 poll_s: float = admission.POLL_SECONDS):
        """*client* is an OllamaClient or a test fake; *sampler_factory* returns a GpuSampler-like object.

        *wait_s* is how long a candidate waits for a busy GPU before the run
        stops (0: stop at once). *memory_query* returns (used, total) MiB or
        None; None (the default) skips the free-VRAM signal.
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
        self._results = open(self.out_dir / "results.jsonl", "a", encoding="utf-8")
        self._loads = open(self.out_dir / "loads.jsonl", "a", encoding="utf-8")
        self._timing = open(self.out_dir / "timing.jsonl", "a", encoding="utf-8")

    def close(self) -> None:
        """Flush and close every output file."""
        for handle in (self._results, self._loads, self._timing):
            handle.close()

    @staticmethod
    def _write(handle, record: dict) -> None:
        """Append one JSON line and flush, so a crash loses at most this line."""
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        handle.flush()

    def run(self) -> None:
        """Every candidate in order; each is unloaded before the next loads."""
        try:
            for cand in self.plan.candidates:
                self._run_candidate(cand)
        finally:
            self.close()

    def _loaded(self, model: str) -> dict | None:
        """The /api/ps entry for *model*, if loaded."""
        return next((m for m in self.client.ps() if m.get("name") == model or m.get("model") == model), None)

    def _run_candidate(self, cand: Candidate) -> None:
        """Load, verify fit, run, unload; one loads.jsonl record whatever happens."""
        record = {"candidate": cand.id, "model": cand.model, "num_ctx": self.plan.num_ctx}
        pulled = {m.get("name"): m for m in self.client.models()}
        if cand.model not in pulled:
            record["skipped"] = "not pulled (the harness never pulls)"
            self._write(self._loads, record)
            self.log(f"[bench] {cand.id}: {cand.model} is not pulled; skipped")
            return
        # The digest names the exact weights in the quality records (C11).
        record["digest"] = pulled[cand.model].get("digest")
        # Plan 6.2: a model loaded by something outside the lock means another
        # client is active; never unload someone else's model. Task 3: wait for
        # it (and for enough free VRAM) up to the time limit instead of stopping.
        probes = [admission.other_models_probe(self.client.ps)]
        if self.memory_query is not None:
            need = admission.need_mib_from_size(pulled[cand.model].get("size"))
            probes.append(admission.free_vram_probe(self.memory_query, need))
        try:
            record["admission_wait_s"] = admission.wait_until_clear(
                probes, self.wait_s, self.poll_s, self.clock, self.sleep, self.log)
        except admission.AdmissionTimeout as exc:
            raise RunAborted(f"{exc}; rerun when it is free, or raise --wait-gpu-minutes") from exc
        sampler = self.sampler_factory()
        sampler.start()
        try:
            started = self.clock()
            resp = self.client.load(cand.model, self.plan.num_ctx, base.RUN_KEEP_ALIVE)
            record["load_wall_s"] = self.clock() - started
            record["load_duration_ns"] = resp.get("load_duration")
            entry = self._loaded(cand.model) or {}
            record["size"] = entry.get("size")
            record["size_vram"] = entry.get("size_vram")
            record["context_length"] = entry.get("context_length")
            record["fits_gpu"] = bool(entry) and entry.get("size") == entry.get("size_vram")
            if not record["fits_gpu"]:
                # Plan 5.6: otherwise unload and step down; for the benchmark,
                # the candidate fails the GPU criterion and is not run.
                record["skipped"] = "size_vram != size (spills to CPU)"
                self.log(f"[bench] {cand.id}: not fully on GPU ({entry}); skipped")
                return
            for p in self.plan.for_candidate(cand):
                if p.phase != "timing":
                    self._run_one(p)
            self._run_timing(cand)
        finally:
            record["gpu"] = sampler.stop()
            try:
                self.client.unload(cand.model)
                record["unloaded"] = self._loaded(cand.model) is None
            finally:
                self._write(self._loads, record)

    def _ask(self, p: Planned, built: base.BuiltRequest) -> tuple[dict, float]:
        """Send one body; returns the response and wall seconds."""
        started = self.clock()
        resp = self.client.chat(built.body)
        return resp, self.clock() - started

    def _score(self, p: Planned, built: base.BuiltRequest, resp: dict) -> tuple[str | None, list]:
        """Parse, decode and check one answer; nothing is repaired."""
        content = (resp.get("message") or {}).get("content", "")
        text, parse_error = p.candidate.adapter.parse(content, p.output)
        restored = codec.decode(text, built.encoded) if text is not None else None
        findings = checks.check(p.row["english"], restored, p.locale)
        if parse_error:
            findings.append(checks.Finding("structured_parse", checks.HARD, parse_error))
        if resp.get("done_reason") == "length":
            # Plan 5.6: truncation is detected by done_reason.
            findings.append(checks.Finding("truncated", checks.HARD, "done_reason=length"))
        return restored, findings

    def _record(self, p: Planned, built, attempt: int, resp: dict, wall: float, restored, findings) -> None:
        """One results.jsonl line with everything needed to re-score without rerunning."""
        msg = resp.get("message") or {}
        self._write(self._results, {
            "candidate": p.candidate.id, "model": p.candidate.model, "adapter": p.candidate.adapter.name,
            "phase": p.phase, "locale": p.locale, "row_id": p.row["id"], "key": p.row["key"],
            "category": p.row["category"], "mode": p.mode, "output": p.output, "attempt": attempt,
            "prompt_hash": built.hash, "options": built.body["options"],
            "content": msg.get("content"), "thinking": msg.get("thinking"),
            "translation": restored, "findings": [f.as_dict() for f in findings],
            "hard": len(checks.hard(findings)), "done_reason": resp.get("done_reason"),
            "wall_s": wall, "timings": _timings(resp),
        })

    def _run_one(self, p: Planned) -> None:
        """First attempt, then at most one retry naming the defect (plan 5.7 metrics)."""
        try:
            resp, wall = self._ask(p, p.built)
        except Exception as exc:  # noqa: BLE001 - classified below
            self._transient(p, exc)
            return
        restored, findings = self._score(p, p.built, resp)
        self._record(p, p.built, 1, resp, wall, restored, findings)
        hard_ids = [f.id for f in checks.hard(findings)]
        if not hard_ids:
            return
        content = (resp.get("message") or {}).get("content", "") or ""
        hints = base.defect_lines(p.built.encoded, content, hard_ids)
        retry = p.candidate.adapter.build(p.candidate.model, p.candidate.options, p.row, p.locale, p.mode,
                                          p.output, num_ctx=self.plan.num_ctx, defect_lines=hints, retry=True)
        try:
            resp2, wall2 = self._ask(p, retry)
        except Exception as exc:  # noqa: BLE001
            self._transient(p, exc)
            return
        restored2, findings2 = self._score(p, retry, resp2)
        self._record(p, retry, 2, resp2, wall2, restored2, findings2)

    def _transient(self, p: Planned, exc: Exception) -> None:
        """Plan 3.9: a transient failure is never recorded as an attempt; server loss stops the run."""
        from bench.ollama_client import OllamaUnavailable  # noqa: PLC0415 - avoids import at dry run
        if isinstance(exc, OllamaUnavailable):
            raise RunAborted(str(exc)) from exc
        self._write(self._results, {
            "candidate": p.candidate.id, "phase": p.phase, "locale": p.locale, "row_id": p.row["id"],
            "mode": p.mode, "output": p.output, "attempt": 0, "error": f"{type(exc).__name__}: {exc}",
        })

    def _run_timing(self, cand: Candidate) -> None:
        """Timing subset per slot count; requests run concurrently up to the slot count."""
        reqs = [p for p in self.plan.for_candidate(cand) if p.phase == "timing"]
        groups: dict[tuple[int, int], list[Planned]] = {}
        for p in reqs:
            groups.setdefault((p.slots, p.repeat), []).append(p)
        for (slots_n, repeat), group in groups.items():
            started = self.clock()
            walls: list[float] = []
            errors = 0
            with ThreadPoolExecutor(max_workers=slots_n) as pool:
                for result in pool.map(lambda q: self._timed(q), group):
                    if result is None:
                        errors += 1
                    else:
                        walls.append(result)
            elapsed = self.clock() - started
            self._write(self._timing, {
                "candidate": cand.id, "model": cand.model, "slots": slots_n, "repeat": repeat,
                "requests": len(group), "errors": errors, "elapsed_s": elapsed,
                "strings_per_s": (len(walls) / elapsed) if elapsed > 0 else None,
                "median_s": statistics.median(walls) if walls else None,
            })

    def _timed(self, p: Planned) -> float | None:
        """One timing request: wall seconds, or None on a non-fatal error."""
        try:
            _resp, wall = self._ask(p, p.built)
            return wall
        except Exception as exc:  # noqa: BLE001
            from bench.ollama_client import OllamaUnavailable  # noqa: PLC0415
            if isinstance(exc, OllamaUnavailable):
                raise RunAborted(str(exc)) from exc
            return None
