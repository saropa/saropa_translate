"""Shared machinery of the format scanners: options, source files, call matching.

Every format module (``dart``, ``ts_l10n``, ``nls``, ``ts_bundle``, ``web``,
``html_hash``) builds on these helpers and adds only its own patterns, so a
pattern for one format lives in one module (WS23 "Scanner approach").

Read-only by construction: this module opens source files for reading and
nothing else. It never runs project code, builds or tests (WS23 rulings,
same rule as WS06).
"""
from __future__ import annotations

import bisect
import fnmatch
import functools
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from hub.adapters import base
from hub.keyscan import _lex
from hub.keyscan.model import MAX_EXPRESSION, REFERENCE_FILES_CAP, DynamicCall, KeyScanError, KeyUse, SourceScan

# Config keys of a resource's ``key_scan`` section, in one place.
CFG_SECTION = "key_scan"
CFG_SOURCES = "sources"
CFG_EXCLUDE = "exclude"
CFG_ACCESSORS = "accessors"
CFG_FUNCTIONS = "functions"
CFG_ENGLISH_FUNCTIONS = "english_functions"
CFG_DYNAMIC_KEYS = "dynamic_keys"
CFG_ENABLED = "enabled"
# Folders no default glob should descend into: dependencies and build output
# hold other packages' calls, which would be reported as this project's.
DEFAULT_EXCLUDE = ("**/node_modules/**", "**/.dart_tool/**", "**/build/**", "**/out/**", "**/dist/**")
# Tokens that, right before a matched name, mean a declaration, not a call.
_DECLARATION_WORDS = {"function", "def", "class", "interface", "new"}
_WS = re.compile(r"\s+")
# Word-like pieces of a string literal that can be a key: identifiers and
# dotted, dashed, colon or slash keys ("status.idle", "panel/title").
_STRING_PIECE = re.compile(r"[\w$.\-:/]+")
# Edge characters of a piece that cannot end a key ("status.idle." in prose).
_PIECE_EDGES = ".-:/"


@dataclass(frozen=True)
class SourceFile:
    """One source file: path relative to the project root and its text."""

    path: str
    text: str


@dataclass(frozen=True)
class ScanOptions:
    """The resource's ``key_scan`` config, normalized (see :func:`options_from`)."""

    sources: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    accessors: tuple[str, ...] = ()
    functions: tuple[str, ...] = ()
    english_functions: tuple[str, ...] = ()
    dynamic_keys: tuple[str, ...] = ()
    enabled: bool = True
    extra: Mapping[str, object] = field(default_factory=dict)  # format-specific keys (html_hash)


def _names(section: Mapping, key: str) -> tuple[str, ...]:
    """A list of non-empty strings under *key*, or a config error."""
    raw = section.get(key, [])
    # A bare string would iterate as characters.
    if isinstance(raw, str) or not isinstance(raw, Iterable):
        raise KeyScanError(f"key_scan.{key} must be a list of strings")
    out = []
    for item in raw:
        # Empty names would match every token.
        if not isinstance(item, str) or not item.strip():
            raise KeyScanError(f"key_scan.{key} entries must be non-empty strings, got {item!r}")
        out.append(item.strip())
    return tuple(out)


def options_from(cfg: Mapping) -> ScanOptions:
    """Options from one resource config; a missing section means all defaults."""
    section = cfg.get(CFG_SECTION) or {}
    # The section is optional; when present it must be an object.
    if not isinstance(section, Mapping):
        raise KeyScanError("key_scan must be an object")
    sources = section.get(CFG_SOURCES, [])
    # One glob or a list, like the adapters' glob keys.
    sources = [sources] if isinstance(sources, str) else sources
    enabled = section.get(CFG_ENABLED, True)
    # A truthy string such as "false" must not enable the scan by accident.
    if not isinstance(enabled, bool):
        raise KeyScanError("key_scan.enabled must be true or false")
    known = {CFG_SOURCES, CFG_EXCLUDE, CFG_ACCESSORS, CFG_FUNCTIONS, CFG_ENGLISH_FUNCTIONS,
             CFG_DYNAMIC_KEYS, CFG_ENABLED}
    return ScanOptions(sources=_names({CFG_SOURCES: sources}, CFG_SOURCES),
                       exclude=_names(section, CFG_EXCLUDE),
                       accessors=_names(section, CFG_ACCESSORS),
                       functions=_names(section, CFG_FUNCTIONS),
                       english_functions=_names(section, CFG_ENGLISH_FUNCTIONS),
                       dynamic_keys=_names(section, CFG_DYNAMIC_KEYS),
                       enabled=enabled,
                       extra={k: v for k, v in section.items() if k not in known})


# ----- source files -------------------------------------------------------


def _excluded(rel: str, patterns: Sequence[str]) -> bool:
    """True when *rel* matches an exclude glob (``**/`` also matches at the root)."""
    for pattern in patterns:
        # fnmatch's "*" crosses "/", so "**/x/**" needs a root-level variant
        # for "x/a.ts", which has no leading folder.
        candidates = [pattern, pattern[3:]] if pattern.startswith("**/") else [pattern]
        if any(fnmatch.fnmatchcase(rel, c) for c in candidates):
            return True
    return False


def source_paths(root: Path, globs: Sequence[str]) -> list[str]:
    """Relative paths of the files under *root* matching *globs*, sorted; nothing excluded or read."""
    found: set[str] = set()
    for pattern in globs:
        try:
            rel = base.relative_path(pattern, "key_scan.sources")
        except base.AdapterConfigError as exc:  # absolute path or "..": outside the project
            raise KeyScanError(str(exc)) from exc
        for path in Path(root).glob(rel):
            # Folders can match a glob; only files hold code.
            if path.is_file():
                found.add(path.relative_to(root).as_posix())
    return sorted(found)


def source_files(root: Path, globs: Sequence[str], exclude: Sequence[str],
                 paths: Sequence[str] | None = None) -> list[SourceFile]:
    """Files under *root* matching *globs* minus *exclude*, read as UTF-8, sorted by path.

    *paths*, when given, is :func:`source_paths` of the same globs, so a
    caller that needs the unfiltered list too does not glob the tree twice.

    An unreadable or undecodable file stops the scan (:class:`KeyScanError`):
    skipping it would report its keys as unused.
    """
    out = []
    for rel in source_paths(root, globs) if paths is None else paths:
        # Excluded after globbing so an explicit source glob can still be narrowed.
        if _excluded(rel, exclude):
            continue
        try:
            text = (Path(root) / rel).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            raise KeyScanError(f"cannot read source file {rel}: {exc}") from exc
        out.append(SourceFile(rel, text))
    return out


@functools.lru_cache(maxsize=1024)
def _tokens_cached(text: str, lang: str) -> tuple[_lex.Token, ...]:
    """Tokens of one source text, kept for the run.

    A project with many catalogs read by the same code (this hub has 40) scans
    the same files once per catalog; lexing each file once instead of 40 times
    is the difference between seconds and minutes. Keyed by the text itself, so
    a changed file is never served stale.
    """
    return tuple(_lex.tokenize(text, lang))


def tokens_of(file: SourceFile, lang: str) -> list[_lex.Token]:
    """Tokens of *file*, with a lexer failure turned into a scan error naming the file.

    A ``.py`` file is always read with the Python lexer, whatever *lang* the
    format scanner asked for: a project (this hub) reads its catalogs from
    Python and JavaScript in one resource, and TS string rules would choke on
    the apostrophes in Python comments.
    """
    try:
        return list(_tokens_cached(file.text, _lex.PY if file.path.endswith(".py") else lang))
    except _lex.LexError as exc:
        raise KeyScanError(f"cannot parse {file.path}: {exc}") from exc


# ----- calls --------------------------------------------------------------


@dataclass(frozen=True)
class Call:
    """A matched call: the name, its first argument's tokens and where it is."""

    name: str
    args: list[_lex.Token]   # first argument, comments removed
    line: int
    end: int                 # token index after the first argument


def split_name(name: str) -> list[str]:
    """``vscode.l10n.t`` -> ``["vscode", ".", "l10n", ".", "t"]`` (token texts)."""
    parts = name.split(".")
    out: list[str] = []
    for i, part in enumerate(parts):
        # Every segment must be an identifier, or the name can never match a token run.
        if not part or not all(ch.isalnum() or ch in "_$" for ch in part):
            raise KeyScanError(f"function or accessor name {name!r} is not a dotted identifier")
        if i:
            out.append(".")
        out.append(part)
    return out


def match_at(tokens: Sequence[_lex.Token], i: int, texts: Sequence[str]) -> int:
    """Index after *texts* matched from token *i* (``?.`` matches ``.``), or -1."""
    j = i
    for text in texts:
        # Out of tokens before the name ended.
        if j >= len(tokens):
            return -1
        tok = tokens[j]
        same = tok.text == text and tok.kind in (_lex.IDENT, _lex.PUNCT)
        # Optional chaining reads like a plain member access.
        if not same and not (text == "." and tok.text == "?."):
            return -1
        j += 1
    return j


def _starts_name(tokens: Sequence[_lex.Token], i: int) -> bool:
    """True when token *i* can start a name: not a member of something else, not a declaration."""
    # First token of the file.
    if i == 0:
        return True
    prev = tokens[i - 1]
    # "x.t(" is not the function "t"; "function t(" declares it.
    if prev.kind == _lex.PUNCT and prev.text in (".", "?."):
        return False
    return not (prev.kind == _lex.IDENT and prev.text in _DECLARATION_WORDS)


def argument(tokens: Sequence[_lex.Token], j: int) -> tuple[list[_lex.Token], int]:
    """Tokens of the argument starting at *j* (after "(" or ","), and the index of its "," or ")"."""
    depth = 0
    args: list[_lex.Token] = []
    while j < len(tokens):
        tok = tokens[j]
        if tok.kind == _lex.PUNCT:
            # End of the argument at the call's own level.
            if depth == 0 and tok.text in ",)":
                return args, j
            if tok.text in "([{":
                depth += 1
            elif tok.text in ")]}":
                depth -= 1
        # Comments are not part of the expression.
        if tok.kind != _lex.COMMENT:
            args.append(tok)
        j += 1
    # File ended inside the call: report what was read.
    return args, j


def _reference_names(tok: _lex.Token) -> list[str]:
    """Names a token can refer to a key by: an identifier, or a string's text and its word pieces."""
    # Numbers lex as identifiers but never name a key.
    if tok.kind == _lex.IDENT:
        return [] if tok.text[:1].isdigit() else [tok.text]
    # Literal text: the whole value (English-text keys) and each key-like piece in it.
    if tok.kind in (_lex.STR, _lex.TMPL) and tok.text:
        pieces = [p.strip(_PIECE_EDGES) for p in _STRING_PIECE.findall(tok.text)]
        # The raw piece is kept too, so a literal "status." still matches a key built from it.
        return [tok.text] + [p for p in pieces if p] + _STRING_PIECE.findall(tok.text)
    return []


def add_references(result: SourceScan, file: SourceFile, tokens: Sequence[_lex.Token]) -> None:
    """Record every name *file* still mentions in code (comments left out) in ``result.references``.

    The removal safety net reads this: a key reached by a pattern no scanner
    knows (a renamed accessor, a member call, a key list) still appears here
    by name, so it is reported as possibly used instead of unused.
    """
    seen: set[str] = set()
    refs = result.references
    for tok in tokens:
        kind = tok.kind
        # Punctuation names nothing; comments mention names without using them.
        if kind == _lex.PUNCT or kind == _lex.COMMENT:
            continue
        # Most identifiers of a file are repeats: dropped before a list is built for them
        # (fix for a slow project check, which asks this of every token of every file).
        if kind == _lex.IDENT and tok.text in seen:
            continue
        for name in _reference_names(tok):
            # First place per file only: the net needs which files, not every line.
            if name in seen:
                continue
            seen.add(name)
            places = refs.setdefault(name, [])
            # Capped: a common identifier in thousands of files needs only a few.
            if len(places) < REFERENCE_FILES_CAP:
                places.append((file.path, tok.line))


_RAW_NAME = re.compile(r"[A-Za-z_$][\w$]*")


def add_text_references(result: SourceScan, root: Path, globs: Sequence[str], exclude: Sequence[str],
                        skip: Iterable[str]) -> None:
    """Record names from files outside the scanned sources (tests) in ``result.references``.

    These files never count as uses; they only keep a key out of removal:
    a key a test still reads would break the test if removed. Read leniently
    (bad bytes replaced, no lexer) because a test file the lexer cannot read
    must not stop the scan, and a comment match only makes removal stricter.
    """
    skip = set(skip)
    refs = result.references
    found: set[str] = set()
    for pattern in globs:
        for path in Path(root).glob(pattern):
            rel = path.relative_to(root).as_posix()
            # Only files, not ones already scanned (their tokens are recorded), not excluded ones.
            if path.is_file() and rel not in skip and not _excluded(rel, exclude):
                found.add(rel)
    for rel in sorted(found):
        try:
            text = (Path(root) / rel).read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            # Unreadable extra file: the scan of the real sources still stands.
            continue
        seen: set[str] = set()
        # Newline offsets once per file, so each line lookup is a binary search.
        newlines = [i for i, ch in enumerate(text) if ch == "\n"]
        for match in list(_RAW_NAME.finditer(text)) + list(_STRING_PIECE.finditer(text)):
            name = match.group(0).strip(_PIECE_EDGES)
            # First place per file, as add_references does.
            if not name or name in seen:
                continue
            seen.add(name)
            places = refs.setdefault(name, [])
            if len(places) < REFERENCE_FILES_CAP:
                # The line, so the person checking the key can open the place.
                places.append((rel, bisect.bisect_right(newlines, match.start() - 1) + 1))


def without_comments(tokens: Sequence[_lex.Token]) -> list[_lex.Token]:
    """Tokens minus comments (for patterns that look at neighbors)."""
    return [t for t in tokens if t.kind != _lex.COMMENT]


def find_calls(tokens: Sequence[_lex.Token], names: Iterable[str]) -> list[Call]:
    """Every call ``<name>(<first arg>...`` of one of *names*; zero-argument calls are skipped."""
    patterns = sorted({n: split_name(n) for n in names}.items(), key=lambda kv: -len(kv[1]))
    code = without_comments(tokens)
    calls: list[Call] = []
    i = 0
    while i < len(code):
        matched = False
        # Longest names first, so "vscode.l10n.t" wins over "t".
        for name, texts in patterns:
            after = match_at(code, i, texts) if _starts_name(code, i) else -1
            # The name must be followed by "(" to be a call.
            if after < 0 or after >= len(code) or code[after].text != "(" or code[after].kind != _lex.PUNCT:
                continue
            args, end = argument(code, after + 1)
            # "t()" looks nothing up.
            if args:
                calls.append(Call(name, args, code[i].line, end))
            i = after + 1
            matched = True
            break
        # No name starts here; try the next token.
        if not matched:
            i += 1
    return calls


# ----- argument classification --------------------------------------------


def literal_chain(args: Sequence[_lex.Token], *, adjacent: bool) -> tuple[str | None, str]:
    """``(value, prefix)`` of an argument made of string literals.

    *value* is the joined text when the whole argument is constant strings
    joined by ``+`` (or written next to each other, when *adjacent*: Dart);
    otherwise None, and *prefix* is the literal text the key starts with.
    """
    parts: list[str] = []
    expect_str = True
    for k, tok in enumerate(args):
        if expect_str:
            if tok.kind == _lex.STR:
                parts.append(tok.text)
                expect_str = False
                continue
            # A substitution: only the text before it is known.
            if tok.kind == _lex.TMPL:
                return None, "".join(parts) + tok.text
            return None, "".join(parts)
        # Between literals: "+", or nothing in Dart.
        if tok.kind == _lex.PUNCT and tok.text == "+":
            expect_str = True
            continue
        if adjacent and tok.kind in (_lex.STR, _lex.TMPL):
            expect_str = True
            # Re-read this token as the next literal.
            value, prefix = literal_chain(args[k:], adjacent=adjacent)
            return (None if value is None else "".join(parts) + value), "".join(parts) + prefix
        # Anything else after a literal: a call, member access or operator.
        return None, "".join(parts)
    # Ended right after "+": not a complete expression.
    if expect_str:
        return None, "".join(parts)
    return "".join(parts), "".join(parts)


def object_message(args: Sequence[_lex.Token]) -> tuple[str | None, str]:
    """The ``message`` literal of ``{message: '...', comment: ...}`` (``vscode.l10n.t`` object form)."""
    # Only an object literal has a message property.
    if not args or args[0].text != "{" or args[0].kind != _lex.PUNCT:
        return None, ""
    depth = 0
    for k, tok in enumerate(args):
        if tok.kind == _lex.PUNCT and tok.text in "([{":
            depth += 1
        elif tok.kind == _lex.PUNCT and tok.text in ")]}":
            depth -= 1
        # "message:" at the object's own level.
        elif depth == 1 and tok.text == "message" and tok.kind in (_lex.IDENT, _lex.STR) \
                and k + 1 < len(args) and args[k + 1].text == ":":
            value_tokens, _end = argument(args, k + 2)
            # argument() stops at "," only; the object's "}" is in the tokens.
            if value_tokens and value_tokens[-1].text == "}":
                value_tokens = value_tokens[:-1]
            return literal_chain(value_tokens, adjacent=False)
    return None, ""


def expression_text(file: SourceFile, args: Sequence[_lex.Token]) -> str:
    """Source text of the argument, whitespace collapsed and cut to MAX_EXPRESSION."""
    # Min and max, not first and last: tokens of a substitution body follow
    # their literal's token but end inside it ("'voiceLex$index'").
    start = min(tok.start for tok in args)
    end = max(tok.end for tok in args)
    text = _WS.sub(" ", file.text[start:end]).strip()
    # Long expressions (minified code) are cut so a report line stays readable.
    if len(text) > MAX_EXPRESSION:
        return text[:MAX_EXPRESSION - 3] + "..."
    return text


def marker_lines(tokens: Sequence[_lex.Token], marker: str) -> set[int]:
    """Lines that carry a comment containing *marker* (for example ``l10n:passthrough``)."""
    return {t.line for t in tokens if t.kind == _lex.COMMENT and marker in t.text}


def conditional_literals(args: Sequence[_lex.Token], *, adjacent: bool) -> list[str] | None:
    """Every key an argument can take when it chooses between literals, or None.

    ``cond ? "a" : "b"`` (TS, JS) and ``"a" if cond else "b"`` (Python) name
    one of two fixed keys at run time. Both are read, so both count as used.
    Nested choices are followed; a branch that is not a constant string makes
    the whole argument dynamic (None), exactly as a plain computed argument.
    """
    depth = 0
    question = colon = -1
    pending = 0
    py_if = py_else = -1
    for k, tok in enumerate(args):
        if tok.kind == _lex.PUNCT:
            if tok.text in "([{":
                depth += 1
            elif tok.text in ")]}":
                depth -= 1
            elif depth == 0 and tok.text == "?":
                if question < 0:
                    question = k
                pending += 1
            elif depth == 0 and tok.text == ":" and question >= 0 and colon < 0:
                # The first ":" that closes the first "?" (nested "?" are counted off).
                pending -= 1
                if pending == 0:
                    colon = k
        elif depth == 0 and tok.kind == _lex.IDENT and tok.text == "if" and py_if < 0 and k:
            py_if = k
        elif depth == 0 and tok.kind == _lex.IDENT and tok.text == "else" and py_if >= 0 and py_else < 0:
            py_else = k
    if 0 <= question < colon:
        branches = [args[question + 1:colon], args[colon + 1:]]
    elif 0 < py_if < py_else:
        branches = [args[:py_if], args[py_else + 1:]]
    else:
        return None
    values: list[str] = []
    for branch in branches:
        value, _prefix = literal_chain(branch, adjacent=adjacent)
        if value is None:
            # A nested choice in this branch.
            nested = conditional_literals(branch, adjacent=adjacent)
            if nested is None:
                return None
            values.extend(nested)
        else:
            values.append(value)
    return values


def classify_calls(file: SourceFile, calls: Iterable[Call], *, adjacent: bool = False,
                   allow_object: bool = False, english: bool = False,
                   skip_lines: set[int] | None = None) -> tuple[list[KeyUse], list[DynamicCall]]:
    """Split *calls* into literal key uses and dynamic calls.

    *skip_lines*: lines whose dynamic calls are deliberate (a passthrough
    marker) and so are not reported as undetermined.
    """
    uses: list[KeyUse] = []
    dynamic: list[DynamicCall] = []
    # Python writes one literal as ``"a" "b"`` (no operator), like Dart.
    adjacent = adjacent or file.path.endswith(".py")
    for call in calls:
        value, prefix = literal_chain(call.args, adjacent=adjacent)
        # vscode.l10n.t({message, comment}) form; only an object literal, so a
        # plain dynamic argument keeps its literal prefix.
        if value is None and allow_object and call.args[0].text == "{":
            value, prefix = object_message(call.args)
        # A choice between literals names either key, so both are uses, not a dynamic call.
        choices = conditional_literals(call.args, adjacent=adjacent) if value is None else None
        if value is not None:
            uses.append(KeyUse(value, file.path, call.line, english))
        elif choices is not None:
            uses.extend(KeyUse(choice, file.path, call.line, english) for choice in choices)
        # Deliberate passthrough: the key was checked where it was built.
        elif skip_lines and call.line in skip_lines:
            continue
        else:
            dynamic.append(DynamicCall(file.path, call.line, expression_text(file, call.args), prefix))
    return uses, dynamic
