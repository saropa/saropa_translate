"""Links for every message that points the person somewhere (owner rule: a pointer is always clickable).

A catalog text marks the place it points at with the same markup the dashboard and the extension draw:
``[words](tab:problems)`` opens a screen (``[words](tab:languages#files)`` at one
section of it), ``[words](log:last)`` opens the last run log. The words stay the
string's own, so a translation keeps its own wording; only the target id is fixed.

This module is the ONE place that turns that markup (and a path) into something a Python surface can show:

* ``markup``   - left as written. The dashboard and the extension draw it themselves (they read the
  markup out of a JSON field or a child process's output), so a surface that feeds them must not rewrite it.
* ``terminal`` - an OSC 8 hyperlink: the words are clickable in a terminal that supports it.
* ``markdown`` - a Markdown link (a written report).
* ``plain``    - the words followed by the full address in brackets, for a terminal without hyperlinks
  and for a log file, so the place is still named in full and can be copied.

Reads and writes nothing; runs no model.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import TextIO
from urllib.parse import quote

# The extension's id (publisher.name from extension/package.json): every screen and log address starts here.
EXTENSION_ID = "saropa.saropa-translate"
# The VS Code address scheme; the extension opens the screen or log the path names.
URI_BASE = f"vscode://{EXTENSION_ID}"

# Override for the surface: set to markup, terminal or plain to force one (a redirected log that should
# carry full addresses sets "plain"; a test sets whichever it needs).
LINKS_ENV = "SAROPA_LINKS"

MARKUP = "markup"
TERMINAL = "terminal"
MARKDOWN = "markdown"
PLAIN = "plain"
SURFACES = (MARKUP, TERMINAL, MARKDOWN, PLAIN)

# The same pattern the extension (pathLinks.ts TARGET_MARK) and the screens (kit.linkPaths) read.
TARGET_MARK = re.compile(r"\[([^\]\n]+)\]\((tab|log):([\w-]*)(?:#([\w-]*))?\)")

# Terminals known to draw OSC 8 hyperlinks; read from the environment variables each one sets.
_HYPERLINK_TERM_PROGRAMS = {"vscode", "iTerm.app", "WezTerm", "ghostty", "Hyper", "Tabby"}


def target_uri(kind: str, ident: str, section: str | None = None) -> str:
    """The full address of a screen (``tab``, at *section* when named) or of the last run log (``log``)."""
    # The log target takes no id (there is one "last" log); a screen target carries its id.
    if kind == "log":
        return f"{URI_BASE}/openLastLog"
    address = f"{URI_BASE}/openScreen/{quote(ident, safe='')}"
    # The extension's address handler opens the named section (uriHandler.ts).
    return f"{address}?section={quote(section, safe='')}" if section else address


def path_uri(path: str | os.PathLike) -> str:
    """A ``file://`` address for an absolute path (a relative one is made absolute from the working folder)."""
    # as_uri() refuses a relative path, so the path is made absolute first; no filesystem access is needed.
    return Path(os.path.abspath(os.fspath(path))).as_uri()


def supports_hyperlinks(stream: TextIO, environ: dict[str, str] | None = None) -> bool:
    """True when *stream* is a terminal that draws OSC 8 hyperlinks."""
    env = os.environ if environ is None else environ
    # A pipe or file cannot draw a link, and a dumb terminal prints the escape bytes as junk.
    isatty = getattr(stream, "isatty", None)
    if not callable(isatty) or not isatty() or env.get("TERM") == "dumb":
        return False
    # Windows Terminal, the VS Code terminal, iTerm, WezTerm, kitty and VTE (GNOME) terminals support OSC 8.
    if env.get("WT_SESSION") or env.get("KITTY_WINDOW_ID") or env.get("TERM_PROGRAM") in _HYPERLINK_TERM_PROGRAMS:
        return True
    vte = env.get("VTE_VERSION", "")
    return vte.isdigit() and int(vte) >= 5000


def surface_for(stream: TextIO | None = None, environ: dict[str, str] | None = None) -> str:
    """The surface a line written to *stream* is drawn on (default: standard output)."""
    env = os.environ if environ is None else environ
    stream = stream if stream is not None else sys.stdout
    forced = env.get(LINKS_ENV, "").strip().lower()
    # An explicit choice wins over detection (a log file that must carry full addresses, a test).
    if forced in SURFACES:
        return forced
    isatty = getattr(stream, "isatty", None)
    # Output that is not a terminal is read by the dashboard or the extension, which draw the markup
    # themselves; rewriting it here would hide the markup from them. Setting SAROPA_LINKS=plain gets full
    # addresses for a redirected log instead.
    if not callable(isatty) or not isatty():
        return MARKUP
    return TERMINAL if supports_hyperlinks(stream, env) else PLAIN


def osc8(uri: str, words: str) -> str:
    """*words* as an OSC 8 hyperlink to *uri* (the string terminator is ESC backslash)."""
    return f"\x1b]8;;{uri}\x1b\\{words}\x1b]8;;\x1b\\"


def link(words: str, uri: str, surface: str) -> str:
    """One link drawn for *surface*."""
    if surface == TERMINAL:
        return osc8(uri, words)
    if surface == MARKDOWN:
        # A bracket or backslash in the words would end the link early.
        escaped = re.sub(r"([\\\[\]])", r"\\\1", words)
        return f"[{escaped}]({uri})"
    if surface == PLAIN:
        # The words stay readable and the full address follows, so nothing depends on a hyperlink.
        return f"{words} ({uri})"
    return words


def render(text: str, surface: str) -> str:
    """*text* with each ``[words](tab:id)`` / ``[words](log:last)`` drawn for *surface*."""
    # The markup surface is the one the dashboard and the extension read: nothing is rewritten.
    if surface == MARKUP or surface not in SURFACES:
        return text
    return TARGET_MARK.sub(lambda m: link(m.group(1), target_uri(m.group(2), m.group(3), m.group(4)), surface), text)


def plain_words(text: str) -> str:
    """*text* with each markup reduced to its words (a title, a log line, a surface that cannot link)."""
    return TARGET_MARK.sub(r"\1", text)


def for_stream(text: str, stream: TextIO | None = None) -> str:
    """*text* drawn for the surface *stream* is."""
    return render(text, surface_for(stream))


def path_text(path: str | os.PathLike, surface: str, words: str | None = None) -> str:
    """A path named in a message, drawn for *surface*.

    ``markup`` and ``plain`` return the full path itself: the screens and the extension link a path they
    find in text, and a plain surface must print the whole path so it can be copied. A terminal gets a
    hyperlink whose words are the path; a Markdown report gets a Markdown link.
    """
    text = os.fspath(path)
    shown = words or text
    if surface in (TERMINAL, MARKDOWN):
        return link(shown, path_uri(text), surface)
    return shown if words is None else f"{shown} ({text})"


def path_for_stream(path: str | os.PathLike, stream: TextIO | None = None, words: str | None = None) -> str:
    """A path drawn for the surface *stream* is."""
    return path_text(path, surface_for(stream), words)


# An absolute path inside a sentence: a drive path (C:\\x or C:/x) or a rooted POSIX path of two or more parts.
# It must not follow a word character or a slash, so the address inside an existing link (file:///C:/x) and the
# words of a path already drawn as a link are never matched a second time.
_PATH_IN_TEXT = re.compile(r"(?<![\w/\\:.])([A-Za-z]:[\\/][^\s\"'<>|*?\x1b]*|/[\w.~-]+(?:/[\w.~-]+)+)")
# Sentence punctuation that follows a path but is not part of it ("saved to C:\\x\\y.json.").
_PATH_TAIL = ".,;:)]}"


def link_paths(text: str) -> str:
    """*text* with each existing absolute path drawn as a terminal hyperlink (terminal surface only).

    A path is linked only when it exists: a sentence that merely mentions a path-like word is left alone, and
    a link never leads nowhere. A path with a space in it ends at the space, so it stays unlinked (its full text
    is still printed, which is the plain fallback).
    """
    def one(match: re.Match) -> str:
        """The match as a link, or unchanged when it is not a real path."""
        raw = match.group(1)
        found = raw.rstrip(_PATH_TAIL)
        tail = raw[len(found):]
        # Existence is the test: it keeps a "/and/or" or "a:b" in prose from becoming a link.
        try:
            exists = bool(found) and os.path.exists(found)
        except OSError:
            exists = False
        return (osc8(path_uri(found), found) + tail) if exists else raw

    return _PATH_IN_TEXT.sub(one, text)
