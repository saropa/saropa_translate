"""Manual overrides: the old project's decided translations -> a converted file for the existing ``import`` command.

Source (read only): ``scripts/.shared/l10n/manual_translation_overrides.json``::

    {"version": 1, "description": "...", "overrides": [
        {"locale": "hi", "key": "k", "from_value": "old text or null", "new_value": "text", "reason": "..."}]}

This is already the hub's override file format (``docs/contracts/import.v1.md``), so the conversion keeps the rows
the hub can read, drops every other field, and lists each row it cannot read with the row number. The catalog
write is NOT done here: the existing ``import`` command does it (with its own checks, approval and Undo). This
importer

* shows what that command would do with the rows (its planner, run in dry-run mode, so the counts are real), and
* on apply writes the converted file to the tool's data folder (``<data>/legacy_import/<project>/``), and says
  which command line imports it.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from hub.adapters.base import AdapterError
from hub.cli import import_overrides as import_command
from hub.project_config import ConfigError
from hub.write import import_overrides as planner
from hub.write.atomic import atomic_write_bytes

from . import _project
from ._base import (
    ADD,
    ALREADY,
    FILE_FOUND,
    FILE_UNREADABLE,
    SKIPPED,
    UNREADABLE,
    WRITES_HUB_FILE,
    Context,
    Kind,
    Plan,
    SourceFile,
    SourceSpec,
    Tally,
    blocked,
    locate,
    read_object,
    shown,
)

SOURCE = "scripts/.shared/l10n/manual_translation_overrides.json"
# Folder (under the tool's data folder) and name of the converted file; one file per project, rewritten in place.
OUTPUT_FOLDER = "legacy_import"
OUTPUT_NAME = "manual_overrides.import.json"
# The command that takes the converted file in (its name in the entry table).
IMPORT_COMMAND = "import_overrides"


def _rows(found: SourceFile) -> list | None:
    """The ``overrides`` list of the source, or None after marking the file unreadable."""
    data = read_object(found)
    if data is None:
        return None
    rows = data.get("overrides")
    if not isinstance(rows, list):
        # A JSON object without the list is not an override file at all.
        found.state, found.code, found.detail = FILE_UNREADABLE, "overrides_not_list", ""
        return None
    return rows


def _converted(row: object) -> dict | None:
    """The row in the hub's override format, or None when the hub's reader would refuse it."""
    if not isinstance(row, dict):
        return None
    for name in planner.FIELDS:
        value = row.get(name)
        # from_value alone may be null (the language had no text for the key yet); the rest must be text.
        if name not in row or not (isinstance(value, str) or (name == "from_value" and value is None)):
            return None
    out = {name: row[name] for name in planner.FIELDS}
    resource = row.get("resource")
    # An optional file the answer is for; kept only when it is usable text (the reader refuses an empty one).
    if isinstance(resource, str) and resource.strip():
        out["resource"] = resource
    return out


def inventory(ctx: Context) -> tuple[list[SourceFile], int]:
    """The source file and how many override rows it lists (read only)."""
    files = [locate(ctx.source, SOURCE)]
    rows = _rows(files[0]) if files[0].state == FILE_FOUND else None
    return files, len(rows) if rows is not None else 0


def output_path(ctx: Context) -> Path:
    """Where the converted file is written: under the tool's data folder, never in a project."""
    return ctx.hub / OUTPUT_FOLDER / ctx.project / OUTPUT_NAME


def _dry_run(ctx: Context, converted: list[dict], tally: Tally) -> dict | None:
    """Run the import command's planner without writing; counts every planned item. A ``blocked`` marker or None."""
    try:
        project = _project.project_ref(ctx)
        # The planner reads a file; the converted rows go to a temporary one outside the project and the data folder.
        with tempfile.TemporaryDirectory(prefix="saropa-legacy-") as temp:
            path = Path(temp) / OUTPUT_NAME
            path.write_text(json.dumps({"overrides": converted}, ensure_ascii=False), encoding="utf-8")
            items = planner.plan(project, planner.load(path))
    except _project.ProjectUnavailable as exc:
        return blocked("dry_run_project_unavailable", exc.detail)
    except (AdapterError, ConfigError, planner.OverrideFileError, OSError, ValueError, RuntimeError) as exc:
        return blocked("dry_run_failed", str(exc))
    for item in items:
        label = f"{item.decision.key} ({item.decision.locale})"
        where = item.ref.path if item.ref else SOURCE
        if item.status in (planner.APPLY, planner.RECORD):
            tally.add(ADD, label, detail=shown(item.decision.value), file=where)
        elif item.status == planner.DONE:
            tally.add(ALREADY, label, detail=shown(item.decision.value), file=where)
        else:
            # The import command's own plain sentence says why (placeholder lost, text edited since, ...).
            tally.add(SKIPPED, label, detail=import_command._reason(item), code=f"override_{item.status}",  # noqa: SLF001
                      file=where)
    return None


def plan(ctx: Context) -> Plan:
    """What converting and importing the overrides would do; reads only. The write is ``Plan.write``."""
    files = [locate(ctx.source, SOURCE)]
    tally = Tally(ctx.max_items)
    rows = _rows(files[0]) if files[0].state == FILE_FOUND else None
    result = Plan(KIND.id, files, tally, len(rows) if rows is not None else 0)
    if rows is None:
        return result
    converted: list[dict] = []
    for number, row in enumerate(rows, start=1):
        fixed = _converted(row)
        if fixed is None:
            tally.add(UNREADABLE, f"row {number}", code="override_row_unreadable", file=SOURCE)
        else:
            converted.append(fixed)
    result.extra["rows"] = len(converted)
    result.extra["converted_file"] = str(output_path(ctx))
    dry = _dry_run(ctx, converted, tally) if converted else None
    if dry is not None:
        # The rows are still converted; only the real counts are missing, and the reason says what to fix.
        result.extra["dry_run_blocked"] = dry
        for fixed in converted:
            tally.add(ADD, f"{fixed['key']} ({fixed['locale']})", detail=shown(fixed["new_value"]), file=SOURCE)
    result.extra["dry_run"] = dry is None

    def write() -> dict:
        """Write the converted file (the same bytes again when nothing changed) and name the import command."""
        path = output_path(ctx)
        data = (json.dumps({"overrides": converted}, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        unchanged = path.is_file() and path.read_bytes() == data
        if not unchanged:
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(path, data)
        return {"written": len(converted), "converted_file": str(path), "unchanged": unchanged,
                "next_step": {"command": IMPORT_COMMAND, "args": [ctx.project, str(path)]}}

    # Nothing to convert: no file is written (an empty override file would only look like work done).
    result.write = write if converted else None
    return result


KIND = Kind("manual_overrides", "legacy_import.kind.manual_overrides.title",
            "legacy_import.kind.manual_overrides.brings", "legacy_import.kind.manual_overrides.destination",
            "legacy_import.unit.overrides", WRITES_HUB_FILE, (SourceSpec(SOURCE),), sys.modules[__name__])
