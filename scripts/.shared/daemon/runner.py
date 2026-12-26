"""The child runner: the background helper runs a queued job's command line as a child process (Activity plan Step 3).

Every job kind but ``strings`` (the helper's own in-process worker) is a ``translate.py`` command a screen used to
start itself (``extension/src/screens/runService.ts``). In the one queue the helper starts it instead, one job at a
time across every kind, so a click never meets "a translation is running" again. This module:

* builds the child's environment per job (``job_env``, plan section 5.7). The helper process itself never carries
  the owner go-ahead; only the child of a job a person clicked, or queued from a terminal that had it set, gets
  ``SAROPA_TRANSLATE_OWNER_GO=run-it``, for that child alone;
* starts the child with ``SAROPA_PROGRESS=json`` and reads its progress lines (contract C-A,
  ``hub.cli._common.progress``) into the job's in-memory progress, never journaled per tick (plan 5.2);
* writes every line the child prints to the job's dated run log (``log_layout``), the one log format;
* pauses a translation through its pause file (``hub/cli/run.py --pause-file``: ``pause`` or ``after-language``);
  stops any other kind by ending its process tree (Windows ``taskkill /T``), which is how a running Compare Models
  or download is paused or canceled (it starts its current step again on resume, plan 5.5);
* turns the child's exit into the job's end state and its ``result`` (exit code, cause code, texts written, held
  and failed, the backup run for Undo This Run).

The consent checks inside the child stay where they are (``hub/engines/gate.py``, ``bench/gates.py``,
``i18n/target_paths.py``...): this module only decides which child gets the variable, as ``pageGate.ts``
``childEnvFor`` did for screen runs. Tests drive it with a fake process (``spawn`` and ``kill`` are injectable),
since hub tests block subprocesses; the real ``subprocess.Popen`` and ``taskkill`` are LOCAL-VERIFY on Windows.
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from . import queue as q
from . import schema
from . import status as st

# The owner go-ahead and the click signal (the same names and values as extension/src/pageGate.ts and
# i18n/target_paths.py; CONTRIBUTOR_RULES 1.2: only the owner's act sets the go-ahead, for one run).
OWNER_GO_ENV = "SAROPA_TRANSLATE_OWNER_GO"
OWNER_GO_VALUE = "run-it"
CLICK_ENV = "SAROPA_TRANSLATE_CLICK"
CLICK_VALUE = "confirmed"
# Variables never passed on from the helper's own environment (pageGate.ts DROPPED): a go-ahead, a click signal or a
# target left in the helper's environment must never reach a child it did not belong to.
DROPPED = frozenset({OWNER_GO_ENV, CLICK_ENV, "SAROPA_TRANSLATE_TARGET", "SAROPA_I18N_MACHINE_TRANSLATE"})
# Set by another VS Code extension in the editor's environment (pageGate.ts LEAKED_BY_ANOTHER_EXTENSION): removed
# for a job a person clicked, so the click is not refused as an agent session.
LEAKED_BY_ANOTHER_EXTENSION = "CLAUDE_AGENT_SDK_VERSION"
# The child runs its own command, never queues it again (daemon/cli_queue.py).
NO_QUEUE_ENV = "SAROPA_TRANSLATE_NO_QUEUE"
# Progress lines on (contract C-A).
PROGRESS_ENV = "SAROPA_PROGRESS"
# The helper job a child belongs to: a child that takes the GPU lock names it in the holder record, so a waiting
# tool can say which job it waits for.
JOB_ID_ENV = "SAROPA_JOB_ID"
PROGRESS_MODE = "json"
PROGRESS_PREFIX = "saropa-progress:"
CAUSE_PREFIX = "saropa-cause:"
# A model the run could not load, with why (the extension's progressLine.ts REFUSAL_PREFIX).
REFUSAL_PREFIX = "saropa-refusal:"
# Cause codes that report counts or notes, never why a run ended: the job's own cause is the last other one.
NOTE_CAUSES = frozenset({"run_tally", "duplicates_fixed", "placeholders_cleaned", "locales_registered",
                         "files_checked"})
# The cause line that carries one language's counts (hub/cli/run.py _report_tally).
TALLY_CODE = "run_tally"
# Causes that say a part wrote nothing (the extension's screens/wroteNothing.ts).
NOTHING_WRITTEN_CODES = frozenset({"all_held", "writes_refused"})
# Most cause, refusal and plain lines kept in a job's result (it is journaled once, at the end; plan 5.2).
MAX_CAUSES = 100
MAX_REFUSALS = 20
MAX_TAIL = 20
MAX_TAIL_CHARS = 300
# Most characters of the child's stdout kept to read its JSON document from (a run's --json result), and the largest
# document kept in the result: the screen that queued a preview or a trial reads its rows from it (Step 6).
MAX_OUT_CHARS = 4_000_000
MAX_JSON_CHARS = 512_000
# The flag Compare Models, the speed test and trials need beside the variable (bench/gates.py).
I_SAID_RUN_IT = "--i-said-run-it"
# Kinds whose child gets the go-ahead flag as well as the variable. Only commands whose parser declares the flag
# (bench_run, bench_speed) belong here. Fix: KIND_TRIAL was listed, but ``engines trial`` has no such option, so every
# trial job died with "unrecognized arguments: --i-said-run-it" (exit 2). A trial is still gated: the owner-go
# variable is set for its child by job_env, and the flag adds nothing the variable does not already enforce.
BENCH_KINDS = frozenset({schema.KIND_COMPARE, schema.KIND_SPEED_TEST})
# Go-aheads that set the variable for the child (plan 5.7): a click, or a terminal that had it set at submission.
# A schedule's job runs through GoAhead.owner_job (gate.py) and an agent's waits for Allow This Run.
GO_CONSENTS = frozenset({schema.CONSENT_CLICK, schema.CONSENT_TERMINAL})
# Kinds that stop cleanly at a pause file and continue on resume from what they wrote (hub/cli/run.py).
PAUSABLE_KINDS = frozenset({schema.KIND_TRANSLATE, schema.KIND_REDO})
# The pause file's words (hub/cli/run.py PAUSE_AFTER_LANGUAGE; anything else pauses at once).
PAUSE_NOW = "pause"
PAUSE_AFTER_LANGUAGE = "after-language"
# The queue reason that asks a running translation to pause after the language under way.
REASON_AFTER_LANGUAGE = q.REASON_AFTER_LANGUAGE
# How often the runner looks at the job's state while the child runs (seconds).
POLL_SECONDS = 0.5
# How long a child may take to stop after its pause file before its tree is ended (seconds).
PAUSE_GRACE_SECONDS = 600
# The cause code a paused translation reports on its way out (hub/causes.py).
CAUSE_PAUSED = "run_paused"
# Outcomes a progress line may name (contract C-A), counted into the result.
OUTCOMES = ("written", "held", "failed")
# The tool's command line, next to the shared folder.
SCRIPTS = Path(__file__).resolve().parents[2]


def job_env(job: Mapping, base: Mapping[str, str], job_id: str | None = None) -> dict[str, str]:
    """The environment of *job*'s child, built from the helper's *base* (plan 5.7); *base* is never changed.

    The go-ahead is added only for a job whose recorded go-ahead is a click or a terminal that had it, and only to
    this child's copy: the helper process never carries it.
    """
    consent = job.get("consent") if isinstance(job.get("consent"), Mapping) else None
    by = consent.get("by") if consent else None
    out: dict[str, str] = {}
    for name, value in base.items():
        # Compared in upper case: Windows names are case-insensitive and Python upper-cases them there.
        if name.upper() in DROPPED:
            continue
        # A click is the person's own act: the marker another extension leaks into the editor must not refuse it.
        if by == schema.CONSENT_CLICK and name.upper() == LEAKED_BY_ANOTHER_EXTENSION:
            continue
        out[name] = value
    out[PROGRESS_ENV] = PROGRESS_MODE
    if job_id:
        # Named for the GPU holder record (a bench child writes it); never the go-ahead or any secret.
        out[JOB_ID_ENV] = job_id
    # UTF-8 output, so a language name or an arrow never crashes a Windows console code page.
    out["PYTHONIOENCODING"] = "utf-8"
    # A "change" job runs no model, so its click never becomes a model go-ahead: the gate stays as closed as when the
    # screen ran the command itself.
    if by in GO_CONSENTS and schema.job_kind(job) != schema.KIND_CHANGE:
        out[OWNER_GO_ENV] = OWNER_GO_VALUE
    # Step 9: the child runs its command itself; without this a job-kind command would put itself in the line again.
    out[NO_QUEUE_ENV] = "1"
    # The click is the typed "yes" of a command that asks for one (pageGate.ts asksTypedYes, owner ruling O1).
    if by == schema.CONSENT_CLICK:
        out[CLICK_ENV] = CLICK_VALUE
    return out


def child_args(job: Mapping, pause_file: Path | None) -> list[str]:
    """The child's arguments: the job's command, its bench go-ahead flag and its pause file.

    A ``--i-said-run-it`` in the record is dropped and added back only for a bench kind whose go-ahead sets the
    variable, so a record can never carry the flag past its consent.
    """
    command = job.get("command") or {}
    args = [a for a in command.get("args") or [] if a != I_SAID_RUN_IT]
    consent = job.get("consent") if isinstance(job.get("consent"), Mapping) else None
    if schema.job_kind(job) in BENCH_KINDS and consent and consent.get("by") in GO_CONSENTS:
        args.append(I_SAID_RUN_IT)
    if pause_file is not None:
        args += ["--pause-file", str(pause_file)]
    return args


def parse_line(line: str) -> tuple[str, dict] | None:
    """A progress, cause or refusal line as (kind, record), or None for any other line."""
    text = line.strip()
    for kind, prefix in (("progress", PROGRESS_PREFIX), ("cause", CAUSE_PREFIX), ("refusal", REFUSAL_PREFIX)):
        if text.startswith(prefix):
            try:
                record = json.loads(text[len(prefix):])
            except ValueError:
                # A cut or garbled line is only text for the log; it never fails the job.
                return None
            return (kind, record) if isinstance(record, dict) else None
    return None


def _count(value: object) -> int | None:
    """A whole number of 0 or more, else None (a bad number must never reach a bar)."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _add_counts(into: dict, locale: str, counts: Mapping) -> None:
    """Add the written, held and failed numbers of *counts* to *locale*'s entry of *into*; a bad number adds 0."""
    entry = into.setdefault(locale, dict.fromkeys(OUTCOMES, 0))
    for name in OUTCOMES:
        entry[name] += _count(counts.get(name)) or 0


def merge_parts(earlier: Mapping, reading: "Reading") -> tuple[dict, list]:
    """The counts of every part of a job: (per-language counts, the texts still held or failed).

    Fix: each resumed part started from zero, so a finished job reported only its last part: the finish notice
    undercounted, or did not appear when that part had nothing left to do. *earlier* is the result of the parts before.
    """
    totals: dict = {}
    stored = earlier.get("languages")
    if not isinstance(stored, Mapping):
        # A job paused under an older helper kept only the three sums; they still count, under no language.
        stored = {"": earlier} if any(_count(earlier.get(name)) for name in OUTCOMES) else {}
    for locale, counts in stored.items():
        _add_counts(totals, locale, counts)
    unwritten = {(row[0], row[1]): row[2] for row in earlier.get("unwritten") or []}
    # A text held or failed before and done again in this part leaves its old count; only the new outcome stays.
    for text in reading.seen:
        name = unwritten.pop(text, None)
        if name is not None and totals.get(text[0], {}).get(name):
            totals[text[0]][name] -= 1
    # run_tally when the part sent it; a part that was ended by force has only its progress lines.
    for locale, counts in (reading.tallies or reading.by_language).items():
        _add_counts(totals, locale, counts)
    unwritten.update({text: name for text, name in reading.seen.items() if name != "written"})
    return totals, [[locale, key, name] for (locale, key), name in unwritten.items()]


@dataclass
class Reading:
    """What the child said so far: progress, tallies, the backup run and the cause it reported."""

    progress: dict = field(default_factory=dict)
    tally: dict = field(default_factory=lambda: dict.fromkeys(OUTCOMES, 0))
    words: int = 0
    run: str | None = None
    cause: dict | None = None
    # Activity plan Step 5: what a screen's run read from its child, kept for the screen that queued the job, so its
    # result card, the finish notice and Undo This Run read the same as when the screen ran it itself.
    causes: list = field(default_factory=list)
    refusals: list = field(default_factory=list)
    tail: list = field(default_factory=list)
    # The child's stdout, when it is read apart from stderr: the --json document a screen reads (Step 6).
    out: list = field(default_factory=list)
    out_chars: int = 0
    # What became of each text of this part, (language, text ID) -> outcome, so a later part that does a held or
    # failed text again does not count it twice.
    seen: dict = field(default_factory=dict)
    # Counts per language from the progress lines, and from the run_tally lines, which are the final word (a write can
    # still refuse a text after its progress line). Kept apart from ``causes``, whose length is capped.
    by_language: dict = field(default_factory=dict)
    tallies: dict = field(default_factory=dict)

    def take(self, kind: str, record: Mapping) -> None:
        """Fold one parsed line into the reading."""
        if kind == "refusal":
            if len(self.refusals) < MAX_REFUSALS:
                self.refusals.append(dict(record))
            return
        if kind == "cause":
            if record.get("code") == TALLY_CODE and isinstance(record.get("locale"), str):
                _add_counts(self.tallies, record["locale"], record)
            if len(self.causes) < MAX_CAUSES:
                self.causes.append(dict(record))
            # The last cause wins: a child reports the one that ended it last. A count or a note (run_tally) is
            # never why a run ended, so it does not replace the cause.
            if record.get("code") not in NOTE_CAUSES:
                self.cause = dict(record)
            return
        done, total = _count(record.get("done")), _count(record.get("total"))
        item = record.get("item")
        label = record.get("label")
        self.progress = {"done": done if done is not None else self.progress.get("done", 0),
                         "total": total if total is not None else self.progress.get("total", 0),
                         # The item in words for the row ("German: appTitle"): the child's label and its text ID.
                         "item": {"text": str(label)[:200] if label else None,
                                  "locale": str(item)[:40] if isinstance(item, str) else None,
                                  "key": str(record["key"])[:200] if isinstance(record.get("key"), str) else None},
                         "step": str(record.get("step") or "")[:60]}
        words = _count(record.get("words"))
        if words is not None:
            self.words += words
        if isinstance(record.get("run"), str):
            self.run = record["run"]
        if record.get("outcome") in OUTCOMES:
            self.tally[record["outcome"]] += 1
            locale = item if isinstance(item, str) else ""
            _add_counts(self.by_language, locale, {record["outcome"]: 1})
            if isinstance(record.get("key"), str):
                self.seen[(locale, record["key"])] = record["outcome"]


# Progress lines are written to the job log at most this often (seconds). Fix: a 9 GB download wrote two lines per
# MiB (about 20,000 lines, a 6.8 MB log) and buried the one line that said why it failed.
PROGRESS_LOG_SECONDS = 2.0
# The plain-text progress record some commands print beside the machine line.
_PROGRESS_EVENT = re.compile(r'^\s*\{\s*"event"\s*:\s*"progress"')


class ProgressThrottle:
    """Lets a job log keep only some progress lines, and counts the rest so the log says how many it left out.

    Thread-safe: stdout and stderr readers share one throttle. ``clock`` is injectable for tests.
    """

    def __init__(self, seconds: float = PROGRESS_LOG_SECONDS, clock: Callable[[], float] = time.monotonic):
        """*seconds* is the least gap between two kept progress lines."""
        self.seconds = seconds
        self.clock = clock
        self._last: float | None = None
        self.skipped = 0
        self._lock = threading.Lock()

    def keep(self, line: str, parsed: tuple[str, dict] | None) -> bool:
        """True when *line* is written to the log; a progress line inside the gap is counted and dropped."""
        is_progress = (parsed is not None and parsed[0] == "progress") or bool(_PROGRESS_EVENT.match(line))
        if not is_progress:
            return True
        with self._lock:
            now = self.clock()
            if self._last is None or now - self._last >= self.seconds:
                self._last = now
                return True
            self.skipped += 1
            return False


def failure_summary(argv: list[str], cwd: object, pid: int | None, code: int | None, seconds: float,
                    reading: "Reading", skipped: int) -> list[str]:
    """The lines that close a failed child's log: everything needed to debug it without reading the whole output.

    Command, working folder, child process id, exit code (or the signal that ended it), how long it ran, the last
    progress step it reported and the last plain lines it printed. Fix: the log had the child's output but never its
    exit code, pid or duration, so a failure could not be told from a kill or a hang.
    """
    signal_name = ""
    if isinstance(code, int) and code < 0:
        # POSIX reports death by signal as a negative code.
        try:
            signal_name = f" (signal {signal.Signals(-code).name})"
        except ValueError:
            signal_name = f" (signal {-code})"
    progress = reading.progress or {}
    item = progress.get("item") or {}
    where = (f"{progress.get('step') or '-'}, {progress.get('done', 0)} of {progress.get('total', 0)}"
             f"{', ' + str(item.get('locale')) if item.get('locale') else ''}") if progress else "none reported"
    lines = [f"FAILED: exit code {code}{signal_name} after {seconds:.1f} s",
             f"  command: {' '.join(argv)}", f"  cwd: {cwd}", f"  child pid: {pid if pid is not None else '-'}",
             f"  last progress step: {where}"]
    if skipped:
        lines.append(f"  progress lines left out of this log: {skipped}")
    if reading.tail:
        lines.append(f"  last {len(reading.tail)} output lines:")
        lines.extend(f"    {entry}" for entry in reading.tail)
    else:
        lines.append("  the child printed no plain output")
    return lines


def kill_tree(process) -> None:
    """End a child and every process it started (Windows ``taskkill /T /F``; elsewhere its process group).

    LOCAL-VERIFY: Windows only in production; the cloud tests pass a fake.
    """
    if process.poll() is not None:
        return
    if sys.platform == "win32":
        # /T takes the children with it (a model server the child started); /F does not wait for a window close.
        done = subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, check=False)
        # check=False hid a refusal ("Access is denied"): a non-zero exit is now left in errors.log with its stderr.
        from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

        # 128 is taskkill's "no such process": the child had already gone, which is the goal, not a failure.
        crash.note_exit(f"daemon runner kill_tree pid {process.pid}", done, ok_codes=(0, 128))
    else:
        import signal  # noqa: PLC0415 - only off Windows
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except OSError:
            # Already gone between the poll and the kill.
            pass


def spawn_child(argv: list[str], env: Mapping[str, str], cwd: Path):
    """Start the child with stderr (progress lines) and stdout (its --json document) on two pipes, in its own group."""
    kwargs: dict = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "stdin": subprocess.DEVNULL,
                    "env": dict(env), "cwd": str(cwd), "text": True, "encoding": "utf-8", "errors": "replace"}
    if sys.platform == "win32":
        # A new group, so taskkill /T reaches what it started and a console Ctrl-C does not.
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen(argv, **kwargs)  # noqa: S603 - argv list from a checked job record, no shell


def json_document(reading: Reading) -> object:
    """The JSON document the child printed on stdout (whole, else its last line, as the screens read it), or None.

    None too when stdout was not read apart, was cut at MAX_OUT_CHARS, or the document passes MAX_JSON_CHARS: a
    result is journaled, and a screen that gets no document says the run gave no result rather than a wrong one.
    The limit is on the document, not on everything printed before it: a command that prints its result so far
    line by line (``try --partial``) is read by its last line.
    """
    text = "".join(reading.out).strip()
    if not text or reading.out_chars >= MAX_OUT_CHARS:
        return None
    for candidate in (text, text.splitlines()[-1]):
        # Only what would be journaled is measured, so earlier lines do not cost the last one its place.
        if len(candidate) > MAX_JSON_CHARS:
            continue
        try:
            doc = json.loads(candidate)
        except ValueError:
            continue
        return doc if isinstance(doc, (dict, list)) else None
    return None


@dataclass
class ChildOutcome:
    """How a child job ended: the state the queue moves it to, why, and its result."""

    state: str
    reason: str | None
    result: dict
    cause: str | None = None
    cause_code: str | None = None


class ChildRunner:
    """Runs one child job at a time for the helper (``Service.tick`` calls ``run``)."""

    def __init__(self, queue: q.JobQueue, *, python: Iterable[str] | None = None, scripts: Path = SCRIPTS,
                 env: Mapping[str, str] | None = None, spawn: Callable = spawn_child, kill: Callable = kill_tree,
                 sleep: Callable[[float], None] = time.sleep, pause_folder: Path | None = None,
                 poll_seconds: float = POLL_SECONDS):
        """*spawn*, *kill* and *sleep* are injectable: tests drive a fake process with no real child."""
        self.queue = queue
        self.python = list(python or [sys.executable])
        self.scripts = Path(scripts)
        self.env = env if env is not None else os.environ
        self.spawn = spawn
        self.kill = kill
        self.sleep = sleep
        self.pause_folder = pause_folder
        self.poll_seconds = poll_seconds

    def _pause_file(self, entry: q.JobEntry) -> Path | None:
        """The job's pause file (a translation or redo only), removed first so an old request never pauses it."""
        if schema.job_kind(entry.job) not in PAUSABLE_KINDS or self.pause_folder is None:
            return None
        self.pause_folder.mkdir(parents=True, exist_ok=True)
        path = self.pause_folder / f"pause_{entry.job_id}.txt"
        path.unlink(missing_ok=True)
        return path

    def run(self, entry: q.JobEntry, log_line: Callable[[str], None]) -> ChildOutcome:
        """Run *entry*'s command to its end, a pause or a stop; every line goes to *log_line*.

        The caller has moved the job to running. The job's live progress is kept on ``entry.progress``.
        """
        job = entry.job
        pause_file = self._pause_file(entry)
        argv = [*self.python, str(self.scripts / f"{job['command']['script']}.py"), *child_args(job, pause_file)]
        reading = Reading()
        entry.progress = {}
        log_line("command: " + " ".join(argv[len(self.python):]))
        began = time.monotonic()
        try:
            process = self.spawn(argv, job_env(job, self.env, entry.job_id), self.scripts.parent)
        except OSError as exc:
            # Python missing or the script gone: the job fails with the reason; the helper goes on.
            # Fix: the log said nothing about which interpreter or folder was tried; both are named now.
            log_line(f"FAILED: the command could not start: {exc}; python: {' '.join(self.python)}; cwd: {self.scripts.parent}")
            return ChildOutcome(st.FAILED, "spawn", {"code": None}, cause=f"The command could not start: {exc}",
                                cause_code="unknown")
        # stderr carries the machine lines and the plain error lines; stdout, when it is a pipe of its own, the --json
        # document. A child whose two streams are one (a test's fake process) is read as one.
        errors = getattr(process, "stderr", None)
        # The child's own process id, working folder and python: the job's header names the helper's pid, not the child's.
        pid = getattr(process, "pid", None)
        log_line(f"child started: pid {pid if isinstance(pid, int) else '-'}, cwd {self.scripts.parent}, python {' '.join(self.python)}")
        # One throttle for both streams: progress lines are logged at most every PROGRESS_LOG_SECONDS and counted.
        throttle = ProgressThrottle()
        readers = [threading.Thread(target=self._read, args=(process.stdout, reading, entry, log_line, errors is not None, throttle),
                                    daemon=True)]
        if errors is not None:
            readers.append(threading.Thread(target=self._read, args=(errors, reading, entry, log_line, False, throttle), daemon=True))
        for reader in readers:
            reader.start()
        asked: str | None = None
        asked_at = 0.0
        while process.poll() is None:
            self.sleep(self.poll_seconds)
            state, reason = self._state_of(entry)
            # A pause or a cancel from the server thread (Activity's buttons) acts on the child.
            if state == st.JOB_PAUSED and reason == q.FORCE_STOPPED and asked != "force":
                # Force Stop: no clean point is waited for, even when a pause was asked first and is still pending.
                # Only this job's own process tree is ended (kill takes this child), so other jobs keep running.
                asked = "force"
                log_line("force stop asked; the job's processes are ended now and the string in flight is lost")
                self.kill(process)
            elif asked == "force":
                # Already killed; wait for the child to exit without a second kill or a pause-file write.
                continue
            elif state == st.JOB_PAUSED and asked is None:
                asked = "pause"
                asked_at = 0.0
                if pause_file is not None:
                    word = PAUSE_AFTER_LANGUAGE if reason == REASON_AFTER_LANGUAGE else PAUSE_NOW
                    pause_file.write_text(word + "\n", encoding="utf-8")
                    log_line(f"pause asked ({word}); the run stops at the next clean point")
                else:
                    # No clean stop point: the child ends now and its current step starts again on resume (5.4).
                    log_line("pause asked; this kind of job stops now and starts its step again on resume")
                    self.kill(process)
            elif state == st.STOPPED and asked != "stop":
                asked = "stop"
                log_line("stop asked; the job's processes are ended")
                self.kill(process)
            elif asked == "pause" and pause_file is not None:
                # A translation that does not reach a clean point in time is ended; what it wrote is kept.
                asked_at += self.poll_seconds
                if asked_at >= PAUSE_GRACE_SECONDS:
                    log_line("the run did not pause in time; its processes are ended")
                    self.kill(process)
        for reader in readers:
            reader.join(timeout=5)
        code = process.returncode
        if pause_file is not None:
            pause_file.unlink(missing_ok=True)
        outcome = self._outcome(entry, code, asked, reading)
        # A failure closes its log with what is needed to debug it (exit code, signal, duration, last step, last
        # output lines); a pause, a stop and a success need no such block.
        if outcome.state == st.FAILED:
            for line in failure_summary(argv[len(self.python):], self.scripts.parent, pid if isinstance(pid, int) else None,
                                        code, time.monotonic() - began, reading, throttle.skipped):
                log_line(line)
        elif throttle.skipped:
            log_line(f"progress lines left out of this log: {throttle.skipped}")
        return outcome

    def _state_of(self, entry: q.JobEntry) -> tuple[str, str | None]:
        """The job's state and reason as the queue holds them now (the server thread changes them)."""
        try:
            current = self.queue.get(entry.job_id)
        except q.QueueError:
            # Removed meanwhile (a rotation cannot remove a running job, so this is a stop).
            return st.STOPPED, None
        return current.state, current.reason

    @staticmethod
    def _read(stream, reading: Reading, entry: q.JobEntry, log_line: Callable[[str], None], keep: bool,
              throttle: ProgressThrottle | None = None) -> None:
        """Read every line of one stream: machine lines update the job, all lines go to the log.

        *keep*: the stream is stdout on a pipe of its own, kept (up to MAX_OUT_CHARS) for its JSON document. Plain lines
        of any other stream are the child's own words, whose newest few say why a failure happened.
        """
        for line in stream:
            parsed = parse_line(line)
            if keep:
                if reading.out_chars < MAX_OUT_CHARS:
                    reading.out.append(line)
                    reading.out_chars += len(line)
            elif parsed is None and line.strip():
                # The newest plain lines: a failure's own words (the screen picks its reason line from them).
                reading.tail = [*reading.tail, line.strip()[:MAX_TAIL_CHARS]][-MAX_TAIL:]
            if parsed is not None:
                reading.take(*parsed)
                if parsed[0] == "progress":
                    # One assignment, so a status reader never sees a half-made progress block.
                    entry.progress = dict(reading.progress)
            # Progress ticks are kept in the job's in-memory progress above; the log keeps one every few seconds.
            if throttle is None or throttle.keep(line, parsed):
                log_line(line.rstrip("\n"))

    @staticmethod
    def _outcome(entry: q.JobEntry, code: int | None, asked: str | None, reading: Reading) -> ChildOutcome:
        """The end state and result of a child that exited with *code* after *asked* (None, pause or stop)."""
        cause_code = str(reading.cause.get("code")) if reading.cause else None
        # A resumed job keeps the result of its earlier part on the queue entry (queue.py JobEntry.result).
        earlier = entry.result if isinstance(getattr(entry, "result", None), Mapping) else {}
        parts = [p for p in earlier.get("parts") or [] if isinstance(p, str)]
        if reading.run and reading.run not in parts:
            parts.append(reading.run)
        totals, unwritten = merge_parts(earlier, reading)
        sums = {name: sum(counts[name] for counts in totals.values()) for name in OUTCOMES}
        causes = reading.causes
        # The screen that queued the job counts from the run_tally lines, so they carry every part's totals too.
        if reading.tallies or (earlier and totals):
            causes = [c for c in causes if c.get("code") != TALLY_CODE]
            causes += [{"v": 1, "code": TALLY_CODE, "locale": locale, **totals[locale]}
                       for locale in sorted(totals) if locale]
        # A last part that wrote nothing must not say so about a job whose earlier parts wrote.
        if sums["written"]:
            causes = [c for c in causes if c.get("code") not in NOTHING_WRITTEN_CODES]
        result = {"code": code, "cause_code": cause_code, **sums,
                  "words": (_count(earlier.get("words")) or 0) + reading.words,
                  # Kept for the next part: the counts per language and the texts it may do again.
                  "languages": totals, "unwritten": unwritten,
                  # The backup run of this run or resumed part: Undo This Run restores it (plan 8, risk list).
                  "backup_run": reading.run,
                  # Every part's backup run, oldest first: a resumed job's Undo This Run takes back all of them.
                  "parts": parts,
                  # The child's cause and refusal lines and its last plain lines, for the screen that queued it.
                  "causes": causes, "refusals": reading.refusals, "tail": reading.tail,
                  # The child's --json document (a preview's rows, a trial's counts), when small enough to keep.
                  "json": json_document(reading)}
        if asked == "stop":
            return ChildOutcome(st.STOPPED, q.CANCELED, dict(result, verdict="stopped"))
        if asked == "force":
            # Resumable: the reason stays force_stopped so the card can say what was lost; finished strings are kept.
            return ChildOutcome(st.JOB_PAUSED, q.FORCE_STOPPED, dict(result, verdict="force_stopped"))
        if asked == "pause" or cause_code == CAUSE_PAUSED:
            # Paused (by the queue, or the child's own pause file): it stays in its place and resumes from what it wrote.
            return ChildOutcome(st.JOB_PAUSED, "owner", dict(result, verdict="paused"))
        if code == 0:
            return ChildOutcome(st.DONE, None, dict(result, verdict="finished"))
        detail = (reading.cause or {}).get("detail") if reading.cause else None
        return ChildOutcome(st.FAILED, "exit", dict(result, verdict="failed"),
                            cause=str(detail) if detail else f"The command ended with code {code}.",
                            cause_code=cause_code)
