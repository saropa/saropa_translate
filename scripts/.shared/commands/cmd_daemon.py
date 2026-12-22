#!/usr/bin/env python3
"""Command ``daemon``: the background daemon and its live dashboard (WS11).

Usage:
    py -3 scripts/translate.py daemon serve [--port N] [--no-browser]   # run it; opens the dashboard
    py -3 scripts/translate.py daemon open                              # a new dashboard link
    py -3 scripts/translate.py daemon status                            # the status file as JSON
    py -3 scripts/translate.py daemon status --json                     # whether it runs, plus that file
    py -3 scripts/translate.py daemon signals                           # each signal and the start verdict (read only)
    py -3 scripts/translate.py daemon stop                              # end the running helper, whoever started it
    py -3 scripts/translate.py daemon jobs list|show|pause|resume|cancel|kill|set-priority|run-now|reorder [--json]
    py -3 scripts/translate.py daemon logs list|show JOB_ID|helper [--lines N] [--follow] [--json]
    py -3 scripts/translate.py daemon proposals list|accept ID|reject ID [--json]

``serve`` runs until Ctrl+C. It serves the dashboard on 127.0.0.1 only
(D27), keeps the job queue and writes ``status.json``. Jobs run through the
WS10 run parts (``hub.translate.jobs``): a job's owner record is its
go-ahead (D1), and a daemon started from an agent session refuses every
model request. ``open`` asks the running daemon for a one-time link (the token
comes from the session file, never from the command line).
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import sys
import time
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path

# Library code lives in scripts/.shared; this file is scripts/.shared/commands/cmd_daemon.py.
_SHARED = Path(__file__).resolve().parents[1]
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))
from daemon import admission, api, cli_control, idle_jobs, locks, service, signals_windows  # noqa: E402
from daemon import journal as daemon_journal, queue as daemon_queue  # noqa: E402
from daemon import settings as daemon_settings  # noqa: E402
from daemon import clock as daemon_clock  # noqa: E402
from hub import envelope  # noqa: E402
from hub.l10n import t  # noqa: E402
from hub.settings import paths  # noqa: E402
from hub.translate import jobs as run_jobs  # noqa: E402

# The exit codes are the shared table (hub/envelope.py); these names stay for this file and its tests.
OK, FAILED, USAGE = envelope.EXIT_OK, envelope.EXIT_FAILED, envelope.EXIT_USAGE
# ``serve`` found another helper holding the lock. Its own code, so the extension (helper.ts
# EXIT_ALREADY_RUNNING) can tell "another window's helper won" from a helper that crashed.
ALREADY_RUNNING = envelope.EXIT_ALREADY_RUNNING
# A poll that raised waits this long before the next, doubling to the most (seconds).
TICK_PAUSE_FIRST = 5.0
TICK_PAUSE_MAX = 60.0
# Set by the extension when it keeps the helper's stdout and stderr in a dated hub log itself.
HELPER_LOG_ENV = "SAROPA_HELPER_LOG"


def _parser() -> argparse.ArgumentParser:
    """The command line; help text from the daemon catalog."""
    parser = argparse.ArgumentParser(prog="translate.py daemon", description=t("daemon.cli.help"))
    parser.add_argument("--settings-dir", help=t("daemon.cli.opt.settings_dir"))
    sub = parser.add_subparsers(dest="action", required=True)
    serve = sub.add_parser("serve", help=t("daemon.cli.serve.help"))
    serve.add_argument("--port", type=int, default=0, help=t("daemon.cli.opt.port"))
    serve.add_argument("--no-browser", action="store_true", help=t("daemon.cli.opt.no_browser"))
    opener = sub.add_parser("open", help=t("daemon.cli.open.help"))
    status = sub.add_parser("status", help=t("daemon.cli.status.help"))
    status.add_argument("--json", action="store_true", help=t("daemon.cli.opt.json"))
    signals = sub.add_parser("signals", help=t("daemon.cli.signals.help"))
    stop = sub.add_parser("stop", help=t("daemon.cli.stop.help"))
    # The common switch (hub/envelope.py): one envelope on stdout, the text for people on stderr.
    for leaf in (serve, opener, signals, stop):
        leaf.add_argument("--json", action="store_true", help=t("envelope.opt.json"))
    # Headless control of the running helper: jobs, logs, proposals (daemon/cli_control.py).
    cli_control.configure(sub)
    return parser


def _stop_on_term(signum, frame) -> None:
    """SIGTERM (a scheduler or Task Manager ending the process) stops like Ctrl+C, so cleanup runs."""
    raise KeyboardInterrupt


class _ZonedFormatter(logging.Formatter):
    """A log formatter whose time carries the UTC offset (``2026-12-21 20:40:42,978 -0500``).

    Fix: the helper's lines had a bare local time, so a log read on another PC, or across a daylight-saving change,
    could not be put in order with the extension's log (which writes ISO times with an offset).
    """

    def formatTime(self, record, datefmt=None):  # noqa: N802 - the logging.Formatter hook name
        """The record's time with milliseconds and the local UTC offset."""
        base = super().formatTime(record, "%Y-%m-%d %H:%M:%S")
        return f"{base},{int(record.msecs):03d} {time.strftime('%z', time.localtime(record.created))}"


def _configure_logging() -> None:
    """Send Python logging to stderr at INFO, redacted, once per process.

    Fix (owner: "practically no logging"): the hub's ``logging`` calls (hub/translate/jobs.py and others) had no
    handler, so everything below WARNING was lost and the rest had no time stamp. The extension pipes the
    helper's stderr into the hub's dated helper log, so this is where those lines are kept.
    """
    from hub.keystore.redaction import install_log_redaction  # noqa: PLC0415 - WS20, loaded on use

    root = logging.getLogger()
    # A second call (tests, a restart in one process) adds no second handler.
    if not any(getattr(h, "_saropa_helper", False) for h in root.handlers):
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(_ZonedFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        handler._saropa_helper = True  # noqa: SLF001 - marks our own handler
        root.addHandler(handler)
    root.setLevel(logging.INFO)
    # Every handler redacts keys from the message, its arguments and any traceback.
    install_log_redaction(root)


def _helper_log():
    """A dated hub log for this helper process (``helper_daemon``), when it was not started by the extension.

    The extension keeps the helper's stdout and stderr itself (``SAROPA_HELPER_LOG`` names that file); a helper
    started in a terminal gets its own file so a crash there is kept too. None when the extension keeps it.
    """
    if os.environ.get(HELPER_LOG_ENV, "").strip():
        return None
    import log_layout  # noqa: PLC0415 - scripts/.shared is on sys.path (above)

    return log_layout.open_log(log_layout.hub_reports(), "helper_daemon", command=sys.argv, label="Background helper")


class _Tee:
    """A text stream that writes to the console stream and to the helper's own log (a terminal-started helper)."""

    def __init__(self, stream, run_log):
        """Keep the console stream and the log."""
        self.stream, self.run_log = stream, run_log

    def write(self, text: str) -> int:
        """Write to both; the log is redacted by its own writer."""
        self.run_log.write(text)
        return self.stream.write(text)

    def flush(self) -> None:
        """Flush the console stream (the log flushes every write)."""
        self.stream.flush()

    def __getattr__(self, name):
        """Everything else (encoding, isatty...) is the console stream's."""
        return getattr(self.stream, name)


def _tick_forever(svc, sleep=time.sleep, poll: float | None = None) -> None:
    """Poll until Ctrl+C; a failing poll is logged with its traceback, waits a growing pause and goes on.

    Fix: only KeyboardInterrupt was caught here, so one exception in a poll (a damaged settings file, a status
    write that failed) ended the helper with nothing in its logs and every queued job stopped.
    """
    poll = service.POLL_SECONDS if poll is None else poll
    pause = 0.0
    while True:
        try:
            svc.tick()
            pause = 0.0
        except KeyboardInterrupt:
            raise
        except Exception as exc:  # noqa: BLE001 - the helper keeps serving; the failure is in both logs
            # Doubling from 5 s to at most 60 s: a fault that repeats every poll does not fill the log every 2 s.
            pause = min(TICK_PAUSE_MAX, max(TICK_PAUSE_FIRST, pause * 2))
            svc.report("error", "tick_error", exc, retry_seconds=pause)
            sleep(pause)
            continue
        sleep(poll)


def _serve(root: Path, args) -> int:
    """Run the daemon until Ctrl+C; a failure at startup is logged with its traceback and exits non-zero."""
    signal.signal(signal.SIGTERM, _stop_on_term)
    _configure_logging()
    own_log = _helper_log()
    if own_log is not None:
        # A terminal-started helper copies its console into its own dated log (the extension keeps its own copy).
        sys.stdout, sys.stderr = _Tee(sys.stdout, own_log), _Tee(sys.stderr, own_log)
        _configure_logging_stream()
    try:
        code = _serve_logged(root, args)
    except Exception as exc:  # noqa: BLE001 - a startup crash is written out, never a silent exit
        from hub.keystore.redaction import format_exception  # noqa: PLC0415

        print(t("daemon.cli.crashed", error=f"{type(exc).__name__}: {exc}"), file=sys.stderr)
        print(format_exception(exc), file=sys.stderr)
        if own_log is not None:
            own_log.close(FAILED, f"{type(exc).__name__}: {exc}")
        return FAILED
    if own_log is not None:
        own_log.close(code)
    return code


def _configure_logging_stream() -> None:
    """Point our stderr handler at the current ``sys.stderr`` (after it was wrapped for the helper's own log)."""
    for handler in logging.getLogger().handlers:
        if getattr(handler, "_saropa_helper", False) and isinstance(handler, logging.StreamHandler):
            handler.setStream(sys.stderr)


def _serve_logged(root: Path, args) -> int:
    """The body of ``_serve``: build the service, serve, poll until Ctrl+C."""
    clock = daemon_clock.SystemClock()
    keep_awake = signals_windows.Win32KeepAwake() if sys.platform == "win32" else None
    # WS10 run parts: jobs translate through the ladder and write through commit_value.
    parts, _jobs = run_jobs.make_run_parts(root)
    # The translation memory service runs with the daemon (tm_hub_wiring plan, step 4).
    from hub.memory import tm_process  # noqa: PLC0415 - loaded with the hub, as run_jobs is
    svc = service.Service(root, port=args.port, clock=clock, signals=signals_windows.default_signals(clock),
                          keep_awake=keep_awake, parts=parts, tm_launcher=tm_process.TmLauncher(root))
    try:
        url = svc.start()
    except locks.AlreadyRunning as exc:
        # Task 5: one daemon per user; say which process holds the lock when known.
        pid = (exc.holder or {}).get("pid")
        print(t("daemon.cli.already_running", pid=pid) if pid else t("daemon.cli.already_running_unknown"),
              file=sys.stderr)
        return ALREADY_RUNNING
    print(t("daemon.cli.serving", port=svc.port))
    print(t("daemon.cli.link", url=url))
    # --json: the helper is up, so the one document goes out now (serve runs until stopped; waiting for its exit
    # would leave a caller with nothing). The exit code is the final result; a no-op without --json.
    envelope.emit_early("daemon serve", status="started", pid=os.getpid(), port=svc.port)
    # The browser gets the one-time link; the token itself is never on screen.
    if not args.no_browser:
        webbrowser.open(url)
    try:
        _tick_forever(svc)
    except KeyboardInterrupt:
        print(t("daemon.cli.stopping"))
    finally:
        svc.stop()
    return OK


def _open(root: Path) -> int:
    """Ask the running daemon for a new one-time link and open it."""
    session = service.read_session(root)
    if session is None:
        print(t("daemon.cli.not_running"), file=sys.stderr)
        return FAILED
    req = urllib.request.Request(session["url"] + "/api/open_code", data=b"{}", method="POST",
                                 headers={api.TOKEN_HEADER: session["token"], "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310 - loopback URL from our own file
            url = json.loads(resp.read().decode("utf-8"))["url"]
    except OSError:
        print(t("daemon.cli.not_running"), file=sys.stderr)
        return FAILED
    # Under --json the one-time link is data, so a script can hand it to its own browser.
    envelope.add_data(url=url)
    print(t("daemon.cli.link", url=url))
    webbrowser.open(url)
    return OK


def _status(root: Path, client=None, now=None) -> int:
    """Print the helper's status: its live answer when it runs, else the status file with its age said plainly.

    Fix: the file was printed as it was, and it is rewritten only by the helper, so a helper that was busy or
    not answering showed hours-old "idle" with no sign that it was old. Now a running helper is asked first
    (the answer is the live document); otherwise a line says how old the file is and why it is being shown.
    *client* and *now* are replaceable for tests; asking is read-only and starts nothing.
    """
    from daemon import wait_text  # noqa: PLC0415 - the shared plain-words helpers

    folder = service.daemon_folder(root)
    path = folder / service.STATUS
    holder = locks.read_holder(folder / locks.LOCK_FILE)
    running = holder is not None and holder.alive()
    if running:
        from daemon.cli_queue import HelperClient  # noqa: PLC0415 - only a status read needs the client

        live = (client or HelperClient(root)).status()
        if isinstance(live, dict):
            print(t("daemon.cli.status.live", pid=holder.pid))
            print(json.dumps(live, indent=2, ensure_ascii=False))
            return OK
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        print(t("daemon.cli.no_status"), file=sys.stderr)
        return FAILED
    # The age comes from when the helper stamped the document; the file's own time is the fallback.
    written = None
    try:
        written = daemon_clock.parse(json.loads(text)["generated_at"])
    except (ValueError, KeyError, TypeError):
        written = None
    if written is None:
        written = datetime.fromtimestamp(path.stat().st_mtime).astimezone()
    age = wait_text.duration_text(((now or datetime.now().astimezone()) - written).total_seconds())
    print(t("daemon.cli.status.file_running" if running else "daemon.cli.status.file_stopped",
            age=age, time=wait_text.clock_text(written), pid=holder.pid if holder else ""))
    print(text, end="")
    return OK


def _status_json(root: Path) -> int:
    """``daemon-status.v1``: whether a helper runs now, and the status file it last wrote. Starts nothing."""
    folder = service.daemon_folder(root)
    # The lock file names the holder; the start time check rules out a reused process id.
    holder = locks.read_holder(folder / locks.LOCK_FILE)
    running = holder is not None and holder.alive()
    path = folder / service.STATUS
    status = None
    # No file yet is a normal state (the helper never ran); a damaged one is not "no status".
    if path.exists():
        try:
            status = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            status = None
        if not isinstance(status, dict):
            print(t("daemon.cli.status_damaged", path=str(path)), file=sys.stderr)
            return FAILED
    # l10n-ignore: machine output (JSON)
    # This shape is a pinned contract (fixture compared byte for byte by the extension tests): left as it is.
    print(json.dumps({"schema": "daemon-status.v1", "running": running, "status": status,
                      # With no helper: jobs a person queued that wait for one (the extension then starts it).
                      "waiting_jobs": 0 if running else _waiting_jobs(folder)}, indent=2, ensure_ascii=False))
    return OK


def _waiting_jobs(folder: Path) -> int:
    """Owner jobs waiting in the journal (``idle_jobs.owner_waiting``); reads only, starts nothing."""
    clock = daemon_clock.SystemClock()
    try:
        queue = daemon_queue.JobQueue.open(folder / service.JOURNAL, clock)
    except (daemon_journal.JournalError, OSError, ValueError, KeyError) as exc:
        # A damaged journal stops the helper too; starting one for it would only fail. Said on stderr.
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 0
    return idle_jobs.owner_waiting(queue.entries.values(), clock.now())


def _stop(root: Path) -> int:
    """End the running helper (``locks.stop_holder``): the fix for one whose window or terminal is gone."""
    outcome = locks.stop_holder(service.daemon_folder(root), session_file=service.SESSION)
    if outcome == locks.NOT_STOPPED:
        print(t("daemon.cli.stop.failed"), file=sys.stderr)
        return FAILED
    # Under --json: whether a helper was ended or none was running (both are a clean exit).
    envelope.add_data(stopped=outcome == locks.STOPPED)
    print(t("daemon.cli.stop.done" if outcome == locks.STOPPED else "daemon.cli.not_running"))
    return OK


def _verdict(snap, thresholds) -> dict:
    """Whether a job could start on this one reading, and what blocks it (the admission rules themselves)."""
    decision = admission.decide_single_sample(snap, thresholds)
    blocked = [{"rule": r, "text": t(f"daemon.reason.{r}"), "reading": admission.RULE_READINGS[r],
                **decision.params[r]} for r in decision.reasons]
    return {"would_run": decision.admitted, "blocked_by": blocked,
            "judged_on_one_sample": {
                "cpu": t("daemon.signals.judged_cpu", seconds=f"{thresholds.cpu_window_seconds:.0f}"),
                "gpu_util_pct": t("daemon.signals.judged_gpu", seconds=f"{thresholds.gpu_quiet_seconds:.0f}")},
            # The running daemon alone checks engine and gpu_lock: trying the lock here would take it.
            "not_judged": ["engine", "gpu_lock", *admission.JOB_RULES, t("daemon.signals.vram_need")]}


def _signals(root: Path) -> int:
    """Task 4 check: read every signal once and print it with the start verdict (read only)."""
    reader = signals_windows.default_signals(daemon_clock.SystemClock())
    if reader is None:
        print(t("daemon.cli.no_signals"), file=sys.stderr)
        return FAILED
    snap = reader.read()
    out = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in vars(snap).items()}
    # The thresholds are the user's settings, as the daemon would apply them.
    out.update(_verdict(snap, daemon_settings.load(root).thresholds))
    # Under --json the reading is the envelope's data; without it the bare document is printed as before.
    if envelope.active():
        envelope.add_data(**json.loads(json.dumps(out, default=list)))
        return OK
    # l10n-ignore: machine output (JSON) for the owner's check
    print(json.dumps(out, indent=2, default=list))
    return OK


def main(argv: list[str] | None = None) -> int:
    """Run one daemon action."""
    raw = list(sys.argv[1:] if argv is None else argv)
    # A rejected command line with --json still gets its one document (argparse's own message is its "why").
    args, usage_code = envelope.parse_args(_parser(), raw, lambda argv: "daemon")
    if usage_code is not None:
        return usage_code
    # serve, open, signals and stop take the common --json: text for people to stderr, one envelope on stdout.
    if args.action in ("serve", "open", "signals", "stop") and getattr(args, "json", False):
        return envelope.run_json(f"daemon {args.action}", lambda: _dispatch(args))
    return _dispatch(args)


def _dispatch(args) -> int:
    """Run the parsed action (the body of ``main``, so ``--json`` can wrap it)."""
    root = paths.hub_root(args.settings_dir)
    # jobs / logs / proposals talk to the running helper through its session file; they never start one.
    if args.action in cli_control.GROUPS:
        return cli_control.run(args, root)
    if args.action == "serve":
        return _serve(root, args)
    if args.action == "open":
        return _open(root)
    if args.action == "signals":
        return _signals(root)
    if args.action == "stop":
        return _stop(root)
    return _status_json(root) if args.json else _status(root)


if __name__ == "__main__":
    sys.exit(main())
