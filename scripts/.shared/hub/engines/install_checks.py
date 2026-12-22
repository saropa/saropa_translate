"""The checks a model install runs by itself, and where their results are kept.

Why: two open reports (``bugs/engine_ollama_vram_check_ignores_resident_and_offload.md`` and the
llama.cpp 8 GB checks) listed measurements that only a real load of the model can produce. The owner
ruled that the tool runs them itself as part of the install, so nobody runs them by hand. Starting a
download is the go-ahead for them; the callers hold the owner go-ahead (``hub.engines.gate``) through
the backends they pass in, and this module never builds a client or a server of its own.

What runs (``run_ollama``), each step reported as done of total with the time spent:

1. **Fit**: does the model fit the card now, counting what other resident models hold (they are
   unloaded to make room) and what this model already holds. Reads only.
2. **Load**: loads the model and records its measured size (``LoadedSizes``) and the load time.
3. **Speed**: three short answers; the last one's generation rate is the figure.
4. **Split**: how much of the loaded model sits on the card and how much on the CPU.
5. **CPU use**: the owner's gate for ``offload_models``: a model may skip the pre-load memory check
   only after its speed partly on the CPU was measured and is usable (``MIN_TOKENS_PER_S``).

``run_llamacpp`` does the same for the llama.cpp model and adds the memory figures, the expert split
trial and the expert cache trials (the open items of the 8 GB checks file).

Results are one record per model in ``<hub root>/engines/install_checks.json`` (a damaged or
unwritable file means "no result yet": it never fails an install). Every sentence of a record is
worded here so the Engine screen only displays it; a record in attention or problem always carries
the fix (UI guide 7.11). Nothing here is allowed to fail the install: a check that cannot run says so
in its row.
"""
from __future__ import annotations

import csv
import json
import re
from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path

from hub.engines.base import ModelCall
from hub.engines.loaded_sizes import full_size
from hub.l10n import t
from hub.write.atomic import AtomicWriteError, atomic_write_bytes

ENGINES_DIR = "engines"
FILE = "install_checks.json"
SCHEMA = "install-checks.v1"
EVENT_SCHEMA = "engines-check.v1"

OK, ATTENTION, PROBLEM, NEUTRAL = "ok", "attention", "problem", "neutral"
# Worst first: a record takes the most severe state of its rows; neutral never outranks a real result.
_SEVERITY = {PROBLEM: 3, ATTENTION: 2, OK: 1, NEUTRAL: 0}

# The owner's guide (FIRST_REAL_MODEL_RUNS section B): under about 5 tokens a second, a 200-text review
# takes too long to be worth it. The one place this figure lives.
MIN_TOKENS_PER_S = 5.0
# Three answers like the guide's three runs: the first pays for warming up, the last is the figure.
SPEED_RUNS = 3
SPEED_PROMPT = "Translate into German: Your changes were saved."
# Short, fixed English texts for the llama.cpp speed figure (texts a minute); no project is read.
SAMPLE_TEXTS = (
    "Your changes were saved.", "Delete this contact?", "No results found.", "Sign in to continue.",
    "The file could not be opened.", "Settings", "{count} items selected", "Try again later.",
)
# The 8 GB checks file: more than 1 GB of card memory left free after loading means the split can move.
FREE_AFTER_LOAD_TRIGGER = 1024 ** 3
# Layers the trial moves back onto the card (the checks file lowers the value by 4).
SPLIT_TRIAL_STEP = 4
# The two expert cache sizes the checks file measures.
MOE_CACHE_TRIALS = (1024, 2048)
# More than this much shared graphics memory in use by the server means the driver spilled card memory into RAM.
SHARED_GPU_LIMIT = 256 * 1024 ** 2
GIB = 1024 ** 3


# ---- the store -----------------------------------------------------------------------------------------


def _positive(value: object) -> bool:
    """A number above zero (bool is not one)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


class CheckStore:
    """Results and offload speed measurements kept under one hub folder; read from disk on every call."""

    def __init__(self, root: Path | str) -> None:
        """Nothing is read or created until asked."""
        self.path = Path(root) / ENGINES_DIR / FILE

    def _read(self) -> dict:
        """The whole document; empty tables when there is no usable file."""
        empty = {"records": {}, "offload": {}}
        try:
            doc = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return empty
        if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
            return empty
        for key in empty:
            if not isinstance(doc.get(key), dict):
                doc[key] = {}
        return doc

    def _write(self, doc: dict) -> None:
        """Save the document; a folder that cannot be written leaves "no result yet" in force."""
        doc["schema"] = SCHEMA
        data = json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(self.path, data.encode("utf-8"))
        except (OSError, AtomicWriteError):
            pass

    def records(self) -> dict[str, dict]:
        """Every kept result, by lower-cased model id."""
        return dict(self._read()["records"])

    def save_record(self, model: str, record: dict) -> None:
        """Keep *record* as the model's newest result."""
        doc = self._read()
        doc["records"][model.lower()] = record
        self._write(doc)

    def save_offload(self, model: str, digest: str | None, tokens_per_s: float | None, gpu_percent: int | None,
                     measured_at: str) -> None:
        """Keep the speed of *model* partly on the CPU, for the build with *digest*."""
        doc = self._read()
        usable = bool(tokens_per_s is not None and tokens_per_s >= MIN_TOKENS_PER_S)
        doc["offload"][model.lower()] = {"digest": digest, "tokens_per_s": tokens_per_s, "gpu_percent": gpu_percent,
                                         "usable": usable, "measured_at": measured_at}
        self._write(doc)

    def offload_usable(self, model: str, digest: str | None) -> bool:
        """True when this build's speed partly on the CPU was measured and is at least ``MIN_TOKENS_PER_S``."""
        row = self._read()["offload"].get(model.lower())
        # A model pulled again is another build: the earlier measurement says nothing about it.
        if not isinstance(row, dict) or not digest or row.get("digest") != digest:
            return False
        return bool(row.get("usable"))


# ---- wording helpers -----------------------------------------------------------------------------------


def gb_text(n: int | float | None) -> str:
    """Bytes as ``6.6 GB`` (decimal figures are what the rest of the screen shows)."""
    return f"{(n or 0) / GIB:.1f} GB"


def clock_text(when: datetime) -> str:
    """12-hour clock time, no leading zero (``2:03 PM``)."""
    return when.strftime("%I:%M %p").lstrip("0")


def elapsed_text(seconds: float) -> str:
    """``45 s`` or ``1 min 20 s``."""
    whole = max(0, int(round(seconds)))
    if whole < 60:
        return t("engines.checks.elapsed_s", seconds=whole)
    return t("engines.checks.elapsed_ms", minutes=whole // 60, seconds=whole % 60)


def row(check_id: str, state: str, label_key: str, value: str, detail: str | None = None, fix: str | None = None,
        **label_params) -> dict:
    """One check row. An attention or problem row without a fix is turned neutral (UI guide 7.11)."""
    # No warning without its fix: a state that needs a person must say what to do, else it is plain information.
    if state in (ATTENTION, PROBLEM) and not fix:
        state = NEUTRAL
    return {"id": check_id, "state": state, "label": t(label_key, **label_params), "value": value,
            "detail": detail, "fix": fix}


def worst(rows: list[dict]) -> str:
    """The most severe state among *rows* (neutral when none has a result)."""
    return max((r["state"] for r in rows), key=_SEVERITY.__getitem__, default=NEUTRAL)


def tokens_per_s(reply) -> float | None:
    """Generation speed of one reply: output tokens over generation time; None when the engine did not say."""
    timings = getattr(reply, "timings", None) or {}
    tokens, ms = int(timings.get("output_tokens") or 0), int(timings.get("eval_ms") or 0)
    if tokens <= 0 or ms <= 0:
        return None
    return round(tokens * 1000 / ms, 1)


# ---- progress ------------------------------------------------------------------------------------------


class Steps:
    """Done of total with the time spent, sent to *emit* as one event per step (percent is whole)."""

    def __init__(self, total: int, emit: Callable[[dict], None], now: Callable[[], datetime]) -> None:
        """*total* counts every step the run can make, so the bar never runs backwards."""
        self.total, self.done = total, 0
        self._emit, self._now = emit, now
        self.started = now()

    def elapsed(self) -> float:
        """Seconds since the run began."""
        return max(0.0, (self._now() - self.started).total_seconds())

    def begin(self, model: str, step_key: str) -> None:
        """Announce the step about to run (the bar shows what is being done and how far along)."""
        self._emit({"schema": EVENT_SCHEMA, "event": "step", "tag": model, "step": t(step_key), "done": self.done,
                    "total": self.total, "percent": int(self.done * 100 / self.total),
                    "elapsed_s": self.elapsed(), "elapsed_text": elapsed_text(self.elapsed()),
                    "started_text": clock_text(self.started)})

    def finish(self, model: str, step_key: str, count: int = 1) -> None:
        """Count *count* finished steps and announce it."""
        self.done = min(self.total, self.done + count)
        self._emit({"schema": EVENT_SCHEMA, "event": "progress", "tag": model, "step": t(step_key), "done": self.done,
                    "total": self.total, "percent": int(self.done * 100 / self.total),
                    "elapsed_s": self.elapsed(), "elapsed_text": elapsed_text(self.elapsed()),
                    "started_text": clock_text(self.started)})


def _record(model: str, engine: str, name: str, rows: list[dict], steps: Steps, ran_at: datetime, log: str | None,
            headline: str, waiting: list[str]) -> dict:
    """The result record the Engine screen shows (shape: see the module doc and ``docs/CLI_REFERENCE.md``)."""
    state = worst(rows)
    fixes = [r["fix"] for r in rows if r["state"] in (ATTENTION, PROBLEM) and r["fix"]]
    return {"schema": SCHEMA, "tag": model, "engine": engine, "name": name, "state": state, "headline": headline,
            # The first fix is the next step; a clean record says plainly that nothing is left to do.
            "next": fixes[0] if fixes else t("engines.checks.no_action"),
            "ran_at": ran_at.isoformat(timespec="seconds"), "ran_text": clock_text(ran_at),
            "elapsed_s": round(steps.elapsed(), 1), "elapsed_text": elapsed_text(steps.elapsed()),
            "log": log, "checks": rows, "waiting": waiting}


# ---- the Ollama model's checks -------------------------------------------------------------------------


def memory_fit(model: str, size: int, measured: int | None, loaded: list[dict], readings: list,
               headroom: int) -> dict:
    """The memory-fit rule, for the check only: what the model needs against what a load can use.

    Counts the memory other resident models hold (a load frees it, ``reclaimable_vram``) and treats
    a model already fully on the card as fitting. The same rule the load gate uses
    (``ollama.vram_refusal``), so the check and the gate cannot disagree.
    Returns ``{"fits", "need", "available", "reclaim", "resident", "unreadable"}``.
    """
    from hub.engines import ollama  # noqa: PLC0415 - deferred: ollama imports loaded_sizes, which reaches this module

    reclaim = ollama.reclaimable_vram(loaded, model)
    need = (measured or size) + headroom
    resident = [str(e.get("name") or e.get("model")) for e in loaded
                if model not in (e.get("name"), e.get("model")) and (e.get("size_vram") or 0) > 0]
    if ollama.fully_resident(loaded, model):
        return {"fits": True, "need": need, "available": None, "reclaim": 0, "resident": resident, "unreadable": False,
                "already": True}
    refused = ollama.vram_refusal(model, size, readings, measured, reclaim)
    known = [r for r in ollama.with_reclaim(readings, reclaim) if r.ok]
    available = max((r.free for r in known), default=None)
    return {"fits": refused is None, "need": need, "available": available, "reclaim": reclaim, "resident": resident,
            "unreadable": refused is not None and not known, "already": False}


def run_ollama(model: str, *, name: str, backend, client, resources, store: CheckStore, num_ctx: int,
               keep_alive: str, offload_ok: tuple[str, ...], sizes=None, headroom: int,
               emit: Callable[[dict], None], now: Callable[[], datetime], log: Callable[[str], None] | None = None,
               log_path: str | None = None) -> dict:
    """Run the five checks on one installed Ollama model; returns (and stores) its record. Never raises.

    *backend* is an ``OllamaBackend`` built with ``measuring=True`` (it loads the model even when it does
    not fit, since loading is the measurement), *client* the same go-ahead-holding client, *resources*
    the live readers. A failed step ends the run early and says so in its row; the remaining steps are
    counted done so the bar still ends at 100%.
    """
    say = log or (lambda _line: None)
    steps = Steps(5, emit, now)
    rows: list[dict] = []
    waiting: list[str] = []
    ran_at = now()
    split: dict = {}
    speed: float | None = None
    digest: str | None = None
    headline_key = "engines.checks.headline.unfinished"
    params = {"name": name}
    try:
        # 1. Fit: reads only, so it runs even when nothing else can.
        steps.begin(model, "engines.checks.step.fit")
        digest, size = _model_facts(client, model)
        if size is None:
            rows.append(row("fit", PROBLEM, "engines.checks.row.fit", t("engines.checks.fit.not_installed"),
                            fix=t("engines.checks.fix.download_first", name=name)))
            headline_key = "engines.checks.headline.not_installed"
            steps.finish(model, "engines.checks.step.fit", 5)
            return _finish(model, "ollama", name, rows, steps, ran_at, log_path, headline_key, params, waiting, store)
        measured = sizes.get(model, digest, num_ctx) if sizes is not None else None
        fit = memory_fit(model, size, measured, client.ps(), resources.free_vram(), headroom)
        rows.append(_fit_row(fit))
        say(f"fit: {fit}")
        steps.finish(model, "engines.checks.step.fit")

        # 2. Load: the measurement itself; unloaded again in the finally below.
        steps.begin(model, "engines.checks.step.load")
        began = now()
        try:
            backend.prepare(model, num_ctx, keep_alive)
        except Exception as exc:  # noqa: BLE001 - any load failure is a result of the check, never a crash of the install
            say(f"load failed: {exc}")
            rows.append(row("load", PROBLEM, "engines.checks.row.load", t("engines.checks.load.failed"),
                            detail=str(exc), fix=t("engines.checks.fix.load_failed")))
            headline_key = "engines.checks.headline.load_failed"
            steps.finish(model, "engines.checks.step.load", 4)
            return _finish(model, "ollama", name, rows, steps, ran_at, log_path, headline_key, params, waiting, store)
        load_s = (now() - began).total_seconds()
        rows.append(row("load", OK, "engines.checks.row.load", elapsed_text(load_s)))
        say(f"loaded in {load_s:.1f} s")
        steps.finish(model, "engines.checks.step.load")

        # 3. Speed: the guide's three runs; the last one's rate is the figure.
        steps.begin(model, "engines.checks.step.speed")
        speed = _measure_speed(backend, model, num_ctx, keep_alive, say)
        rows.append(row("speed", OK if speed is not None else NEUTRAL, "engines.checks.row.speed",
                        t("engines.checks.speed.value", rate=speed) if speed is not None
                        else t("engines.checks.speed.unknown")))
        steps.finish(model, "engines.checks.step.speed")

        # 4. Split: what the engine says the loaded model holds on the card.
        steps.begin(model, "engines.checks.step.split")
        split = _split_of(client, model)
        rows.append(_split_row(split))
        steps.finish(model, "engines.checks.step.split")

        # 5. CPU use: the gate. Only a partly-offloaded model has anything to gate.
        steps.begin(model, "engines.checks.step.offload")
        gate_row, headline_key = _gate_row(model, name, split, speed, offload_ok, store, digest, now, fit)
        rows.append(gate_row)
        steps.finish(model, "engines.checks.step.offload")
        return _finish(model, "ollama", name, rows, steps, ran_at, log_path, headline_key,
                       {**params, "rate": speed if speed is not None else 0}, waiting, store)
    except Exception as exc:  # noqa: BLE001 - the install already succeeded; a check that cannot run must not undo it
        say(f"checks stopped: {exc}")
        rows.append(row("stopped", PROBLEM, "engines.checks.row.stopped", t("engines.checks.stopped.value"),
                        detail=str(exc), fix=t("engines.checks.fix.try_again")))
        return _finish(model, "ollama", name, rows, steps, ran_at, log_path, "engines.checks.headline.stopped",
                       params, waiting, store)
    finally:
        # Plan 5.6: nothing stays in memory after the checks.
        try:
            backend.finish()
        except Exception as exc:  # noqa: BLE001 - the unload is best effort; the engine drops the model on its own timer
            # Quiet to the person (shutdown path) but recorded: a model left loaded holds graphics memory.
            from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

            crash.note("install_checks ollama backend.finish (model unload)", exc)


def _finish(model: str, engine: str, name: str, rows: list[dict], steps: Steps, ran_at: datetime, log: str | None,
            headline_key: str, params: Mapping, waiting: list[str], store: CheckStore) -> dict:
    """Close the run: build the record, keep it, and report 100%."""
    steps.done = steps.total
    record = _record(model, engine, name, rows, steps, ran_at, log, t(headline_key, **params), waiting)
    store.save_record(model, record)
    return record


def _model_facts(client, model: str) -> tuple[str | None, int | None]:
    """``(digest, file size)`` of the installed model from the engine's model list; ``(None, None)`` when not listed."""
    for entry in client.models():
        if model in (entry.get("name"), entry.get("model")):
            return entry.get("digest"), entry.get("size")
    return None, None


def _fit_row(fit: dict) -> dict:
    """The memory-fit row, with the resident models named when they were counted."""
    need = gb_text(fit["need"])
    if fit.get("already"):
        return row("fit", OK, "engines.checks.row.fit", t("engines.checks.fit.loaded_now", need=need))
    if fit["unreadable"]:
        return row("fit", ATTENTION, "engines.checks.row.fit", t("engines.checks.fit.unreadable"),
                   fix=t("engines.checks.fix.try_again"))
    detail = t("engines.checks.fit.resident", models=", ".join(fit["resident"]), size=gb_text(fit["reclaim"])) \
        if fit["resident"] and fit["reclaim"] else None
    if fit["fits"]:
        return row("fit", OK, "engines.checks.row.fit",
                   t("engines.checks.fit.fits", need=need, available=gb_text(fit["available"])), detail=detail)
    # Not fitting is a fact, not yet a warning: the speed partly on the CPU decides (the last row).
    return row("fit", NEUTRAL, "engines.checks.row.fit",
               t("engines.checks.fit.short", need=need, available=gb_text(fit["available"])), detail=detail)


def _measure_speed(backend, model: str, num_ctx: int, keep_alive: str, say) -> float | None:
    """Three short answers; the last one's generation rate (tokens a second), None when it is not reported."""
    rate = None
    for number in range(SPEED_RUNS):
        call = ModelCall(model=model, messages=({"role": "user", "content": SPEED_PROMPT},),
                         options={"num_ctx": num_ctx, "temperature": 0.0, "seed": 1, "num_predict": 64},
                         structured=False, keep_alive=keep_alive)
        reply = backend.complete(call)
        rate = tokens_per_s(reply)
        say(f"speed run {number + 1}: {rate}")
    return rate


def _split_of(client, model: str) -> dict:
    """``{"size", "vram", "gpu_percent", "full"}`` from the engine's loaded-model list; empty when not listed."""
    for entry in client.ps():
        if model in (entry.get("name"), entry.get("model")):
            size, vram = entry.get("size"), entry.get("size_vram")
            if not _positive(size):
                return {}
            vram = vram if isinstance(vram, int) else 0
            return {"size": size, "vram": vram, "gpu_percent": int(vram * 100 / size), "full": full_size(entry) is not None}
    return {}


def _split_row(split: dict) -> dict:
    """The row saying how much of the model sits on the card."""
    if not split:
        return row("split", NEUTRAL, "engines.checks.row.split", t("engines.checks.split.unknown"))
    if split["full"]:
        return row("split", OK, "engines.checks.row.split", t("engines.checks.split.full"))
    return row("split", NEUTRAL, "engines.checks.row.split",
               t("engines.checks.split.partly", gpu=split["gpu_percent"], cpu=100 - split["gpu_percent"]))


def _gate_row(model: str, name: str, split: dict, speed: float | None, offload_ok: tuple[str, ...],
              store: CheckStore, digest: str | None, now, fit: dict) -> tuple[dict, str]:
    """The CPU-use row and the record's headline key: the owner's gate for ``offload_models``."""
    rate = speed if speed is not None else 0
    if split.get("full") or (not split and fit["fits"]):
        return (row("offload", OK, "engines.checks.row.offload", t("engines.checks.offload.not_needed")),
                "engines.checks.headline.fits")
    # Partly on the CPU: keep the speed, which is what opens the gate for this build.
    store.save_offload(model, digest, speed, split.get("gpu_percent"), now().isoformat(timespec="seconds"))
    allowed = model in offload_ok
    if speed is None:
        return (row("offload", NEUTRAL, "engines.checks.row.offload", t("engines.checks.offload.unmeasured")),
                "engines.checks.headline.partly_unmeasured")
    if speed < MIN_TOKENS_PER_S:
        # A model too slow partly on the CPU stays refused before load; the fix is a smaller one.
        return (row("offload", ATTENTION, "engines.checks.row.offload",
                    t("engines.checks.offload.slow", rate=speed, minimum=MIN_TOKENS_PER_S),
                    fix=t("engines.checks.fix.too_slow", name=name)), "engines.checks.headline.partly_slow")
    if allowed:
        return (row("offload", OK, "engines.checks.row.offload", t("engines.checks.offload.allowed", rate=rate)),
                "engines.checks.headline.partly_allowed")
    # Usable but not allowed yet: information with the one way to allow it, never a warning.
    return (row("offload", NEUTRAL, "engines.checks.row.offload", t("engines.checks.offload.usable", rate=rate),
                detail=t("engines.checks.offload.how_to_allow")), "engines.checks.headline.partly_usable")


# ---- the llama.cpp model's checks ----------------------------------------------------------------------

_PID_COLUMN = "pid_{pid}_"


def parse_shared_usage(csv_text: str, pid: int) -> int | None:
    """Bytes of shared graphics memory the process *pid* holds, from ``typeperf`` CSV; None when unreadable."""
    lines = [ln for ln in csv_text.splitlines() if ln.strip()]
    if len(lines) < 2:
        return None
    try:
        head = next(csv.reader([lines[0]]))
        vals = next(csv.reader([lines[1]]))
    except (StopIteration, ValueError):
        return None
    total, found = 0, False
    for column, value in zip(head, vals):
        if _PID_COLUMN.format(pid=pid) in column:
            try:
                total += int(float(value))
                found = True
            except ValueError:
                continue
    return total if found else None


def read_shared_gpu(pid: int | None) -> int | None:
    """Shared graphics memory held by *pid* (Windows performance counter); None when it cannot be read here."""
    import subprocess  # noqa: PLC0415 - tests pass their own reader; the real one touches this PC
    import sys  # noqa: PLC0415

    if pid is None or sys.platform != "win32":
        return None
    try:
        done = subprocess.run(["typeperf", r"\GPU Process Memory(*)\Shared Usage", "-sc", "1"], capture_output=True,
                              text=True, timeout=20, check=False)
        out = done.stdout
    except (OSError, subprocess.SubprocessError) as exc:
        # Recorded (was silent): an unreadable counter reads as "unknown", and this says why.
        from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

        crash.note("install_checks typeperf shared GPU memory", exc)
        return None
    # A non-zero exit (counter missing, access denied) was ignored; it is now left in errors.log.
    from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

    crash.note_exit("install_checks typeperf shared GPU memory", done)
    return parse_shared_usage(out, pid)


def _first_reading(readings: list):
    """The first readable card reading (the one the server loads onto), or None."""
    return next((r for r in readings if r.ok), None)


def _texts_per_minute(backend, model: str, num_ctx: int, now, say) -> tuple[float | None, float | None]:
    """``(texts a minute, tokens a second)`` over ``SAMPLE_TEXTS`` through the running server."""
    began, rate = now(), None
    for text in SAMPLE_TEXTS:
        call = ModelCall(model=model, messages=({"role": "user", "content": f"Translate into German: {text}"},),
                         options={"num_ctx": num_ctx, "temperature": 0.0, "seed": 1, "num_predict": 64},
                         structured=False, keep_alive="0")
        rate = tokens_per_s(backend.complete(call)) or rate
    seconds = (now() - began).total_seconds()
    per_minute = round(len(SAMPLE_TEXTS) * 60 / seconds, 1) if seconds > 0 else None
    say(f"speed: {per_minute} texts a minute, {rate} tokens a second")
    return per_minute, rate


def run_llamacpp(model: str, *, name: str, make_backend: Callable[[], object], resources, store: CheckStore,
                 num_ctx: int, emit: Callable[[dict], None], now: Callable[[], datetime],
                 shared_gpu: Callable[[int | None], int | None] = read_shared_gpu,
                 log: Callable[[str], None] | None = None, log_path: str | None = None) -> dict:
    """The llama.cpp model's checks (the open items of the 8 GB checks file); returns (and stores) its record.

    Six steps: fit, start and memory, speed, a split trial, and the two expert cache trials. *make_backend*
    builds one ``LlamaCppBackend`` (the caller's go-ahead is inside it). Never raises; a trial that does
    not start is reported in its row and the run goes on with the next one.
    """
    say = log or (lambda _line: None)
    steps = Steps(6, emit, now)
    rows: list[dict] = []
    waiting: list[str] = []
    ran_at = now()
    params = {"name": name}
    backend = None
    try:
        backend = make_backend()
        # 1. Fit: every check a load makes, nothing started.
        steps.begin(model, "engines.checks.step.fit")
        try:
            backend.check_fits(model)
        except Exception as exc:  # noqa: BLE001 - every refusal kind is a result row with its own fix
            say(f"fit refused: {exc}")
            rows.append(row("fit", PROBLEM, "engines.checks.row.fit", t("engines.checks.fit.refused"), detail=str(exc),
                            fix=_refusal_fix(exc, name)))
            steps.finish(model, "engines.checks.step.fit", 6)
            return _finish(model, "llamacpp", name, rows, steps, ran_at, log_path,
                           "engines.checks.headline.load_failed", params, waiting, store)
        rows.append(row("fit", OK, "engines.checks.row.fit", t("engines.checks.fit.llama_ok")))
        steps.finish(model, "engines.checks.step.fit")

        # 2. Start and memory: the figures the checks file asks for by hand.
        steps.begin(model, "engines.checks.step.start")
        ram_before = resources.free_ram()
        began = now()
        try:
            backend.prepare(model, num_ctx, "0")
        except Exception as exc:  # noqa: BLE001 - a start refusal is the result
            say(f"start failed: {exc}")
            rows.append(row("load", PROBLEM, "engines.checks.row.load", t("engines.checks.load.failed"), detail=str(exc),
                            fix=t("engines.checks.fix.load_failed")))
            steps.finish(model, "engines.checks.step.start", 5)
            return _finish(model, "llamacpp", name, rows, steps, ran_at, log_path,
                           "engines.checks.headline.load_failed", params, waiting, store)
        load_s = (now() - began).total_seconds()
        rows.append(row("load", OK, "engines.checks.row.load", elapsed_text(load_s)))
        started = getattr(backend, "started", None)
        n_cpu_moe = started.split.n_cpu_moe if started is not None else None
        pid = getattr(getattr(getattr(backend, "server", None), "process", None), "pid", None)
        rows.extend(_memory_rows(resources, ram_before, shared_gpu(pid), n_cpu_moe, started))
        steps.finish(model, "engines.checks.step.start")

        # 3. Speed through the running server.
        steps.begin(model, "engines.checks.step.speed")
        base_rate, base_tps = _texts_per_minute(backend, model, num_ctx, now, say)
        rows.append(row("speed", OK if base_rate else NEUTRAL, "engines.checks.row.speed_texts",
                        t("engines.checks.speed.texts", texts=base_rate, rate=base_tps or 0) if base_rate
                        else t("engines.checks.speed.unknown")))
        steps.finish(model, "engines.checks.step.speed")

        # 4-6. Trials: each restarts the server with one setting changed and measures the same texts.
        free_now = _first_reading(resources.free_vram())
        spare = free_now.free if free_now is not None else None
        rows.append(_trial_split(backend, model, num_ctx, now, say, steps, n_cpu_moe, spare, base_rate))
        for cache in MOE_CACHE_TRIALS:
            rows.append(_trial_cache(backend, model, num_ctx, now, say, steps, cache, base_rate))
        return _finish(model, "llamacpp", name, rows, steps, ran_at, log_path, "engines.checks.headline.llama_done",
                       {**params, "rate": base_rate or 0}, waiting, store)
    except Exception as exc:  # noqa: BLE001 - the install already succeeded; a check that cannot run must not undo it
        say(f"checks stopped: {exc}")
        rows.append(row("stopped", PROBLEM, "engines.checks.row.stopped", t("engines.checks.stopped.value"),
                        detail=str(exc), fix=t("engines.checks.fix.try_again")))
        return _finish(model, "llamacpp", name, rows, steps, ran_at, log_path, "engines.checks.headline.stopped",
                       params, waiting, store)
    finally:
        if backend is not None:
            try:
                backend.finish()
            except Exception as exc:  # noqa: BLE001 - best effort; the program is ended with this process
                # Quiet to the person (shutdown path) but recorded: a program left running holds memory.
                from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

                crash.note("install_checks llamacpp backend.finish (server stop)", exc)


def _refusal_fix(exc: Exception, name: str) -> str:
    """The fix sentence for a load refusal, chosen by the refusal's kind (by class name, the module is optional)."""
    kind = type(exc).__name__
    if kind == "ServerMissing":
        return t("engines.checks.fix.install_program")
    if kind == "NotDownloaded":
        return t("engines.checks.fix.download_first", name=name)
    if kind == "NotEnoughRam":
        return t("engines.checks.fix.free_memory")
    return t("engines.checks.fix.load_failed")


def _memory_rows(resources, ram_before, shared: int | None, n_cpu_moe: int | None, started) -> list[dict]:
    """Card memory, system memory, shared graphics memory and the split, read right after the server is ready."""
    rows: list[dict] = []
    card = _first_reading(resources.free_vram())
    if card is not None and card.total:
        rows.append(row("card", OK, "engines.checks.row.card",
                        t("engines.checks.card.value", used=gb_text(card.total - card.free), total=gb_text(card.total),
                          free=gb_text(card.free))))
    ram_after = resources.free_ram()
    if ram_before.ok and ram_after.ok:
        rows.append(row("ram", OK, "engines.checks.row.ram",
                        t("engines.checks.ram.value", used=gb_text(max(0, ram_before.free - ram_after.free)))))
    if shared is None:
        rows.append(row("shared", NEUTRAL, "engines.checks.row.shared", t("engines.checks.shared.unreadable")))
    elif shared > SHARED_GPU_LIMIT:
        # Card memory spilled into RAM: slow, and the driver setting is the fix.
        rows.append(row("shared", ATTENTION, "engines.checks.row.shared",
                        t("engines.checks.shared.spilled", size=gb_text(shared)), fix=t("engines.checks.fix.fallback")))
    else:
        rows.append(row("shared", OK, "engines.checks.row.shared", t("engines.checks.shared.none")))
    if n_cpu_moe is not None:
        rows.append(row("split_moe", NEUTRAL, "engines.checks.row.moe", t("engines.checks.moe.value", layers=n_cpu_moe)))
    return rows


def _restart(backend, model: str, num_ctx: int, **settings) -> None:
    """Stop the server and start it again with *settings* set on the backend (``n_cpu_moe``, ``moe_cache_mib``)."""
    backend.finish()
    for key, value in settings.items():
        setattr(backend, key, value)
    backend.prepare(model, num_ctx, "0")


def _trial_split(backend, model, num_ctx, now, say, steps: Steps, n_cpu_moe, spare, base_rate) -> dict:
    """The split trial: with over 1 GB of card memory left, run again with fewer expert layers in system memory."""
    steps.begin(model, "engines.checks.step.split_trial")
    try:
        if n_cpu_moe is None or spare is None or spare <= FREE_AFTER_LOAD_TRIGGER or n_cpu_moe <= SPLIT_TRIAL_STEP:
            return row("trial_split", OK, "engines.checks.row.trial_split",
                       t("engines.checks.trial_split.used_well", free=gb_text(spare or 0)))
        lower = n_cpu_moe - SPLIT_TRIAL_STEP
        try:
            _restart(backend, model, num_ctx, n_cpu_moe=lower)
        except Exception as exc:  # noqa: BLE001 - a start that fails at the lower value is the answer to the trial
            say(f"split trial {lower} did not start: {exc}")
            return row("trial_split", NEUTRAL, "engines.checks.row.trial_split",
                       t("engines.checks.trial_split.failed", layers=lower), detail=str(exc))
        rate, _tps = _texts_per_minute(backend, model, num_ctx, now, say)
        return row("trial_split", NEUTRAL, "engines.checks.row.trial_split",
                   t("engines.checks.trial_split.result", layers=lower, rate=rate or 0, base=base_rate or 0))
    finally:
        # The setting returns to "chosen by the hub" so a later run is not changed by the trial.
        backend.n_cpu_moe = None
        steps.finish(model, "engines.checks.step.split_trial")


def _trial_cache(backend, model, num_ctx, now, say, steps: Steps, cache: int, base_rate) -> dict:
    """One expert cache trial: restart with ``--moe-cache-mib`` set and measure the same texts."""
    steps.begin(model, "engines.checks.step.cache_trial")
    try:
        try:
            _restart(backend, model, num_ctx, moe_cache_mib=cache)
        except Exception as exc:  # noqa: BLE001 - a start refusal is the answer for that size
            say(f"cache trial {cache} did not start: {exc}")
            return row(f"trial_cache_{cache}", NEUTRAL, "engines.checks.row.trial_cache",
                       t("engines.checks.trial_cache.failed"), detail=str(exc), size=cache)
        rate, _tps = _texts_per_minute(backend, model, num_ctx, now, say)
        return row(f"trial_cache_{cache}", NEUTRAL, "engines.checks.row.trial_cache",
                   t("engines.checks.trial_cache.result", rate=rate or 0, base=base_rate or 0), size=cache)
    finally:
        # Off again (the setting's default) so a trial never stays in force.
        backend.moe_cache_mib = None
        steps.finish(model, "engines.checks.step.cache_trial")


def safe_name(tag: str) -> str:
    """A file-name-safe form of a model id, for the log's name."""
    return re.sub(r"[^A-Za-z0-9._-]+", "_", tag)
