"""Pipeline code and VS Code wiring rules (QA queue links).

Source: 2026-11-29 config audit findings filed in ``bugs/qa_queue/`` whose
problem is a code or manifest pattern a read-only rule can see:

* A JSON load that turns a parse or read error into ``{}`` (saropa_lints
  S0-L1, saropa_workspace S0-W1, saropa_drift_advisor #11, jupiter-tablet
  J1): the caller then writes back only this run's entries and the damaged
  file's contents are lost. Only a missing file may read as empty.
* VS Code notifications whose message is a string literal
  (saropa-log-capture #13): ``show*Message("...")`` bypasses ``l10n.t``.
* ``l10n.t(`` in an extension whose ``package.json`` has no ``l10n`` field
  (claude-chat-explorer E1): VS Code never loads a bundle, so every call
  returns English.
* Atomic catalog writes through ``*.tmp`` files that neither ignore file
  excludes (saropa-log-capture #19): a leftover temp file can be committed
  or shipped in the VSIX.
* A sentence built from pieces (error type A17, 2026-11-30 report): two
  translation calls, or a translation call and a literal word, joined by
  ``+`` or inside one template string. Word order and agreement differ by
  language, so the joined sentence is wrong in most of them; the whole
  sentence must be one text with placeholders.
"""
from __future__ import annotations

import re
from pathlib import Path

from hub.configcheck import files
from hub.configcheck.rules_manifest import _extension_manifests
from hub.configcheck.runner import ConfigFinding, Rule, finding

# An except clause that catches a JSON parse error (alone or in a tuple).
_EXCEPT_JSON = re.compile(r"^(?P<indent>\s*)except\b[^:]*\bJSONDecodeError\b[^:]*:\s*(?:#.*)?$")
# The handler's first statement returns an empty mapping.
_RETURN_EMPTY = re.compile(r"^\s*return\s+(?:\{\s*\}|dict\(\s*\))\s*(?:#.*)?$")
# show{Information,Warning,Error}Message whose first argument is a string literal.
_LITERAL_NOTIFY = re.compile(r"""\bshow(?:Information|Warning|Error)Message\(\s*["'`]""")
# A call of the VS Code l10n API (vscode.l10n.t or an imported l10n.t).
_L10N_T = re.compile(r"\bl10n\.t\(")
# A ".tmp" suffix written as a literal (with_suffix(".tmp"), path + ".tmp").
_TMP_SUFFIX = re.compile(r"""["']\.tmp["']""")
_SCRIPT_SUFFIXES = frozenset({".ts", ".js", ".mjs", ".cjs"})

# A translation call in TS/JS: t('x'), i18n.t("x"), l10n.t(`x`), vscode.l10n.t(...), translate('x').
_TS_CALL = r"""(?:\b(?:(?:vscode\.)?l10n|i18n|i18next|intl)\.t|\bt|\btranslate)\(\s*["'`][^"'`\n]*["'`][^()\n]*\)"""
# A translation lookup in Dart: AppLocalizations.of(context)!.key, S.of(context).key, l10n.key,
# context.l10n.key, 'key'.tr(), tr('key').
_DART_CALL = (r"""(?:\b(?:AppLocalizations|S|L10n)\.of\(\s*\w+\s*\)!?|\b(?:context\.)?l10n|\bloc)\.\w+(?:\([^()\n]*\))?"""
              r"""|["'][^"'\n]*["']\.tr\(\)|\btr\(\s*["'][^"'\n]*["']\s*\)""")
# A literal holding a word (two letters in a row), not only spaces, punctuation or a separator.
_WORD_LITERAL = r"""["'](?=[^"'\n]*[A-Za-z]{2})[^"'\n]*["']"""
_PIECE_SUFFIXES = {".ts": _TS_CALL, ".dart": _DART_CALL}


def _piece_patterns(call: str) -> tuple[re.Pattern[str], re.Pattern[str]]:
    """(joined by +, inside one template) patterns for one language's translation call.

    Joined: call + ... + call, call + 'word', 'word' + call on one line. Template: a `...` (TS) or
    '...' (Dart) string with a ${call} interpolation and another ${call} or a literal word.
    """
    joined = re.compile(rf"(?:{call})\s*\+[^;\n]*?(?:{call}|{_WORD_LITERAL})|{_WORD_LITERAL}\s*\+\s*(?:{call})")
    template = re.compile(rf"\$\{{\s*(?:{call})\s*\}}")
    return joined, template


_PIECES = {suffix: _piece_patterns(call) for suffix, call in _PIECE_SUFFIXES.items()}
# The rest of a template string after its interpolations are removed: letters there are English words.
_TEMPLATE_WORD = re.compile(r"[A-Za-z]{2}")
# Any other interpolation (${count}, Dart $name): a value, not words, so it is removed before the word test.
_INTERPOLATION = re.compile(r"\$\{[^}]*\}|\$\w+")
# A template or interpolated string literal on one line (TS backticks, Dart quotes with ${...}).
_TEMPLATE_STRING = re.compile(r"`[^`\n]*`|'[^'\n]*\$\{[^'\n]*'|\"[^\"\n]*\$\{[^\"\n]*\"")


def _always(_root: Path) -> bool:
    """Code-pattern rules apply to every project; a project without code yields nothing."""
    return True


def _compiled(rel_path: str, path: Path) -> bool:
    """True for TypeScript compiler output: a .js beside its .ts, or a file under an ``out-*`` folder.

    ``out/`` is skipped by the shared walk; secondary tsconfig outputs
    (``out-test/``, ``out-ux/``) are not, and hold copies of the sources.
    """
    if path.suffix == ".js" and path.with_suffix(".ts").is_file():
        return True
    return any(part.startswith("out-") for part in rel_path.split("/")[:-1])


def _check_load_swallows(root: Path) -> list[ConfigFinding]:
    """``except ...JSONDecodeError...: return {}`` in Python code: a damaged file reads as empty."""
    out = []
    for name, path, _text in files.code_files(root, frozenset({".py"})):
        lines = files.lines(path)
        for index, line in enumerate(lines):
            match = _EXCEPT_JSON.match(line)
            if not match:
                continue
            # The handler body: the first non-blank, non-comment line after the clause.
            body = next((ln for ln in lines[index + 1:index + 6] if ln.strip() and not files.is_comment(ln)), "")
            # Only a body indented under the clause belongs to it.
            indented = len(body) - len(body.lstrip()) > len(match.group("indent"))
            if indented and _RETURN_EMPTY.match(body):
                out.append(finding(LOAD_SWALLOWS, f"{name}:{index + 1}",
                                   "a JSON read or parse error returns {}: the next save replaces the "
                                   "damaged file with this run's entries only"))
    return out


def _check_literal_notify(root: Path) -> list[ConfigFinding]:
    """``show*Message("literal")`` in a VS Code extension's non-test sources."""
    out = []
    # Only projects that ship an extension show VS Code notifications.
    if not _extension_manifests(root):
        return out
    for name, path, _text in files.code_files(root, _SCRIPT_SUFFIXES):
        # Compiler output (a .js beside its .ts, or an out-*/ folder) would report every call twice.
        if _compiled(name, path):
            continue
        # The whole comment-free text is searched, because "\s*" then spans the
        # line break of a call that puts its message on the next line. Fix: a
        # per-line search missed showWarningMessage(\n  "literal").
        text = files.code_text(path)
        for match in _LITERAL_NOTIFY.finditer(text):
            number = text.count("\n", 0, match.start()) + 1
            out.append(finding(LITERAL_NOTIFY, f"{name}:{number}",
                               "notification text is a literal, so it is English in every locale; "
                               "pass it through l10n.t"))
    return out


def _check_l10n_field(root: Path) -> list[ConfigFinding]:
    """An extension that calls ``l10n.t(`` while its ``package.json`` has no ``l10n`` field."""
    out = []
    for path, _text, data in _extension_manifests(root):
        # With the field set VS Code loads the bundles; nothing to report.
        if "l10n" in data:
            continue
        folder = path.parent
        calls = 0
        for _name, p, text in files.code_files(folder, _SCRIPT_SUFFIXES):
            # Compiler output would double the count.
            if _compiled(_name, p):
                continue
            calls += len(_L10N_T.findall(text))
        if calls:
            out.append(finding(L10N_FIELD, files.rel(root, path),
                               f"{calls} l10n.t( call(s) but package.json has no \"l10n\" field: VS Code "
                               f"loads no bundle and every call returns English"))
    return out


def files_list_packs(data: dict, local: str) -> bool:
    """True when the ``files`` list of a package.json packs *local* (a path relative to the extension).

    The list names what goes in, so a temp file ships only when an entry covers it. Negated entries
    are not counted either way: the card's instruction is to name only what ships.
    """
    entries = data.get("files")
    if not isinstance(entries, list):
        return False
    wanted = [e.removeprefix("./") for e in entries if isinstance(e, str) and not e.startswith("!")]
    return files.is_ignored(wanted, local)


def _check_tmp_ignored(root: Path) -> list[ConfigFinding]:
    """Bundle folders written through ``.tmp`` files that ``.gitignore`` or ``.vscodeignore`` does not exclude."""
    out = []
    # Only code that writes temp files can leave one behind.
    if not any(_TMP_SUFFIX.search(text) for _n, _p, text in files.code_files(root)):
        return out
    for path, _text, data in _extension_manifests(root):
        folder = path.parent
        bundles = folder / "l10n"
        # VS Code bundles live in <extension>/l10n/bundle.l10n*.json.
        if not bundles.is_dir() or not any(bundles.glob("bundle.l10n*.json")):
            continue
        probe = files.rel(root, bundles / "bundle.l10n.de.tmp")
        local = files.rel(folder, bundles / "bundle.l10n.de.tmp")
        missing = []
        if not files.git_ignored(root, probe):
            missing.append(".gitignore")
        vscodeignore = folder / ".vscodeignore"
        if not vscodeignore.is_file() and "files" in data:
            # Fix: an extension packed by a "files" list was always reported, since it can have no
            # .vscodeignore; it is a finding only while an entry of that list covers the temp file.
            if files_list_packs(data, local):
                missing.append('the package.json "files" list')
        # Without a .vscodeignore vsce packs everything, so the temp file ships too.
        elif not vscodeignore.is_file() or not files.is_ignored(files.ignore_patterns(vscodeignore), local):
            missing.append(".vscodeignore")
        if missing:
            out.append(finding(TMP_IGNORED, files.rel(root, bundles),
                               f"leftover l10n/*.tmp files are not excluded by {' or '.join(missing)}"))
    return out


def _template_pieces(line: str, template: re.Pattern[str]) -> bool:
    """True when one template string on *line* joins two translation calls or a call and a word."""
    for literal in _TEMPLATE_STRING.findall(line):
        calls = template.findall(literal)
        # Two translated pieces, or one beside English words written into the template itself.
        if len(calls) >= 2 or (calls and _TEMPLATE_WORD.search(_INTERPOLATION.sub("", template.sub("", literal)[1:-1]))):
            return True
    return False


def _check_sentence_pieces(root: Path) -> list[ConfigFinding]:
    """A sentence joined from translation calls and literal words (Dart and TS/TSX, one finding per line)."""
    out = []
    for name, path, _text in files.code_files(root, frozenset(_PIECES)):
        joined, template = _PIECES[path.suffix.lower()]
        # Comment-free lines with strings kept: the literals are what the rule reads.
        for number, line in files.code_lines(path):
            if joined.search(line) or _template_pieces(line, template):
                out.append(finding(SENTENCE_PIECES, f"{name}:{number}",
                                   "a sentence is joined from translated pieces or literal words; word order "
                                   "differs by language, so make it one text with placeholders"))
    return out


LOAD_SWALLOWS = Rule(
    rule_id="code.load_error_returns_empty", severity="high",
    summary="JSON read or parse error returns {} (damaged file then overwritten)",
    applies=_always, check=_check_load_swallows,
    audit_refs={"saropa_lints": "saropa_lints S0-L1", "saropa_workspace": "saropa_workspace S0-W1",
                "saropa_drift_advisor": "saropa_drift_advisor #11", "jupiter-tablet": "jupiter-tablet J1"})

LITERAL_NOTIFY = Rule(
    rule_id="vscode.notification_literal", severity="low",
    summary="VS Code notification message is a string literal",
    applies=_always, check=_check_literal_notify,
    audit_refs={"saropa-log-capture": "saropa-log-capture #13"})

L10N_FIELD = Rule(
    rule_id="vscode.l10n_field_missing", severity="medium",
    summary="l10n.t( used but package.json has no l10n field",
    applies=lambda root: bool(_extension_manifests(root)), check=_check_l10n_field,
    audit_refs={"claude-chat-explorer": "claude-chat-explorer E1"})

TMP_IGNORED = Rule(
    rule_id="packaging.l10n_tmp_not_ignored", severity="low",
    summary="Bundle temp files (l10n/*.tmp) not git- or package-ignored",
    applies=lambda root: bool(_extension_manifests(root)), check=_check_tmp_ignored,
    audit_refs={"saropa-log-capture": "saropa-log-capture #19"})

SENTENCE_PIECES = Rule(
    rule_id="code.sentence_from_pieces", severity="low",
    summary="Sentence joined from translation calls or literal words",
    applies=_always, check=_check_sentence_pieces)

RULES = [LOAD_SWALLOWS, LITERAL_NOTIFY, L10N_FIELD, TMP_IGNORED, SENTENCE_PIECES]
