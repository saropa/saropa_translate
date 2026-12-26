"""The command line joins the one line (Activity plan Step 9, section 5.6).

A job-kind command typed in a terminal (``run``, ``redo run``, ``bench_run``, ``bench_speed``, ``engines
pull|remove|trial|ollama install|ollama update|ollama-move``, ``llamacpp download|install``, ``semantic_check``) is
put in the background helper's line instead of running beside it, so two model runs never load at once and the job
shows on Activity like any other. The terminal then follows it: its log, as the child writes it, and its end. Ctrl-C
stops that job; ``--detach`` leaves it in the line and returns at once.

What stays in the terminal's own process, as before:

* every other command, a ``--dry-run``, a ``--help``, and ``after_run`` (no model, no download);
* the helper's own child and the editor's own runs, which carry ``SAROPA_TRANSLATE_NO_QUEUE=1`` (the helper's runner
  and the extension set it), and every test (``_isolation`` sets it), so nothing here ever reaches the real helper;
* a command with ``--no-queue``, which first asks the helper whether a job is running in the line and refuses if so;
* a shell without the owner's go-ahead, or one with agent variables: the command then refuses in its own words, as
  it always did (``hub.engines.gate``). The go-ahead is read here, at submission only (plan 5.7, consent
  ``terminal``); the helper's child gets it for that job alone (``runner.job_env``).

Talking to the helper goes through ``HelperClient`` (the session file's port and token, loopback only), which tests
replace; starting a helper that is not running is ``start_helper``, also replaceable.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable, Mapping
from pathlib import Path

from . import api, service

# Set for a process that must run its command itself: the helper's own child, the editor's runs, the tests.
NO_QUEUE_ENV = "SAROPA_TRANSLATE_NO_QUEUE"
NO_QUEUE_FLAG = "--no-queue"
DETACH_FLAG = "--detach"
# How the terminal follows a job (seconds), and how long a helper the command started may take to answer.
FOLLOW_SECONDS = 1.0
START_WAIT_SECONDS = 30.0
# Exit codes: the job's own end (done 0, failed 1), a stop 130 (as Ctrl-C), a refusal here 2.
EXIT_OK = 0
EXIT_FAILED = 1
EXIT_REFUSED = 2
EXIT_STOPPED = 130
# Ended states of a helper job (daemon/status.py).
FINAL = frozenset({"done", "failed", "stopped"})
# Why a request to the helper got no usable answer (``HelperClient.failure``): each has its own message and fix.
FAIL_NOT_RUNNING = "not_running"   # no session file, or nothing listens on its port
FAIL_NO_ANSWER = "no_answer"       # the helper is there but did not answer in time
FAIL_REPLACED = "replaced"         # a different helper took over while the request was sent
FAIL_UNREADABLE = "unreadable"     # something answered, but not with a readable reply
# Seconds one request waits for the helper's answer.
REQUEST_SECONDS = 10
# The owner go-ahead (i18n/target_paths.py; never set here, only read).
OWNER_GO_ENV = "SAROPA_TRANSLATE_OWNER_GO"
OWNER_GO_VALUE = "run-it"


def options(args: list[str]) -> list[str]:
    """The arguments before ``--``: after it, a value that looks like a flag is a value."""
    return args[: args.index("--")] if "--" in args else args


def queue_kind(name: str, args: list[str]) -> str | None:
    """The job kind of ``translate.py <name> <args>``, or None for a command that runs in this process.

    The same commands the screens queue (``extension/src/screens/runService.ts`` queueKind), minus the steps after
    translation, which the terminal runs itself.
    """
    flags = options(args)
    if "-h" in flags or "--help" in flags or "--dry-run" in flags:
        return None
    first = args[0] if args else ""
    second = args[1] if len(args) > 1 else ""
    if name in ("run", "translate"):
        return "translate"
    if name == "redo" and first == "run":
        return "redo"
    # A try in every language is one model job; the helper lists it with the other trials.
    if name == "try":
        return "trial"
    if name == "bench_run":
        return "compare"
    if name == "bench_speed" and "--report" not in flags:
        return "speed_test"
    if name == "semantic_check":
        return "meaning_check"
    # Regional texts adapted by the model: a model job like the screens' own.
    if name == "variants" and "--adapt" in flags:
        return "adapt"
    if name == "engines":
        kinds = {"pull": "download_model", "remove": "remove_model", "trial": "trial", "ollama-move": "install_engine"}
        if first == "ollama" and second in ("install", "update"):
            return "install_engine"
        return kinds.get(first)
    if name == "llamacpp":
        return {"download": "download_model", "install": "install_engine"}.get(first)
    return None


def project_of(kind: str, args: list[str]) -> str | None:
    """The project a job names, as the helper lists it: a run's or redo's project argument, else ``--project``."""
    named = args[1] if kind == "redo" and len(args) > 1 else args[0] if kind == "translate" and args else None
    if named is not None:
        return None if named.startswith("-") else named
    flags = options(args)
    at = flags.index("--project") if "--project" in flags else -1
    return flags[at + 1] if 0 <= at < len(flags) - 1 else None


def locales_of(args: list[str]) -> list[str]:
    """The languages a command names (``--locale x``, ``--locale=x``, ``--locales a,b``)."""
    out: list[str] = []
    flags = options(args)
    for i, a in enumerate(flags):
        if a == "--locale" and i + 1 < len(flags):
            out.append(flags[i + 1])
        elif a.startswith("--locale="):
            out.append(a.split("=", 1)[1])
        elif a == "--locales" and i + 1 < len(flags):
            out.extend(x for x in flags[i + 1].split(",") if x)
    return out


def go_ahead(environ: Mapping[str, str]) -> bool:
    """True when this shell carries the owner's go-ahead and no agent variable (the terminal rule of the gate)."""
    from hub.engines.gate import agent_variables  # noqa: PLC0415 - loaded on use

    return environ.get(OWNER_GO_ENV, "").strip().lower() == OWNER_GO_VALUE and not agent_variables(environ)


class HelperClient:
    """The running helper's local API, through its session file (loopback, token header)."""

    def __init__(self, hub_root: Path):
        self.hub_root = hub_root
        # Why the last call returned None (one of the FAIL_* codes); None after an answer.
        self.failure: str | None = None

    def _session(self) -> dict | None:
        return service.read_session(self.hub_root)

    def _call(self, method: str, path: str, body: Mapping | None = None) -> dict | None:
        """One API call; None when no helper answers, and ``failure`` then says which of four causes it was.

        Why: every "no answer" used to read as "the daemon is not running", though the helper may have been
        running and merely slow, or replaced by a restart while the request was in flight (the job could then
        already be in the line).
        """
        self.failure = None
        session = self._session()
        if session is None:
            self.failure = FAIL_NOT_RUNNING
            return None
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(session["url"] + path, data=data, method=method,
                                     headers={api.TOKEN_HEADER: session["token"], "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=REQUEST_SECONDS) as resp:  # noqa: S310 - loopback URL from our own file
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            # A refusal comes with its envelope; it is the answer, not a missing helper.
            try:
                return json.loads(exc.read().decode("utf-8"))
            except (OSError, ValueError):
                self.failure = FAIL_UNREADABLE
                return None
        except ValueError:
            # The reply arrived but was not a document.
            self.failure = FAIL_UNREADABLE
            return None
        except OSError as exc:
            self.failure = self._classify(session, exc)
            return None

    def _classify(self, sent_to: dict, exc: OSError) -> str:
        """The cause of a failed request: a helper that took over meanwhile, a slow one, or none running.

        The session file is read again: a different token or port than the request was sent to means the
        helper was replaced during the request, whatever the error was; a missing file means it stopped.
        """
        now = self._session()
        # Fix: a refused connection means the request never reached any helper, so it cannot be "in the line"
        # even when a new helper has rewritten the session file since; only a timeout or reset can be replaced.
        reason = getattr(exc, "reason", exc)
        refused = isinstance(exc, ConnectionRefusedError) or isinstance(reason, ConnectionRefusedError)
        if not refused and now is not None and (now.get("token"), now.get("url")) != (sent_to.get("token"), sent_to.get("url")):
            return FAIL_REPLACED
        if isinstance(exc, TimeoutError) or isinstance(reason, TimeoutError):
            return FAIL_NO_ANSWER
        # A refused connection (or a removed session file) is a helper that is not there.
        return FAIL_NOT_RUNNING

    def status(self) -> dict | None:
        """The status document, or None when no helper answers."""
        return self._call("GET", "/api/status")

    def act(self, action: Mapping) -> dict | None:
        """One action's envelope (``ok``, ``result`` or ``error``), or None when no helper answers."""
        return self._call("POST", "/api/action", action)


def start_helper(scripts: Path, environ: Mapping[str, str]) -> None:
    """Start the helper headless (no browser), detached from this terminal; its own log says how it went."""
    env = {k: v for k, v in environ.items() if k not in (OWNER_GO_ENV, NO_QUEUE_ENV)}
    kwargs: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
                    "env": env, "cwd": str(scripts.parent)}
    if sys.platform == "win32":
        # LOCAL-VERIFY: no console window and its own group, so closing this terminal leaves the helper running.
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | getattr(subprocess, "DETACHED_PROCESS", 0)
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen([sys.executable, str(scripts / "translate.py"), "daemon", "serve", "--no-browser"], **kwargs)  # noqa: S603


def job_row(status: Mapping | None, job_id: str) -> dict | None:
    """The job's row in a status document, or None."""
    for job in (status or {}).get("jobs") or []:
        if isinstance(job, Mapping) and job.get("job_id") == job_id:
            return dict(job)
    return None


def running_job(status: Mapping | None) -> dict | None:
    """The job running in the line now, or None."""
    for job in (status or {}).get("jobs") or []:
        if isinstance(job, Mapping) and job.get("state") == "running":
            return dict(job)
    return None


class Follower:
    """Prints a followed job's log as the child writes it, and the job's end."""

    def __init__(self, out: Callable[[str], None]):
        self.out = out
        self.path: str | None = None
        self.offset = 0

    def tail(self, log: str | None) -> None:
        """Print the new lines of *log* since the last look (the child's own output, as it ran in the terminal)."""
        if not log:
            return
        if log != self.path:
            self.path, self.offset = log, 0
        try:
            with open(log, encoding="utf-8", errors="replace") as handle:
                handle.seek(self.offset)
                text = handle.read()
                self.offset = handle.tell()
        except OSError:
            return
        for line in text.splitlines():
            self.out(line)


def route(name: str, rest: list[str], *, hub_root: Path, scripts: Path, environ: Mapping[str, str] | None = None,
          client: HelperClient | None = None, start: Callable[[], None] | None = None,
          out: Callable[[str], None] = print, err: Callable[[str], None] | None = None,
          sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
          ) -> tuple[int | None, list[str]]:
    """Put a job-kind command in the line and follow it; returns (exit code, args) or (None, args) to run it here.

    *args* come back without ``--no-queue`` and ``--detach``, which only this function reads.
    """
    from hub.l10n import t  # noqa: PLC0415 - loaded on use

    env = os.environ if environ is None else environ
    say_err = err or (lambda line: print(line, file=sys.stderr))
    flags = options(rest)
    no_queue = NO_QUEUE_FLAG in flags
    detach = DETACH_FLAG in flags
    cut = len(flags)
    args = [a for a in rest[:cut] if a not in (NO_QUEUE_FLAG, DETACH_FLAG)] + rest[cut:]
    # The helper's own child, the editor's runs and the tests run here, untouched.
    if env.get(NO_QUEUE_ENV) == "1":
        return None, args
    kind = queue_kind(name, args)
    if kind is None:
        return None, args
    helper = client or HelperClient(hub_root)
    if no_queue:
        # Runs here, but never beside a job of the line: two would load two models on one graphics card.
        running = running_job(helper.status())
        if running is not None:
            say_err(t("daemon.cli.queue.busy", job=running.get("label") or running.get("job_id") or ""))
            return EXIT_REFUSED, args
        return None, args
    # Without the go-ahead (or from an agent's shell) the command refuses by itself, in its own words, as before.
    if not go_ahead(env):
        return None, args
    if helper.status() is None:
        out(t("daemon.cli.queue.starting"))
        (start or (lambda: start_helper(scripts, env)))()
        until = clock() + START_WAIT_SECONDS
        while helper.status() is None:
            if clock() >= until:
                say_err(t("daemon.cli.queue.no_helper"))
                return EXIT_FAILED, args
            sleep(FOLLOW_SECONDS)
    # A try names its project first, as a run does; its job kind (trial) reads --project only.
    project = project_of(kind, args) if name != "try" else next(iter(args[:1]), None)
    if project is not None and project.startswith("-"):
        project = None
    answer = helper.act({"kind": "jobs.queue_job", "job_kind": kind, "consent": "terminal",
                         "command": {"script": "translate", "args": [name, *args]},
                         "label": " ".join([name, *args])[:200], "locales": locales_of(args),
                         **({"project": project} if project else {})})
    result = (answer or {}).get("result") if (answer or {}).get("ok") else None
    if not result or not result.get("job_id"):
        say_err(refusal_text(answer, getattr(helper, "failure", None), hub_root))
        return EXIT_REFUSED, args
    job_id = str(result["job_id"])
    out(t("daemon.cli.queue.added", job=job_id, position=int(result.get("position") or 0) + 1))
    if detach:
        return EXIT_OK, args
    return follow(helper, job_id, out=out, err=say_err, sleep=sleep), args


def refusal_text(answer: Mapping | None, failure: str | None, hub_root: Path) -> str:
    """Why a job was not added to the line, each cause in its own words with what to do.

    Fix: one sentence, "The daemon is not running", covered four different facts: the helper was not running, it
    did not answer in time (the job may be added anyway), it answered and refused (with its reason), or it was
    replaced while the request was sent. The first is the only one that may say "not running".
    """
    from hub.l10n import t  # noqa: PLC0415 - loaded on use

    if answer is not None:
        # The helper answered: say what it said, or that it gave no reason (never "not running").
        error = answer.get("error") if isinstance(answer.get("error"), Mapping) else {}
        problems = [str(p) for p in (error.get("problems") or [])]
        if answer.get("ok") and not problems:
            problems = [t("daemon.cli.queue.no_job_number")]
        return t("daemon.cli.queue.refused", reason="; ".join(problems) or t("daemon.cli.queue.no_reason"))
    jobs = str(service.daemon_folder(hub_root) / service.JOURNAL)
    if failure == FAIL_NO_ANSWER:
        return t("daemon.cli.queue.no_answer", seconds=REQUEST_SECONDS, journal=jobs)
    if failure == FAIL_REPLACED:
        return t("daemon.cli.queue.replaced", journal=jobs)
    if failure == FAIL_UNREADABLE:
        return t("daemon.cli.queue.unreadable", journal=jobs)
    return t("daemon.cli.queue.not_running")


def follow(helper: HelperClient, job_id: str, *, out: Callable[[str], None], err: Callable[[str], None],
           sleep: Callable[[float], None] = time.sleep) -> int:
    """Print the job's log as it runs and return its exit code; Ctrl-C stops the job (and only that job)."""
    from hub.l10n import t  # noqa: PLC0415 - loaded on use

    tail = Follower(out)
    try:
        while True:
            job = job_row(helper.status(), job_id)
            if job is None:
                err(t("daemon.cli.queue.lost", job=job_id))
                return EXIT_FAILED
            tail.tail(job.get("log"))
            if job.get("state") in FINAL:
                return ended(job, out=out, err=err)
            sleep(FOLLOW_SECONDS)
    except KeyboardInterrupt:
        helper.act({"kind": "jobs.cancel", "job_id": job_id})
        err(t("daemon.cli.queue.stopped", job=job_id))
        return EXIT_STOPPED


def ended(job: Mapping, *, out: Callable[[str], None], err: Callable[[str], None]) -> int:
    """Say how the job ended and give its exit code: the child's own when it reported one."""
    from hub.l10n import t  # noqa: PLC0415 - loaded on use

    state = job.get("state")
    result = job.get("result") if isinstance(job.get("result"), Mapping) else {}
    code = result.get("code")
    if state == "done":
        out(t("daemon.cli.queue.done", log=job.get("log") or ""))
        return EXIT_OK
    if state == "stopped":
        err(t("daemon.cli.queue.stopped", job=job.get("job_id") or ""))
        return EXIT_STOPPED
    err(t("daemon.cli.queue.failed", reason=job.get("cause") or "", log=job.get("log") or ""))
    return code if isinstance(code, int) and not isinstance(code, bool) and code > 0 else EXIT_FAILED
