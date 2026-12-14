"""Manifest rule: literal user-facing strings in a VS Code extension ``package.json``.

Source: saropa_lints, where 18 contributed strings were literal English
instead of ``%key%`` references, so no ``package.nls.<tag>.json`` could ever
translate them and no key check noticed (the key checks only compare keys
that exist).

Only ``contributes`` is checked: that is the text VS Code draws in the UI.
The top-level ``displayName`` and ``description`` are left to the owner.
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path

from hub.configcheck import files
from hub.configcheck.runner import ConfigFinding, Rule, finding
from hub.spans import brand_list

MANIFEST = "package.json"

# A value VS Code replaces from package.nls*.json: the whole string is %key%.
_REFERENCE = re.compile(r"^%[^%]+%$")

# Contribution fields whose string value VS Code shows to the user.
_TEXT_FIELDS = frozenset({
    "title", "shortTitle", "contextualTitle", "category", "label", "contents", "placeholder",
    "description", "markdownDescription", "deprecationMessage", "markdownDeprecationMessage",
    # languageModelTools / customEditors: VS Code resolves %key% in both and draws them in the UI; a
    # literal one was invisible to this rule while an extension's own manifest localizes them.
    "displayName", "userDescription",
})
# Fields holding a list of such strings.
_LIST_FIELDS = frozenset({"enumDescriptions", "markdownEnumDescriptions", "enumItemLabels"})
# Setting values and schema data: a "title" inside them is data, not UI text.
_DATA_FIELDS = frozenset({"default", "examples", "enum", "const"})


def _extension_manifests(root: Path) -> list[tuple[Path, str, dict]]:
    """(path, text, parsed object) of each ``package.json`` that declares ``engines.vscode``."""
    found = []
    for path in files.walk(root, frozenset({".json"})):
        # Fixture extensions in test folders are not shipped.
        if path.name != MANIFEST or files.is_test_path(files.rel(root, path)):
            continue
        text = files.read_text(path)
        if text is None:
            continue
        try:
            data = json.loads(text)
        except ValueError:
            # A damaged manifest is not this rule's finding; the build already fails on it.
            continue
        engines = data.get("engines") if isinstance(data, dict) else None
        # engines.vscode is what makes an npm package a VS Code extension.
        if isinstance(engines, dict) and "vscode" in engines:
            found.append((path, text, data))
    return found


def _is_literal(value: object) -> bool:
    """True for text a translator would have to translate."""
    # Empty or symbol-only strings have nothing to translate; a bare brand
    # name (category "Saropa Lints") is never translated anyway.
    return (isinstance(value, str) and any(c.isalpha() for c in value)
            and not _REFERENCE.match(value.strip()) and value.strip() not in brand_list.effective(brand_list.SCOPE_PARSER))


def _strings(node: object, where: str, in_views: bool, trail: tuple = ()) -> Iterator[tuple[str, str, tuple]]:
    """(location, literal text, trail) for every user-facing string under *node*.

    *trail* is the same location as a tuple of dict keys and list indexes: a setting named
    ``a.b`` holds a dot of its own, so the dotted location cannot be split back reliably.
    """
    if isinstance(node, list):
        for index, item in enumerate(node):
            yield from _strings(item, f"{where}[{index}]", in_views, (*trail, index))
        return
    if not isinstance(node, dict):
        return
    for key, value in node.items():
        if key in _DATA_FIELDS:
            continue
        here = f"{where}.{key}"
        # "name" is UI text only for a view; elsewhere it is mostly an identifier.
        text_field = key in _TEXT_FIELDS or (in_views and key == "name")
        if text_field and _is_literal(value):
            yield here, value, (*trail, key)
        elif key in _LIST_FIELDS and isinstance(value, list):
            for index, item in enumerate(value):
                if _is_literal(item):
                    yield f"{here}[{index}]", item, (*trail, key, index)
        else:
            # A setting may itself be named "title"; its value is then an object to walk.
            yield from _strings(value, here, in_views or (where == "contributes" and key == "views"), (*trail, key))


# One JSON string token, escapes included. Strings never span lines, so a line scanned from its start tokenizes exactly.
STRING_TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"')


def decode_token(token: str) -> str | None:
    """The text a JSON string token stands for, whatever escaping it uses; None when it is not valid."""
    try:
        value = json.loads(token)
    except ValueError:
        return None
    return value if isinstance(value, str) else None


def split_lines(text: str) -> list[str]:
    """*text* cut at line feeds only, line endings kept.

    ``str.splitlines`` also cuts at U+2028, U+0085 and form feeds, which JSON allows raw inside a string:
    a text holding one was torn over two "lines", could never be found or edited, and shifted every
    later line number away from the editor's.
    """
    return re.findall(r"[^\n]*\n|[^\n]+", text)


def _line_of(lines: list[str], value: str, used: set[int]) -> int | None:
    """First unused 1-based line holding the string *value* in any JSON escaping; None when no line does."""
    for number, line in enumerate(lines, start=1):
        # "used" keeps two equal strings from citing the same line.
        if number in used:
            continue
        # Decoded, not compared as text: a manifest may write é, \/ or raw characters for one string
        # (the old fixed two spellings missed uppercase hex, escaped slashes and ').
        if any(decode_token(m.group()) == value for m in STRING_TOKEN.finditer(line)):
            used.add(number)
            return number
    return None


def literals(text: str, data: dict) -> list[tuple[str, str, int | None, tuple]]:
    """(location, literal text, 1-based line or None, trail) of every contributed literal string of one manifest.

    One place for the walk, so the audit finding and the one-click fix
    (``hub.project_config.manifest_text``) always agree on which strings
    are literal and which line each one sits on.
    """
    lines = split_lines(text)
    # "used" keeps two equal strings from citing the same line.
    used: set[int] = set()
    return [(where, value, _line_of(lines, value, used), trail)
            for where, value, trail in _strings(data.get("contributes"), "contributes", False, ("contributes",))]


def manifests(root: Path) -> list[tuple[Path, str, dict]]:
    """(path, text, parsed object) of each VS Code extension ``package.json`` under *root*."""
    return _extension_manifests(root)


def _check_literals(root: Path) -> list[ConfigFinding]:
    """One finding per contributed literal string."""
    out = []
    for path, text, data in _extension_manifests(root):
        rel = files.rel(root, path)
        for where, value, number, _trail in literals(text, data):
            shown = value if len(value) <= 60 else value[:57] + "..."
            out.append(finding(LITERAL_STRING, f"{rel}:{number}" if number else rel,
                               f"{where}: literal text {shown!r} cannot be translated; use a %key% "
                               "reference into package.nls.json"))
    return out


LITERAL_STRING = Rule(
    rule_id="manifest.literal_string", severity="medium",
    summary="VS Code package.json holds literal user-facing text instead of %key%",
    applies=lambda root: bool(_extension_manifests(root)), check=_check_literals,
    # The same literal-manifest finding was filed for saropa-log-capture (#8)
    # and claude-chat-explorer (E2); the rule detects exactly that problem there.
    audit_refs={"saropa_lints": "saropa_lints #10", "saropa-log-capture": "saropa-log-capture #8",
                "claude-chat-explorer": "claude-chat-explorer E2"})

RULES = [LITERAL_STRING]
