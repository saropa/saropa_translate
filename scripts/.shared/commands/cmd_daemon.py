#!/usr/bin/env python3
"""Command ``daemon``: the background daemon and its live dashboard (WS11).

Usage:
    py -3 scripts/translate.py daemon serve [--port N] [--no-browser]   # run it; opens the dashboard
    py -3 scripts/translate.py daemon open                              # a new dashboard link
    py -3 scripts/translate.py daemon status                            # the status file as JSON
    py -3 scripts/translate.py daemon status --json                     # whether it runs, plus that file
    py -3 scripts/translate.py daemon signals                           # each signal and the start verdict (read only)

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
import signal
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

# Library code lives in scripts/.shared; this file is scripts/.shared/commands/cmd_daemon.py.
_SHARED = Path(__file__).resolve().parents[1]
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))
from daemon import admission, api, locks, service, signals_windows  # noqa: E402
from daemon import settings as daemon_settings  # noqa: E402
from daemon import clock as daemon_clock  # noqa: E402
from hub.l10n import t  # noqa: E402
from hub.settings import paths  # noqa: E402
from hub.translate import jobs as run_jobs  # noqa: E402

OK, FAILED, USAGE = 0, 1, 2


def _parser() -> argparse.ArgumentParser:
    """The command line; help text from the daemon catalog."""
    parser = argparse.ArgumentParser(prog="translate.py daemon", description=t("daemon.cli.help"))
    parser.add_argument("--settings-dir", help=t("daemon.cli.opt.settings_dir"))
    sub = parser.add_subparsers(dest="action", required=True)
    serve = sub.add_parser("serve", help=t("daemon.cli.serve.help"))
    serve.add_argument("--port", type=int, default=0, help=t("daemon.cli.opt.port"))
    serve.add_argument("--no-browser", action="store_true", help=t("daemon.cli.opt.no_browser"))
    sub.add_parser("open", help=t("daemon.cli.open.help"))
    status = sub.add_parser("status", help=t("daemon.cli.status.help"))
    status.add_argument("--json", action="store_true", help=t("daemon.cli.opt.json"))
    sub.add_parser("signals", help=t("daemon.cli.signals.help"))
    return parser


def _stop_on_term(signum, frame) -> None:
    """SIGTERM (a scheduler or Task Manager ending the process) stops like Ctrl+C, so cleanup runs."""
    raise KeyboardInterrupt


def _serve(root: Path, args) -> int:
    """Run the daemon until Ctrl+C."""
    signal.signal(signal.SIGTERM, _stop_on_term)
    clock = daemon_clock.SystemClock()
    keep_awake = signals_windows.Win32KeepAwake() if sys.platform == "win32" else None
    # WS10 run parts: jobs translate through the ladder and write through commit_value.
    parts, _jobs = run_jobs.make_run_parts(root)
    svc = service.Service(root, port=args.port, clock=clock, signals=signals_windows.default_signals(clock),
                          keep_awake=keep_awake, parts=parts)
    try:
        url = svc.start()
    except locks.AlreadyRunning as exc:
        # Task 5: one daemon per user; say which process holds the lock when known.
        pid = (exc.holder or {}).get("pid")
        print(t("daemon.cli.already_running", pid=pid) if pid else t("daemon.cli.already_running_unknown"),
              file=sys.stderr)
        return FAILED
    print(t("daemon.cli.serving", port=svc.port))
    print(t("daemon.cli.link", url=url))
    # The browser gets the one-time link; the token itself is never on screen.
    if not args.no_browser:
        webbrowser.open(url)
    try:
        while True:
            svc.tick()
            time.sleep(service.POLL_SECONDS)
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
    print(t("daemon.cli.link", url=url))
    webbrowser.open(url)
    return OK


def _status(root: Path) -> int:
    """Print the status file."""
    path = service.daemon_folder(root) / service.STATUS
    try:
        print(path.read_text(encoding="utf-8"), end="")
    except OSError:
        print(t("daemon.cli.no_status"), file=sys.stderr)
        return FAILED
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
    print(json.dumps({"schema": "daemon-status.v1", "running": running, "status": status}, indent=2,
                     ensure_ascii=False))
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
    # l10n-ignore: machine output (JSON) for the owner's check
    print(json.dumps(out, indent=2, default=list))
    return OK


def main(argv: list[str] | None = None) -> int:
    """Run one daemon action."""
    args = _parser().parse_args(argv)
    root = paths.hub_root(args.settings_dir)
    if args.action == "serve":
        return _serve(root, args)
    if args.action == "open":
        return _open(root)
    if args.action == "signals":
        return _signals(root)
    return _status_json(root) if args.json else _status(root)


if __name__ == "__main__":
    sys.exit(main())
