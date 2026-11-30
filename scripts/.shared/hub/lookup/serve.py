"""Request and reply lines of ``lookup --serve`` (``docs/contracts/lookup.md``).

One JSON request per input line, one reply per line, flushed, in order. A
bad line or a failed lookup is a reply with ``ok: false``; the loop only
ends when the input ends, because the extension keeps this process alive.
"""
from __future__ import annotations

import json
from typing import TextIO

from hub.l10n import t

from .index import NoFiles, ProjectIndex, UnknownKey

BAD_REQUEST = "lookup.error.bad_request"
UNKNOWN_KEY = "lookup.error.unknown_key"
NO_FILES = "lookup.error.no_files"


def _refusal(ident, key: str, reason: str, line: str) -> dict:
    """A reply that carries a reason instead of an answer."""
    return {"id": ident, "ok": False, "key": key, "error": {"reason_key": reason, "line": line}}


def answer(index: ProjectIndex, request_line: str, warn) -> dict:
    """The reply to one request line."""
    try:
        request = json.loads(request_line)
    except (ValueError, RecursionError):
        request = None
    if not isinstance(request, dict):
        return _refusal(None, "", BAD_REQUEST, t("lookup.error.bad_request"))
    ident = request.get("id")
    # Only a string or an integer can be matched back by the caller (bool is an int in Python).
    if not isinstance(ident, (str, int)) or isinstance(ident, bool):
        ident = None
    key = request.get("key")
    if ident is None or request.get("op") != "key" or not isinstance(key, str) or not key:
        return _refusal(ident, key if isinstance(key, str) else "", BAD_REQUEST, t("lookup.error.bad_request"))
    try:
        found = index.lookup(key)
    except UnknownKey:
        return _refusal(ident, key, UNKNOWN_KEY, t("lookup.error.unknown_key"))
    except NoFiles:
        return _refusal(ident, key, NO_FILES, t("lookup.error.no_files"))
    except Exception as exc:  # noqa: BLE001 - one bad file must not end the long-lived process
        warn(f"{type(exc).__name__}: {exc}")
        return _refusal(ident, key, NO_FILES, t("lookup.error.no_files"))
    return {"id": ident, "ok": True, "key": key, **found}


def serve(index: ProjectIndex, requests: TextIO, replies: TextIO, warn) -> None:
    """Answer every line of *requests* on *replies* until the input ends or the reader goes away."""
    # readline, not iteration: each request must be answered as soon as it arrives.
    for line in iter(requests.readline, ""):
        reply = answer(index, line, warn)
        try:
            # ASCII escapes: a lone surrogate in a catalog value cannot be written as UTF-8,
            # and an escaped reply decodes to the same text.
            replies.write(json.dumps(reply, ensure_ascii=True, separators=(",", ":")) + "\n")  # l10n-ignore: JSON
            replies.flush()
        except (BrokenPipeError, ValueError):
            # The caller closed the pipe; there is nobody left to answer.
            return
