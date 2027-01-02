"""Registering new languages in the project's own locale lists, before any translation file is written for them.

Why (contacts bug "locales not registered in consumer locale lists"): the hub's project settings listed five new
languages and a run generated their ARB files, but the project's own lists (the Python language tables, the Dart
supported-locales list, the Android and iOS declarations, the Gradle filters) did not name them, so the project's
pre-commit check rejected the files. Owner ruling: the hub owns the whole l10n workflow, so the hub keeps those
lists in step itself. The hub finds WHICH files hold a list and in WHICH format from the project's own files
(``hub.write.locale_detect``); an explicit ``locale_lists`` block in the project's settings overrides that, but
nobody has to write one. The hub knows the formats.

Rules:

* Only the lists found (or named) are touched. A project with no list the tool knows is left alone.
* A language already in a list is left alone: running twice changes nothing (idempotent), and a pass with nothing
  to add writes no file and keeps no backup.
* One pass writes every changed file under ONE backup run (``file_undo``), so one Undo (``restore --run``) takes
  the whole registration back while no file changed since: backup and Undo, no confirm.
* A language that cannot be registered in EVERY list that applies to it (file missing, format not recognized, the
  list not found in the file) is refused as a whole: none of its edits are made, and the run leaves that language
  out and says which file to edit and why (``Refusal``). Nothing is guessed.
* Every new language goes into the project's secondary list, or the only list when there is one: an entry whose
  tier is ``primary`` (a PRIMARY table next to a SECONDARY one) never takes a language the tool adds. There is no
  per-language choice; nobody picks a tier.
* A list the tool cannot write (``Detection.blocked``) holds back only the languages its file does not mention; the
  others are registered in the remaining lists and translated.

Names come from the hub's language registry (``hub.prompts.languages``), the same English names the prompts use.
"""
from __future__ import annotations

import re
import shutil
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from pathlib import Path

from hub.project_config.schema import LocaleListFile
from hub.prompts import languages
from hub.validate import endonyms

from . import file_undo
from .atomic import atomic_write_bytes
from .backup import BackupError, default_root
from .commit import ProjectRef
from .duplicate_keys import Policy
from .locale_detect import lists_of, mentions
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# Prefix of the backup run id, so a person can tell this run apart in the backup folder.
RUN_PREFIX = "locale-register"

# Why a language was refused (stable codes; the run words each one).
NO_FILE = "file_missing"          # the named file is not in the project
NOT_RECOGNIZED = "not_recognized"  # the file has no list in the format the project said
AMBIGUOUS = "ambiguous_lists"     # the project's files hold a list the tool cannot read or write


@dataclass(frozen=True)
class Refusal:
    """One language the hub could not register, with the file that blocks it and why (the run's card says both)."""

    locale: str
    file: str
    code: str
    detail: str = ""


@dataclass(frozen=True)
class FileEdit:
    """What registration changes in one file: the languages added, the new bytes and the bytes planned from."""

    file: str
    added: tuple[str, ...]
    updated: bytes = field(repr=False)
    original: bytes = field(repr=False)


@dataclass(frozen=True)
class Registration:
    """One pass: the files it changed, the languages it refused, and the ONE backup run Undo restores."""

    files: tuple[FileEdit, ...]
    refused: tuple[Refusal, ...] = ()
    backup: str | None = None
    backup_run: str | None = None
    notes: tuple[str, ...] = ()

    @property
    def added(self) -> tuple[str, ...]:
        """Every language the pass registered somewhere, once, in order."""
        return tuple(dict.fromkeys(tag for f in self.files for tag in f.added))


class _Unrecognized(Exception):
    """A list the project named could not be found or written in its file; carries the Refusal's code and detail."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(detail or code)
        self.code = code
        self.detail = detail


# --- reading the text of a list ------------------------------------------------------------------------------

def _close_of(text: str, open_at: int) -> int:
    """Index of the bracket that closes the one at *open_at*, skipping quoted text and comments; -1 when unclosed.

    Why a scanner: a language name or a comment inside a list may hold a bracket (``"Chinese (Simplified)"``,
    ``# [see]``), and stopping at the first closing bracket would write inside the wrong place.
    """
    pairs = {"[": "]", "{": "}", "(": ")"}
    stack = [pairs[text[open_at]]]
    i = open_at + 1
    while i < len(text):
        ch = text[i]
        if ch in "\"'":
            # A quoted string ends at its matching quote on the same line (escapes skipped).
            j = i + 1
            while j < len(text) and text[j] != ch and text[j] != "\n":
                j += 2 if text[j] == "\\" else 1
            i = j + 1
            continue
        if ch == "#" or text.startswith("//", i):
            end = text.find("\n", i)
            i = len(text) if end < 0 else end
            continue
        if text.startswith("<!--", i):
            end = text.find("-->", i)
            i = len(text) if end < 0 else end + 3
            continue
        if ch in pairs:
            stack.append(pairs[ch])
        elif ch in ")]}":
            if ch != stack[-1]:
                return -1
            stack.pop()
            if not stack:
                return i
        i += 1
    return -1


def _norm(tag: str) -> str:
    """A tag as lists compare it: lower case, ``-`` between subtags."""
    return tag.strip().lower().replace("_", "-")


def _newline(text: str) -> str:
    """The file's own line ending, so an added line never mixes endings into the file."""
    return "\r\n" if "\r\n" in text else "\n"


def _line_start(text: str, index: int) -> int:
    """Index of the first character of the line holding *index*."""
    return text.rfind("\n", 0, index) + 1


def _indent_of(text: str, index: int) -> str:
    """The leading whitespace of the line holding *index*."""
    line = text[_line_start(text, index):]
    return line[:len(line) - len(line.lstrip(" \t"))]


# --- one handler per format: find(text, entry) -> (codes present, adder) ------------------------------------------
# Each ``read`` returns the normalized tags the list holds. Each ``add`` returns the text with the tags written in
# (never a partial edit: it raises _Unrecognized first).

def _py_dict_span(text: str, name: str) -> tuple[int, int]:
    """(open, close) indexes of the ``NAME ... = {`` literal in a Python file."""
    match = re.search(rf"^{re.escape(name)}\b[^=\n]*=\s*\{{", text, re.MULTILINE)
    if not match:
        raise _Unrecognized(NOT_RECOGNIZED, f"no dictionary named {name} was found")
    open_at = match.end() - 1
    close = _close_of(text, open_at)
    if close < 0:
        raise _Unrecognized(NOT_RECOGNIZED, f"{name} is not closed")
    return open_at, close


def _py_dict_read(text: str, entry: LocaleListFile) -> set[str]:
    """The tags the named Python dictionary holds as keys."""
    if not entry.name:
        raise _Unrecognized(NOT_RECOGNIZED, "the entry has no name for the dictionary")
    open_at, close = _py_dict_span(text, entry.name)
    body = text[open_at + 1:close]
    # Keys only: a quoted tag followed by a colon, outside comments.
    body = re.sub(r"#[^\n]*", "", body)
    return {_norm(m.group(1)) for m in re.finditer(r"""["']([A-Za-z][\w-]*)["']\s*:""", body)}


def _holds_native_names(body: str) -> bool:
    """True when the dictionary body names its languages in their own script rather than in English.

    Counts the entries whose value is the registry's native name against the entries whose value is the registry's
    English name. Native wins only by a strict majority, so a list with no evidence (empty, or names the registry
    does not know) stays English, which is what the tool always wrote before.
    """
    native = english = 0
    for tag, value in re.findall(r"""["']([A-Za-z][\w-]*)["']\s*:\s*["']([^"'\n]+)["']""", re.sub(r"#[^\n]*", "", body)):
        shown = value.strip().casefold()
        own = endonyms.native_name(tag)
        try:
            plain = languages.name(tag)
        except languages.UnknownLanguage:
            plain = None
        # A name that is both (Filipino-like or an English-only list's "English") counts for neither side.
        if own and plain and own.casefold() == plain.casefold():
            continue
        if own and shown == own.casefold():
            native += 1
        elif plain and shown == plain.casefold():
            english += 1
    return native > english


def holds_names(body: str) -> bool:
    """True when the dictionary body maps languages to their names (English or native), not to codes or addresses.

    A value that repeats its own tag counts as a name (a list nobody has worded yet). True by a strict majority of the
    entries, so a few special wordings ("Brazilian Portuguese" for ``pt``) do not matter.
    """
    pairs = re.findall(r"""["']([A-Za-z][\w-]*)["']\s*:\s*["']([^"'\n]+)["']""", re.sub(r"#[^\n]*", "", body))
    named = 0
    for tag, value in pairs:
        known = {tag.casefold(), (endonyms.native_name(tag) or tag).casefold()}
        try:
            known.add(languages.name(tag).casefold())
        except languages.UnknownLanguage:
            pass
        named += value.strip().casefold() in known
    return named * 2 > len(pairs)


def _py_dict_add(text: str, entry: LocaleListFile, tags: list[str]) -> str:
    """Write ``"tag": "Name",`` lines before the closing brace of the named dictionary."""
    open_at, close = _py_dict_span(text, entry.name)
    nl = _newline(text)
    body = text[open_at + 1:close]
    # The entries' own indentation; four spaces when the dictionary is empty.
    last = re.findall(r"^([ \t]+)[\"']", body, re.MULTILINE)
    indent = last[-1] if last else "    "
    lines = []
    # A list that already holds native names ("de": "Deutsch") gets native names for the new languages; one that
    # holds English names keeps getting English names. Decided per list from its own entries, never from a setting.
    native = _holds_native_names(body)
    for tag in tags:
        try:
            label = languages.name(tag)
        except languages.UnknownLanguage:
            # No name known: the tag still names the language, and one plain entry beats leaving the language out.
            label = tag
        if native:
            # The registry may lack a native name for a tag; the English name still names the language, so the
            # list stays valid (one odd entry beats refusing the language).
            label = endonyms.native_name(tag) or label
        lines.append(f'{indent}"{tag}": "{label}",{nl}')
    # The closing brace sits on its own line: the new lines go before that line.
    at = _line_start(text, close)
    if text[at:close].strip():
        # The brace shares a line with the last entry: break the line first so the layout stays one entry per line.
        head = text[:close].rstrip()
        if not head.endswith(","):
            head += ","
        return head + nl + "".join(lines) + text[close:]
    return text[:at] + "".join(lines) + text[at:]


def _dart_span(text: str, name: str) -> tuple[int, int]:
    """(open, close) of the ``List<Locale>`` literal (named *name*, or the first one) in a Dart file."""
    pattern = (rf"\b{re.escape(name)}\s*=\s*(?:const\s*)?(?:<Locale>\s*)?\[" if name
               else r"List<Locale>\s+\w+\s*=\s*(?:const\s*)?(?:<Locale>\s*)?\[")
    match = re.search(pattern, text)
    if not match:
        raise _Unrecognized(NOT_RECOGNIZED, "no list of Locale values was found")
    open_at = match.end() - 1
    close = _close_of(text, open_at)
    if close < 0:
        raise _Unrecognized(NOT_RECOGNIZED, "the list of Locale values is not closed")
    return open_at, close


_DART_LOCALE = re.compile(r"""Locale\(\s*['"]([A-Za-z]{2,3})['"]\s*(?:,\s*['"]([A-Za-z0-9]+)['"]\s*)?,?\s*\)""")
# The form a script needs: ``Locale.fromSubtags(languageCode: 'zh', scriptCode: 'Hant', countryCode: 'TW')``.
_DART_SUBTAGS = re.compile(r"Locale\.fromSubtags\(([^)]*)\)")
_DART_PART = re.compile(r"""(languageCode|scriptCode|countryCode)\s*:\s*['"]([A-Za-z0-9]+)['"]""")


def _dart_literal(tag: str) -> str:
    """The Dart value of *tag*: ``Locale('de')``, ``Locale('pt', 'BR')``, or ``Locale.fromSubtags`` for a script."""
    language, *rest = tag.replace("_", "-").split("-")
    script = next((p.title() for p in rest if len(p) == 4 and p.isalpha()), "")
    region = next((p.upper() for p in rest if re.fullmatch(r"[A-Za-z]{2}|\d{3}", p)), "")
    if script:
        return (f"Locale.fromSubtags(languageCode: '{language.lower()}', scriptCode: '{script}'"
                + (f", countryCode: '{region}'" if region else "") + ")")
    return f"Locale('{language.lower()}', '{region}')" if region else f"Locale('{language.lower()}')"


def _dart_read(text: str, entry: LocaleListFile) -> set[str]:
    """The tags the Dart list holds (``Locale('de')`` is ``de``, ``Locale('en', 'AU')`` is ``en-au``)."""
    open_at, close = _dart_span(text, entry.name)
    body = re.sub(r"//[^\n]*", "", text[open_at + 1:close])
    tags = {_norm(f"{m.group(1)}-{m.group(2)}" if m.group(2) else m.group(1)) for m in _DART_LOCALE.finditer(body)}
    for match in _DART_SUBTAGS.finditer(body):
        parts = dict(_DART_PART.findall(match.group(1)))
        if parts.get("languageCode"):
            tags.add(_norm("-".join(parts[k] for k in ("languageCode", "scriptCode", "countryCode") if parts.get(k))))
    return tags


def _dart_add(text: str, entry: LocaleListFile, tags: list[str]) -> str:
    """Write one ``Locale`` line per tag in alphabetical place among the language-only entries of the Dart list."""
    open_at, close = _dart_span(text, entry.name)
    nl = _newline(text)
    body = text[open_at + 1:close]
    items = [(m.start() + open_at + 1, m.group(1).lower()) for m in _DART_LOCALE.finditer(body) if not m.group(2)]
    out = text
    # Insert from the back so earlier indexes stay valid; each tag goes before the first larger language-only entry.
    placed: list[tuple[int, str]] = []
    for tag in tags:
        later = [pos for pos, code in items if code > tag.lower()]
        if later:
            line_at = _line_start(out, later[0])
            indent = _indent_of(out, later[0])
        else:
            line_at = _line_start(out, close) if not out[_line_start(out, close):close].strip() else close
            indent = (_indent_of(out, items[-1][0]) if items else "  ")
        placed.append((line_at, f"{indent}{_dart_literal(tag)},{nl}"))
    for line_at, line in sorted(placed, key=lambda p: p[0], reverse=True):
        out = out[:line_at] + line + out[line_at:]
    return out


def _xml_span(text: str, tag: str) -> tuple[int, int]:
    """(content start, index of the closing tag) of the first ``<tag ...>`` element."""
    match = re.search(rf"<{tag}\b[^>]*>", text)
    end = text.find(f"</{tag}>", match.end()) if match else -1
    if not match or end < 0:
        raise _Unrecognized(NOT_RECOGNIZED, f"no <{tag}> element was found")
    return match.end(), end


def _android_read(text: str, entry: LocaleListFile) -> set[str]:
    """The tags an Android ``locales_config.xml`` declares."""
    start, end = _xml_span(text, "locale-config")
    body = re.sub(r"<!--.*?-->", "", text[start:end], flags=re.DOTALL)
    return {_norm(m.group(1)) for m in re.finditer(r'<locale\s+android:name="([^"]+)"', body)}


def _android_add(text: str, entry: LocaleListFile, tags: list[str]) -> str:
    """Write ``<locale android:name="tag" />`` lines before the closing element, with the existing indentation."""
    _start, end = _xml_span(text, "locale-config")
    nl = _newline(text)
    last = list(re.finditer(r'^([ \t]*)<locale\b', text[:end], re.MULTILINE))
    indent = last[-1].group(1) if last else "    "
    lines = "".join(f'{indent}<locale android:name="{tag}" />{nl}' for tag in tags)
    at = _line_start(text, end)
    return text[:at] + lines + text[at:]


def _ios_span(text: str) -> tuple[int, int]:
    """(content start, index of ``</array>``) of the CFBundleLocalizations array in an Info.plist."""
    key = re.search(r"<key>CFBundleLocalizations</key>\s*<array>", text)
    end = text.find("</array>", key.end()) if key else -1
    if not key or end < 0:
        raise _Unrecognized(NOT_RECOGNIZED, "no CFBundleLocalizations array was found")
    return key.end(), end


def _ios_read(text: str, entry: LocaleListFile) -> set[str]:
    """The tags an iOS ``CFBundleLocalizations`` array declares."""
    start, end = _ios_span(text)
    return {_norm(m.group(1)) for m in re.finditer(r"<string>([^<]+)</string>", text[start:end])}


def _ios_add(text: str, entry: LocaleListFile, tags: list[str]) -> str:
    """Write ``<string>tag</string>`` lines before ``</array>``, with the existing indentation."""
    start, end = _ios_span(text)
    nl = _newline(text)
    last = list(re.finditer(r"^([ \t]*)<string>", text[start:end], re.MULTILINE))
    indent = last[-1].group(1) if last else "\t\t"
    lines = "".join(f"{indent}<string>{tag}</string>{nl}" for tag in tags)
    at = _line_start(text, end)
    return text[:at] + lines + text[at:]


def _quoted_span(text: str, name: str) -> tuple[int, int]:
    """(open, close) of the bracketed list of quoted tags that follows *name* (a Gradle ``localeFilters += [...]``
    or Kotlin ``localeFilters += listOf(...)``)."""
    if not name:
        raise _Unrecognized(NOT_RECOGNIZED, "the entry has no name for the list")
    match = re.search(rf"\b{re.escape(name)}\b[^\[\n]*?(?:\[|\b(?:listOf|setOf|mutableSetOf|arrayOf)\s*\()", text)
    if not match:
        raise _Unrecognized(NOT_RECOGNIZED, f"no list named {name} was found")
    open_at = match.end() - 1
    close = _close_of(text, open_at)
    if close < 0:
        raise _Unrecognized(NOT_RECOGNIZED, f"{name} is not closed")
    return open_at, close


def _quoted_read(text: str, entry: LocaleListFile) -> set[str]:
    """The quoted tags the named list holds."""
    open_at, close = _quoted_span(text, entry.name)
    body = re.sub(r"//[^\n]*", "", text[open_at + 1:close])
    return {_norm(m.group(1)) for m in re.finditer(r"""['"]([A-Za-z][\w-]*)['"]""", body)}


def _quoted_add(text: str, entry: LocaleListFile, tags: list[str]) -> str:
    """Write the quoted tags on their own line before the closing bracket, after the last tag's comma."""
    open_at, close = _quoted_span(text, entry.name)
    nl = _newline(text)
    head = text[:close].rstrip()
    # The last tag needs its comma before more follow.
    if not head.endswith((",", "[", "(")):
        head += ","
    # The list's own quote mark: Kotlin has no single-quoted text, so a guess would break the build.
    used = re.search(r"""['"]""", text[open_at:close])
    quote = used.group(0) if used else ('"' if entry.file.endswith(".kts") else "'")
    joined = ", ".join(f"{quote}{tag}{quote}" for tag in tags)
    start = _line_start(text, close)
    alone = not text[start:close].strip()
    # A list on one line, or a closing bracket sharing a line with the last tag, is extended in place.
    if "\n" not in text[open_at:close] or not alone:
        return head + " " + joined + text[close:]
    tokens = list(re.finditer(r"^([ \t]+)['\"]", text[open_at:close], re.MULTILINE))
    indent = tokens[-1].group(1) if tokens else "  "
    # The tags get a line of their own; the bracket keeps its own line and indentation.
    return head + nl + indent + joined + "," + nl + text[start:close] + text[close:]


# Format name -> (read, add). The one table; a format is added here and in schema.LOCALE_LIST_FORMATS.
_HANDLERS: dict[str, tuple[Callable[[str, LocaleListFile], set[str]], Callable[[str, LocaleListFile, list[str]], str]]] = {
    "py_dict": (_py_dict_read, _py_dict_add),
    "dart_locale_list": (_dart_read, _dart_add),
    "android_locale_config": (_android_read, _android_add),
    "ios_localizations": (_ios_read, _ios_add),
    "quoted_list": (_quoted_read, _quoted_add),
}


# --- planning ------------------------------------------------------------------------------------------------

def _is_english(tag: str) -> bool:
    """English is the source language and the project's English variants are not targets: never registered."""
    return _norm(tag) == "en" or _norm(tag).startswith("en-")


def plan(project: ProjectRef, locales: Collection[str]) -> tuple[list[FileEdit], list[Refusal]]:
    """The edits that register *locales* in the project's lists, and the languages that cannot be; reads only.

    Language by language, so a language that cannot be written into one of its lists changes none of them: the
    working text of every file is copied before a language's edits and put back when one of them fails.
    """
    found = lists_of(project)
    entries = found.entries
    root = Path(project.root)
    originals: dict[str, bytes] = {}
    texts: dict[str, str] = {}
    refused: list[Refusal] = []
    added: dict[str, list[str]] = {}
    if not entries and not found.blocked:
        return [], []
    for tag in dict.fromkeys(locales):
        if _is_english(tag):
            continue
        # A list the tool cannot write holds back only a language its file does not mention already.
        held = next(((file, detail, code) for file, detail, code in found.blocked
                     if not mentions(_raw(root, file), tag)), None)
        if held:
            refused.append(Refusal(tag, held[0], held[2], held[1]))
            continue
        # A language the tool adds never goes into a PRIMARY table: it joins the secondary list, or the only list.
        applying = [e for e in entries if e.tier != "primary"]
        snapshot = dict(texts)
        try:
            for entry in applying:
                text = _load(root, entry.file, originals, texts)
                read, add = _HANDLERS[entry.format]
                # A language already in a list is done there; a table kept in two tiers also counts the other one.
                present = read(text, entry)
                if entry.format == "py_dict":
                    present |= _siblings_present(texts, entries, entry, root, originals)
                if _norm(tag) in present:
                    continue
                texts[entry.file] = add(text, entry, [tag])
                added.setdefault(entry.file, []).append(tag)
        except _Unrecognized as exc:
            # The language is left out whole: none of its edits are kept, and its file is named.
            texts.clear()
            texts.update(snapshot)
            for file, tags in added.items():
                added[file] = [t for t in tags if t != tag]
            refused.append(Refusal(tag, entry.file, exc.code, exc.detail))
    edits = [FileEdit(file, tuple(tags), texts[file].encode("utf-8"), originals[file])
             for file, tags in added.items() if tags and texts.get(file) is not None
             and texts[file].encode("utf-8") != originals[file]]
    return edits, refused


def _raw(root: Path, file: str) -> str:
    """The text of a file the tool cannot parse, for ``mentions``; "" when it cannot be read at all."""
    try:
        return (root / file).read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return ""


def read_entry(root: Path, entry: LocaleListFile) -> set[str]:
    """The tags one list holds on disk now; raises ``Unrecognized`` (``NO_FILE``, ``NOT_RECOGNIZED``) when it cannot."""
    return _HANDLERS[entry.format][0](_load(root, entry.file, {}, {}), entry)


def _load(root: Path, file: str, originals: dict[str, bytes], texts: dict[str, str]) -> str:
    """The working text of *file* (read once); raises ``_Unrecognized`` when the file is missing or not text."""
    if file not in texts:
        path = root / file
        try:
            data = path.read_bytes()
            texts[file] = data.decode("utf-8")
        except FileNotFoundError as exc:
            raise _Unrecognized(NO_FILE, "the file is not in the project") from exc
        except (OSError, UnicodeDecodeError) as exc:
            raise _Unrecognized(NOT_RECOGNIZED, f"the file cannot be read as text: {exc}") from exc
        originals[file] = data
    return texts[file]


def _siblings_present(texts: dict[str, str], entries: tuple[LocaleListFile, ...], entry: LocaleListFile,
                      root: Path, originals: dict[str, bytes]) -> set[str]:
    """Tags held by the other ``py_dict`` entries of the same file (a language lives in one tier's table only)."""
    out: set[str] = set()
    for other in entries:
        if other is not entry and other.file == entry.file and other.format == "py_dict":
            out |= _py_dict_read(_load(root, other.file, originals, texts), other)
    return out


# --- applying ------------------------------------------------------------------------------------------------

def apply(project: ProjectRef, backup_root: Path, locales: Collection[str]) -> Registration | None:
    """Register *locales*: ONE backup of every file first, then the writes, then the Undo record.

    None when the project keeps no lists, or every language is registered already (nothing written, no backup).
    Refused languages are returned even when nothing was written. BackupError and OSError propagate with nothing
    written: the backup of every file comes before the first write.
    """
    edits, refused = plan(project, locales)
    if not edits:
        return Registration((), tuple(refused)) if refused else None
    root = Path(project.root)
    # Someone saved a file between the plan and the backup: writing would throw that save away.
    if any(safe_read.read_bytes(root / e.file, "locale_register.apply") != e.original for e in edits):
        raise BackupError("a locale list changed while the registration ran; nothing was changed")
    run = file_undo.start(Path(backup_root), project.name, root, [e.file for e in edits], RUN_PREFIX)
    if any(safe_read.read_bytes(root / e.file, "locale_register.apply") != e.original for e in edits):
        shutil.rmtree(run.backup.folder, ignore_errors=True)
        raise BackupError("a locale list changed while the registration ran; nothing was changed")
    for edit in edits:
        atomic_write_bytes(root / edit.file, edit.updated)
    backup_run: str | None = run.run_id
    notes: tuple[str, ...] = ()
    try:
        file_undo.finish(run)
    except BackupError as exc:
        # Written and backed up, but without the record Undo could overwrite a later save: no Undo is offered.
        backup_run = None
        notes += (str(exc),)
    return Registration(tuple(edits), tuple(refused), str(run.backup.folder.resolve()), backup_run, notes)


def settle(project: ProjectRef, policy: Policy, locales: Collection[str]) -> Registration | None:
    """The run-start registration under *policy*; None when nothing was written or refused.

    *policy.allowed* False or *policy.write* False (changes not allowed, a count or a preview) writes nothing:
    the languages are then only checked, so the run can still leave out the ones the lists lack.
    """
    root = Path(policy.backup_root) if policy.backup_root is not None else default_root()
    if not policy.allowed or not policy.write:
        # Read only: what a real run would register is reported as refused-by-not-allowed by the caller.
        edits, refused = plan(project, locales)
        return Registration((), tuple(refused)) if refused else None
    return apply(project, root, locales)


def row(result: Registration) -> dict:
    """The pass as one JSON row: the files with the languages added, the refusals, and the Undo run."""
    return {"files": [{"file": f.file, "added": list(f.added)} for f in result.files],
            "added": list(result.added), "backup_run": result.backup_run,
            "refused": [{"locale": r.locale, "file": r.file, "code": r.code, "detail": r.detail}
                        for r in result.refused]}


# Public names of the readers, for ``hub.write.locale_detect`` (one parser per format, here and nowhere else).
Unrecognized = _Unrecognized
py_dict_span = _py_dict_span
py_dict_read = _py_dict_read
dart_read = _dart_read
android_read = _android_read
ios_read = _ios_read
quoted_read = _quoted_read
