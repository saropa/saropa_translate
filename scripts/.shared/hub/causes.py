"""Why a command failed or stopped, as a stable cause code (contract C-A, "Failure cause").

The one place that names failure causes. A screen words each code and its fix
itself (``extension/src/causes.ts``); the English text printed for the console
stays as it was. Why this exists: a failed run showed only "The run did not
finish" and a log path, so the person had to read a traceback to learn that
Ollama was stopped or a translation file had a missing comma.

``report`` writes one line on stderr, only when ``SAROPA_PROGRESS=json``::

    saropa-cause: {"v":1,"code":"file_unreadable","file":"l10n/app_de.arb","line":3,"detail":"..."}

Exceptions are matched by class name along the MRO, not by ``isinstance``:
classifying must never import (and so never fail on) the module that raised.
Standard library only, for the same reason.
"""
from __future__ import annotations

import errno
import json
import os
import re
import shutil
import sys
from collections.abc import Callable
from dataclasses import dataclass, field

# The same switch as progress lines (hub.cli._common); a person at a console gets no machine lines.
PROGRESS_ENV = "SAROPA_PROGRESS"
PROGRESS_MODE = "json"
CAUSE_PREFIX = "saropa-cause: "
CAUSE_VERSION = 1
# Longest detail kept: a screen shows one line, the log keeps the rest.
MAX_DETAIL = 240

# The code for a failure with no known cause; its ``detail`` carries the error's own line.
UNKNOWN = "unknown"

# Every code a command may send. docs/analysis/run_failure_causes.md lists trigger, words and fix,
# and extension/src/causes.ts must word each one (test_causes checks both).
CODES: tuple[str, ...] = (
    # Ollama and models.
    "ollama_not_installed", "ollama_not_running", "ollama_no_answer", "ollama_timeout", "ollama_server_error", "ollama_error",
    # Ollama refused a model that needs a newer Ollama (is_version_refusal below); updating Ollama clears it.
    "ollama_too_old",
    "out_of_memory", "vram", "vram_unknown", "not_pulled", "not_resident", "load_failed", "no_model",
    # A llama.cpp model refused before its start (hub.engines.llamacpp.backend): too little free system memory
    # (with the smaller size that fits and the apps to close), llama.cpp missing or too old, or no size fits
    # this PC. Before, all three read as load_failed, whose words blame Ollama and say to restart it.
    "ram", "llamacpp_missing", "llamacpp_no_fit",
    # Permission to run or to write.
    "owner_go_missing", "agent_session", "changes_not_allowed", "project_not_registered", "project_protected",
    "engine_not_allowed",
    # The project and its files.
    "project_not_found", "project_settings_invalid", "file_unreadable", "file_missing", "file_locked",
    "source_unparsable",
    # A JSON translation file lists one text twice (adapters.base.DuplicateKeysError): unreadable, with a fix the
    # tool can make (``duplicate_keys --apply``), so a screen offers that button instead of only "correct the file".
    "duplicate_keys",
    # A JSON language file left with git merge-conflict markers (adapters.base.ConflictMarkersError): unreadable, with a
    # fix the tool can make (``resolve_conflict --apply``), so a screen offers Resolve Conflict, not only Open File.
    "merge_conflict",
    # A duplicate the run could not fix because the project's changes are not allowed (DuplicateKeysLockedError):
    # that language is skipped, and its fix is Allow Changes.
    "duplicate_keys_not_allowed",
    # A run fixed a language file's duplicate texts before translating it (hub.write.duplicate_keys.settle): one
    # notice per file with its counts and backup run, so the screen shows the result line and Undo on that language.
    "duplicates_fixed",
    # A run cleaned placeholders the English text no longer uses out of the ARB language files, at its start or its
    # end (hub.write.placeholder_cleanup): one notice per pass with the counts and the ONE backup run Undo restores.
    "placeholders_cleaned",
    # A run or Repair checked the project's JSON language files and rewrote some in the tool's one JSON layout, or found
    # a file that fails the check (hub.write.json_format): one notice per pass with the counts, the first failing file
    # and the ONE backup run Undo restores.
    "files_checked",
    # A run added new languages to the project's own language lists before translating (hub.write.locale_register):
    # one notice per pass with the languages, the files and the ONE backup run Undo restores.
    "locales_registered",
    # After a run, the rules wrote the variant files (hub.cli.run.rules_after): the count and the backup run Undo restores.
    "rules_written",
    # A run or its count skipped languages whose translation file cannot be read, and did the rest
    # (hub.cli.run._report_skipped_languages). A notice of a run that ended well: it names the languages and why.
    "languages_skipped",
    # A command named an English file or resource that the project settings do not list.
    "resource_unknown",
    # A removal named texts the scan no longer reports as unused: the screen's list is older than the code.
    "unused_list_old",
    # A removal asked for texts only resources with the key scan turned off (or without a scanner) define.
    "resource_not_scanned",
    # Resources of the settings that cannot be told apart safely (one name twice, one language file in two formats).
    "resource_clash",
    # This PC and the tool's own data.
    "disk_full", "backup_failed", "pc_memory", "python_package_missing", "tool_settings_damaged",
    "tool_records_damaged", "helper_running", "key_unreadable", "git_failed", "network",
    # How a translation run ended.
    # Another job (the Saropa Workspace extension, Contacts' old script, a second tool window) holds the machine-wide
    # GPU lock (hub.translate.gpu_lock), so no model was loaded and nothing was written.
    "gpu_lock_held",
    "run_stopped", "values_restored", "writes_refused", "all_held", "canceled",
    # The owner paused the run (run --pause-file); the rest waits for a resume.
    "run_paused",
    # One language's counts of a run that finished or paused (hub.cli.run._report_tally): texts written, held back,
    # failed. Never a cause of failure; the finish notification counts the written texts from it.
    "run_tally",
    # Texts not sent again: the same request already put a fixed number in a plural form shown for other
    # numbers (hub.translate.runner.held_reason). A notice on a run that ended well.
    "plural_number_held",
    # Texts not sent again: their answer worded a plural one form exactly like its other form, over an older text
    # with words of its own, so the write kept the older text (hub.translate.parking.HOLD_SINGULAR_KEPT). A notice
    # too. (No quoted words in this list's comments: the extension's test reads every quoted word here as a code.)
    "plural_singular_held",
    # Texts not sent again: their answer said a word twice or more (hub.translate.parking.HOLD_REPEAT). A notice.
    "repeated_words_held",
    # Texts not sent again: every way a run has to ask for them was refused (hub.translate.second_tries). A notice.
    "second_tries_held",
    # How many refused texts a run asked for again in another way, and how many of them that closed. A notice.
    "second_tries",
    # The holding database of engine answers cannot be read or written, so nothing is translated or saved
    # until it is set aside.
    "holding_damaged",
    # ``scan`` chose no project, so it checked nothing and still ended well (exit 0): every registered
    # project is excluded, or none is registered. A notice, so a screen never reads the exit code as a finished check.
    "none_included", "none_registered",
    UNKNOWN,
)

# Exception class name -> code. The first class in the MRO that is listed wins, so a subclass
# (NoGoAhead is a PermissionError) is named for what it is rather than for its base.
_BY_CLASS: dict[str, str] = {
    "ModelNotPulled": "not_pulled", "NotResident": "not_resident", "VramUnknown": "vram_unknown",
    "NotEnoughVram": "vram", "LoadRefused": "load_failed",
    "NotEnoughRam": "ram", "ServerMissing": "llamacpp_missing", "NoQuantFits": "llamacpp_no_fit",
    "NoGoAhead": "owner_go_missing",
    # The benchmark client names a slow answer with its own class.
    "OllamaTimeout": "ollama_timeout",
    "EngineNotAllowed": "engine_not_allowed", "CloudEngineRefused": "engine_not_allowed",
    "MissingResourceError": "file_missing", "AdapterReadError": "file_unreadable",
    # Listed so the subclass wins over AdapterReadError (the first class of the MRO in this table is used).
    "ConflictMarkersError": "merge_conflict", "DuplicateKeysError": "duplicate_keys", "DuplicateKeysLockedError": "duplicate_keys_not_allowed",
    "AdapterConfigError": "project_settings_invalid", "ConfigError": "project_settings_invalid",
    "RegistryError": "tool_settings_damaged", "SettingsError": "tool_settings_damaged",
    "JsonFileError": "tool_settings_damaged",
    "StoreReadError": "tool_records_damaged", "IssuesStoreError": "tool_records_damaged",
    "JournalError": "tool_records_damaged",
    "AtomicWriteError": "file_locked", "PermissionError": "file_locked",
    "BackupError": "backup_failed",
    "DiskTooSmall": "disk_full",
    "MemoryError": "pc_memory",
    "ModuleNotFoundError": "python_package_missing",
    "AlreadyRunning": "helper_running",
    "KeyStoreError": "key_unreadable", "ProtectorError": "key_unreadable",
    "GitError": "git_failed",
    "OnlineError": "network",
    "UnknownResource": "resource_unknown",
    "ResourceClash": "resource_clash",
    "UnicodeDecodeError": "file_unreadable", "JSONDecodeError": "file_unreadable",
    "FileNotFoundError": "file_missing",
    "KeyboardInterrupt": "canceled",
}

# A file named inside an error message: the last path-like word with a translation or settings suffix.
_FILE = re.compile(r"((?:[A-Za-z]:[\\/])?[\w.@\-\\/]+\.(?:arb|json|jsonl|yaml|yml|ts|js|html|csv|xml|po))\b")
# "line 345" as json's own message words it.
_LINE = re.compile(r"\bline (\d+)")
# Windows error numbers for a full disk (ERROR_DISK_FULL, ERROR_HANDLE_DISK_FULL).
_WIN_DISK_FULL = (112, 39)

# Ollama's refusals of a model that needs a newer server. Checked against Ollama's source on 2026-12-04:
# server/images.go checkPullRequires says "model requires ollama version X or newer (current version is vY)";
# the registry (closed source) answers the manifest request with HTTP 412 and "The model you are attempting
# to pull requires a newer version of Ollama". Matched loosely on purpose, so a reworded release still counts:
# "requires" near "newer/later/more recent version of Ollama", "requires Ollama (version) <number>",
# "Ollama <number> or newer/later/higher", or "manifest: 412" (the registry's version gate). The 412 must
# follow "manifest:" directly, so another error that merely holds the number (a port, a byte count) is not it.
# Kept here (standard library only) so the cause classifier and every caller share one matcher.
_VERSION_REFUSAL = re.compile(
    r"requires\s+(?:a\s+)?(?:newer|later|more\s+recent)\s+version\s+of\s+ollama"
    r"|requires\s+ollama\s+(?:version\s+)?v?\d"
    r"|ollama\s+(?:version\s+)?v?\d[\w.\-]*\s+or\s+(?:newer|later|higher)"
    r"|manifest:\s*412\b",
    re.IGNORECASE,
)


def is_version_refusal(text: str | None) -> bool:
    """True when an Ollama error says the server is too old for the model (any wording above)."""
    return bool(_VERSION_REFUSAL.search(text or ""))


@dataclass(frozen=True)
class Cause:
    """One cause: a code of ``CODES`` and the facts a screen words it with."""

    code: str
    facts: dict = field(default_factory=dict)


def one_line(text: str) -> str:
    """*text* as one bounded line: the last non-blank line, so a pasted traceback gives its error."""
    lines = [line.strip() for line in str(text).splitlines() if line.strip()]
    return " ".join(lines[-1].split())[:MAX_DETAIL] if lines else ""


def file_facts(message: str) -> dict:
    """``file`` (and ``line``) named in *message*; empty when it names none."""
    found = _FILE.findall(message)
    if not found:
        return {}
    # The first path is the file the message is about; later ones are inside the cause's text.
    facts: dict = {"file": found[0]}
    line = _LINE.search(message)
    if line:
        facts["line"] = int(line.group(1))
    return facts


def _chain(exc: BaseException) -> list[BaseException]:
    """*exc* and what caused it, outermost first (bounded, so a cycle cannot loop)."""
    out: list[BaseException] = []
    seen: BaseException | None = exc
    while seen is not None and seen not in out and len(out) < 8:
        out.append(seen)
        seen = seen.__cause__ or seen.__context__
    return out


def _disk_full(exc: BaseException) -> bool:
    """True for the system's "no space left" error, on either platform."""
    return isinstance(exc, OSError) and (exc.errno == errno.ENOSPC or getattr(exc, "winerror", None) in _WIN_DISK_FULL)


def ollama_installed(which: Callable[[str], str | None] = shutil.which) -> bool:
    """True when an Ollama program can be found on this PC (PATH or the default install folder)."""
    if which("ollama"):
        return True
    local = os.environ.get("LOCALAPPDATA", "")
    # The Windows installer puts it here and an already-open editor has the old PATH.
    return bool(local) and os.path.isfile(os.path.join(local, "Programs", "Ollama", "ollama.exe"))


def _ollama(exc: BaseException) -> str:
    """The code for a server that did not answer or answered with an error."""
    if type(exc).__name__ == "OllamaUnavailable":
        # A timeout means a server is there but slow or stuck; the fix differs from starting it.
        if getattr(exc, "timeout", False):
            return "ollama_timeout"
        return "ollama_not_running" if ollama_installed() else "ollama_not_installed"
    # A server too old for the model: its fix is an Ollama update, not a restart or another model, so it is
    # named before the generic error codes below (an in-stream refusal arrives as HTTP 500).
    if is_version_refusal(str(exc)):
        return "ollama_too_old"
    if "memory" in str(exc).lower():
        return "out_of_memory"
    return "ollama_server_error" if getattr(exc, "status", 0) >= 500 else "ollama_error"


def _code_of(exc: BaseException) -> str:
    """The code of one exception (not its causes); ``UNKNOWN`` when its type says nothing."""
    names = [cls.__name__ for cls in type(exc).__mro__]
    if "OllamaUnavailable" in names or "OllamaError" in names:
        return _ollama(exc)
    code = next((_BY_CLASS[name] for name in names if name in _BY_CLASS), UNKNOWN)
    message = str(exc)
    # An agent session is refused by the same exception, but pressing the button again cannot clear it.
    if code == "owner_go_missing" and "agent environment" in message:
        return "agent_session"
    # The write layer raises one type for a held file and for a missing folder.
    if code == "file_locked" and "folder does not exist" in message:
        return "file_missing"
    # The planner's one refusal type covers an unchosen model and English that cannot be parsed.
    if "RunRefused" in names:
        if "no model chosen" in message:
            return "no_model"
        return "source_unparsable" if "does not parse" in message else UNKNOWN
    # Fix (review): a removal refused for an out-of-date list fell to the unknown cause, which said to press
    # the button again; only a new check changes the list. The refusal type also covers reasons a new check
    # cannot clear, so these two (hub.keyscan.remove REASON_*) are picked by name.
    if "RemovalRefused" in names and getattr(exc, "reason", "") in ("not_unused", "not_in_catalog"):
        return "unused_list_old"
    # Fix (review finding 8): texts only unscanned resources define were sent as unused_list_old, whose
    # Check Again can never clear it; the settings decide, so the cause names the resource and the file.
    if "RemovalRefused" in names and getattr(exc, "reason", "") == "not_scanned":
        return "resource_not_scanned"
    # resolve_project raises a plain LookupError (its subclasses KeyError and IndexError are code bugs).
    if type(exc) is LookupError:
        return "project_not_found"
    return code


def _facts(code: str, exc: BaseException) -> dict:
    """The facts a screen needs for *code*, read from the exception."""
    message = one_line(str(exc))
    facts: dict = {"detail": message} if message else {}
    if code in ("file_unreadable", "file_missing", "file_locked", "project_settings_invalid",
                "tool_settings_damaged", "tool_records_damaged", "duplicate_keys", "duplicate_keys_not_allowed",
                "merge_conflict"):
        named = getattr(exc, "filename", None)
        # The system names the file in a field; the tool's own errors name it in the message.
        facts.update({"file": str(named)} if named else file_facts(message))
    # The duplicated text's ID: the card names it, so the person can find it in the file.
    # The locked duplicate names its text too, so the row says which one waits for Allow Changes.
    if code in ("duplicate_keys", "duplicate_keys_not_allowed"):
        key = str(getattr(exc, "key", "") or "")
        if key:
            facts["key"] = key[:MAX_DETAIL]
    # What was asked for, and the settings file to open: the console sentence holds both only as words.
    if code == "resource_unknown":
        facts["resource"] = str(getattr(exc, "resource", "") or "")
        settings_file = str(getattr(exc, "settings_file", "") or "")
        if settings_file:
            facts["file"] = settings_file
    # The settings file to open; the detail sentence names the resources or the file at fault.
    if code == "resource_clash":
        settings_file = str(getattr(exc, "settings_file", "") or "")
        if settings_file:
            facts["file"] = settings_file
    # The texts the removal refused, bounded like any detail.
    if code in ("unused_list_old", "resource_not_scanned"):
        facts["keys"] = ", ".join(getattr(exc, "keys", ()))[:MAX_DETAIL]
    # The resources whose scan is off, and the settings file where it is turned on.
    if code == "resource_not_scanned":
        facts["resource"] = ", ".join(getattr(exc, "resources", ()))[:MAX_DETAIL]
        settings_file = str(getattr(exc, "settings_file", "") or "")
        if settings_file:
            facts["file"] = settings_file
    if code == "python_package_missing":
        module = str(getattr(exc, "name", "") or "")
        if module:
            facts["module"] = module.split(".")[0]
    if code in ("vram", "vram_unknown", "not_pulled", "not_resident", "load_failed", "ram", "llamacpp_missing",
                "llamacpp_no_fit"):
        facts["model"] = str(getattr(exc, "model", "") or "")
        # The same numbers a refusal line carries.
        if hasattr(exc, "facts"):
            facts.update(exc.facts())
    return facts


def classify(exc: BaseException) -> Cause:
    """The cause of *exc*: a full disk anywhere in its chain, else the first exception with a known type."""
    chain = _chain(exc)
    full = next((e for e in chain if _disk_full(e)), None)
    if full is not None:
        return Cause("disk_full", _facts("disk_full", full))
    for seen in chain:
        code = _code_of(seen)
        if code != UNKNOWN:
            # A missing program that is Ollama itself has the better words and fix.
            if code == "file_missing" and "ollama" in os.path.basename(str(getattr(seen, "filename", ""))).lower():
                return Cause("ollama_not_installed", {})
            return Cause(code, _facts(code, seen))
    # Unknown: the error's own line, with its type so "'x'" (a KeyError) still says something.
    message = one_line(str(exc))
    name = type(exc).__name__
    return Cause(UNKNOWN, {"detail": f"{name}: {message}"[:MAX_DETAIL] if message else name})


def report(code: str, **facts: object) -> None:
    """One cause line on stderr when ``SAROPA_PROGRESS=json``; else nothing. Never raises on a closed pipe."""
    # Read at call time: the variable belongs to this run, not to the import.
    if os.environ.get(PROGRESS_ENV) != PROGRESS_MODE:
        return
    record = {"v": CAUSE_VERSION, "code": code}
    # Empty facts are left out, so a reader never words a blank.
    record.update({name: value for name, value in facts.items() if value is not None and value != ""})
    # ASCII escapes and one write call, for the same reasons as a progress line.
    line = CAUSE_PREFIX + json.dumps(record, ensure_ascii=True, separators=(",", ":"), default=str)
    try:
        sys.stderr.write(line + "\n")  # l10n-ignore: machine output (JSON)
        sys.stderr.flush()
    except (OSError, ValueError):
        # The reader went away: reporting a cause never causes another failure.
        pass


def report_cause(cause: Cause) -> None:
    """Send an already classified cause."""
    report(cause.code, **cause.facts)


def report_handled(exc: BaseException | None) -> None:
    """Report the cause of an exception a command caught itself; an unknown one is left to its own line.

    A command's own error sentence is better than a raw exception text, so
    only a known code is sent here.
    """
    if exc is None:
        return
    cause = classify(exc)
    if cause.code != UNKNOWN:
        report_cause(cause)


def skipped_rows(items) -> list[dict]:
    """The language files a reader skipped (``adapters.base.UnreadableFile``), one JSON row each.

    ``locale``, ``resource``, ``file``, the cause ``code`` (``duplicate_keys``
    when the tool can fix the file, else ``file_unreadable`` or another file
    code), the error's one ``detail`` line, and for a duplicate the first
    duplicated ``key``. Shared by the run's count (run-dry.v1) and Repair
    (repair.v1), so every screen reads the same shape.
    """
    rows = []
    for item in items:
        cause = classify(item.error)
        row = {"locale": item.locale, "resource": item.resource, "file": item.path, "code": cause.code,
               "detail": one_line(str(item.error))}
        # Only a duplicate names its text: the screen says which one, and the fix needs nothing else.
        if cause.facts.get("key"):
            row["key"] = cause.facts["key"]
        rows.append(row)
    return rows


def report_skipped(rows: list[dict]) -> None:
    """The ``languages_skipped`` notice for *rows* (``skipped_rows``); nothing when none was skipped.

    One notice for all of them (a screen shows one cause per run): ``locales``
    lists every skipped language, ``count`` how many, and ``file``, ``detail``,
    ``reason`` (its cause code), ``locale`` and ``key`` describe the first, so
    the card can offer that file's fix.
    """
    if not rows:
        return
    first = rows[0]
    report("languages_skipped", locales=", ".join(dict.fromkeys(r["locale"] for r in rows)), count=len(rows),
           file=first["file"], detail=first["detail"], reason=first["code"], locale=first["locale"], key=first.get("key"))


def report_fixed(rows: list[dict]) -> None:
    """One ``duplicates_fixed`` notice per file a run fixed before translating (``hub.write.duplicate_keys.fixed_rows``).

    Each names the file, its language, how many texts were kept once and
    removed, the removed texts' IDs and the backup run Undo restores, so the
    screen puts the result line and Undo on that language.
    """
    for row in rows:
        report("duplicates_fixed", file=row["file"], locale=row["locale"], collapsed=len(row["collapsed"]),
               removed=len(row["removed"]), keys=", ".join(row["removed"]), run=row.get("backup_run"))


def report_placeholders_cleaned(row: dict) -> None:
    """One ``placeholders_cleaned`` notice for a cleanup pass (``hub.write.placeholder_cleanup.row``).

    Facts: the pass (``phase``: start or end), how many files and texts it touched, the files and languages named,
    and the backup run. The first file's language carries the Undo on the screen, since one Undo takes back the
    whole pass; it is never the reason a run failed.
    """
    files = row["files"]
    report("placeholders_cleaned", phase=row["phase"], files=len(files), texts=row["texts"],
           names=", ".join(f["file"] for f in files), locale=files[0]["locale"] if files else None,
           locales=", ".join(f["locale"] for f in files), run=row.get("backup_run"))


def report_files_checked(row: dict, phase: str) -> None:
    """One ``files_checked`` notice for a check-and-format pass (``hub.write.json_format.Report.row``); nothing when quiet.

    Facts: the pass (``phase``: run or repair), how many files were checked, formatted and failed, the formatted files
    and the language of the first (the row that carries the pass's one Undo), the backup run, and the first failing
    file with its reason and line so the card can open it. Never the reason a run failed.
    """
    # A file with a repeated text has its own cause and fix (duplicate_keys), so it is not worded a second time here.
    formatted = row["formatted"]
    invalid = [r for r in row["invalid"] if r.get("kind") != "duplicate"]
    # A clean pass says nothing: the console line already states the count.
    if not formatted and not invalid and not row.get("error"):
        return
    bad = invalid[0] if invalid else {}
    report("files_checked", phase=phase, checked=row["checked"], formatted=len(formatted), invalid=len(invalid),
           names=", ".join(f["file"] for f in formatted), locale=formatted[0]["locale"] if formatted else None,
           locales=", ".join(dict.fromkeys(f["locale"] for f in formatted)), run=row.get("backup_run"),
           file=bad.get("file"), detail=bad.get("why"), line=bad.get("line") or None, bad_locale=bad.get("locale"),
           error=one_line(row["error"]) if row.get("error") else None)


def report_locales_registered(row: dict) -> None:
    """One ``locales_registered`` notice for a registration pass (``hub.write.locale_register.row``).

    Facts: the languages added, the files named, and the backup run Undo restores. Never the reason a run failed.
    ``locale`` is the first language added: the screen puts the pass's one Undo on that language's row (as
    ``placeholders_cleaned`` does).
    """
    report("locales_registered", locales=", ".join(row["added"]), count=len(row["added"]),
           locale=row["added"][0] if row["added"] else None,
           names=", ".join(f["file"] for f in row["files"]), file=row["files"][0]["file"] if row["files"] else None,
           run=row.get("backup_run"))


def guard(action: Callable[[], int]) -> int:
    """Run *action* (a whole command); report the cause of anything it lets escape, then re-raise.

    The traceback and exit code are unchanged: this only adds the cause line.
    ``SystemExit`` passes through untouched (argparse usage errors print their own line).
    """
    try:
        return action()
    except (Exception, KeyboardInterrupt) as exc:
        report_cause(classify(exc))
        raise
