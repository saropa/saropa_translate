"""``keyscan`` subcommand: two-way key scan and the explicit remove-unused action (WS23).

Run through ``scripts/translate.py``::

    translate.py keyscan scan <project> [--format md|csv|json]
    translate.py keyscan remove <project> --resource NAME|ENGLISH_FILE KEY [KEY ...] --preview
    translate.py keyscan remove <project> --resource NAME|ENGLISH_FILE KEY [KEY ...]

``<project>`` is a registered project name or a folder holding
``.saropa-translate/`` (WS07 ``resolve_project``); the config comes from
``hub.project_config``. Each resource may carry a ``key_scan`` section
(see ``hub.keyscan._scanner``).

The plan names the command ``keys scan``; ``keys`` is already the WS20 API
key command, so this one is ``keyscan`` (recorded as a WS23 open item).

``scan`` and ``remove --preview`` only read. ``remove`` asks for a typed
"yes" at an interactive terminal and refuses piped input (same rule as WS22
``setup fix``); a run started by a person's click in the extension (its
one-click Remove button) carries that "yes" already (owner ruling O1,
``_common.click_confirmed``; an agent session never counts). Where a
confirmed removal goes:

* this repository, or a registered project with ``migration_approved``:
  each locale value is removed through the C6 write path (``commit_value``,
  with a run backup and the run-end re-verify). C6 never writes the English
  source, so the English files are listed for a manual edit;
* any other project: the change set for its bug report is printed and
  nothing is written.

Undo (plan 9.8, undo not confirm): the run backup of a written removal is
also recorded as a whole-file run (``hub.write.file_undo.finish``), so
``restore <project> --run ID --apply`` puts every language file back byte for
byte, and refuses while a later change owns one of them. A value-level
restore could not promise that: it re-inserts a removed key at the end of
its object. ``--json`` prints the result with that run id (``backup_run``).
"""
from __future__ import annotations

import csv
import io
import json
import sys
import uuid
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path

from hub import project_config
from hub.keyscan import (
    KINDS,
    MISSING,
    POSSIBLY_USED,
    TARGET_APPROVED,
    TARGET_OTHER,
    TARGET_THIS_REPO,
    UNDETERMINED,
    UNUSED,
    KeyScanError,
    KeyScanResult,
    RemovalRefused,
    UnknownResource,
    apply_removal,
    c6_writer,
    matching_resources,
    preview_removal,
    resource_cfgs,
    scan_config,
)
from hub.keyscan.model import REASON_SCAN_UNTRUSTED
from hub.l10n import t
from hub.settings import registry
from hub.write import ProjectRef, end_run, file_undo
from hub.write.backup import BackupError, RunBackup, default_root

from . import _common

NAME = "keyscan"
HELP = "keyscan.help"
# The hub repository root (this file is scripts/.shared/hub/cli/keyscan.py).
REPO = Path(__file__).resolve().parents[4]
FORMATS = ("md", "csv", "json")
CONFIRM_WORD = "yes"
# Columns per kind, in output order; the CSV adds "kind" in front.
COLUMNS = {
    MISSING: ("key", "resource", "file", "line"),
    UNUSED: ("key", "resource"),
    POSSIBLY_USED: ("key", "resource", "reason", "pattern", "file", "line"),
    UNDETERMINED: ("resource", "file", "line", "expression"),
}
# "reason" last, so existing column positions stay where readers expect them.
CSV_COLUMNS = ("kind", "key", "resource", "file", "line", "pattern", "expression", "reason")
# The column whose value is a code that the catalog words for a person.
_REASON_COLUMN = "reason"


def _help(key: str) -> str:
    """Catalog text for argparse ``help=``, with ``%`` doubled (argparse %-expands help)."""
    return t(key).replace("%", "%%")


def configure(parser) -> None:
    """``scan`` and ``remove`` with their options."""
    sub = parser.add_subparsers(dest="keyscan_command", required=True, metavar="ACTION")
    s = sub.add_parser("scan", help=_help("keyscan.scan.help"))
    s.add_argument("project", help=_help("keyscan.opt.project"))
    s.add_argument("--format", choices=FORMATS, default="md", help=_help("keyscan.opt.format"))
    r = sub.add_parser("remove", help=_help("keyscan.remove.help"))
    r.add_argument("project", help=_help("keyscan.opt.project"))
    r.add_argument("keys", nargs="+", help=_help("keyscan.opt.keys"))
    r.add_argument("--resource", required=True, help=_help("keyscan.opt.resource"))
    r.add_argument("--preview", action="store_true", help=_help("keyscan.opt.preview"))
    # The screens read the preview as data (which language files a removal writes), not as a diff.
    r.add_argument("--json", action="store_true", help=_help("keyscan.opt.json"))
    r.add_argument("--reason", default=None, help=_help("keyscan.opt.reason"))
    r.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                   help=_help("keyscan.opt.backup_root"))


# ----- output -------------------------------------------------------------


def render_md(result: KeyScanResult, project: str) -> str:
    """Markdown: a summary line, skipped resources, then one table per kind."""
    d = result.as_dict()
    lines = [t("keyscan.summary", project=project, files=result.scanned_files,
               missing=len(d[MISSING]), unused=len(d[UNUSED]), possibly=len(d[POSSIBLY_USED]),
               undetermined=len(d[UNDETERMINED]))]
    for skipped in d["skipped_resources"]:
        lines.append(t("keyscan.skipped", resource=skipped["resource"], adapter=skipped["adapter"],
                       reason=t(f"keyscan.skip_reason.{skipped['reason']}")))
    for kind in KINDS:
        cols = COLUMNS[kind]
        lines += ["", f"## {t('keyscan.kind.' + kind)}", ""]
        # An empty kind gets a word, not an empty table.
        if not d[kind]:
            lines.append(t("keyscan.none"))
            continue
        lines.append("| " + " | ".join(t(f"keyscan.col.{c}") for c in cols) + " |")
        lines.append("|" + "---|" * len(cols))
        for item in d[kind]:
            # The reason is a code; the reader gets its words.
            values = [t(f"keyscan.reason.{item[c]}") if c == _REASON_COLUMN else item[c] for c in cols]
            # Pipes inside a cell would split the row.
            cells = [str(v).replace("|", "\\|") for v in values]
            lines.append("| " + " | ".join(cells) + " |")
    # Uncertain keys need a person's look before anything is removed; say what to do.
    if d[POSSIBLY_USED]:
        lines += ["", t("keyscan.uncertain.next", count=len(d[POSSIBLY_USED]))]
    # A scan that was not trusted says so once, with the way out.
    if any(item["reason"] == REASON_SCAN_UNTRUSTED for item in d[POSSIBLY_USED]):
        lines.append(t("keyscan.untrusted.next"))
    return "\n".join(lines) + "\n"


def render_csv(result: KeyScanResult) -> str:
    """CSV: one row per item, the kind in the first column."""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, lineterminator="\n")
    writer.writeheader()
    d = result.as_dict()
    for kind in KINDS:
        for item in d[kind]:
            writer.writerow({"kind": kind, **{c: item.get(c, "") for c in CSV_COLUMNS if c != "kind"}})
    return buf.getvalue()


def render(result: KeyScanResult, project: str, fmt: str) -> str:
    """The scan in the requested format."""
    if fmt == "json":
        return json.dumps(result.as_c5_fragment(), indent=2, ensure_ascii=False) + "\n"
    if fmt == "csv":
        return render_csv(result)
    return render_md(result, project)


# ----- removal ------------------------------------------------------------


def target_of(target: _common.Target, hub_root: Path) -> str:
    """Where a removal may go: this repository, an approved migration, or neither."""
    # The hub itself is written through C6 like any approved project.
    if Path(target.root).resolve() == REPO:
        return TARGET_THIS_REPO
    entry = registry.find(registry.load(hub_root), target.name) if target.registered else None
    # Only the owner's recorded approval (D30) lets the hub write another project.
    if entry is not None and entry.migration_approved:
        return TARGET_APPROVED
    return TARGET_OTHER


def _settings_file(target: _common.Target) -> str:
    """The file that lists the project's resources: its own (project-relative), else the hub-side copy."""
    own = project_config.config_path(target.root)
    # Relative inside the project, so a screen resolves it against the open folder.
    if own is not None:
        return own.relative_to(Path(target.root)).as_posix()
    return str(target.hub_config) if target.hub_config else ""


def _resource(target: _common.Target, cfgs: list[Mapping], ref: str) -> Mapping:
    """The one resource config *ref* names: a resource name or an English file of the resource."""
    found = matching_resources(target.root, cfgs, ref)
    # Exactly one: anything else would mean guessing which catalog to remove texts from.
    if len(found) == 1:
        return found[0]
    # Several resources share the English file: name them. None: list every name the settings have.
    key = "keyscan.config.shared_source" if found else "keyscan.config.no_resource"
    names = ", ".join(c["name"] for c in (found or cfgs))
    raise UnknownResource(t(key, resource=ref, names=names), ref, _settings_file(target))


def _confirmed(out=None) -> bool:
    """True only after a typed "yes".

    *out* is where the question is written: stderr when stdout is kept for one JSON document.
    """
    out = sys.stdout if out is None else out
    out.write(t("keyscan.remove.confirm"))
    out.flush()
    return sys.stdin.readline().strip().lower() == CONFIRM_WORD


def _show_preview(preview, out) -> None:
    """The removal preview as text (title, diff per file, missing files, manual edits) on *out*."""
    print(t("keyscan.remove.preview_title", count=len(preview.keys), resource=preview.resource), file=out)
    # Nothing to change still prints a line, so the run has a visible outcome.
    if not preview.changes:
        print(t("keyscan.remove.no_changes"), file=out)
    for change in preview.changes:
        out.write(change.diff())
    for path in preview.missing_files:
        print(t("keyscan.remove.missing_file", path=path), file=out)
    for path in preview.manual_edits:
        print(t("keyscan.remove.manual", path=path), file=out)


def _remove(args, target: _common.Target, config, hub_root: Path) -> int:
    """Preview, then (typed or clicked yes) carry out the removal or print its change set."""
    result = scan_config(target.root, config)
    cfg = _resource(target, resource_cfgs(config), args.resource)
    preview = preview_removal(target.root, cfg, args.keys, result)
    # --preview --json: the change set as data for a screen (each file with its language); only reads.
    as_json = bool(getattr(args, "json", False))
    if args.preview and as_json:
        _common.print_json(preview.as_dict())
        return _common.OK
    # The click on the confirm button is the "yes"; which one it was is recorded with the removal. Read before
    # the preview is shown, because where the preview goes depends on it (below). A preview-only run never
    # confirms anything, so the click signal is not asked for there.
    clicked = not args.preview and _common.click_confirmed()
    # A removal with --json prints one JSON document only (a screen parses all of stdout). Fix (review): a
    # typed "yes" with --json used to be asked with the preview left out, so the person confirmed a removal
    # without seeing it, and the prompt text broke the JSON on stdout. The preview and the prompt now go to
    # stderr in that case; only a clicked removal (the screen showed the preview itself) leaves them out.
    out = sys.stderr if as_json else sys.stdout
    if not (as_json and clicked):
        _show_preview(preview, out)
    # The preview only reads; it ends here.
    if args.preview:
        return _common.OK
    confirmed_by = "click" if clicked else "cli"
    if confirmed_by == "cli":
        # Piped input is a script or agent, which cannot confirm a removal.
        if not sys.stdin.isatty():
            _common.err(t("keyscan.remove.not_interactive"))
            return _common.FAILED
        # Anything but "yes" cancels.
        if not _confirmed(out):
            # Beside the question: with --json, stdout stays free of anything but a document.
            print(t("keyscan.remove.canceled"), file=out)
            return _common.FAILED
    where = target_of(target, hub_root)
    # Not approved: the change set is the whole outcome; nothing is written.
    if where == TARGET_OTHER:
        outcome = apply_removal(preview, project=target.name, target=where, confirmed_by=confirmed_by)
        # As data: the change set, with nothing written and so no backup run to undo.
        if as_json:
            _common.print_json({**outcome.as_dict(), "written": False, "removed": 0, "backup_run": None})
            return _common.OK
        print(t("keyscan.remove.changeset"))
        print()
        sys.stdout.write(outcome.as_markdown(t))
        return _common.OK
    return _write(args, target, preview, where, confirmed_by)


def new_run_id() -> str:
    """A run id for one removal: time plus a short random part (a safe folder name)."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"keyscan-{stamp}-{uuid.uuid4().hex[:8]}"


def _write(args, target: _common.Target, preview, where: str, confirmed_by: str) -> int:
    """Remove the locale values through C6 in one run, then re-verify the run."""
    project = ProjectRef.load(target.root, target.name, args.backup_root, fallback=target.hub_config)
    run_id = new_run_id()
    reason = args.reason or t("keyscan.remove.default_reason")
    try:
        outcome = apply_removal(preview, project=target.name, target=where, confirmed_by=confirmed_by,
                                writer=c6_writer(project, run_id, reason))
    except BackupError as exc:
        # No backup, no write (WS09 invariant 4).
        end_run(run_id)
        _common.err(t("keyscan.remove.backup_error", error=str(exc)))
        return _common.FAILED
    except BaseException:
        # Close the run on any other failure so its writes are still re-verified.
        end_run(run_id)
        raise
    report = end_run(run_id)
    backup_run = _record_file_run(project, preview, outcome, run_id)
    if getattr(args, "json", False):
        # One document for a screen: the counts, what was refused and the run its Undo restores.
        _common.print_json({
            "resource": preview.resource, "keys": list(preview.keys), "written": True, "removed": outcome.writes,
            "refused": [{"key": i.key, "path": i.path, "locale": i.locale, "reason": i.reason} for i in outcome.refused],
            "verify": list(report.restored), "source_edits": list(outcome.source_edits), "backup_run": backup_run})
        return _common.OK if not outcome.refused and report.ok else _common.FAILED
    print(t("keyscan.remove.done", count=outcome.writes))
    for item in outcome.refused:
        print(t("keyscan.remove.value_refused", key=item.key, path=item.path, reason=item.reason))
    for line in report.restored:
        print(t("keyscan.remove.verify_failed", line=line))
    for path in outcome.source_edits:
        print(t("keyscan.remove.manual", path=path))
    # Any refused or restored value means the removal is not complete.
    return _common.OK if not outcome.refused and report.ok else _common.FAILED


def _record_file_run(project: ProjectRef, preview, outcome, run_id: str) -> str | None:
    """Mark the removal's run backup as a whole-file run; its id for Undo, or None when there is none.

    The write path (C6) already copied every language file into ``<backup root>/<project>/<run id>/``
    before its first change. Recording what each written file holds now (``file_undo.finish``) lets
    ``restore --run`` put those copies back byte for byte, and refuse while a later save owns a file.
    Only files with at least one removed value are recorded: a file whose every value was refused was
    not changed, so Undo leaves it alone.
    """
    # Nothing written: nothing to take back, so no Undo is offered.
    if not outcome.writes:
        return None
    refused_per_path: dict[str, int] = {}
    for item in outcome.refused:
        refused_per_path[item.path] = refused_per_path.get(item.path, 0) + 1
    # English sources are never written by C6; a language file counts when not all of its keys were refused.
    paths = tuple(c.ref.path for c in preview.changes
                  if not c.ref.is_source and refused_per_path.get(c.ref.path, 0) < len(c.keys))
    root = project.backup_root if project.backup_root is not None else default_root()
    # The same folder C6 used (RunBackup is only a name here: building it copies nothing).
    backup = RunBackup(Path(root), project.name, run_id)
    try:
        file_undo.finish(file_undo.FileRun(backup, Path(project.root), paths))
    except BackupError:
        # The values are removed and backed up, but without the record Undo could overwrite a later save:
        # no Undo is offered rather than an unsafe one.
        return None
    return run_id


def run(args) -> int:
    """Scan or remove; 0 done, 1 refused or unreadable, 2 unknown project."""
    hub_root = _common.hub_root(args)
    try:
        target = _common.resolve_project(args.project, hub_root)
    except (LookupError, registry.RegistryError) as exc:
        _common.err(str(exc))
        return _common.USAGE
    try:
        config = project_config.load(target.root, target.name, fallback=target.hub_config)
    except project_config.ConfigError as exc:
        _common.err(t("keyscan.config.invalid", reason="; ".join(exc.problems)))
        return _common.FAILED
    try:
        # scan: read-only report in the chosen format.
        if args.keyscan_command == "scan":
            sys.stdout.write(render(scan_config(target.root, config), config.name, args.format))
            return _common.OK
        return _remove(args, target, config, hub_root)
    except RemovalRefused as exc:
        _common.err(t(f"keyscan.remove.refused.{exc.reason}", keys=", ".join(exc.keys)))
        return _common.FAILED
    except project_config.ConfigError as exc:
        # ProjectRef.load re-reads the config for the write path.
        _common.err(t("keyscan.config.invalid", reason="; ".join(exc.problems)))
        return _common.FAILED
    except KeyScanError as exc:
        _common.err(t("keyscan.error", reason=str(exc)))
        return _common.FAILED
