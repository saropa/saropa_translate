"""Check and format a project's JSON language files (the check always runs; formatting is the ``format_json`` setting).

Owner request: after a language run, and in the Repair (Problems) process, every JSON translation file is

* CHECKED, always: readable UTF-8, valid JSON, one top-level object, no text listed twice. A file that fails is
  named with its line and the reason, and is never rewritten (a person or ``duplicate_keys`` fixes it first);
* FORMATTED, when the project's ``format_json`` setting is on (default on): rewritten in the tool's one JSON
  convention, ``json_io.dumps`` (two-space indent, real characters, keys in the file's own order, one final
  newline). The convention lives only in ``json_io``; this module never spells it a second time. A byte order
  mark and the file's line ending style (LF or CRLF) are kept as they were, so a Windows project does not get
  every line of every file changed by a line-ending flip.

Safety, as every other whole-file write of the tool: only files the project's own settings list, never the English
file (a person owns it), never a read-only project, only a file whose content changes, one whole-file backup for the
pass (``file_undo``) so Undo (``restore --run``) puts every file back while nobody changed it since, an atomic write
per file, and a file that changed between the read and the write is left alone. The formatted text must read as
exactly the same data as the original, or the file is reported and left as it is. No model runs.
"""
from __future__ import annotations

import json
import shutil
import sys
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from hub import adapters
from hub.adapters import base as adapter_base
from hub.adapters._jsontext import BOM
from hub.l10n import t

from . import file_undo
from .approval import is_read_only
from .atomic import atomic_write_bytes
from .backup import BackupError, default_root
from .commit import ProjectRef
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# The project setting and its default, one literal each (catalog row C13, hub.settings.fields.PROJECT).
SETTING = "format_json"
DEFAULT = True
# Prefix of the backup run's id, so a person can tell this pass apart in the backup folder.
RUN_PREFIX = "format-json"
# ``Verdict.kind`` of a file with a repeated text: reported by its own cause (``duplicate_keys``), so no second notice.
DUPLICATE = "duplicate"
# Only JSON catalogs are checked and formatted; any other format has its own reader and writer.
JSON_SUFFIXES = (".arb", ".json")
# The i18n folder holds json_io, imported flat (as hub.engines.gate imports target_paths).
_I18N = Path(__file__).resolve().parents[2] / "i18n"


def enabled(project_settings: Mapping[str, object] | None) -> bool:
    """True unless the project's settings turn formatting off with the boolean False.

    Default on (owner request). Only an explicit ``false`` turns it off, so a missing or damaged settings file
    keeps the default, as ``nearby.enabled`` does.
    """
    if not project_settings:
        return DEFAULT
    return project_settings.get(SETTING, DEFAULT) is not False


def _json_io():
    """The ``json_io`` module, which owns the formatting convention; loaded on use so importing the hub has no side effect."""
    if str(_I18N) not in sys.path:
        sys.path.insert(0, str(_I18N))
    import json_io  # noqa: PLC0415 - flat import from the i18n folder, see _I18N
    return json_io


@dataclass(frozen=True)
class Verdict:
    """The check of one file's bytes.

    *problem*: why the file fails the check (empty: it passes). *line*: the line of the failure, 0 when unknown.
    *canonical*: the file's bytes in the tool's convention (None when the file fails the check).
    *kind*: ``duplicate`` for a file that lists a text twice (its own cause and Remove Duplicate Texts fix already
    say so), else empty.
    """

    problem: str = ""
    line: int = 0
    canonical: bytes | None = None
    kind: str = ""


def inspect(data: bytes) -> Verdict:
    """Check *data* and work out its formatted bytes; never raises (a failure is the verdict's *problem*)."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        # Not text at all: no formatting can help, a person must look at the file.
        return Verdict(problem=f"not valid UTF-8 ({exc.reason} at byte {exc.start})")
    bom = ""
    # A BOM is set aside and written back unchanged, as every other write of the tool does.
    if text.startswith(BOM):
        bom, text = BOM, text[1:]
    # One list of repeated keys per object, in the order the parser finishes the objects: an inner object always
    # finishes before the one holding it, so the LAST entry is the top-level object (see below).
    per_object: list[list[str]] = []

    def pairs(items: list[tuple[str, object]]) -> dict:
        """Collect repeated keys per object: plain ``json.loads`` keeps the last copy without a word, and formatting would lose the rest."""
        seen: set[str] = set()
        repeated_here: list[str] = []
        for key, _value in items:
            if key in seen and key not in repeated_here:
                repeated_here.append(key)
            seen.add(key)
        per_object.append(repeated_here)
        return dict(items)

    def reject_constant(name: str):
        """Refuse NaN and Infinity: they are not JSON, and NaN never equals itself so the same-data check would misfire."""
        raise ValueError(f"{name} is not valid JSON")

    try:
        root = json.loads(text, object_pairs_hook=pairs, parse_constant=reject_constant)
    except ValueError as exc:
        # JSONDecodeError carries the place; any other ValueError (a too deep file) has none.
        line = getattr(exc, "lineno", 0)
        where = f" at line {line}, column {getattr(exc, 'colno', 0)}" if line else ""
        return Verdict(problem=f"not valid JSON{where}: {getattr(exc, 'msg', str(exc))}", line=line)
    # A catalog is one object of texts; a list or a bare value is not a translation file.
    if not isinstance(root, dict):
        return Verdict(problem="the file is not a JSON object")
    # The root object is the last one the hook saw. Only its repeated keys are texts listed twice: that is the
    # case Remove Duplicate Texts fixes. Same semantics as hub.write.duplicate_keys (it only edits top-level members).
    repeated = per_object[-1] if per_object else []
    nested = [key for keys in per_object[:-1] for key in keys]
    if repeated:
        # Left to Remove Duplicate Texts (hub.write.duplicate_keys): which copy is right is not decided here.
        shown = ", ".join(repeated[:3]) + (f" and {len(repeated) - 3} more" if len(repeated) > 3 else "")
        return Verdict(problem=f"lists a text more than once: {shown}", kind=DUPLICATE)
    if nested:
        # A key repeated inside a value (for example "@key" metadata with two "description" entries) is not a text
        # listed twice and has no automatic fix (the adapters refuse such a file, and Remove Duplicate Texts does
        # too), so it is a plain failing file with its own words; kind stays empty so its notice is shown.
        shown = ", ".join(dict.fromkeys(nested[:3])) + (f" and {len(nested) - 3} more" if len(nested) > 3 else "")
        return Verdict(problem=f"repeats a key inside a value: {shown}")
    formatted = _json_io().dumps(root)
    # The file's own line endings stay: only CRLF is converted back, as plain LF is the convention's own.
    if "\r\n" in text:
        formatted = formatted.replace("\n", "\r\n")
    # Safety net: the formatted text must read as the same data, or the file is not touched.
    if json.loads(formatted) != root:
        return Verdict(problem="formatting would change what the file says, so it was left as it is")
    try:
        encoded = (bom + formatted).encode("utf-8")
    except UnicodeEncodeError:
        # A lone surrogate escape (backslash-u d800) parses but cannot be written as UTF-8; it is reported
        # as a failing file instead of crashing the whole after-run pass.
        return Verdict(problem="contains a broken character escape (a lone surrogate) that cannot be saved as UTF-8")
    return Verdict(canonical=encoded)


def _norm(path: str) -> str:
    """A project-relative path in the settings' form (forward slashes, no leading slash)."""
    return PurePosixPath(path.replace("\\", "/")).as_posix().lstrip("/")


def language_files(project: ProjectRef, locales: Collection[str] | None = None) -> list[adapter_base.ResourceRef]:
    """The JSON language files the project's settings list, English files excluded, one entry per path.

    *locales*: only these languages (None: every one). A resource that cannot be listed is skipped (the audit says
    why); only a file the settings list is ever touched, never an arbitrary path.
    """
    wanted = {tag.lower() for tag in locales} if locales is not None else None
    found: dict[str, adapter_base.ResourceRef] = {}
    for resource in project.config.resources:
        try:
            refs = adapters.get(resource.adapter).discover(project.root, resource.cfg)
        except adapter_base.AdapterError:
            continue
        for ref in refs:
            # The English file is the source of every text: a person owns it. Other formats have their own writers.
            if ref.is_source or not ref.path.lower().endswith(JSON_SUFFIXES):
                continue
            if wanted is not None and ref.locale.lower() not in wanted:
                continue
            found.setdefault(_norm(ref.path), ref)
    return list(found.values())


@dataclass
class Report:
    """What one check-and-format pass found and did.

    Fields:
        checked: files that were read and checked.
        invalid: files that fail the check, as ``{file, locale, why, line, kind}`` rows; they are never rewritten.
        formatted: files rewritten, as ``{file, locale}`` rows.
        backup_run / backup: the one backup run Undo restores for every formatted file, and its folder.
        notes: sentences about a file that could not be written or an Undo record that could not be kept.
        error: why the pass could not write at all (no backup possible), else empty; the check still ran.
    """

    checked: int = 0
    invalid: list[dict] = field(default_factory=list)
    formatted: list[dict] = field(default_factory=list)
    backup_run: str | None = None
    backup: str | None = None
    notes: list[str] = field(default_factory=list)
    error: str = ""

    def row(self) -> dict:
        """The pass as one JSON row (counts, the two file lists, the Undo run) for a notice or a command's document."""
        return {"checked": self.checked, "invalid": list(self.invalid), "formatted": list(self.formatted),
                "backup_run": self.backup_run, "error": self.error}

    @property
    def quiet(self) -> bool:
        """True when there is nothing to say: no file failed, none was rewritten, nothing went wrong."""
        return not (self.invalid or self.formatted or self.error or self.notes)


def check_and_format(project: ProjectRef, locales: Collection[str] | None = None, *, fmt: bool = True,
                     backup_root: Path | None = None) -> Report:
    """Check the project's JSON language files (always) and format the ones that differ (when *fmt*).

    *locales*: only these languages (None: every one). Raises nothing for a bad file: it lands in
    ``Report.invalid``. A failed backup (invariant 4: no backup, no write) stops only the writing and is in
    ``Report.error``; the check results are kept. Nothing is written into a read-only project.
    """
    report = Report()
    todo: list[tuple[adapter_base.ResourceRef, bytes, bytes]] = []
    for ref in language_files(project, locales):
        path = Path(project.root) / ref.path
        try:
            original = safe_read.read_bytes(path, "json_format.check")
        except (OSError, ValueError) as exc:
            # A missing or unreadable file is a finding, not a crash: the language's own run says what it needs.
            report.checked += 1
            report.invalid.append({"file": ref.path, "locale": ref.locale, "why": f"cannot be read: {exc}", "line": 0})
            continue
        report.checked += 1
        verdict = inspect(original)
        if verdict.problem:
            report.invalid.append({"file": ref.path, "locale": ref.locale, "why": verdict.problem, "line": verdict.line,
                                   "kind": verdict.kind})
        # Only a file whose content changes is rewritten, so an already formatted project costs no write and no backup.
        elif fmt and verdict.canonical is not None and verdict.canonical != original:
            todo.append((ref, original, verdict.canonical))
    if todo:
        # The project's own backup root (tests and the storage profile set one), else the default folder.
        root = backup_root if backup_root is not None else project.backup_root
        _write(project, todo, report, Path(root) if root is not None else default_root())
    return report


def _write(project: ProjectRef, todo: list[tuple[adapter_base.ResourceRef, bytes, bytes]], report: Report,
           backup_root: Path) -> None:
    """Write the formatted bytes of *todo*: one backup for the pass, then one atomic write per unchanged file."""
    # Never into a read-only project, whatever the caller checked; said, so the setting is not blamed.
    if is_read_only(project.root):
        report.error = f"{project.name} is read only (protected), so its files were checked but not formatted"
        return
    root = Path(project.root)
    try:
        run = file_undo.start(backup_root, project.name, root, [ref.path for ref, _o, _c in todo], RUN_PREFIX)
    except BackupError as exc:
        # No backup, no write (invariant 4); the check results stay.
        report.error = str(exc)
        return
    written = 0
    for ref, original, canonical in todo:
        path = root / ref.path
        try:
            # Someone saved the file since it was read: writing would throw their change away.
            if safe_read.read_bytes(path, "json_format.write") != original:
                report.notes.append(f"{ref.path} changed while it was checked, so it was not formatted")
                continue
            atomic_write_bytes(path, canonical)
        except (OSError, ValueError) as exc:
            # A held file (open in another program) is skipped; the rest of the pass goes on.
            report.notes.append(f"{ref.path} could not be formatted: {exc}")
            continue
        report.formatted.append({"file": ref.path, "locale": ref.locale})
        written += 1
    # Nothing written: the backup run is removed, not left behind as an Undo that restores nothing.
    if not written:
        shutil.rmtree(run.backup.folder, ignore_errors=True)
        return
    report.backup = str(run.backup.folder.resolve())
    try:
        file_undo.finish(run)
        report.backup_run = run.run_id
    except BackupError as exc:
        # The files are written and backed up, but without the record Undo could overwrite a later save.
        report.notes.append(str(exc))


def console_lines(report: Report, project: str, *, name_duplicates: bool = False) -> list[str]:
    """The pass in plain console lines: the check count always, then each failing file, the formatted files and Undo.

    *name_duplicates*: False (run and Repair) leaves a file that lists a text twice out of the per-file lines, since
    its own cause (``duplicate_keys`` / skipped language) already names it and printing it here said it twice; it
    stays in the count. True (Format all now) names it, as nothing else does there.
    """
    lines: list[str] = []
    if report.invalid:
        lines.append(t("write.json_format.checked_bad", count=report.checked, bad=len(report.invalid)))
    else:
        lines.append(t("write.json_format.checked", count=report.checked))
    for bad in report.invalid:
        # Said once: a repeated-text file is named by its own cause unless this pass is the only one speaking.
        if bad.get("kind") == DUPLICATE and not name_duplicates:
            continue
        where = t("write.json_format.where", line=bad["line"]) if bad.get("line") else ""
        lines.append(t("write.json_format.bad_file", file=bad["file"], where=where, why=bad["why"]))
    if report.formatted:
        lines.append(t("write.json_format.done", count=len(report.formatted)))
        lines.extend(t("write.json_format.file", file=f["file"]) for f in report.formatted)
        # Undo is named only when its record was kept; else the line says why none is offered.
        if report.backup_run:
            lines.append(t("write.json_format.undo", run=report.backup_run, project=project))
        else:
            lines.append(t("write.json_format.no_undo", error="; ".join(report.notes) or "no backup record"))
    elif report.notes:
        lines.extend(t("write.json_format.note", note=note) for note in report.notes)
    if report.error:
        lines.append(t("write.json_format.error", error=report.error))
    return lines
