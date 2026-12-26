"""``handover <project> plan|make|check|list``: the backend of "Brief for AI Tool" (contract ``handover.v1``).

Commands (``scripts/translate.py handover ...``)::

    handover <project> plan  [--json]
    handover <project> make  [--locale TAG] [--group G] [--part N] [--from-brief ID] [--root-run RUN] [--combined] [--backup-root DIR] [--json]
    handover <project> check --brief ID [--json]
    handover <project> list  [--json]

``plan`` says which briefs there are (one per language and group, at most 40 texts each) and how many texts a
rule can fix first. ``make`` copies every file a brief lists into the hub's backup folder, then writes the
brief (JSON, Markdown and a manifest) into the tool's data folder; if the copy fails no brief is made.
``check`` reads the project again and says per text whether it is fixed, still open, now another problem,
untouched or removed, and arms the Undo (``restore <project> --run ID --apply``). ``list`` shows the saved briefs.

Nothing is written into the project and no model runs. The files written: the backup copies and the brief
folder under the hub folder.

Exit codes: 0 done; 1 the project could not be read or the backup failed; 2 unknown project or brief, bad usage.
"""
from __future__ import annotations

import sys
from pathlib import Path

from hub import problems_export as pe
from hub.audit import utc_stamp
from hub.handover import build, check, groups, store
from hub.health import project
from hub.l10n import t
from hub.settings import registry
from hub.write import file_undo
from hub.write.atomic import atomic_write_bytes
from hub.write.backup import BackupError, default_root

from . import _common

NAME = "handover"
HELP = "handover.help"
ACTIONS = ("plan", "make", "check", "list")


def configure(parser) -> None:
    """The project, the action and the filters (the screen's language, group and part pickers)."""
    parser.add_argument("project", help=t("handover.opt.project"))
    parser.add_argument("action", choices=ACTIONS, help=t("handover.opt.action"))
    parser.add_argument("--locale", action="append", default=[], metavar="TAG", help=t("handover.opt.locale"))
    # A fixed list: a typo is a usage error, never a brief that silently matches nothing.
    parser.add_argument("--group", action="append", default=[], choices=groups.GROUPS, metavar="G",
                        help=t("handover.opt.group"))
    parser.add_argument("--part", type=int, default=None, metavar="N", help=t("handover.opt.part"))
    parser.add_argument("--from-brief", dest="from_brief", metavar="ID", default=None,
                        help=t("handover.opt.from_brief"))
    parser.add_argument("--root-run", dest="root_run", metavar="RUN", default=None, help=t("handover.opt.root_run"))
    parser.add_argument("--brief", metavar="ID", default=None, help=t("handover.opt.brief"))
    parser.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                        help=t("handover.opt.backup_root"))
    # One file holding every brief made, so a person pastes once into the AI tool (the screen's Fix All).
    parser.add_argument("--combined", action="store_true", help=t("handover.opt.combined"))
    parser.add_argument("--json", action="store_true", help=t("handover.opt.json"))


def _folder(arg: str, hub: Path) -> Path | None:
    """The project folder: a registered name's folder, else *arg* itself when it is a folder; None otherwise."""
    entry = registry.find(registry.load(hub), arg)
    # A registered name wins, as in every other command, so a folder sharing the name is not picked.
    if entry is not None:
        return Path(entry.path)
    return Path(arg) if Path(arg).is_dir() else None


def _say(text: str) -> None:
    """One output line."""
    sys.stdout.write(text + "\n")


def _listed(manifest: dict, hub: Path) -> dict:
    """One ``briefs[]`` row of ``handover-list.v1`` from a manifest and its saved files."""
    folder = store.folder_for(hub, manifest["project"], manifest["id"])
    return {"id": manifest["id"], "group": manifest["group"], "title": manifest["title"],
            "locale": manifest["locale"], "language": manifest["language"], "part": manifest["part"],
            "parts": manifest["parts"], "items": len(manifest["items"]), "generated_at": manifest["generated_at"],
            "json": str(folder / store.BRIEF), "md": str(folder / store.MARKDOWN),
            "backup_run": manifest["backup_run"],
            # Fix: the list carried only backup_run, so a reloaded extension took a chained brief's own run as its
            # Undo run while check names the chain's first run. root_run is that run: the manifest's, else its own.
            "root_run": check.chain_run(manifest), "last_check": store.last_check(hub, manifest["project"], manifest["id"])}


def _do_plan(plan: build.Plan, args) -> int:
    """``plan``: the briefs, nothing written."""
    doc = build.plan_doc(plan)
    if args.json:
        _common.print_json(doc)
        return _common.OK
    _say(t("handover.plan.line", items=doc["items"], briefs=len(doc["briefs"]), fixable=doc["fixable_by_rule"]))
    for row in doc["briefs"]:
        _say(t("handover.plan.row", title=row["title"], language=row["language"], part=row["part"],
               parts=row["parts"], items=row["items"]))
    return _common.OK


def _from_brief(plan: build.Plan, old: dict) -> list[groups.Part]:
    """The one part holding the texts of *old* that still have a problem, with their current values.

    The rows come from the fresh read, so the new brief carries what the AI tool left in the file and the
    reason it still fails, and a text whose problem is gone is not offered again.
    """
    wanted = {(i["file"], i["key"]) for i in old["items"]}
    rows: list[dict] = []
    for part in plan.parts:
        if part.locale == old["locale"] and part.group == old["group"]:
            rows += [r for r in part.rows if (r["file"], r["key"]) in wanted]
    if not rows:
        return []
    return [groups.Part(old["group"], old["locale"], 1, 1, tuple(rows), len(rows))]


def _combine(hub: Path, project: str, made: list[dict]) -> Path:
    """Write every brief of *made* into one Markdown file beside the brief folders and return it.

    Each brief keeps its own text and id, so ``check --brief ID`` still works per brief. The file sits
    next to the brief folders (not inside one), so ``list`` never takes it for a brief.
    """
    head = t("handover.combined.head", count=len(made))
    body = "\n\n---\n\n".join(row["markdown"].rstrip() for row in made)
    target = store.folder_for(hub, project) / f"combined-{build.new_id()}.md"
    atomic_write_bytes(target, f"{head}\n\n---\n\n{body}\n".encode("utf-8"))
    return target


def _do_make(plan: build.Plan, snap: pe.Snapshot, args, hub: Path) -> int:
    """``make``: back up the listed files, then write each brief; stops at the first failed backup."""
    if args.from_brief:
        old = store.manifest(hub, snap.found.name, args.from_brief)
        if old is None:
            _common.err(t("handover.error.not_brief", brief=args.from_brief, project=snap.found.name))
            return _common.USAGE
        # A brief whose edit was undone is not followed up: its texts are back as before the brief, so a
        # follow-up would describe an AI edit that no longer exists.
        if check.is_undone(old):
            _common.err(t("handover.error.undone_brief", brief=args.from_brief))
            return _common.USAGE
        parts = _from_brief(plan, old)
    else:
        parts = build.select_parts(plan, args.locale, args.group, args.part)
    made: list[dict] = []
    failure = None
    # A follow-up joins the chain of the brief it follows: one Undo (the first brief's run) for the whole chain.
    # chain_run is the one rule shared with ``list``/``check``: the old brief's root_run, or for a legacy manifest
    # without one (a chain of one) its own run. The extension passes the listed root_run, so both always agree.
    chain = ({"follow_up_of": old["id"], "root_run": check.chain_run(old)}
             if args.from_brief else {})
    try:
        backup_root = Path(args.backup_root) if args.backup_root else default_root()
    except BackupError as exc:
        backup_root, failure = None, t("handover.error.backup", error=str(exc))
    if args.root_run and not failure:
        # An explicit chain (the extension re-making a brief against an existing first run) wins over the one
        # derived from --from-brief; the brief then has root_run (and follow_up_of only when --from-brief was given).
        # Checked against the backup root that holds the run, so a typo is a usage error, never a dead Undo.
        # The files of every part are passed: a run that holds no copy of one of them cannot undo that brief (see run_can_chain).
        needed = tuple(sorted({r["file"] for part in parts for r in part.rows}))
        if not check.run_can_chain(backup_root, snap.found.name, args.root_run, needed):
            _common.err(t("handover.error.root_run", run=args.root_run))
            return _common.USAGE
        chain = {**chain, "root_run": args.root_run}
    for part in parts:
        if failure:
            break
        files = sorted({r["file"] for r in part.rows})
        _common.progress(t("handover.progress.backup"), step="backup")
        try:
            # The copy comes first and its failure ends the command: no backup, no brief (invariant 4).
            run = file_undo.start(backup_root, snap.found.name, snap.found.folder, files, build.ID_PREFIX)
        except (BackupError, OSError) as exc:
            failure = t("handover.error.backup", error=str(exc))
            break
        generated_at = utc_stamp()
        brief_id = build.new_id()
        values = build.file_values(snap, set(files))
        brief = build.brief_doc(plan, part, brief_id, hub, values, generated_at)
        manifest = build.manifest_doc(brief, plan, values, run.run_id, str(backup_root), **chain)
        markdown = build.render_markdown(brief)
        _common.progress(t("handover.progress.write"), step="write")
        try:
            folder = store.save(hub, snap.found.name, brief_id, brief, markdown, manifest)
        except store.StoreError as exc:
            failure = t("handover.error.save", error=str(exc))
            break
        made.append({"id": brief_id, "group": part.group, "title": brief["title"], "locale": part.locale,
                     "language": brief["language"], "part": part.part, "parts": part.parts,
                     "items": len(part.rows),
                     "files": [{"file": f["file"], "path": f["path"], "items": f["items"]} for f in brief["files"]],
                     "json": str(folder / store.BRIEF), "md": str(folder / store.MARKDOWN),
                     "backup_run": run.run_id, "markdown": markdown})
    combined = None
    # The briefs already made stay usable when a later one failed, so they are still combined.
    if args.combined and made:
        try:
            combined = _combine(hub, snap.found.name, made)
        except (OSError, store.StoreError) as exc:
            failure = failure or t("handover.error.save", error=str(exc))
    if args.json:
        doc = {"schema": "handover-make.v1", "briefs": made}
        if combined:
            doc["combined"] = str(combined)
        if failure:
            doc["error"] = failure
        _common.print_json(doc)
    else:
        for row in made:
            _say(t("handover.make.row", id=row["id"], title=row["title"], language=row["language"],
                   part=row["part"], parts=row["parts"], items=row["items"], json=row["json"], md=row["md"]))
        if combined:
            _say(t("handover.make.combined", path=combined))
        if not made and not failure:
            _say(t("handover.error.from_brief", brief=args.from_brief) if args.from_brief
                 else t("handover.error.nothing"))
    if failure:
        _common.err(failure)
        return _common.FAILED
    return _common.OK


def _do_check(snap: pe.Snapshot, args, hub: Path) -> int:
    """``check``: the files against the brief's manifest."""
    if not args.brief:
        _common.err(t("handover.error.need_brief"))
        return _common.USAGE
    manifest = store.manifest(hub, snap.found.name, args.brief)
    if manifest is None:
        _common.err(t("handover.error.not_brief", brief=args.brief, project=snap.found.name))
        return _common.USAGE
    _common.progress(t("handover.progress.check"), step="check")
    result = check.run(snap, manifest, hub=hub)
    try:
        store.save_check(hub, snap.found.name, args.brief, result)
    except store.StoreError as exc:
        _common.err(t("handover.error.save", error=str(exc)))
        return _common.FAILED
    if args.json:
        _common.print_json(result)
        return _common.OK
    _say(result["summary"])
    for reason in result["reasons"]:
        _say(t("handover.check.line", state=reason["text"], count=reason["count"]))
    for warning in result["warnings"]:
        _say(warning["text"])
    _say(result["meaning_note"])
    return _common.OK


def _do_list(snap_name: str, args, hub: Path) -> int:
    """``list``: the saved briefs, newest first (reads only the tool's data folder)."""
    rows = []
    for brief_id in store.listed(hub, snap_name):
        manifest = store.manifest(hub, snap_name, brief_id)
        if manifest is not None:
            rows.append(_listed(manifest, hub))
    if args.json:
        _common.print_json({"schema": "handover-list.v1", "briefs": rows})
        return _common.OK
    if not rows:
        _say(t("handover.list.empty", project=snap_name))
    for row in rows:
        _say(t("handover.list.row", id=row["id"], title=row["title"], language=row["language"],
               part=row["part"], parts=row["parts"], items=row["items"]))
    return _common.OK


def run(args) -> int:
    """Run the action; see the module text for the exit codes."""
    hub = _common.hub_root(args)
    try:
        folder = _folder(args.project, hub)
    except registry.RegistryError as exc:
        _common.err(t("handover.error.read", error=str(exc)))
        return _common.USAGE
    # Neither a registered name nor a folder: there is no project to read.
    if folder is None:
        _common.err(t("handover.error.not_project", project=args.project))
        return _common.USAGE
    # The list needs only the name: reading and judging the whole project first made it time out on a large one.
    if args.action == "list":
        return _do_list(project.name_at(hub, folder), args, hub)
    _common.progress(t("handover.progress.read"), step="read")
    try:
        snap = pe.snapshot(hub, folder)
    except pe.ExportError as exc:
        # The catalog line for the person, the technical cause after it for the log.
        _common.err(t("handover.error.read", error=" ".join(p for p in (t(exc.reason_key), exc.detail) if p)))
        return _common.FAILED
    if args.action == "check":
        return _do_check(snap, args, hub)
    plan = build.plan(snap, hub)
    return _do_plan(plan, args) if args.action == "plan" else _do_make(plan, snap, args, hub)
