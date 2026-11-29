"""Scanner for Flutter projects with ARB catalogs (contacts, jupiter-tablet, kykto, radiance).

Flutter's ``gen-l10n`` turns each ARB key into a getter (or a method, for
keys with placeholders) on the generated localizations class, so a key is
used where code reads ``<accessor>.<key>``:

* ``AppLocalizations.of(context).greeting`` and ``AppLocalizations.of(context)!.greeting``
* ``l10n.greeting`` (a local or field holding the localizations object)
* ``context.l10n.greeting`` (the common extension getter)
* ``S.of(context).greeting``, ``S.current.greeting`` (the intl_utils style)

An accessor written with ``()`` at its end (``AppLocalizations.of()``)
matches a call with any arguments; one without matches the plain member
chain. Projects add their own accessor names in ``key_scan.accessors``.

Dart has no computed member access on the generated class, so getter access
is always a literal key. Undetermined calls come only from lookup functions
the project names in ``key_scan.functions`` (helpers that take the key as a
string, such as ``lookup('key')``); adjacent string literals
(``'a' 'b'``) join as Dart does.

Generated files are excluded by default (``app_localizations*.dart``,
``*.g.dart``): they declare every getter and would mark every key used.
"""
from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from hub.keyscan import _lex, _scanner
from hub.keyscan.model import KeyUse, SourceScan

NAME = "dart"
ADAPTERS = ("arb",)
DEFAULT_SOURCES = ("lib/**/*.dart",)
DEFAULT_EXCLUDE = _scanner.DEFAULT_EXCLUDE + ("**/app_localizations*.dart", "**/l10n/generated/**",
                                              "**/*.g.dart")
DEFAULT_ACCESSORS = ("AppLocalizations.of()", "S.of()", "S.current", "context.l10n", "l10n")
# Members of the generated class that are not catalog keys.
NOT_KEYS = frozenset({"localeName", "of", "delegate", "supportedLocales", "localizationsDelegates",
                      "toString", "hashCode", "runtimeType", "noSuchMethod"})
_CALL_SUFFIX = "()"


def _accessor_patterns(names: Sequence[str]) -> list[tuple[list[str], bool]]:
    """``(token texts, takes call)`` per accessor, longest first so ``context.l10n`` wins over ``l10n``."""
    out = []
    for name in names:
        call = name.endswith(_CALL_SUFFIX)
        out.append((_scanner.split_name(name[:-2] if call else name), call))
    return sorted(out, key=lambda p: -len(p[0]))


def _skip_parens(code: Sequence[_lex.Token], j: int) -> int:
    """Index after the balanced ``(...)`` starting at *j*, or -1 when *j* is not "("."""
    # Not a call where the accessor needs one.
    if j >= len(code) or code[j].text != "(":
        return -1
    depth = 0
    while j < len(code):
        if code[j].text == "(":
            depth += 1
        elif code[j].text == ")":
            depth -= 1
            # The accessor call's own closing parenthesis.
            if depth == 0:
                return j + 1
        j += 1
    return -1


def getter_uses(file: _scanner.SourceFile, code: Sequence[_lex.Token],
                accessors: Sequence[str]) -> list[KeyUse]:
    """Keys read as ``<accessor>.<key>`` in one file."""
    patterns = _accessor_patterns(accessors)
    uses: list[KeyUse] = []
    i = 0
    while i < len(code):
        hit = -1
        for texts, call in patterns:
            # An accessor that is itself a member of something else ("x.l10n") is
            # still the localizations object; only the start must match.
            j = _scanner.match_at(code, i, texts)
            if j >= 0 and call:
                j = _skip_parens(code, j)
            if j >= 0:
                hit = j
                break
        # No accessor starts at this token.
        if hit < 0:
            i += 1
            continue
        j = hit
        # Null assertion after of(context): "!.key".
        if j < len(code) and code[j].text == "!":
            j += 1
        # "<accessor>.<identifier>" is a key read, unless the member is not a key.
        if j + 1 < len(code) and code[j].text in (".", "?.") and code[j + 1].kind == _lex.IDENT \
                and code[j + 1].text not in NOT_KEYS:
            uses.append(KeyUse(code[j + 1].text, file.path, code[j + 1].line))
            i = j + 2
        else:
            i = j
    return uses


def scan(root: Path, options: _scanner.ScanOptions, adapter: str = "") -> SourceScan:
    """Getter reads and configured lookup calls in the project's Dart files."""
    files = _scanner.source_files(root, options.sources or DEFAULT_SOURCES,
                                  DEFAULT_EXCLUDE + options.exclude)
    result = SourceScan(files=len(files))
    accessors = DEFAULT_ACCESSORS + options.accessors
    for file in files:
        tokens = _scanner.tokens_of(file, _lex.DART)
        code = _scanner.without_comments(tokens)
        result.uses.extend(getter_uses(file, code, accessors))
        # Lookup helpers exist only when the project names them.
        if options.functions:
            uses, dynamic = _scanner.classify_calls(file, _scanner.find_calls(tokens, options.functions),
                                                    adjacent=True)
            result.uses.extend(uses)
            result.dynamic.extend(dynamic)
    return result
