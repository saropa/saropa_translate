"""Speed settings test: requests at once (server slots) by texts per request (``batch_size``, setting B53).

``bench_run`` compares models with one prompt per string; this compares two
run settings on one model. Every setting goes through the hub's own engine
(``LadderEngine`` and the settings' prompt plan), so batch answers, retries
and parked strings are what a real translation run would produce:

* texts per request 1 calls ``translate`` per string, above 1 calls
  ``translate_many`` on consecutive strings, as ``hub.translate.runner`` does;
* requests at once is the number of threads sending those calls. Today's
  runner sends one request at a time, so rows above 1 show what concurrent
  requests would give, not what a run does now.

Quality is measured per setting: parked strings (failed every check), hard
findings of the benchmark's own checks, strings whose text differs from the
one-request, one-text setting, and (after blind judging) the wrong-meaning
count. The first pass's answers go to ``results.jsonl`` in the shape
``bench_blind_export`` reads.

Nothing here opens a socket: the client is passed in.
"""
from __future__ import annotations

import json
import statistics
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from bench import admission, checks, report, server_settings, testset
from bench.adapters import base
from hub.engines.base import OK, PARKED, TRANSIENT, ModelCall, ModelReply, Transient
from hub.engines.ollama import chat_body
from hub.engines.settings import EngineSettings
from hub.prompts import units
from hub.spans import parse
from hub.translate.ladder import LadderEngine, request_for

# The model the comparison is for.
MODEL = "qwen3.5:9b"
# Blind export and judgments name a system as (candidate, mode, output).
CANDIDATE = "A"
OUTPUT = "plain"
SLOT_CHOICES = (1, 2, 4)
BATCH_CHOICES = (1, 4)
DEFAULT_LOCALE = "fr"
# Texts of the small (default) test; the full test takes every row of the language.
SMALL_ROWS = 40
META, GROUPS, ANSWERS, REPORT_MD = "speed_meta.json", "speed.jsonl", "results.jsonl", "speed_report.md"
SCHEMA = "bench-speed.v1"
# This many passes with unanswered texts in a row means the server is gone or hung.
MAX_TRANSIENT_PASSES = 2


class SpeedAborted(RuntimeError):
    """A condition that stops the test; what finished before it stays in the folder."""


class ModelNotPulled(SpeedAborted):
    """The model is not downloaded. ``hub.causes`` knows this class name, so a screen offers Open Engine."""

    def __init__(self, model: str, message: str):
        """Keep *model* for the screen's sentence."""
        super().__init__(message)
        self.model = model


@dataclass(frozen=True)
class Setting:
    """One combination under test."""
    slots: int
    batch: int

    @property
    def name(self) -> str:
        """Stable id, used as the blind export's mode."""
        return f"slots{self.slots}-batch{self.batch}"


# The way a run works today; every other setting is compared with it.
BASELINE = Setting(1, 1)


@dataclass
class Plan:
    """Everything the test will send."""
    rows: list[dict]
    locale: str
    settings: list[Setting]
    repeats: int
    engine: EngineSettings
    model: str = MODEL


def make_settings(slots: list[int], batches: list[int]) -> list[Setting]:
    """Every combination, the baseline always first; ValueError for a value outside the choices."""
    bad = [n for n in slots if n not in SLOT_CHOICES] + [n for n in batches if n not in BATCH_CHOICES]
    if bad or not slots or not batches:
        raise ValueError(f"requests at once must be from {SLOT_CHOICES} and texts per request from {BATCH_CHOICES}")
    combos = {Setting(s, b) for s in slots for b in batches} | {BASELINE}
    # (1, 1) sorts first, so the text every other setting is compared with exists early.
    return sorted(combos, key=lambda c: (c.slots, c.batch))


def make_plan(all_rows: list[dict], locale: str, size: str, slots: list[int], batches: list[int], repeats: int,
              engine: EngineSettings, model: str = MODEL) -> Plan:
    """The test of *locale*: the small sample or every row, each setting *repeats* times."""
    if repeats < 1:
        raise ValueError("--repeats must be 1 or more")
    limit = SMALL_ROWS if size == "small" else None
    rows = testset.sample_rows(testset.rows_for(all_rows, locale), limit)
    return Plan(rows, locale, make_settings(slots, batches), repeats, engine, model)


def build_request(plan: Plan, row: dict):
    """The hub request for *row*, with the prompt plan a run would use for this model."""
    s = plan.engine
    # ICU rows need the ICU parse; the others are VS Code extension strings.
    parsed = parse(row["english"], "arb" if row.get("icu") else "vscode_l10n")
    options = {"num_ctx": s.num_ctx, "temperature": s.temperature, "seed": s.seed}
    context = {"where": row["context"]} if row.get("context") else {}
    return request_for(row["english"], parsed, plan.locale, model=plan.model, plan=s.plan_for(plan.model),
                       options=options, context=context)


def make_engine(plan: Plan, backend) -> LadderEngine:
    """A ladder with the settings' retry values; one per request group, so threads share no state."""
    s = plan.engine
    return LadderEngine(backend, retry_temperature=s.retry_temperature, split_chars=s.split_chars,
                        keep_alive=base.RUN_KEEP_ALIVE)


def groups_of(items: list, size: int) -> list[list]:
    """Consecutive slices of at most *size*."""
    return [items[i:i + size] for i in range(0, len(items), size)]


def _units(req) -> int:
    """Model calls one text needs on its own: 1, or one per plural branch."""
    level = units.plan(req.parsed, req.locale, req.context.get("language"))
    return sum(u.needs_model for u in level.units())


def first_calls(plan: Plan, setting: Setting) -> int:
    """Requests one pass of *setting* sends when no answer needs a retry."""
    engine = make_engine(plan, None)
    total = 0
    for group in groups_of([build_request(plan, r) for r in plan.rows], setting.batch):
        shared = [r for r in group if setting.batch > 1 and engine.batchable(r)]
        # Two or more batchable texts share one request; a single one is sent alone.
        if len(shared) >= 2:
            total += 1
        else:
            shared = []
        total += sum(_units(r) for r in group if r not in shared)
    return total


def counts(plan: Plan) -> dict[str, int]:
    """Setting name to its first-attempt requests, all passes."""
    return {c.name: first_calls(plan, c) * plan.repeats for c in plan.settings}


class SpeedBackend:
    """The ``Backend`` over the benchmark client; counts calls across threads."""

    def __init__(self, client, think_off: bool):
        """*client* is bench's OllamaClient or a test fake."""
        self.client = client
        self.think_off = think_off
        self.calls = 0
        self._lock = threading.Lock()

    def complete(self, call: ModelCall) -> ModelReply:
        """One chat request; server loss stops the test, a slow or failed answer is transient."""
        from bench.ollama_client import OllamaError, OllamaTimeout, OllamaUnavailable  # noqa: PLC0415
        with self._lock:
            self.calls += 1
        try:
            resp = self.client.chat(chat_body(call, self.think_off))
        except OllamaUnavailable as exc:
            raise SpeedAborted(str(exc)) from exc
        except OllamaTimeout as exc:
            raise Transient("timeout") from exc
        except OllamaError as exc:
            raise Transient("server_error") from exc
        timings = {"prompt_tokens": int(resp.get("prompt_eval_count") or 0),
                   "output_tokens": int(resp.get("eval_count") or 0),
                   "model_ms": int((resp.get("total_duration") or 0) // 1_000_000)}
        content = str((resp.get("message") or {}).get("content") or "")
        return ModelReply(content, resp.get("done_reason"), timings)

    def model_digest(self, model: str) -> None:
        """Not needed per text: the digest is recorded once for the whole test."""
        return None


def run_pass(plan: Plan, setting: Setting, backend: SpeedBackend, clock=time.monotonic,
             on_group: Callable[[int], None] | None = None) -> tuple[list, float]:
    """Translate every row once under *setting*; returns (results in row order, elapsed seconds)."""
    requests = [build_request(plan, r) for r in plan.rows]
    groups = groups_of(requests, setting.batch)
    results: list = [[] for _ in groups]

    def send(group: list) -> list:
        """One group, exactly as the runner sends it."""
        engine = make_engine(plan, backend)
        return engine.translate_many(group) if len(group) > 1 else [engine.translate(group[0])]

    started = clock()
    pool = ThreadPoolExecutor(max_workers=setting.slots)
    try:
        futures = {pool.submit(send, g): i for i, g in enumerate(groups)}
        for future in as_completed(futures):
            index = futures[future]
            results[index] = future.result()
            if on_group is not None:
                on_group(len(groups[index]))
    finally:
        # On a stop or Ctrl-C, requests still waiting are dropped instead of sent.
        pool.shutdown(wait=True, cancel_futures=True)
    return [r for group in results for r in group], clock() - started


def summarize_pass(plan: Plan, setting: Setting, repeat: int, results: list, elapsed: float, calls: int,
                   baseline: dict) -> tuple[dict, list[dict]]:
    """(pass record, answer rows); *baseline* maps row id to the text of the one-and-one setting."""
    answers, hard, changed, compared = [], 0, 0, 0
    for row, result in zip(plan.rows, results):
        # ARB rows are judged by Flutter's plural rules; an unanswered row has nothing to check.
        findings = checks.check(row["english"], result.value, plan.locale,
                                flutter=checks.is_arb_row(row)) if result.status == OK else []
        broken = len(checks.hard(findings))
        hard += bool(broken)
        # Only texts both settings translated can be compared.
        if result.status == OK and baseline.get(row["id"]) is not None:
            compared += 1
            changed += result.value != baseline[row["id"]]
        # An unanswered (transient) text has nothing to judge.
        if result.status != TRANSIENT:
            answers.append({"candidate": CANDIDATE, "model": plan.model, "phase": "full", "locale": plan.locale,
                            "row_id": row["id"], "key": row["key"], "category": row["category"],
                            "mode": setting.name, "output": OUTPUT, "attempt": 1, "translation": result.value,
                            "status": result.status, "reason": result.reason,
                            "findings": [f.as_dict() for f in findings], "hard": broken})
    answered = sum(r.status != TRANSIENT for r in results)
    record = {"setting": setting.name, "slots": setting.slots, "batch": setting.batch, "repeat": repeat,
              "strings": len(plan.rows), "ok": sum(r.status == OK for r in results),
              "parked": sum(r.status == PARKED for r in results), "transient": len(plan.rows) - answered,
              "batched": sum(bool(r.timings.get("batch")) for r in results), "calls": calls,
              "output_tokens": sum(int(r.timings.get("output_tokens", 0)) for r in results), "hard": hard,
              "changed": changed, "compared": compared, "elapsed_s": elapsed,
              "strings_per_min": 60 * answered / elapsed if elapsed > 0 else None}
    return record, answers


def _append(path: Path, records: list[dict]) -> None:
    """Add JSON lines and flush, so a stop keeps every finished pass."""
    with open(path, "a", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def _write_meta(out: Path, meta: dict) -> None:
    """Store the test's settings and measurements."""
    (out / META).write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")


def _load_checked(plan: Plan, client, meta: dict, slot_reader) -> None:
    """Load the model and refuse a load that would give misleading numbers; the fix is in the message."""
    client.load(plan.model, plan.engine.num_ctx, base.RUN_KEEP_ALIVE)
    entry = next((m for m in client.ps() if plan.model in (m.get("name"), m.get("model"))), {})
    meta.update(size=entry.get("size"), size_vram=entry.get("size_vram"))
    # More slots need more graphics memory; a spill to the CPU would time the CPU.
    if not entry or entry.get("size") != entry.get("size_vram"):
        raise SpeedAborted(
            f"{plan.model} does not fit fully on the graphics card. Close apps that use the card, or set "
            f"{server_settings.NAME} to 2, restart Ollama and test requests at once 1 and 2 only")
    slots = slot_reader()
    meta["loaded_slots"] = slots
    top = max(c.slots for c in plan.settings)
    # The load's own slot count beats the configured value: with fewer, the extra requests only wait.
    if top > 1 and slots is not None and slots < top:
        raise SpeedAborted(
            f"Ollama loaded the model with {slots} slot(s), so {top} requests at once would only wait in line. "
            f"Quit Ollama from the tray and start it again; if it still loads with {slots}, "
            "test requests at once 1 only")


def execute(plan: Plan, client, out: Path, meta: dict, sampler_factory, *, memory_query=None, wait_s: float = 0.0,
            slot_reader: Callable[[], "int | None"] = server_settings.loaded_slots, clock=time.monotonic,
            sleep=time.sleep, log=print, on_progress: Callable[[int, int], None] | None = None) -> None:
    """Load once, check the fit and the slot count, warm up, time every setting, unload.

    Raises ``SpeedAborted`` with the fix in its message.
    """
    from bench.ollama_client import OllamaError, OllamaTimeout, OllamaUnavailable  # noqa: PLC0415
    from bench.runner import elapsed_text  # noqa: PLC0415

    out = Path(out)
    # A second test in one folder would mix two sets of timings.
    if (out / META).exists() or (out / ANSWERS).exists():
        raise SpeedAborted(f"{out} already holds a run; use a new --out")
    pulled = {m.get("name"): m for m in client.models()}
    if plan.model not in pulled:
        raise ModelNotPulled(plan.model,
                             f"{plan.model} is not downloaded (the test never downloads); get it in This PC > Models")
    # Another client's model means the card is in use (a translation run, for one): wait, never unload it.
    probes = [admission.other_models_probe(client.ps)]
    if memory_query is not None:
        need = admission.need_mib_from_size(pulled[plan.model].get("size"))
        probes.append(admission.free_vram_probe(memory_query, need))
    try:
        admission.wait_until_clear(probes, wait_s, clock=clock, sleep=sleep, log=log)
    except admission.AdmissionTimeout as exc:
        raise SpeedAborted(f"{exc}; run it again when the graphics card is free") from exc
    meta = {**meta, "schema": SCHEMA, "model": plan.model, "digest": pulled[plan.model].get("digest"),
            "locale": plan.locale, "strings": len(plan.rows), "repeats": plan.repeats,
            "num_ctx": plan.engine.num_ctx, "settings": [c.name for c in plan.settings]}
    sampler = sampler_factory()
    sampler.start()
    try:
        _load_checked(plan, client, meta, slot_reader)
        _write_meta(out, meta)
        backend = SpeedBackend(client, plan.engine.think_off)
        log("[speed] warming up (not timed)")
        # The first requests after a load are far slower; they must not count against the first setting.
        largest = max(c.batch for c in plan.settings)
        warm = Plan(plan.rows[:largest], plan.locale, plan.settings, 1, plan.engine, plan.model)
        for batch in sorted({c.batch for c in plan.settings}):
            run_pass(warm, Setting(1, batch), backend, clock)
        total = len(plan.rows) * len(plan.settings) * plan.repeats
        done, stalled, began = 0, 0, clock()

        def tick(n: int) -> None:
            """Count finished texts: X of N, percent, time elapsed."""
            nonlocal done
            done += n
            log(f"[speed] {done} of {total} texts ({100 * done // max(1, total)}%), "
                f"elapsed {elapsed_text(clock() - began)}")
            if on_progress is not None:
                on_progress(done, total)

        baseline: dict = {}
        for repeat in range(plan.repeats):
            for setting in plan.settings:
                log(f"[speed] requests at once {setting.slots}, texts per request {setting.batch}, "
                    f"pass {repeat + 1} of {plan.repeats}")
                before = backend.calls
                results, elapsed = run_pass(plan, setting, backend, clock, tick)
                if repeat == 0 and setting == BASELINE:
                    baseline = {row["id"]: r.value for row, r in zip(plan.rows, results)}
                record, answers = summarize_pass(plan, setting, repeat, results, elapsed,
                                                 backend.calls - before, baseline)
                _append(out / GROUPS, [record])
                # One pass is judged; later passes repeat it for the timing only.
                if repeat == 0:
                    _append(out / ANSWERS, answers)
                stalled = stalled + 1 if record["transient"] else 0
                if stalled >= MAX_TRANSIENT_PASSES:
                    raise SpeedAborted("Ollama failed to answer in two settings in a row; check that it is running")
    except (OllamaError, OllamaTimeout, OllamaUnavailable) as exc:
        raise SpeedAborted(str(exc)) from exc
    finally:
        meta["gpu"] = sampler.stop()
        try:
            client.unload(plan.model)
        except Exception as exc:  # noqa: BLE001 - must not hide the error that ended the test
            log(f"[speed] unload not confirmed ({exc})")
        # Only a test that got past the load has a folder worth reading.
        if (out / META).is_file():
            _write_meta(out, meta)


def _jsonl(path: Path) -> list[dict]:
    """Lines of a JSONL file, or [] when it does not exist."""
    if not path.is_file():
        return []
    # Split on newline only: translations may hold other Unicode line breaks.
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line.strip()]


def _row(name: str, records: list[dict], marks: list[str]) -> dict:
    """One setting's figures: the median speed of its passes, the quality of the first."""
    first = records[0]
    rates = [r["strings_per_min"] for r in records if r.get("strings_per_min")]
    return {"setting": name, "slots": first["slots"], "batch": first["batch"], "passes": len(records),
            "strings": first["strings"], "strings_per_min": statistics.median(rates) if rates else None,
            "calls": first["calls"], "batched": first["batched"], "parked": first["parked"],
            "transient": sum(r["transient"] for r in records), "hard": first["hard"],
            "changed": first["changed"], "compared": first["compared"],
            "judged": len(marks), "wrong": marks.count("W") if marks else None}


def best(rows: list[dict]) -> str | None:
    """Fastest setting that loses no quality against the baseline, or None without a baseline.

    No quality lost: no more failed texts, and no more wrong meanings once
    both are judged. A setting with unanswered texts is never best.
    """
    ref = next((r for r in rows if r["setting"] == BASELINE.name), None)
    if ref is None:
        return None

    def failed(r: dict) -> int:
        """Texts that would not be written, or would be written broken."""
        return r["parked"] + r["hard"]

    good = [r for r in rows if r["strings_per_min"] and not r["transient"] and failed(r) <= failed(ref)
            and (r["wrong"] is None or ref["wrong"] is None or r["wrong"] <= ref["wrong"])]
    return max(good, key=lambda r: r["strings_per_min"])["setting"] if good else None


def summary(folder: Path, verdicts: dict | None = None) -> dict:
    """The ``bench-speed.v1`` document of a test folder; a figure with no data is null, never 0."""
    folder = Path(folder)
    meta = json.loads((folder / META).read_text(encoding="utf-8"))
    passes: dict[str, list[dict]] = {}
    for record in _jsonl(folder / GROUPS):
        passes.setdefault(record["setting"], []).append(record)
    judged: dict[str, list[str]] = {}
    for (_cand, mode, _out, _loc, _row_id), verdict in (verdicts or {}).items():
        judged.setdefault(mode, []).append(verdict)
    # A stopped test leaves later settings without a pass: they are not listed.
    rows = [_row(n, passes[n], judged.get(n, [])) for n in meta.get("settings", []) if passes.get(n)]
    ref = next((r["strings_per_min"] for r in rows if r["setting"] == BASELINE.name), None)
    for r in rows:
        r["speedup"] = r["strings_per_min"] / ref if r["strings_per_min"] and ref else None
    complete = len(rows) == len(meta.get("settings", [])) and all(r["passes"] == meta.get("repeats") for r in rows)
    return {"schema": SCHEMA, "model": meta.get("model"), "locale": meta.get("locale"),
            "strings": meta.get("strings"), "repeats": meta.get("repeats"), "started": meta.get("started"),
            "loaded_slots": meta.get("loaded_slots"), "complete": complete, "rows": rows, "best": best(rows),
            "report": str((folder / REPORT_MD).resolve()) if (folder / REPORT_MD).is_file() else None}


def render(doc: dict) -> str:
    """The Markdown report."""
    lines = ["# Speed settings test", "",
             f"- model {doc['model']}, language {doc['locale']}, {doc['strings']} texts, {doc['repeats']} pass(es)",
             f"- started {doc['started']}, slots Ollama loaded: {doc['loaded_slots'] or 'not confirmed'}"]
    if not doc["complete"]:
        lines.append("- The test stopped early: some settings or passes have no result.")
    lines += ["", "| Requests at once | Texts per request | Texts per minute | Against 1 and 1 | Requests | "
                  "Answered in a batch | Parked | Broken | Text differs from 1 and 1 | Unanswered | Wrong meaning |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in doc["rows"]:
        rate = f"{r['strings_per_min']:.0f}" if r["strings_per_min"] else "n/a"
        speedup = f"{r['speedup']:.2f}x" if r["speedup"] else "n/a"
        wrong = f"{r['wrong']} of {r['judged']}" if r["wrong"] is not None else "not judged"
        lines.append(f"| {r['slots']} | {r['batch']} | {rate} | {speedup} | {r['calls']} | {r['batched']} | "
                     f"{r['parked']} | {r['hard']} | {r['changed']} of {r['compared']} | {r['transient']} | {wrong} |")
    lines += ["", f"Fastest without more failed texts or wrong meanings: {doc['best'] or 'not decided'}.",
              "Requests at once above 1 is not used by translation runs yet: the runner sends one at a time."]
    return "\n".join(lines) + "\n"


def write_report(folder: Path, judgments: Path | None = None) -> tuple[dict, Path]:
    """Write speed_report.md into *folder*, with blind verdicts when given; returns (document, file)."""
    verdicts = report.load_judgments(Path(judgments)) if judgments else None
    doc = summary(folder, verdicts)
    target = Path(folder) / REPORT_MD
    target.write_text(render(doc), encoding="utf-8")
    return {**doc, "report": str(target.resolve())}, target
