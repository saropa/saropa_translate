"""``render``: one translation filled with sample values, per plural form (contract C-D, WOW 5).

Command (``scripts/translate.py render ...``)::

    render --serve                    # JSON lines: one request in, one reply out
    render --json --request FILE      # one request

``--serve`` is the long-lived child the extension keeps for the live
preview: one JSON request per line on stdin, one JSON reply per line on
stdout, flushed after each, in request order; end of input ends it with 0.
Every line gets a reply, even one that is not JSON, so the reader on the
other side never waits for an answer that will not come.

``--request FILE`` answers one request: exit 0 when the reply is ``ok``, 1
when it is not (the reply is still printed), 2 when the file cannot be read.

No model, no network, nothing written. The reply shape is in
``docs/contracts/render.md``; the work is in ``hub/ui_render``.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from hub import ui_render
from hub.l10n import t

from . import _common

NAME = "render"
HELP = "render.help"

# Plain-text labels for the forms when --json is not given (a person at a console).
_STATUS_KEYS = {"ok": "render.text.status.ok", "missing": "render.text.status.missing",
                "wrong": "render.text.status.wrong"}


def configure(parser) -> None:
    """Serve mode or a single request file."""
    # One long-lived process, or one request from a file; never both.
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--serve", action="store_true", help=t("render.opt.serve"))
    mode.add_argument("--request", metavar="FILE", help=t("render.opt.request"))
    parser.add_argument("--json", action="store_true", help=t("render.opt.json"))


def run(args) -> int:
    """Serve until end of input, or answer the one request in the file."""
    if args.serve:
        return serve(sys.stdin, sys.stdout)
    return _one(Path(args.request), bool(args.json))


def reply_line(line: str) -> str:
    """The JSON reply, as one line, for one line of input."""
    try:
        request = json.loads(line)
    except ValueError:
        # Not JSON: no id can be read, so the reply says null (contract).
        reply = ui_render.error_reply(None, ui_render.BAD_REQUEST)
    else:
        reply = ui_render.answer(request)
    # ensure_ascii keeps the line pure ASCII, so no console code page can garble
    # it; JSON readers turn the escapes back into the same characters.
    return json.dumps(reply, ensure_ascii=True, separators=(",", ":"))


def serve(stdin, stdout) -> int:
    """Answer each non-blank line of *stdin* on *stdout*, flushing after every reply."""
    # Bytes when there are bytes: the text layer of a Windows pipe may use a
    # code page instead of UTF-8, which would garble Arabic or Japanese values.
    source = getattr(stdin, "buffer", stdin)
    for raw in iter(source.readline, b"" if source is not stdin else ""):
        line = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
        # Blank lines (a trailing newline, a keep-alive) need no answer.
        if not line.strip():
            continue
        try:
            stdout.write(reply_line(line) + "\n")
            stdout.flush()
        except (BrokenPipeError, OSError, ValueError):
            # The extension went away (closed pipe): nobody is left to answer.
            return _common.OK
    return _common.OK


def _one(path: Path, as_json: bool) -> int:
    """Answer the request in *path*; see the module note for the exit codes."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        # Only an unreadable file is exit 2; an unreadable request is a reply.
        _common.err(t("render.error.file", path=str(path)))
        return _common.USAGE
    try:
        request = json.loads(text)
    except ValueError:
        reply = ui_render.error_reply(None, ui_render.BAD_REQUEST)
    else:
        reply = ui_render.answer(request)
    if as_json:
        _common.print_json(reply)
    else:
        _print_text(reply)
    return _common.OK if reply.get("ok") else _common.FAILED


def _print_text(reply: dict) -> None:
    """The reply in plain lines: one per form, then placeholders and problems."""
    # Not ok: the reason line is the whole answer.
    if not reply.get("ok"):
        _common.err(reply["error"]["line"])
        return
    for form in reply["forms"]:
        status = t(_STATUS_KEYS.get(form["status"], "render.text.status.wrong"))
        # A value without a plural has no category to name.
        if form["category"]:
            print(t("render.text.form", category=form["category"], sample=form["sample"], text=form["text"],
                    status=status))
        else:
            print(t("render.text.plain", text=form["text"], status=status))
    for mark in reply["placeholders"]:
        print(t("render.text.placeholder", name=mark["name"], status=mark["status"]))
    for found in reply["findings"]:
        print(t("render.text.finding", detail=found["detail"]))
