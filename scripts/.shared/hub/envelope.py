"""The one machine-output envelope and exit-code table of every ``translate.py`` command.

Single source of truth (coverage doc gap 4). A script, an agent or an SSH session drives the CLI
with ``--json`` and gets exactly ONE JSON document on stdout; everything meant for a person
(progress, banners, summaries) goes to stderr while ``--json`` is set.

The document::

    {"schema": "saropa-cli.v1", "ok": true,  "command": "levels detect", "exit_code": 0,
     "data": {...}, "error": null}
    {"schema": "saropa-cli.v1", "ok": false, "command": "levels detect", "exit_code": 4,
     "data": null, "error": {"what": "...", "why": "...", "fix": "...", "paths": ["/abs/path"]}}

Commands that had their own ``--json`` shape before this module keep it unchanged (the extension
parses those shapes, see ``docs/contracts/``): the envelope is for every command that had none, the
daemon control group, and any new command. A legacy shape may gain ``ok`` and ``command`` fields,
never lose or rename one.

Exit codes (stable; the one table, reused by ``daemon/cli_control.py``):

* 0 ``EXIT_OK``: done.
* 1 ``EXIT_FAILED``: the command ran and refused, or hit an error.
* 2 ``EXIT_USAGE``: the command line was wrong (argparse exits 2 as well).
* 3 ``EXIT_ALREADY_RUNNING``: ``daemon serve`` found another helper holding the lock.
* 4 ``EXIT_NOT_RUNNING``: no background helper answers.
* 5 ``EXIT_NOT_FOUND``: the job, proposal, log or project asked for does not exist.
* 6 ``EXIT_NEEDS_YES``: an irreversible action was asked without ``--yes``; nothing changed.
* 7 ``EXIT_NO_GO_AHEAD``: the owner's go-ahead is missing for this run; nothing changed.
* 130 ``EXIT_STOPPED``: stopped by the person (Ctrl+C), as a shell reports it.
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_ALREADY_RUNNING = 3
EXIT_NOT_RUNNING = 4
EXIT_NOT_FOUND = 5
EXIT_NEEDS_YES = 6
EXIT_NO_GO_AHEAD = 7
EXIT_STOPPED = 130

# Every code a command may return, with the catalog key of its "what to do" sentence. One table so the
# docs, the failure builder and the tests read the same list.
EXIT_CODES: dict[int, str] = {
    EXIT_OK: "envelope.exit.ok",
    EXIT_FAILED: "envelope.exit.failed",
    EXIT_USAGE: "envelope.exit.usage",
    EXIT_ALREADY_RUNNING: "envelope.exit.already_running",
    EXIT_NOT_RUNNING: "envelope.exit.not_running",
    EXIT_NOT_FOUND: "envelope.exit.not_found",
    EXIT_NEEDS_YES: "envelope.exit.needs_yes",
    EXIT_NO_GO_AHEAD: "envelope.exit.no_go_ahead",
    EXIT_STOPPED: "envelope.exit.stopped",
}

SCHEMA = "saropa-cli.v1"
# How many trailing stderr lines become the "why" of a failure that printed its reason but raised nothing.
WHY_LINES = 3

# Data a command contributes while it runs under ``run_json`` (see ``add_data``); None outside it.
_SINK: dict | None = None


def _t(key: str, **fields: object) -> str:
    """Catalog text, loaded on use so importing this module stays cheap."""
    from hub.l10n import t  # noqa: PLC0415

    return t(key, **fields)


def success(command: str, data: Mapping | None = None, *, flat: bool = False) -> dict:
    """The success envelope. *flat* also copies *data* to the top level (a shape that predates the envelope)."""
    doc: dict = {"schema": SCHEMA, "ok": True, "command": command, "exit_code": EXIT_OK,
                 "data": dict(data) if data is not None else {}, "error": None}
    # Backward compatibility: the daemon group printed its fields at the top level before the envelope existed.
    if flat and data:
        for key, value in data.items():
            doc.setdefault(key, value)
    return doc


def failure(command: str, code: int, what: str, why: str = "", fix: str = "",
            paths: list[Path | str] | None = None, *, legacy_todo: bool = False) -> dict:
    """The failure envelope: what failed, why, what to do, and the absolute paths involved."""
    shown = [str(Path(p).resolve()) for p in paths or []]
    error = {"what": what, "why": why, "fix": fix, "paths": shown}
    # The daemon group's earlier failures named the fix ``todo``; keep that key beside ``fix``.
    if legacy_todo:
        error["todo"] = fix
    return {"schema": SCHEMA, "ok": False, "command": command, "exit_code": int(code), "data": None, "error": error}


def dumps(doc: Mapping) -> str:
    """One document as text: UTF-8 friendly, indented, and never raising on a stray path or date."""
    # l10n-ignore: machine output (JSON)
    return json.dumps(doc, indent=2, ensure_ascii=False, default=str)


def active() -> bool:
    """True while a command runs under ``run_json`` (its human text is on stderr and it may add data)."""
    return _SINK is not None


def add_data(**fields: object) -> None:
    """Contribute structured result fields to the running command's envelope; a no-op outside ``--json``."""
    if _SINK is not None:
        _SINK.update(fields)


class _Tee(io.TextIOBase):
    """A stderr stand-in that keeps what was said, so a failure's reason can be quoted in the envelope."""

    def __init__(self, real) -> None:
        """Wrap the real stderr; text still reaches it unchanged."""
        self.real = real
        self.kept: list[str] = []

    def write(self, text: str) -> int:
        """Pass the text on and remember it."""
        self.kept.append(text)
        return self.real.write(text)

    def flush(self) -> None:
        """Flush the real stream."""
        self.real.flush()

    def lines(self) -> list[str]:
        """The non-empty lines written so far."""
        return [ln.strip() for ln in "".join(self.kept).splitlines() if ln.strip()]


def fix_for(code: int) -> str:
    """The plain "what to do" sentence for an exit code; the generic one for a code outside the table."""
    # Literal keys, so the catalog key checkers see each one.
    keys = {EXIT_FAILED: "envelope.fix.failed", EXIT_USAGE: "envelope.fix.usage",
            EXIT_ALREADY_RUNNING: "envelope.fix.already_running", EXIT_NOT_RUNNING: "envelope.fix.not_running",
            EXIT_NOT_FOUND: "envelope.fix.not_found", EXIT_NEEDS_YES: "envelope.fix.needs_yes",
            EXIT_NO_GO_AHEAD: "envelope.fix.no_go_ahead", EXIT_STOPPED: "envelope.fix.stopped"}
    return _t(keys.get(code, "envelope.fix.failed"))


def emit(doc: Mapping, stream=None) -> None:
    """Print the one document on stdout (or *stream*)."""
    print(dumps(doc), file=stream or sys.stdout)


def run_json(command: str, run: Callable[[], int | None], *, out=None) -> int:
    """Run *run* with its human text on stderr, then print ONE envelope on stdout; returns the exit code.

    Why: a consumer parses stdout whole, so nothing else may reach it. stdout is pointed at stderr for the
    call, and the document goes to the real stdout (*out*, for tests) afterwards. A command that fails with a
    message on stderr (the hub's convention) gets that message as the ``why``; one that raises gets the
    exception, so no failure leaves stdout empty.
    """
    global _SINK  # noqa: PLW0603 - the sink is per run, restored below
    real_out = out or sys.stdout
    tee = _Tee(sys.stderr)
    previous, _SINK = _SINK, {}
    code: int = EXIT_OK
    crash: BaseException | None = None
    try:
        with contextlib.redirect_stdout(tee.real), contextlib.redirect_stderr(tee):
            try:
                code = int(run() or 0)
            except SystemExit as exc:
                # A command (or argparse) ended the process on purpose: its code stands.
                code = exc.code if isinstance(exc.code, int) else (EXIT_OK if exc.code is None else EXIT_FAILED)
            except KeyboardInterrupt:
                code = EXIT_STOPPED
            except Exception as exc:  # noqa: BLE001 - the envelope reports it; a JSON consumer must not get a traceback alone
                code, crash = EXIT_FAILED, exc
        data = dict(_SINK)
    finally:
        _SINK = previous
    if code == EXIT_OK:
        doc = success(command, data)
    else:
        lines = tee.lines()
        why = f"{type(crash).__name__}: {crash}" if crash is not None else " ".join(lines[-WHY_LINES:])
        doc = failure(command, code, _t("envelope.what_failed", command=command, code=code), why, fix_for(code))
        # Whatever the command managed to collect before it failed is still useful to the caller.
        if data:
            doc["data"] = data
    print(dumps(doc), file=real_out)
    return code


def parse_args(parser, argv, command_of: Callable[[list[str]], str], *, out=None):
    """Parse *argv*; returns ``(args, None)``, or ``(None, exit code)`` after printing the usage envelope.

    Only a command line that asks for ``--json`` is intercepted: argparse's ``error:`` line (kept from its
    stderr text) becomes the envelope's ``why``, so a script that mistyped a flag still gets one document on
    stdout. ``--help`` (exit 0) and every other command line behave exactly as before.
    """
    if "--json" not in argv:
        return parser.parse_args(argv), None
    tee = _Tee(sys.stderr)
    try:
        with contextlib.redirect_stderr(tee):
            return parser.parse_args(argv), None
    except SystemExit as exc:
        # Help and version exit 0 and are not failures; leave them alone.
        if exc.code in (0, None):
            raise
        lines = tee.lines()
        error_line = next((ln for ln in reversed(lines) if "error:" in ln), lines[-1] if lines else "")
        return None, usage_failure(command_of(argv), int(exc.code), error_line, out=out)


def usage_failure(command: str, code: int, detail: str, *, out=None) -> int:
    """The envelope for a command line argparse rejected (argparse already printed its usage on stderr)."""
    doc = failure(command, code or EXIT_USAGE, _t("envelope.what_usage", command=command or "translate.py"),
                  detail, fix_for(EXIT_USAGE))
    print(dumps(doc), file=out or sys.stdout)
    return int(doc["exit_code"])
