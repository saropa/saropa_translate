"""``keyscan`` subcommand: two-way key scan and the explicit remove-unused action (WS23).

Run through ``scripts/translate.py``::

    translate.py keyscan scan <project> [--format md|csv|json]
    translate.py keyscan remove <project> --resource NAME|ENGLISH_FILE KEY [KEY ...] --preview
    translate.py keyscan remove <project> --resource NAME|ENGLISH_FILE KEY [KEY ...]

``<project>`` is a registered project name or a folder holding
``.saropa/translate/`` (WS07 ``resolve_project``); the config comes from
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
    ResourceClash,
    UnknownResource,
    apply_removal,
    c6_writer,
    matching_resources,
    file_selections,
    plan_removal,
    resource_cfgs,
    scan_config,
)
from hub.keyscan.model import REASON_SCAN_UNTRUSTED, SHARED_HELD
from hub.keyscan.remove import REASON_BAD_ITEMS, REASON_NO_KEYS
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
    # Keys go with --resource; --item pairs an English file (or resource) with one key, so texts of several
    # English files are one removal (review finding 2). Both forms may be mixed; at least one key is needed.
    r.add_argument("keys", nargs="*", help=_help("keyscan.opt.keys"))
    r.add_argument("--resource", default=None, help=_help("keyscan.opt.resource"))
    r.add_argument("--item", nargs=2, action="append", default=[], metavar=("RESOURCE", "KEY"),
                   help=_help("keyscan.opt.item"))
    # Review items 3 and 6: a screen's whole pick as one JSON list, from a file or "-" (stdin). A command line with
    # one --item per text passed the Windows limit (32767 characters) at a few hundred texts, and a text ID starting
    # with "-" was read as an option. Both go away when the texts are data, not arguments.
    r.add_argument("--items", default=None, metavar="FILE", help=_help("keyscan.opt.items"))
    r.add_argument("--preview", action="store_true", help=_help("keyscan.opt.preview"))
    # The screens read the preview as data (which language files a removal writes), not as a diff.
    r.add_argument("--json", action="store_true", help=_help("keyscan.opt.json"))
    r.add_argument("--reason", default=None, help=_help("keyscan.opt.reason"))
    # Fix (keyscan_undo): a removal cut off by a hard stop never recorded its Undo; a screen that saw the run id
    # in the run's log asks for the record to be made afterwards.
    r.add_argument("--record-run", dest="record_run", default=None, metavar="RUN", help=_help("keyscan.opt.record_run"))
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
    # Where resources share files this list differs from a per-resource or per-text count: say why.
    if result.shared_texts:
        lines.append("")
        for text in result.shared_texts:
            line = "keyscan.shared.held" if text.state == SHARED_HELD else "keyscan.shared.per_resource"
            # "text", not "key": t() already names its first argument key.
            lines.append(t(line, text=text.key, resources=", ".join(text.resources), files=", ".join(text.files)))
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


def _resources(target: _common.Target, cfgs: list[Mapping], ref: str) -> list[Mapping]:
    """The resource configs *ref* names: one by resource name, or every one that lists that English file."""
    found = matching_resources(target.root, cfgs, ref)
    if found:
        return found
    # Nothing matched: list every name the settings have.
    names = ", ".join(c["name"] for c in cfgs)
    raise UnknownResource(t("keyscan.config.no_resource", resource=ref, names=names), ref, _settings_file(target))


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
    # Language entries other texts still read stay; said before the confirmation so the diff is not misread.
    for line in preview.kept_lines(t):
        print(line, file=out)
    # Said before the confirmation: a resource nobody scanned may still use the text.
    if preview.unchecked:
        print(t("keyscan.remove.unchecked", names=", ".join(preview.unchecked)), file=out)


def _listed_items(source: str | None) -> list[tuple[str, str]]:
    """``(resource or English file, key)`` pairs of the ``--items`` list: a JSON file, or "-" for stdin.

    The list is ``[{"resource": ..., "key": ...}, ...]``. Anything else is refused with
    :data:`REASON_BAD_ITEMS` before a file is read, so a damaged list never becomes a partial removal.
    """
    # No list given: the texts come from the arguments only.
    if source is None:
        return []
    try:
        text = sys.stdin.read() if source == "-" else Path(source).read_text(encoding="utf-8")
        data = json.loads(text)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise RemovalRefused(REASON_BAD_ITEMS, str(exc)) from exc
    # Only a list of objects with two non-empty strings is a list of texts; nothing else is guessed at.
    if not isinstance(data, list) or not all(
            isinstance(i, dict) and isinstance(i.get("resource"), str) and i["resource"]
            and isinstance(i.get("key"), str) and i["key"] for i in data):
        raise RemovalRefused(REASON_BAD_ITEMS, "expected a JSON list of {resource, key} objects")
    return [(i["resource"], i["key"]) for i in data]


def _items(args) -> dict[str, list[str]]:
    """``resource or English file -> keys`` from ``--resource`` with its keys, every ``--item`` pair and the
    ``--items`` list, in order."""
    items: dict[str, list[str]] = {}
    # Keys without --resource name no place to remove them from: refused like an empty selection.
    if args.keys and not args.resource:
        raise RemovalRefused(REASON_NO_KEYS, "keys need --resource", args.keys)
    pairs = ([(args.resource, key) for key in args.keys] + [(ref, key) for ref, key in args.item]
             + _listed_items(getattr(args, "items", None)))
    for ref, key in pairs:
        keys = items.setdefault(ref, [])
        if key not in keys:
            keys.append(key)
    if not items:
        raise RemovalRefused(REASON_NO_KEYS, "no keys selected")
    return items


def _plan(target: _common.Target, cfgs: list[Mapping], items: dict[str, list[str]], result: KeyScanResult):
    """One removal plan for every ``(resource or English file, keys)`` item.

    Fix (review): resources sharing an English file used to stop the command, and a screen only ever passes
    the file, so such a project could never remove a text; then the screen ran one removal per English file,
    so two picked texts of two files that share a language entry each kept it for the other, forever. Every
    item now goes into the one plan.
    """
    selections = []
    # (ref as given, key) -> the resources that text was taken from, so the answer can name each item as the caller
    # did (review item 2: rows are matched by their English file and ID, not by the ID alone).
    owners: dict[tuple[str, str], set[str]] = {}
    for ref, keys in items.items():
        found = _resources(target, cfgs, ref)
        # A resource name is one resource and its keys as given; a file is every resource that lists it.
        if any(c.get("name") == ref for c in found):
            chosen = [(found[0], tuple(keys))]
        else:
            chosen = file_selections(target.root, found, ref, keys)
        selections += chosen
        for cfg, mine in chosen:
            for key in mine:
                owners.setdefault((ref, key), set()).add(str(cfg.get("name")))
    return plan_removal(target.root, cfgs, selections, result), owners


def _named(owners: dict[tuple[str, str], set[str]], taken: set[tuple[str, str]]) -> list[dict]:
    """The caller's items (``{"resource": ref as given, "key"}``) with a text among *taken* ``(resource, ID)``."""
    return [{"resource": ref, "key": key} for (ref, key), names in owners.items()
            if any((name, key) in taken for name in names)]


def _item_answer(preview, owners: dict[tuple[str, str], set[str]], removed: set[tuple[str, str]],
                 refused=()) -> dict:
    """Per-item fields of a JSON answer: which of the caller's items lose (or lost), keep or were refused a value.

    Review item 2: ``removed_keys`` and ``kept[].keys`` are bare IDs, so a screen holding two rows with one ID (two
    English files) could not tell which went. These name each item as the caller passed it.
    """
    refused_items = []
    for (ref, key), names in owners.items():
        for value in refused:
            # A refused value belongs to the item whose resource owns it (an older owner-less value: any item).
            if value.key == key and (not value.owner or value.owner in names):
                refused_items.append({"resource": ref, "key": key, "path": value.path, "locale": value.locale,
                                      "reason": value.reason, "codes": list(value.codes)})
    return {"removed_items": _named(owners, removed), "kept_items": _named(owners, preview.kept_items()),
            "refused_items": refused_items}


def _remove(args, target: _common.Target, config, hub_root: Path) -> int:
    """Preview, then (typed or clicked yes) carry out the removal or print its change set."""
    # Fix (keyscan_undo gap c): recording the Undo of a cut-off run needs no items and removes nothing.
    if getattr(args, "record_run", None):
        project = ProjectRef.load(target.root, target.name, args.backup_root, fallback=target.hub_config)
        ok, message = record_cut_off_run(project, args.record_run)
        if getattr(args, "json", False):
            _common.print_json({"recorded": ok, "backup_run": args.record_run if ok else None, "message": message})
        else:
            print(message)
        return _common.OK if ok else _common.FAILED
    items = _items(args)
    result = scan_config(target.root, config)
    cfgs = resource_cfgs(config)
    preview, owners = _plan(target, cfgs, items, result)
    # --preview --json: the change set as data for a screen (each file with its language); only reads. The items
    # say, as the caller named them, which would lose a translation and which keep it for other texts.
    as_json = bool(getattr(args, "json", False))
    if args.preview and as_json:
        _common.print_json({**preview.as_dict(), **_item_answer(preview, owners, preview.removed_items())})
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
        # As data: the change set, with nothing written and so no backup run to undo. Fix (review item 4): the
        # preview's removed_keys came along, so a screen counted the texts as removed beside written false. Nothing
        # left any file, so no text is named as removed; `not_written` says why for the screen's fix line.
        if as_json:
            _common.print_json({**outcome.as_dict(), **_item_answer(preview, owners, set()), "written": False,
                                "not_written": "not_approved", "removed": 0, "removed_keys": [], "backup_run": None})
            return _common.OK
        print(t("keyscan.remove.changeset"))
        print()
        sys.stdout.write(outcome.as_markdown(t))
        return _common.OK
    return _write(args, target, preview, where, confirmed_by, owners)


def new_run_id() -> str:
    """A run id for one removal: time plus a short random part (a safe folder name)."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"keyscan-{stamp}-{uuid.uuid4().hex[:8]}"


def _write(args, target: _common.Target, preview, where: str, confirmed_by: str,
           owners: dict[tuple[str, str], set[str]]) -> int:
    """Remove the locale values through C6 in one run, then re-verify the run.

    *owners* maps each item as the caller named it to its resources, so the JSON answer names items, not bare IDs.
    """
    project = ProjectRef.load(target.root, target.name, args.backup_root, fallback=target.hub_config)
    run_id = new_run_id()
    as_json = bool(getattr(args, "json", False))
    reason = args.reason or t("keyscan.remove.default_reason")
    # Fix (keyscan_undo gap c): the run id is told before the first write, on stderr (stdout stays one document),
    # so a screen whose process was stopped hard, or whose answer could not be read, can still find the run and
    # have its Undo recorded (--record-run).
    print(t("keyscan.remove.run_started", run=run_id, folder=_run_folder(project, run_id)), file=sys.stderr, flush=True)
    try:
        outcome = apply_removal(preview, project=target.name, target=where, confirmed_by=confirmed_by,
                                writer=c6_writer(project, run_id, reason))
    except BaseException as exc:
        # Close the run on any failure so its writes are still re-verified.
        try:
            end_run(run_id)
        except Exception as close_exc:  # noqa: BLE001 - the original failure is the one to report
            # The close failure is logged (was silent) so the unverified run can be found; the original is raised.
            from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

            crash.note(f"keyscan end_run {run_id} after a failed removal", close_exc)
        partial = getattr(exc, "partial_removal", None)
        written = partial.writes if partial is not None else 0
        # No value was written: nothing to undo or claim. A backup that could not be made says so (WS09
        # invariant 4: no backup, no write).
        if not written:
            if isinstance(exc, BackupError):
                _common.err(t("keyscan.remove.backup_error", error=str(exc)))
                return _common.FAILED
            raise
        # Fix (keyscan_undo gap a): values were removed before the failure or stop. The whole-file run is recorded
        # so Undo works, and the answer says what went and how to take it back, instead of leaving it unsaid.
        backup_run = _record_file_run(project, preview, partial, run_id)
        folder = _run_folder(project, run_id)
        if as_json:
            _common.print_json({
                "resource": preview.resource, "resources": list(preview.resources),
                "unchecked": list(preview.unchecked), "keys": list(preview.keys), "written": True,
                "removed": partial.writes, "removed_keys": list(partial.removed_keys),
                "kept": [k.as_dict() for k in preview.kept],
                "refused": [{"key": i.key, "path": i.path, "locale": i.locale, "reason": i.reason, "codes": list(i.codes)}
                            for i in partial.refused],
                **_item_answer(preview, owners, set(partial.removed_items), partial.refused),
                "verify": [], "source_edits": list(partial.source_edits), "backup_run": backup_run,
                "backup_folder": str(folder), "interrupted": str(exc) or type(exc).__name__})
        elif backup_run:
            print(t("keyscan.remove.interrupted", count=partial.writes, error=str(exc) or type(exc).__name__,
                    project=target.name, run=backup_run))
        else:
            print(t("keyscan.remove.interrupted_none_undo", count=partial.writes,
                    error=str(exc) or type(exc).__name__, folder=folder))
        # A stop (Ctrl+C, a signal) is not swallowed: it ends the process after the answer is out.
        if not isinstance(exc, Exception):
            raise
        return _common.FAILED
    report = end_run(run_id)
    backup_run = _record_file_run(project, preview, outcome, run_id)
    folder = _run_folder(project, run_id)
    if as_json:
        # One document for a screen: the counts, what was refused and the run its Undo restores.
        _common.print_json({
            "resource": preview.resource, "resources": list(preview.resources), "unchecked": list(preview.unchecked),
            "keys": list(preview.keys), "written": True, "removed": outcome.writes,
            # The texts whose translations left a file: a screen counts and undoes these rows only.
            "removed_keys": list(outcome.removed_keys),
            # Entries left because other texts read them: the count above leaves them out on purpose.
            "kept": [k.as_dict() for k in preview.kept],
            "refused": [{"key": i.key, "path": i.path, "locale": i.locale, "reason": i.reason, "codes": list(i.codes)}
                        for i in outcome.refused],
            # Review items 1 and 2: the same as the caller's items, so a screen hides, keeps or marks each row by
            # its own file and ID, even when this run exits 1 because one value was refused.
            **_item_answer(preview, owners, set(outcome.removed_items), outcome.refused),
            "verify": list(report.restored), "source_edits": list(outcome.source_edits), "backup_run": backup_run,
            # Fix (keyscan_undo gap b): values were removed but no Undo could be recorded; the screen says so and
            # names the folder holding the files as they were, so the texts can be copied back by hand.
            "backup_folder": str(folder) if outcome.writes and not backup_run else None})
        return _common.OK if not outcome.refused and report.ok else _common.FAILED
    print(t("keyscan.remove.done", count=outcome.writes))
    # Fix (keyscan_undo gap b): said in words when no Undo exists, so "a backup is kept" is never read as Undo.
    if outcome.writes and not backup_run:
        print(t("keyscan.remove.no_undo", count=outcome.writes, folder=folder))
    for item in outcome.refused:
        print(t("keyscan.remove.value_refused", key=item.key, path=item.path, reason=item.reason))
    for line in report.restored:
        print(t("keyscan.remove.verify_failed", line=line))
    for path in outcome.source_edits:
        print(t("keyscan.remove.manual", path=path))
    # Repeated after the removal, so the count is not read as covering the entries left in place.
    for line in preview.kept_lines(t):
        print(line)
    # Repeated after the removal, beside the English lines still to be deleted by hand.
    if preview.unchecked:
        print(t("keyscan.remove.unchecked", names=", ".join(preview.unchecked)))
    # Any refused or restored value means the removal is not complete.
    return _common.OK if not outcome.refused and report.ok else _common.FAILED


def _run_folder(project: ProjectRef, run_id: str) -> Path:
    """The folder holding the run's backup copies (the same one C6 wrote), for a line that names it."""
    root = project.backup_root if project.backup_root is not None else default_root()
    return RunBackup(Path(root), project.name, run_id).folder


def record_cut_off_run(project: ProjectRef, run_id: str) -> tuple[bool, str]:
    """Record the Undo of a removal run that was cut off before it could (``--record-run``).

    Fix (keyscan_undo gap c): a hard stop or an unreadable answer left a run backup with no whole-file record, so
    ``restore --run`` refused it. The backed-up language files are the ones the run may have changed; their current
    state is recorded now. Returns ``(ok, message)``; the run is left alone when it is already recorded.
    """
    from hub.write.restore import load_run  # noqa: PLC0415 - restore pulls in the catalog layer; loaded on use only
    root = project.backup_root if project.backup_root is not None else default_root()
    if file_undo.is_file_run(Path(root), project.name, run_id):
        return True, t("keyscan.remove.recorded", project=project.name, run=run_id)
    try:
        backup = load_run(Path(root), project.name, run_id)
        file_undo.finish(file_undo.FileRun(backup, Path(project.root), tuple(sorted(backup.saved))))
    except BackupError as exc:
        return False, t("keyscan.remove.record_failed", run=run_id, error=str(exc))
    return True, t("keyscan.remove.recorded", project=project.name, run=run_id)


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
        # Fix (keyscan_review): C6 copies a file only just before its first write, so after an error or a stop the
        # planned files the run never reached have no copy. Naming them in the record made Undo refuse the whole
        # run (bad backup) although other files had changed. Only files the run really saved are recorded.
        from hub.write.restore import load_run  # noqa: PLC0415 - restore pulls in the catalog layer; loaded on use only
        saved = load_run(Path(root), project.name, run_id).saved
        paths = tuple(p for p in paths if p in saved)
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
        # The settings file is what a screen opens for a resource whose scan is off (its own cause).
        exc.settings_file = _settings_file(target)
        _common.err(t(f"keyscan.remove.refused.{exc.reason}", keys=", ".join(exc.keys),
                      resources=", ".join(exc.resources)))
        return _common.FAILED
    except project_config.ConfigError as exc:
        # ProjectRef.load re-reads the config for the write path.
        _common.err(t("keyscan.config.invalid", reason="; ".join(exc.problems)))
        return _common.FAILED
    except ResourceClash as exc:
        # From the scan or the removal plan: the cause line offers to open the file that has to change.
        exc.settings_file = _settings_file(target)
        _common.err(t("keyscan.error", reason=str(exc)))
        # A console has no Open File button: the line says what to change.
        print(t("keyscan.clash.fix"), file=sys.stderr)
        return _common.FAILED
    except KeyScanError as exc:
        _common.err(t("keyscan.error", reason=str(exc)))
        return _common.FAILED
