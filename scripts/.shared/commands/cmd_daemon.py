#!/usr/bin/env python3
"""Command ``daemon``: the background daemon and its live dashboard (WS11).

Usage:
    py -3 scripts/translate.py daemon serve [--port N] [--no-browser]   # run it; opens the dashboard
    py -3 scripts/translate.py daemon open                              # a new dashboard link
    py -3 scripts/translate.py daemon status                            # the status file as JSON

``serve`` runs until Ctrl+C. It serves the dashboard on 127.0.0.1 only
(D27), keeps the job queue and writes ``status.json``. It runs no model and
contacts no Ollama: jobs wait with the reason "engine" until WS10 provides
the engine. ``open`` asks the running daemon for a one-time link (the token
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
from daemon import api, service  # noqa: E402
from hub.l10n import t  # noqa: E402
from hub.settings import paths  # noqa: E402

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
    sub.add_parser("status", help=t("daemon.cli.status.help"))
    return parser


def _stop_on_term(signum, frame) -> None:
    """SIGTERM (a scheduler or Task Manager ending the process) stops like Ctrl+C, so cleanup runs."""
    raise KeyboardInterrupt


def _serve(root: Path, args) -> int:
    """Run the daemon until Ctrl+C."""
    signal.signal(signal.SIGTERM, _stop_on_term)
    svc = service.Service(root, port=args.port)
    url = svc.start()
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


def main(argv: list[str] | None = None) -> int:
    """Run one daemon action."""
    args = _parser().parse_args(argv)
    root = paths.hub_root(args.settings_dir)
    if args.action == "serve":
        return _serve(root, args)
    if args.action == "open":
        return _open(root)
    return _status(root)


if __name__ == "__main__":
    sys.exit(main())
