"""Adapter for TypeScript string registries (saropa_drift_advisor extension host, saropa-log-capture).

The English lives in TypeScript object literals such as::

    export const PANEL_STRINGS = {
      'panel.schema.timeline.empty.body': 'No timeline data when the database ' +
        'has no rows yet.',
    };

and each locale's values live in a ``vscode.l10n`` bundle keyed by the
English text (``l10n/bundle.l10n.<tag>.json``). So ``Entry.key`` is the
symbolic registry key, and ``Entry.meta["file_key"]`` is the English text
under which the bundle holds the value; ``render`` takes those bundle keys
(``base.file_key``).

The bug this module exists to avoid: the drift extractor kept only the first
literal of a value concatenated with ``+`` across lines, so the bundle key
was cut at "...when the database " and the full runtime string matched no
key and showed English (config audit section 4, finding 8; log-capture
finding 1 is the same bug). Here a value is the whole chain of string
literals joined by ``+``. A chain that continues with anything other than a
string literal (a variable, a call, a template literal with ``${...}``) is
refused with AdapterReadError instead of being truncated.

Which properties count: ``<key>: <string literal> [+ <string literal>]...``
where the key is a string literal or an identifier, it follows ``{`` or
``,``, and the chain ends at ``,`` or ``}``. Keys of nested object literals
are joined with dots. Anything else (type unions, ternaries, calls) is not a
registry entry and is skipped. Two different values for one key in one file
stop the read; identical repeats are kept once (config audit section 3,
finding 21: duplicates across registries, identical today). A key repeated
across files cannot be seen by one read; the audit reports it
(``MERGED_KEYS``).

Not supported (stops or is skipped, never guessed): regular expression
literals that contain quote characters, computed keys (``[KEY]: ...``).
Real registry files are unverified from the cloud (WS05 task 5, LOCAL).

Config: ``registries`` (glob or list of globs, for example
``extension/src/l10n/strings-*.ts``), ``pattern``
(``l10n/bundle.l10n.{file_tag}.json``), ``locales``, optional ``file_tags``.
"""
from __future__ import annotations

import bisect
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from hub.adapters import base
from hub.adapters._catalog import FlatMessages

# Escape characters of JS string literals and what they stand for.
_SIMPLE_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f", "v": "\v", "0": "\0"}
_QUOTES = "'\"`"
_IDENT_START = "_$"
# One line break as an editor counts it: CRLF, LF or a lone CR.
_LINE_BREAK = re.compile(r"\r\n|\r|\n")
# The registry files of one bundle are merged into one key space at run time,
# so the audit reports a key that two of them define.
MERGED_KEYS = True


@dataclass(frozen=True)
class Token:
    """One lexical token: kind, decoded text (strings) or raw text, and offset."""

    kind: str     # "str", "tmpl" (template with ${...}), "ident", "punct"
    text: str
    pos: int


def _line(source: str, pos: int) -> int:
    """1-based line number of *pos*, for error messages."""
    return source.count("\n", 0, pos) + 1


def _read_escape(source: str, i: int) -> tuple[str, int]:
    """Decode the escape whose backslash is at *i*; return (text, next index)."""
    ch = source[i + 1]
    # Line continuation: backslash-newline contributes nothing.
    if ch in "\r\n":
        end = i + 2
        # CRLF continuation consumes both characters.
        if ch == "\r" and source[end:end + 1] == "\n":
            end += 1
        return "", end
    if ch in _SIMPLE_ESCAPES:
        return _SIMPLE_ESCAPES[ch], i + 2
    # \xHH
    if ch == "x":
        return chr(int(source[i + 2:i + 4], 16)), i + 4
    if ch == "u":
        # \u{X...} code point form.
        if source[i + 2] == "{":
            close = source.index("}", i + 3)
            return chr(int(source[i + 3:close], 16)), close + 1
        return chr(int(source[i + 2:i + 6], 16)), i + 6
    # Any other escaped character stands for itself (\' \" \\ \`).
    return ch, i + 2


def tokenize(source: str, label: str) -> list[Token]:
    """Tokens of a TS file: strings decoded, comments dropped, other code reduced to idents and punct."""
    tokens: list[Token] = []
    i, n = 0, len(source)
    while i < n:
        ch = source[i]
        # Whitespace separates tokens only.
        if ch.isspace():
            i += 1
        # Line comment.
        elif source.startswith("//", i):
            end = source.find("\n", i)
            i = n if end < 0 else end
        # Block comment.
        elif source.startswith("/*", i):
            end = source.find("*/", i + 2)
            # Unclosed comment: the file is cut or not TypeScript.
            if end < 0:
                raise base.AdapterReadError(f"ts_registry: {label}: unclosed comment at line {_line(source, i)}")
            i = end + 2
        elif ch in _QUOTES:
            token, i = _string(source, i, label)
            tokens.append(token)
        elif ch.isalnum() or ch in _IDENT_START:
            start = i
            while i < n and (source[i].isalnum() or source[i] in _IDENT_START):
                i += 1
            tokens.append(Token("ident", source[start:i], start))
        else:
            tokens.append(Token("punct", ch, i))
            i += 1
    return tokens


def _string(source: str, start: int, label: str) -> tuple[Token, int]:
    """Read the string or template literal at *start*."""
    quote = source[start]
    parts: list[str] = []
    i = start + 1
    has_expr = False
    while True:
        # End of file inside a literal: refuse a half-read value.
        if i >= len(source):
            raise base.AdapterReadError(f"ts_registry: {label}: unclosed string at line {_line(source, start)}")
        ch = source[i]
        if ch == "\\":
            try:
                text, i = _read_escape(source, i)
            except (ValueError, IndexError) as exc:  # malformed \x or \u escape
                raise base.AdapterReadError(
                    f"ts_registry: {label}: bad escape at line {_line(source, i)}") from exc
            parts.append(text)
            continue
        # Closing quote ends the literal.
        if ch == quote:
            i += 1
            break
        # Plain quotes cannot span lines (a template literal can).
        if ch == "\n" and quote != "`":
            raise base.AdapterReadError(f"ts_registry: {label}: newline in string at line {_line(source, i)}")
        # Template substitution: the value is not a constant.
        if quote == "`" and source.startswith("${", i):
            has_expr = True
        parts.append(ch)
        i += 1
    return Token("tmpl" if has_expr else "str", "".join(parts), start), i


def registry_strings(source: str, label: str, positions: dict[str, int] | None = None) -> dict[str, str]:
    """``key -> full English`` from every registry property in *source*.

    When *positions* is a dict, it receives ``key -> offset`` of the key token
    of each property (the first one for an identical repeat), so
    :meth:`_Adapter.key_lines` finds lines with the same parse that read the
    values instead of a second, possibly different, text search.
    """
    tokens = tokenize(source, label)
    out: dict[str, str] = {}
    # Names of enclosing object literals opened by a property (None for
    # braces not opened by a property: blocks, top-level literals).
    stack: list[str | None] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        # Brace bookkeeping for nested key names.
        if tok.kind == "punct" and tok.text == "{":
            stack.append(None)
        elif tok.kind == "punct" and tok.text == "}":
            # Unbalanced closing brace: keep going; the stack only names keys.
            if stack:
                stack.pop()
        key = _property_key(tokens, i)
        # Not "<key> :" after "{" or ",": not a registry property.
        if key is None:
            i += 1
            continue
        value_at = i + 2
        # "<key>: {": a nested object; its braces carry this key's name.
        if _is(tokens, value_at, "punct", "{"):
            stack.append(key)
            i = value_at + 1
            continue
        chain, after = _chain(tokens, value_at, label, source)
        # No string literal after the colon: a non-text property.
        if chain is None:
            i = value_at
            continue
        # Chain must end the property; otherwise this was not a registry value.
        if not (_is(tokens, after, "punct", ",") or _is(tokens, after, "punct", "}")):
            i = after
            continue
        full = ".".join([name for name in stack if name] + [key])
        # One key, two texts: ambiguous, stop.
        if full in out and out[full] != chain:
            raise base.AdapterReadError(f"ts_registry: {label}: key {full!r} has two different values")
        out.setdefault(full, chain)
        # Asked for positions: the key token's offset, first definition only (as setdefault keeps it).
        if positions is not None:
            positions.setdefault(full, tok.pos)
        i = after
    return out


def _is(tokens: list[Token], i: int, kind: str, text: str | None = None) -> bool:
    """True when token *i* exists and has *kind* (and *text*)."""
    return i < len(tokens) and tokens[i].kind == kind and (text is None or tokens[i].text == text)


def _property_key(tokens: list[Token], i: int) -> str | None:
    """Key of a property starting at *i* (``key :`` right after ``{`` or ``,``), else None."""
    tok = tokens[i]
    # Keys are string literals or identifiers.
    if tok.kind not in ("str", "ident"):
        return None
    # A property starts right after "{" or ","; this rejects ternaries ("? 'a' : 'b'").
    if i == 0 or not (_is(tokens, i - 1, "punct", "{") or _is(tokens, i - 1, "punct", ",")):
        return None
    # The key is followed by a colon.
    if not _is(tokens, i + 1, "punct", ":"):
        return None
    return tok.text


def _chain(tokens: list[Token], i: int, label: str, source: str) -> tuple[str | None, int]:
    """Join ``'a' + 'b' + ...`` starting at *i*; return (text or None, index after the chain)."""
    # A template with ${...} as a registry value cannot be a constant key.
    if _is(tokens, i, "tmpl"):
        raise base.AdapterReadError(
            f"ts_registry: {label}: template literal with ${{...}} at line {_line(source, tokens[i].pos)}")
    # The value does not start with a string: not a text property.
    if not _is(tokens, i, "str"):
        return None, i
    parts = [tokens[i].text]
    i += 1
    while _is(tokens, i, "punct", "+"):
        # "+ 'more'" continues the constant; anything else would truncate it.
        if _is(tokens, i + 1, "str"):
            parts.append(tokens[i + 1].text)
            i += 2
            continue
        raise base.AdapterReadError(
            f"ts_registry: {label}: value continues with a non-literal at line {_line(source, tokens[i].pos)}")
    return "".join(parts), i


class _Adapter(FlatMessages):
    """Registry reader (English from TS) and bundle renderer (locale values keyed by English)."""

    name = "ts_registry"
    profile = "vscode_l10n"

    def discover(self, root: Path, cfg: Mapping) -> list[base.ResourceRef]:
        """One English ref per registry file, one bundle ref per configured locale."""
        return base.standard_refs(self.name, cfg, base.glob_sources(root, cfg, "registries"))

    def read(self, root: Path, ref: base.ResourceRef, source: base.ResourceRef) -> list[base.Entry]:
        """Registry keys of *source* with the bundle value under each English text."""
        base.check_pair(ref, source)
        data = base.read_bytes(root, source)
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:  # not UTF-8: cannot be read as TypeScript here
            raise base.AdapterReadError(f"ts_registry: {source.path}: not valid UTF-8: {exc}") from exc
        english = registry_strings(text, source.path)
        # The English ref against itself: the value is the English text.
        if ref == source:
            values = {v: v for v in english.values()}
        else:
            values = self.locale_map(self.load(root, ref), ref)
        return [base.Entry(key, en, values.get(en), self.profile, {base.FILE_KEY: en})
                for key, en in english.items()]

    def key_lines(self, root: Path, ref: base.ResourceRef) -> dict[str, int]:
        """``key -> 1-based line``: registry keys in a TS file, English-text keys in a bundle.

        The English refs are TypeScript, which the JSON parser cannot read, so
        they are located by the same tokenizer that reads their values; the
        locale bundles are JSON and use the shared JSON walk.
        """
        # A locale bundle: flat JSON keyed by the English text.
        if not ref.is_source:
            return super().key_lines(root, ref)
        data = base.read_bytes(root, ref)
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:  # same refusal as read(): not UTF-8, not readable here
            raise base.AdapterReadError(f"ts_registry: {ref.path}: not valid UTF-8: {exc}") from exc
        positions: dict[str, int] = {}
        registry_strings(text, ref.path, positions)
        # Line starts once per file: counting from the top for every key is quadratic on large registries.
        # The same breaks as the JSON files (CRLF, LF, lone CR), so both kinds of file agree with the editor.
        starts = [0] + [m.end() for m in _LINE_BREAK.finditer(text)]
        return {key: bisect.bisect_right(starts, pos) for key, pos in positions.items()}


# Module-level contract (C4), so the module itself satisfies the Adapter protocol.
ADAPTER = _Adapter()
name = ADAPTER.name
# WS27 Design 7: region variety files are filled in full; nothing in this adapter proves the app
# falls back to the base language. Proof needed before "base": the project's own loader (the user's choice is the only source).
variety_fallback_default = base.VARIETY_FALLBACK_FULL
discover = ADAPTER.discover
read = ADAPTER.read
render = ADAPTER.render
