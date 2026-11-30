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

Accessors derived from the code. A fixed name list misses how a project
names its localizations object (jupiter-tablet reads ``l.sendToFamily``
after ``final l = AppLocalizations.of(context)!``, and ``boardL10n(context)``
from a helper), and every key read that way was reported unused. So the
scanner also learns the accessors from the code, whatever they are called:

* the localizations types: ``AppLocalizations``, ``S``, the ``output-class``
  of ``l10n.yaml``, and every class the generated localization files declare
  (``AppLocalizationsEn``);
* a name declared with one of those types: a variable, field or parameter
  (``AppLocalizations l``, ``final AppLocalizations? words``), a getter
  (``AppLocalizations get l10n =>``) or a function
  (``AppLocalizations boardL10n(BuildContext c) =>``, also from the generated
  files: ``lookupAppLocalizations``);
* a name assigned an accessor and nothing else
  (``final l = AppLocalizations.of(context)!``, ``final w = boardL10n(ctx)``,
  ``get t => l ?? AppLocalizationsEn()``), repeated until no new name appears.

A read through a derived accessor counts only for a catalog key
(``KeyUse.inferred``): another variable called ``l`` reading ``l.length``
is not reported as a missing key.

Dart has no computed member access on the generated class, so getter access
is always a literal key. Undetermined calls come only from lookup functions
the project names in ``key_scan.functions`` (helpers that take the key as a
string, such as ``lookup('key')``); adjacent string literals
(``'a' 'b'``) join as Dart does.

Generated files are excluded by default (``app_localizations*.dart``,
``*.g.dart``): they declare every getter and would mark every key used. The
localization ones are still read, for their class and function names only.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from pathlib import Path

from hub.adapters import base
from hub.keyscan import _lex, _scanner
from hub.keyscan.model import KeyScanError, KeyUse, SourceScan

NAME = "dart"
ADAPTERS = ("arb",)
DEFAULT_SOURCES = ("lib/**/*.dart",)
# Code read only for the removal safety net (names), never for uses.
REFERENCE_ONLY_SOURCES = ("test/**/*.dart", "integration_test/**/*.dart", "bin/**/*.dart", "tool/**/*.dart")
# Generated localization files: excluded from uses, read for declarations.
L10N_GENERATED = ("**/app_localizations*.dart", "**/l10n/generated/**")
DEFAULT_EXCLUDE = _scanner.DEFAULT_EXCLUDE + L10N_GENERATED + ("**/*.g.dart",)
DEFAULT_ACCESSORS = ("AppLocalizations.of()", "S.of()", "S.current", "context.l10n", "l10n")
# Localizations class names every project may use without declaring them here.
DEFAULT_TYPES = ("AppLocalizations", "S")
# Static members of a localizations class that return the localizations object.
TYPE_ACCESSORS = frozenset({"of", "maybeOf", "current", "instance"})
# Members of the generated class that are not catalog keys.
NOT_KEYS = frozenset({"localeName", "of", "delegate", "supportedLocales", "localizationsDelegates",
                      "toString", "hashCode", "runtimeType", "noSuchMethod"})
# Words that can follow a type name without being the declared name.
_NOT_NAMES = frozenset({"extends", "implements", "with", "on", "Function", "operator", "is", "as",
                        "in", "async", "sync", "set"})
# Words before "name =" that make it a declaration or plain assignment target.
_ALIAS_PREFIX = frozenset({"final", "var", "const", "late", "static"})
# Passes of the alias rule: each pass can only add names, and chains in real
# code are short (l = boardL10n(c), w = l), so a few passes reach the fixpoint.
_ALIAS_PASSES = 6
# Longest right-hand side kept per assignment for the alias rule (tokens).
_ALIAS_SLICE = 48
_CALL_SUFFIX = "()"
# "output-class: AppLocalizations" in l10n.yaml (quotes optional).
_OUTPUT_CLASS = re.compile(r"^\s*output-class\s*:\s*['\"]?([A-Za-z_$][\w$]*)", re.MULTILINE)
# Class declarations and "Type name(" function declarations in generated files.
_CLASS_DECL = re.compile(r"\bclass\s+([A-Za-z$][\w$]*)")
_FUNC_DECL = re.compile(r"\b([A-Za-z_$][\w$]*)\??\s+([A-Za-z_$][\w$]*)\s*\(")
# Statement ends after which an accessor expression is complete.
_EXPR_END = frozenset({";", ",", ")", "}", "]"})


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


def _member_after(code: Sequence[_lex.Token], j: int) -> tuple[str, int, int] | None:
    """``(member, line, index after)`` of ``[!](. | ?.)<identifier>`` at *j*, or None."""
    # Null assertion after the accessor: "!.key".
    if j < len(code) and code[j].text == "!":
        j += 1
    # "<accessor>.<identifier>" is a key read, unless the member is not a key.
    if j + 1 < len(code) and code[j].text in (".", "?.") and code[j + 1].kind == _lex.IDENT \
            and code[j + 1].text not in NOT_KEYS:
        return code[j + 1].text, code[j + 1].line, j + 2
    return None


def getter_uses(file: _scanner.SourceFile, code: Sequence[_lex.Token],
                accessors: Sequence[str]) -> list[KeyUse]:
    """Keys read as ``<accessor>.<key>`` in one file, for the configured accessor names."""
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
        member = _member_after(code, hit)
        if member is not None:
            uses.append(KeyUse(member[0], file.path, member[1]))
            i = member[2]
        else:
            i = hit
    return uses


# ----- accessors derived from the code ------------------------------------


def _is_ident(code: Sequence[_lex.Token], k: int) -> bool:
    """True when token *k* exists and is an identifier."""
    return 0 <= k < len(code) and code[k].kind == _lex.IDENT


def _type_accessor_end(code: Sequence[_lex.Token], k: int, types: frozenset[str]) -> int:
    """Index after ``T.of(...)``, ``T.current`` or ``T(...)`` at *k* (T a localizations type), or -1."""
    # Only a localizations type starts this form.
    if not _is_ident(code, k) or code[k].text not in types:
        return -1
    # "AppLocalizationsEn()": a constructor gives the object itself.
    if k + 1 < len(code) and code[k + 1].text == "(":
        return _skip_parens(code, k + 1)
    # "T.of(context)", "T.current": a static member returning the object.
    if k + 2 < len(code) and code[k + 1].text == "." and code[k + 2].text in TYPE_ACCESSORS:
        after = k + 3
        # "of" and "maybeOf" are calls; "current" is a plain getter.
        if after < len(code) and code[after].text == "(":
            return _skip_parens(code, after)
        return after
    return -1


def _accessor_end(code: Sequence[_lex.Token], k: int, types: frozenset[str], names: set[str]) -> int:
    """Index after an expression at *k* that is only the localizations object, or -1.

    Accepted: a type form (:func:`_type_accessor_end`), or a derived name
    with an optional call (``boardL10n(context)``), each optionally behind a
    member or import prefix (``context.l10n``, ``loc.AppLocalizations.of(c)``).
    """
    end = _type_accessor_end(code, k, types)
    # A derived name: variable, getter or function.
    if end < 0 and _is_ident(code, k) and code[k].text in names:
        end = k + 1
        # A function accessor is called: "boardL10n(context)".
        if end < len(code) and code[end].text == "(":
            end = _skip_parens(code, end)
    # Not here: try past a member or import prefix ("widget.l", "context.l10n").
    if end < 0 and _is_ident(code, k) and k + 1 < len(code) and code[k + 1].text in (".", "?."):
        return _accessor_end(code, k + 2, types, names)
    return end


def _object_expr_end(code: Sequence[_lex.Token], k: int, types: frozenset[str], names: set[str]) -> int:
    """Index after an expression at *k* made only of accessors (``a!``, ``a ?? b``), or -1.

    ``AppLocalizations.of(context)!``, ``l ?? AppLocalizationsEn()`` and
    ``boardL10n(c)`` qualify; the caller decides what may follow.
    """
    while True:
        end = _accessor_end(code, k, types, names)
        # The expression does not start with the localizations object.
        if end < 0:
            return -1
        # Null assertion keeps the object.
        if end < len(code) and code[end].text == "!":
            end += 1
        # "a ?? b": both sides must be the object.
        if end + 1 < len(code) and code[end].text == "?" and code[end + 1].text == "?":
            k = end + 2
            continue
        return end


def _alias_target(code: Sequence[_lex.Token], k: int, types: frozenset[str], names: set[str]) -> bool:
    """True when the expression at *k* is an accessor and nothing more, up to the statement's end.

    ``l.title`` (a string) does not qualify: a member follows the object.
    """
    end = _object_expr_end(code, k, types, names)
    return end >= 0 and (end >= len(code) or code[end].text in _EXPR_END)


def _paren_object_end(code: Sequence[_lex.Token], i: int, types: frozenset[str], names: set[str]) -> int:
    """Index after ``( <accessors> )`` at *i*, or -1: ``(l ?? AppLocalizationsEn()).boardLateChip``."""
    close = _skip_parens(code, i)
    # Not a parenthesized expression.
    if close < 0:
        return -1
    end = _object_expr_end(code, i + 1, types, names)
    # The accessors must fill the parentheses exactly; "(l.title)" is a string.
    return close if end == close - 1 else -1


def _typed_names(code: Sequence[_lex.Token], types: frozenset[str]) -> set[str]:
    """Names declared with a localizations type: variables, fields, parameters, getters, functions."""
    names: set[str] = set()
    for i, tok in enumerate(code):
        # Only a type name that is not a member of something else ("x.S") declares.
        if tok.kind != _lex.IDENT or tok.text not in types or (i and code[i - 1].text in (".", "?.")):
            continue
        j = i + 1
        # Nullable type: "AppLocalizations? l".
        if j < len(code) and code[j].text == "?":
            j += 1
        # Getter: "AppLocalizations get l10n => ...".
        if _is_ident(code, j) and code[j].text == "get" and _is_ident(code, j + 1):
            names.add(code[j + 1].text)
        # Variable, field, parameter or function: the identifier right after the type.
        elif _is_ident(code, j) and code[j].text not in _NOT_NAMES and code[j].text not in types:
            names.add(code[j].text)
    return names


def _statement_slice(code: Sequence[_lex.Token], k: int) -> list[_lex.Token] | None:
    """The right-hand side at *k* in a compact form, or None when it cannot be only an accessor.

    Kept: identifiers, ``.``, ``?.``, ``!``, ``?`` and each call's parentheses
    (their arguments dropped, as they never change what the call returns),
    up to the expression's end. Anything else at the top level (an operator,
    a literal, a collection) means the value is not the localizations
    object, so nothing is stored: most assignments of a large project are
    dropped here, which keeps pass 1 small.
    """
    out: list[_lex.Token] = []
    depth = 0
    for tok in code[k:k + _ALIAS_SLICE]:
        if depth:
            # Inside a call's arguments: only the matching ")" matters.
            if tok.text == "(":
                depth += 1
            elif tok.text == ")":
                depth -= 1
                # The call's own closing parenthesis is kept.
                if not depth:
                    out.append(tok)
            continue
        # End of the expression: the candidate is complete.
        if tok.text in _EXPR_END or tok.text == ";":
            return out
        if tok.text == "(":
            depth = 1
            out.append(tok)
        elif tok.kind == _lex.IDENT or tok.text in (".", "?.", "!", "?"):
            out.append(tok)
        else:
            # An operator, literal or bracket at the top level: not an accessor.
            return None
    # Cut by the cap or the file's end: a complete expression only if nothing is open.
    return out if not depth else None


def alias_candidates(code: Sequence[_lex.Token]) -> list[tuple[str, list[_lex.Token]]]:
    """``(name, right-hand side tokens)`` of every ``name = ...`` and ``get name => ...`` in one file.

    Collected once per file so the alias rule can run to its fixpoint
    without keeping every file's tokens in memory (contacts has 23,000 files).
    """
    found: list[tuple[str, list[_lex.Token]]] = []
    for i, tok in enumerate(code):
        # "name = <expr>" (not "==" or "=>") after a declaration word, a nullable type or a type.
        if tok.kind == _lex.IDENT and i + 2 < len(code) and code[i + 1].text == "=" \
                and code[i + 2].text not in ("=", ">") and (i == 0 or code[i - 1].text in _ALIAS_PREFIX
                                                            or code[i - 1].text == "?"
                                                            or code[i - 1].kind == _lex.IDENT):
            rhs = _statement_slice(code, i + 2)
            # Only a right-hand side that can be the object is kept.
            if rhs:
                found.append((tok.text, rhs))
        # "get name => <expr>": a getter returning the object.
        elif tok.text == "get" and _is_ident(code, i + 1) and i + 3 < len(code) \
                and code[i + 2].text == "=" and code[i + 3].text == ">":
            rhs = _statement_slice(code, i + 4)
            if rhs:
                found.append((code[i + 1].text, rhs))
    return found


def l10n_types(root: Path, generated: Iterable[str]) -> frozenset[str]:
    """Localizations class names: defaults, ``l10n.yaml`` ``output-class`` and generated classes."""
    types = set(DEFAULT_TYPES)
    yaml = Path(root) / "l10n.yaml"
    # The project may rename the class; gen-l10n reads it from l10n.yaml.
    if yaml.is_file():
        try:
            match = _OUTPUT_CLASS.search(yaml.read_text(encoding="utf-8-sig", errors="replace"))
        except OSError:
            # An unreadable l10n.yaml only loses the custom name; the net still guards removal.
            match = None
        if match:
            types.add(match.group(1))
    for text in generated:
        # Every public class of a generated localization file is the object or a locale subclass.
        types.update(name for name in _CLASS_DECL.findall(text) if not name.startswith("_"))
    return frozenset(types)


def _generated_texts(root: Path, sources: Sequence[str], exclude: Sequence[str]) -> list[str]:
    """Text of the generated localization files under the source globs (read for declarations only)."""
    found: set[str] = set()
    for pattern in sources:
        try:
            rel = base.relative_path(pattern, "key_scan.sources")
        except base.AdapterConfigError as exc:  # absolute path or "..": outside the project
            raise KeyScanError(str(exc)) from exc
        for path in Path(root).glob(rel):
            posix = path.relative_to(root).as_posix()
            # Only generated localization files, and not ones the project excluded outright.
            if path.is_file() and _scanner._excluded(posix, L10N_GENERATED) \
                    and not _scanner._excluded(posix, exclude):
                found.add(posix)
    texts = []
    for posix in sorted(found):
        try:
            # Declarations only: a bad byte must not stop the scan or hide the class names.
            texts.append((Path(root) / posix).read_text(encoding="utf-8-sig", errors="replace"))
        except OSError:
            # Unreadable generated file: its names are lost; the safety net still guards removal.
            continue
    return texts


def derived_accessors(typed: set[str], candidates: Sequence[tuple[str, list[_lex.Token]]],
                      types: frozenset[str], generated: Iterable[str]) -> set[str]:
    """Every accessor name the project declares or assigns, by the rules in the module doc.

    *typed*: names declared with a localizations type (:func:`_typed_names`
    over every file); *candidates*: every file's :func:`alias_candidates`.
    """
    names = set(typed)
    for text in generated:
        # "AppLocalizations lookupAppLocalizations(Locale locale)" in the generated file.
        names.update(name for typ, name in _FUNC_DECL.findall(text) if typ in types and name not in _NOT_NAMES)
    for _ in range(_ALIAS_PASSES):
        new = {name for name, rhs in candidates if name not in names and _alias_target(rhs, 0, types, names)}
        # Fixpoint: no assignment adds a name.
        if not new:
            break
        names |= new
    return names - types


def derived_uses(file: _scanner.SourceFile, code: Sequence[_lex.Token], types: frozenset[str],
                 names: set[str]) -> list[KeyUse]:
    """Keys read through a derived accessor or a localizations type in one file (``inferred`` uses)."""
    uses: list[KeyUse] = []
    for i, tok in enumerate(code):
        # "(l ?? AppLocalizationsEn()).key": a parenthesized object, then the member.
        if tok.text == "(" and tok.kind == _lex.PUNCT:
            end = _paren_object_end(code, i, types, names)
            member = _member_after(code, end) if end >= 0 else None
            if member is not None:
                uses.append(KeyUse(member[0], file.path, member[1], inferred=True))
            continue
        # Only identifiers can start an accessor.
        if tok.kind != _lex.IDENT:
            continue
        end = _type_accessor_end(code, i, types)
        # A derived name, called or not: "l.key", "boardL10n(context).key".
        if end < 0 and tok.text in names:
            end = i + 1
            if end < len(code) and code[end].text == "(":
                end = _skip_parens(code, end)
        # Not an accessor here.
        if end < 0:
            continue
        member = _member_after(code, end)
        if member is not None:
            uses.append(KeyUse(member[0], file.path, member[1], inferred=True))
    return uses


def scan(root: Path, options: _scanner.ScanOptions, adapter: str = "") -> SourceScan:
    """Getter reads (configured and derived accessors) and configured lookup calls in the Dart files."""
    sources = options.sources or DEFAULT_SOURCES
    files = _scanner.source_files(root, sources, DEFAULT_EXCLUDE + options.exclude)
    result = SourceScan(files=len(files))
    accessors = DEFAULT_ACCESSORS + options.accessors
    generated = _generated_texts(root, sources, _scanner.DEFAULT_EXCLUDE + options.exclude)
    types = l10n_types(root, generated)
    # Pass 1: declarations and assignments only, so no file's tokens stay in memory.
    typed: set[str] = set()
    candidates: list[tuple[str, list[_lex.Token]]] = []
    for file in files:
        code = _scanner.without_comments(_scanner.tokens_of(file, _lex.DART))
        typed |= _typed_names(code, types)
        candidates.extend(alias_candidates(code))
    names = derived_accessors(typed, candidates, types, generated)
    # Pass 2: uses through configured and derived accessors (the lexer runs again per file).
    for file in files:
        tokens = _scanner.tokens_of(file, _lex.DART)
        code = _scanner.without_comments(tokens)
        result.uses.extend(getter_uses(file, code, accessors))
        result.uses.extend(derived_uses(file, code, types, names))
        # Names for the removal safety net: a read this scanner does not
        # understand ("(cond ? a : b).key") still names the key.
        _scanner.add_references(result, file, tokens)
        # Lookup helpers exist only when the project names them.
        if options.functions:
            uses, dynamic = _scanner.classify_calls(file, _scanner.find_calls(tokens, options.functions),
                                                    adjacent=True)
            result.uses.extend(uses)
            result.dynamic.extend(dynamic)
    # Tests read keys too (jupiter-tablet: setupSampleData only in test/); they
    # never make a key used, but removing a key a test reads breaks the test.
    _scanner.add_text_references(result, root, REFERENCE_ONLY_SOURCES, DEFAULT_EXCLUDE + options.exclude,
                                 (f.path for f in files))
    return result
