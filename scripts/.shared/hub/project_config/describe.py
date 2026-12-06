"""A suggested product description, read from the project's own files (no model).

Why: every translation request used to say only "for a software product".
The project's ``context.description`` setting replaces that with what the
product is; to spare a person from writing it from nothing, the settings
screen offers a suggestion they accept or edit. The suggestion is plain file
reading, never a model run, in this order (first found wins):

1. ``pubspec.yaml`` ``description:`` (Flutter and Dart projects);
2. ``package.json`` ``"description"`` (Node, VS Code extensions);
3. the first prose paragraph of ``README.md`` (headings, badges, images,
   HTML, lists, quotes and code are skipped).

The text is cut to the setting's limit (``schema.MAX_DESCRIPTION``) at the
last full sentence, else the last word, so a suggestion always validates.
Nothing here writes anything.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .schema import MAX_DESCRIPTION

# Where each suggestion came from; the screen names the file, so a person knows what was read.
SOURCE_PUBSPEC = "pubspec.yaml"
SOURCE_PACKAGE = "package.json"
SOURCE_README = "README.md"
# Read at most this much of a file: a description is near the top, and a huge file must not stall a check.
_MAX_READ = 256 * 1024
# A README line that is not prose: heading, badge or image, HTML, list item, quote, table, rule or fence.
_NOT_PROSE = re.compile(r"^\s*(#|!\[|\[!\[|<|[-*+]\s|\d+[.)]\s|>|\||---|===|```|~~~)")
# Markdown links and emphasis, reduced to their words. A single "_" is kept: it is part of names such as
# saropa_translate far more often than it is emphasis.
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_EMPHASIS = re.compile(r"(\*\*|__|\*|`)")


def _read(path: Path) -> str | None:
    """The start of a text file, or None when it is missing or unreadable (a suggestion is never required)."""
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            return handle.read(_MAX_READ)
    except OSError:
        return None


def _clean(text: str) -> str:
    """One line: whitespace runs (line breaks included) become one space, edges trimmed."""
    return " ".join(text.split())


def _fit(text: str) -> str:
    """*text* within ``MAX_DESCRIPTION``: cut after the last full sentence that fits, else the last word."""
    if len(text) <= MAX_DESCRIPTION:
        return text
    head = text[:MAX_DESCRIPTION]
    end = max(head.rfind(". "), head.rfind("! "), head.rfind("? "))
    # A sentence end that keeps a useful part reads better than a word cut.
    if end > MAX_DESCRIPTION // 3:
        return head[:end + 1]
    return head.rsplit(" ", 1)[0].rstrip(",;:")


def _pubspec(folder: Path) -> str | None:
    """``description:`` of pubspec.yaml, single-line or a folded/literal block (``>`` or ``|``)."""
    text = _read(folder / SOURCE_PUBSPEC)
    if text is None:
        return None
    lines = text.splitlines()
    for i, line in enumerate(lines):
        # Top-level key only: a nested "description:" belongs to something else (a dependency's map).
        match = re.match(r"^description:\s*(.*)$", line)
        if not match:
            continue
        value = match.group(1).strip()
        # A block scalar: the indented lines under the key are the text.
        if value[:1] in (">", "|"):
            parts = []
            for nxt in lines[i + 1:]:
                if nxt.strip() and not nxt[:1].isspace():
                    break
                parts.append(nxt.strip())
            value = " ".join(p for p in parts if p)
        # Quoted scalar: the quotes are YAML syntax, not part of the text.
        elif len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        value = _clean(value)
        return value or None
    return None


def _package(folder: Path) -> str | None:
    """``"description"`` of package.json, when it is non-empty text."""
    text = _read(folder / SOURCE_PACKAGE)
    if text is None:
        return None
    try:
        data = json.loads(text)
    except ValueError:
        return None
    value = data.get("description") if isinstance(data, dict) else None
    # A placeholder key (%description%) is a localized manifest entry, not the text itself.
    if not isinstance(value, str) or (value.startswith("%") and value.endswith("%")):
        return None
    return _clean(value) or None


def _readme(folder: Path) -> str | None:
    """The first prose paragraph of README.md: consecutive plain lines after any heading, badges or code."""
    text = _read(folder / SOURCE_README)
    if text is None:
        return None
    paragraph: list[str] = []
    fenced = False
    for line in text.splitlines():
        # Code blocks are skipped whole: their lines can look like prose.
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            continue
        if fenced:
            continue
        if not line.strip() or _NOT_PROSE.match(line):
            # The first paragraph ends at a blank or non-prose line; before it, such lines are skipped.
            if paragraph:
                break
            continue
        paragraph.append(line.strip())
    if not paragraph:
        return None
    words = _EMPHASIS.sub("", _LINK.sub(r"\1", " ".join(paragraph)))
    return _clean(words) or None


def suggest(folder: Path) -> dict | None:
    """``{"text": ..., "source": ...}`` from the project's own files, or None when none has a description."""
    for source, read in ((SOURCE_PUBSPEC, _pubspec), (SOURCE_PACKAGE, _package), (SOURCE_README, _readme)):
        value = read(Path(folder))
        # The first file with a description wins; later ones are not read.
        if value:
            return {"text": _fit(value), "source": source}
    return None
