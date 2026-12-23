"""The one brand / do-not-translate list: shipped defaults plus every stored layer (plan Phase 7, Decision 8).

Before this module the tool had three unrelated lists (the parser's ``DEFAULT_DNT``, the legacy machine
translation shield in ``i18n/mt_fallback.py`` and the whole-string passthrough list in ``i18n/dictionaries.py``)
and the tool-wide ``do_not_translate`` setting reached none of them. Every reader now asks this module, so masking
before a model call and the ``dnt.count`` check can never disagree about what a brand is.

Layers, in the order they are added to the answer of :func:`effective`:

1. Shipped defaults of one *scope* (``SHIPPED`` below), minus the ones switched off for the project.
2. The tool-wide list: ``settings/shared.json`` ``shared.do_not_translate`` (the existing setting, one home).
3. The project's own terms: ``dnt_terms`` of its config (passed in by the caller, which already holds it) and the
   hub-side override ``settings/projects/<name>.json`` ``do_not_translate``.
4. Terms the developer accepted from a suggestion (stored here, see below).

Scopes, because the three old lists did different jobs and each must keep its exact behavior:

``parser``
    Terms the span parser finds as ``dnt`` spans: masked before the model call, counted by ``dnt.count``.
``shield``
    Terms the legacy MT shield masks with ``ZZ<n>ZZ``. Includes code identifiers (file names, config keys) that
    the parser does not treat as brands. ORDER MATTERS here: the sentinel numbers follow the list order, and a
    longer term must be masked before a shorter one inside it.
``kept``
    Product and technical words that stay Latin inside a translated sentence. Only the leftover-English and
    wrong-script checks read this scope: they do not count these words as English left untranslated. It never
    masks or shields anything.
``whole_string``
    Source strings that stay identical in every locale (``generate_locales`` passthrough). Whole strings, not
    words inside a sentence.

Stored decisions: ``<hub root>/settings/brand_list.json`` (``brand-list.v1``), hub-side only. It never lives in a
project's files or in the English library::

    {"schema": "brand-list.v1",
     "accepted": {"<project>": ["Term", ...]},      # suggestions the developer accepted
     "rejected": {"<project>": ["Word", ...]},      # suggestions refused, never offered twice
     "switched_off": {"*": ["Term"], "<project>": ["Term"]}}   # shipped terms turned off ("*" = tool-wide)

This module reads files with the standard library only and imports nothing else of the hub at load time: the
parser, the legacy shield and ``dictionaries`` all import it, some of them before the rest of the hub is on
``sys.path``.
"""
from __future__ import annotations

import json
import os
import time
from collections.abc import Iterable, Sequence
from pathlib import Path

import data_paths

SCOPE_PARSER = "parser"
SCOPE_SHIELD = "shield"
SCOPE_WHOLE_STRING = "whole_string"
SCOPE_KEPT = "kept"
SCOPES = (SCOPE_PARSER, SCOPE_SHIELD, SCOPE_WHOLE_STRING, SCOPE_KEPT)

SCHEMA = "brand-list.v1"
STATE_FILE = "brand_list.json"
# The existing tool-wide and per-project settings sections (hub/settings/fields.py); spelled here once for readers.
TOOL_WIDE_SETTING = "do_not_translate"
# Key of the "all projects" entry in the switched-off table.
ALL_PROJECTS = "*"

# Scopes whose answer means "mask this word"; the tool-wide, project and accepted layers apply to these only.
_MASKING_SCOPES = (SCOPE_PARSER, SCOPE_SHIELD)

_P, _S, _W, _K = SCOPE_PARSER, SCOPE_SHIELD, SCOPE_WHOLE_STRING, SCOPE_KEPT

# Each shipped term is written ONCE with the scopes that use it. The relative order of the ``shield`` terms is the
# order the legacy shield has always applied them in (longest / most specific first); do not reorder them.
SHIPPED: tuple[tuple[str, tuple[str, ...]], ...] = (
    # --- shield: code identifiers MT had transliterated ("violations.json" -> Arabic, "dart analyze" -> "the
    # projectile"). A code identifier is literal in every language. Longest / most specific first.
    ("workspace.textDocuments", (_S,)),
    ("analysis_options", (_S,)),
    ("dev_dependencies", (_S,)),
    ("violations.json", (_S,)),
    ("pubspec.yaml", (_S,)),
    ("pubspec.lock", (_S,)),
    ("build_runner", (_S,)),
    ("saropa_lints", (_S,)),
    ("dart analyze", (_S,)),
    ("dart format", (_S,)),
    ("Drift Advisor", (_S,)),
    ("Saropa Lints", (_P, _S)),
    # Product names (owner ruling): kept in English in every locale. Matching is case-sensitive, so the generic
    # phrases "code health" / "package vibrancy" are still translated.
    ("Package Vibrancy", (_S,)),
    ("Code Health", (_S,)),
    ("VS Code", (_P, _S)),
    ("pub.dev", (_P, _S)),
    ("GitHub", (_P, _S)),
    ("Flutter", (_P, _S)),
    ("OWASP", (_S,)),
    ("Daemon", (_S,)),
    ("SPDX", (_S,)),
    ("Dart", (_P, _S)),
    ("RSS", (_S,)),
    ("PID", (_S,)),
    ("OSV", (_S,)),
    ("Saropa", (_P, _S)),
    # --- parser only (the shield above does not list them). The parser sorts its terms longest first itself, so
    # the position of these rows does not matter. "Ordinary words that are also store names (Marketplace)" stay
    # out: listing them here would force English in every project; a project adds them through dnt_terms.
    ("Saropa Contacts", (_P,)),
    ("Saropa Log Capture", (_P,)),
    ("Saropa Drift Advisor", (_P,)),
    ("Saropa Workspace", (_P,)),
    ("Visual Studio Code", (_P,)),
    ("Drift", (_P,)),
    ("SQLite", (_P,)),
    ("Ollama", (_P,)),
    ("Google", (_P,)),
    # Android tool name that was being translated (saropa-log-capture).
    ("Logcat", (_P,)),
    # --- whole_string: strings kept identical in every locale. Only add a string whose English value is a
    # technical identifier, column header keyword or code-level token, never ordinary prose: an entry here
    # silently suppresses translation of that exact string in EVERY locale.
    ("Migration", (_W,)),
    ("Mobile", (_W,)),
    ("Web", (_W,)),
    ("runtime_tier", (_W,)),
    ("rule_name", (_W,)),
    ("saropa_quality_gate.yaml thresholds", (_W,)),
    ("saropa_tier", (_W,)),
    ("{grade} · {score}/100", (_W,)),
    # Product/SDK proper nouns and the Saropa feature name: one spelling worldwide.
    ("Dart SDK", (_W,)),
    ("Flutter SDK", (_W,)),
    ("Flutter daemons", (_W,)),
    ("Vibrancy", (_W,)),
    # Dart analyzer comment directive: literal code syntax.
    ("// ignore_for_file:", (_W,)),
    # "saropa_lints" and "pubspec" are config-file / package identifiers, not prose.
    ("saropa_lints: pubspec {version}", (_W,)),
    # Memory readout: RSS and heap are process-metric terms, universally English.
    ("{rss} RSS · {heap} / {heapTotal} heap", (_W,)),
    # Product/protocol names and abbreviations written the same worldwide.
    ("WASM", (_W,)),
    ("GitHub Actions CI", (_W,)),
    ("+docs", (_W,)),
    ("N/A", (_W,)),
    ("UPDATE", (_W,)),
    # --- kept: product and technical words that stay Latin in a sentence of any language (the checks for English
    # left untranslated and for the wrong script skip them). Matching is case-sensitive, so the ordinary words
    # "python" or "readme" in lower case are still judged.
    ("Python", (_K,)),
    ("Qwen", (_K,)),
    ("NLLB", (_K,)),
    ("Homebrew", (_K,)),
    ("Claude Code", (_K,)),
    ("JSON", (_K,)),
    ("HTML", (_K,)),
    ("README", (_K,)),
    ("llama", (_K,)),
)


def shipped(scope: str) -> tuple[str, ...]:
    """The shipped default terms of *scope*, in table order (a typo in *scope* is an error, not an empty list)."""
    if scope not in SCOPES:
        raise ValueError(f"unknown brand list scope {scope!r}; expected one of {SCOPES}")
    return tuple(term for term, scopes in SHIPPED if scope in scopes)


# ----- reading the stored layers -------------------------------------------------------------------------------

# Last read of each file: path -> ((mtime_ns, size), parsed object). The parser asks on every parse, so an
# unchanged file must cost one stat and no JSON read.
_file_cache: dict[str, tuple[tuple[int, int], object]] = {}
# Hub root per (settings env, local app data): data_paths loads its path module from disk on every call, which is
# too slow for the parser's hot path; the answer only changes when the environment does.
_root_cache: dict[tuple[str, str, str], Path] = {}


def hub_root() -> Path:
    """The per-machine hub folder (same resolution as ``hub.settings.paths.hub_root``)."""
    key = (os.environ.get("SAROPA_TRANSLATE_SETTINGS_DIR", ""), os.environ.get("OLLAMA_MODELS", ""), os.environ.get("LOCALAPPDATA", ""))
    root = _root_cache.get(key)
    if root is None:
        root = _root_cache[key] = data_paths.hub_root()
    return root


def _read_object(path: Path) -> dict:
    """The JSON object in *path*; ``{}`` for a missing, unreadable or wrongly shaped file.

    A damaged settings file is reported by the settings screens (``SettingsError``). A reader on the translate
    path must not crash on it and must not guess: it falls back to the shipped list, the same as no file.
    """
    try:
        stat = path.stat()
    except OSError:
        return {}
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _file_cache.get(str(path))
    # Same file as the last read: reuse the parsed object.
    if cached is not None and cached[0] == key:
        return cached[1]  # type: ignore[return-value]
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        raw = {}
    obj = raw if isinstance(raw, dict) else {}
    _file_cache[str(path)] = (key, obj)
    return obj


def _texts(value: object) -> tuple[str, ...]:
    """The non-empty text items of a stored list; anything else is ignored rather than guessed at."""
    if not isinstance(value, list):
        return ()
    return tuple(x.strip() for x in value if isinstance(x, str) and x.strip())


def tool_wide(root: Path | None = None) -> tuple[str, ...]:
    """The tool-wide list: ``shared.do_not_translate`` of ``settings/shared.json``."""
    doc = _read_object((root or hub_root()) / "settings" / "shared.json")
    shared = doc.get("shared")
    return _texts(shared.get(TOOL_WIDE_SETTING)) if isinstance(shared, dict) else ()


def _file_stem(project: str) -> str:
    """The project name as a safe file name (``safe_name``), so a name with a separator cannot leave the folder.

    Fix: the stamp and the reader each spelled the file name themselves; one helper keeps them on the same file.
    Imported inside the function: this module must not load the write package at import time. A name safe_name
    refuses has no override file, so it maps to a name safe_name never yields
    (it starts with "-"), which no override file carries.
    """
    from hub.write.backup import BackupError, safe_name  # noqa: PLC0415

    try:
        return safe_name(project, "project name")
    except BackupError:
        return "-invalid-project-name"


# Directory listing cache for _override_file: folder -> (folder mtime in ns, file names). effective() runs once per
# text in a large run, and each call listed the whole settings folder. The folder's mtime changes whenever a file is
# added, removed or renamed in it, so an unchanged mtime means the cached names are still the folder's names.
_NAMES_CACHE: dict[str, tuple[int, list[str]]] = {}
# How old a folder's mtime must be before its listing is trusted: longer than the coarsest file system clock tick (FAT, 2 s).
_SETTLE_NS = 3_000_000_000


def _folder_names(folder: Path) -> list[str]:
    """The file names in *folder*, listed again only when the folder's mtime changed since the last listing."""
    key = str(folder)
    mtime = folder.stat().st_mtime_ns  # raises OSError for a missing folder; the caller handles it
    hit = _NAMES_CACHE.get(key)
    if hit is not None and hit[0] == mtime:
        return hit[1]
    names = os.listdir(folder)
    # Fix: a file changed again within the folder clock's tick (about 16 ms on Windows, 2 s on FAT) leaves the mtime
    # as it was, so a cached listing could name a file that is gone or miss one just made, and the case-collision
    # guard then judged a project by the stale names. Only a listing whose mtime is clearly in the past is kept
    # (the "racy timestamp" rule of version control tools); a younger one is read again on the next call.
    if time.time_ns() - mtime > _SETTLE_NS:
        _NAMES_CACHE[key] = (mtime, names)
    else:
        _NAMES_CACHE.pop(key, None)
    return names


def _override_file(project: str, root: Path) -> Path:
    """The override file of *project*, or a path that does not exist when the file on disk belongs to another name.

    Fix (stem collision): ``safe_name`` accepts "Foo" and "foo" as different names and the registry registers both
    (names are compared exactly), but on a case-insensitive disk (Windows, macOS) they open the same file. The
    second project then read the first one's ``do_not_translate`` list. The file's real spelling on disk
    (``resolve`` returns it) must equal the wanted stem, otherwise this project has no override: it never reads
    another project's words. Names ``safe_name`` refuses all map to one stem that never exists, so they have no
    override either and are never merged with each other.
    """
    path = root / "settings" / "projects" / f"{_file_stem(project)}.json"
    try:
        # Fix: the guard compared ``path.resolve().name`` with the wanted name, but ``resolve`` does not restore the
        # on-disk case on macOS, so the guard did nothing there. The folder's own name list is compared instead,
        # case-insensitively, so it holds on every OS: when the exact name is absent and only a case-variant is
        # present, the variant belongs to another project and this one has no override.
        names = _folder_names(path.parent)
        if path.name not in names and any(n.lower() == path.name.lower() for n in names):
            return path.with_name("-other-project-owns-this-file.json")
    except OSError:
        # A missing or unreadable folder is treated as the plain path: the reader then reports no file.
        pass
    return path


def _project_override(project: str, root: Path) -> tuple[str, ...]:
    """The hub-side override list of one project: ``settings/projects/<name>.json`` ``do_not_translate``."""
    doc = _read_object(_override_file(project, root))
    settings = doc.get("settings")
    return _texts(settings.get(TOOL_WIDE_SETTING)) if isinstance(settings, dict) else ()


def accepted(project: str, root: Path | None = None) -> tuple[str, ...]:
    """The terms the developer accepted for *project* (stored hub-side); empty when none."""
    return tuple(state(root).get("accepted", {}).get(project, ()))


def state(root: Path | None = None) -> dict:
    """The stored decisions with every section present: ``accepted``, ``rejected`` and ``switched_off``."""
    doc = _read_object((root or hub_root()) / "settings" / STATE_FILE)
    out: dict = {"schema": SCHEMA}
    for section in ("accepted", "rejected", "switched_off"):
        raw = doc.get(section)
        out[section] = {str(k): list(_texts(v)) for k, v in raw.items()} if isinstance(raw, dict) else {}
    return out


# ----- the answer ------------------------------------------------------------------------------------------------


def _dedupe(terms: Iterable[str]) -> tuple[str, ...]:
    """The terms without repeats, first occurrence kept, so a term in two layers is listed once."""
    return tuple(dict.fromkeys(t for t in terms if t))


# (scope, hub root, project) -> (file stamp, answer) for answers that need no caller-supplied terms.
_answer_cache: dict[tuple[str, str, str | None], tuple[tuple, tuple[str, ...]]] = {}


# Seconds a file stamp is trusted before the files are stat-ed again. Fix: the parser asks for the list on every
# parse and every ask stat-ed two or three files; a scan of one project parses about 28,000 texts, so it made
# about 58,000 stat calls (6.5 s of a 24 s scan on an idle disk). On a busy disk (other children reading
# hundreds of MB of state files) each stat waits in the queue, which stalled the plural scan on its first file
# until the check's time limit. A change is still seen within this window by a long-running process.
_STAMP_TTL = 1.0

# (root, project) -> (monotonic time of the last stat, stamp it returned).
_stamp_seen: dict[tuple[str, str | None], tuple[float, tuple]] = {}


def _stamp_recent(root: Path, project: str | None = None) -> tuple:
    """_stamp, but the files are stat-ed at most once per _STAMP_TTL seconds for the same root and project."""
    key = (str(root), project)
    now = time.monotonic()
    seen = _stamp_seen.get(key)
    # Inside the window the answer of the last look stands; no file system call is made.
    if seen is not None and now - seen[0] < _STAMP_TTL:
        return seen[1]
    stamp = _stamp(root, project)
    _stamp_seen[key] = (now, stamp)
    return stamp


# Counts the forgets, so a holder of values derived from the lists (validate.memo's key parts) sees an in-process write.
generation = 0


def forget_stamps() -> None:
    """Drop every remembered file stamp so the next ask looks at the files again (called after an in-process write)."""
    global generation  # noqa: PLW0603 - a counter other modules compare
    generation += 1
    _stamp_seen.clear()


def _stamp(root: Path, project: str | None = None) -> tuple:
    """Modification time and size of the files an answer reads (None for a missing file).

    Always the tool-wide setting and the stored decisions; with a project also that project's override file, so
    editing it is seen at once by a long-running process.
    """
    files = [root / "settings" / "shared.json", root / "settings" / STATE_FILE]
    if project is not None:
        # Same file as _project_override reads (including its case-collision guard), so the stamp watches the
        # file that is actually used.
        files.append(_override_file(project, root))
    out = []
    for file in files:
        try:
            st = file.stat()
            out.append((st.st_mtime_ns, st.st_size))
        except OSError:
            out.append(None)
    return tuple(out)


def effective(scope: str = SCOPE_PARSER, *, project: str | None = None, project_terms: Sequence[str] = (),
              root: Path | None = None) -> tuple[str, ...]:
    """The effective list for *scope*: shipped (minus switched off) + tool-wide + project + accepted.

    *project* names the registered project whose hub-side layers (override list, accepted terms, switched-off
    defaults) apply; None gives the tool-wide answer, which is what the parser uses on its own. *project_terms* is
    the project's config ``dnt_terms``, passed in because the caller already holds the loaded config.
    """
    base = root or hub_root()
    # The parser asks on every parse: answer from memory while no file it reads changed. Fix: the memo used to be
    # tool-wide only, so a per-project answer (accepted and switched-off terms) re-read the files on every parse;
    # it is now kept per project. Not used when the caller adds its own terms, which the key cannot see.
    stamp = _stamp_recent(base, project) if not project_terms else None
    cache_key = (scope, str(base), project)
    if stamp is not None and cache_key in _answer_cache and _answer_cache[cache_key][0] == stamp:
        return _answer_cache[cache_key][1]
    stored = state(base)
    off = set(stored["switched_off"].get(ALL_PROJECTS, ()))
    extras: list[str] = list(tool_wide(base))
    if project is not None:
        off |= set(stored["switched_off"].get(project, ()))
        extras += _project_override(project, base)
    extras += project_terms
    if project is not None:
        extras += stored["accepted"].get(project, ())
    kept = [t for t in shipped(scope) if t not in off]
    # Fix: the extra layers say "mask this word". Only the parser and shield scopes mean that; whole_string is
    # exact source strings and kept is words the checks skip, so an accepted brand such as "Update" made the
    # standalone string "Update" stay untranslated in every locale.
    if scope not in _MASKING_SCOPES:
        extras = []
    result = _dedupe([*kept, *extras])
    # Only the legacy shield depends on order: a longer term must be masked before a shorter one inside it, or
    # "Saropa" would shield the first half of an added "Saropa Translate". Sorted only when something was added,
    # so the shipped-only answer keeps the exact order (and so the sentinel numbers) it always had.
    if scope == SCOPE_SHIELD and extras:
        result = tuple(sorted(result, key=len, reverse=True))
    if stamp is not None:
        _answer_cache[cache_key] = (stamp, result)
    return result


def fingerprint(scope: str = SCOPE_PARSER, *, project: str | None = None) -> str:
    """Empty while the answer (for *project*, or tool-wide) equals the shipped list, otherwise it joined into one text.

    For cache keys: a cache of parses or validation findings must not outlive a change of the list, but a key that
    gains a part for everybody would throw away every stored entry once. Empty keeps the old keys valid.
    """
    # Fix: a project's accepted and switched-off terms change parses and findings, so they must change the key too.
    now = effective(scope, project=project)
    return "" if now == shipped(scope) else "\n".join(now)


# ----- editing the stored decisions ------------------------------------------------------------------------------


def _clean(term: str) -> str:
    """The term trimmed; empty text or a control character is refused so a stray paste cannot enter the list."""
    text = term.strip() if isinstance(term, str) else ""
    if not text or any(ord(ch) < 32 for ch in text):
        raise ValueError("a brand term must be non-empty text without control characters")
    return text


def _save(root: Path, doc: dict) -> None:
    """Write the state atomically (a crash leaves the old file or the new one, never half)."""
    # Imported here: hub.project_config pulls in the config schema, which the parser must not load at import time.
    from hub.project_config._io import write_json_atomic  # noqa: PLC0415

    write_json_atomic(root / "settings" / STATE_FILE, doc)
    # This process just changed the file, so its own next ask must see the change at once, not after the window.
    # (write_json_atomic also clears; kept so the guarantee does not depend on that hook.)
    forget_stamps()


def _edit(section: str, key: str, term: str, present: bool, root: Path | None) -> bool:
    """Add or remove *term* in ``state[section][key]``; True when the stored file changed."""
    base = root or hub_root()
    doc = state(base)
    items = doc[section].setdefault(key, [])
    text = _clean(term)
    # Already in the wanted state: write nothing, so a repeat click leaves the file untouched.
    if (text in items) == present:
        return False
    if present:
        items.append(text)
    else:
        items.remove(text)
        # An emptied list is dropped so the file does not accumulate empty project entries.
        if not items:
            del doc[section][key]
    _save(base, doc)
    return True


def accept(project: str, term: str, root: Path | None = None) -> bool:
    """Record a suggestion the developer accepted; it also leaves the rejected list. True when the file changed."""
    changed = _edit("rejected", project, term, False, root)
    return _edit("accepted", project, term, True, root) or changed


def reject(project: str, term: str, root: Path | None = None) -> bool:
    """Record a refused suggestion so it is not offered twice; it also leaves the accepted list."""
    changed = _edit("accepted", project, term, False, root)
    return _edit("rejected", project, term, True, root) or changed


def set_default_off(term: str, off: bool, project: str | None = None, root: Path | None = None) -> bool:
    """Switch a shipped term off (or back on) for *project*, or for every project when it is None."""
    return _edit("switched_off", ALL_PROJECTS if project is None else project, term, off, root)
