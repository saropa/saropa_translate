"""``plural_forms <project>``: remove Flutter plural forms that replace each other.

Command (``scripts/translate.py plural_forms ...``)::

    plural_forms <project> --preview --json   # plural-forms.v1
    plural_forms <project> --apply --json     # plural-forms-apply.v1

``--preview`` reads only and lists each change before and after (bounded in
JSON; in full on the console), plus the texts left for a hand edit.
``--apply`` removes one form of each ``=0``/``zero``, ``=1``/``one`` or
``=2``/``two`` pair (``write.plural_forms.pair_choice`` says which) in every
ARB language file (never the English template), with a backup, and only into
a registered project whose changes the owner approved. No model runs.

Documents: ``docs/contracts/plural-forms.v1.md``.
"""
from __future__ import annotations

import sys
from pathlib import Path

from hub import project_config
from hub.l10n import t
from hub.settings import registry
from hub.write import plural_forms as engine
from hub.write.backup import BackupError, default_root
from hub.write.commit import ProjectRef

from . import _common

NAME = "plural_forms"
HELP = "plural_forms.help"

PREVIEW_SCHEMA = "plural-forms.v1"
APPLY_SCHEMA = "plural-forms-apply.v1"


def configure(parser) -> None:
    """The project and preview or apply."""
    parser.add_argument("project", help=t("plural_forms.opt.project"))
    # Exactly one of the two: nothing is ever written by leaving a flag out.
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preview", action="store_true", help=t("plural_forms.opt.preview"))
    mode.add_argument("--apply", action="store_true", help=t("plural_forms.opt.apply"))
    parser.add_argument("--json", action="store_true", help=t("plural_forms.opt.json"))
    # As in repair: tests and the storage profile pass their own root; the default is the per-machine folder.
    parser.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                        help=t("plural_forms.opt.backup_root"))


def _say(text: str) -> None:
    """One line of text output (without --json)."""
    sys.stdout.write(text + "\n")


def _progress(done: int, total: int, item: str) -> None:
    """One progress line (contract C-A) while the language files are read."""
    _common.progress(t("plural_forms.progress.read", file=item), done, total, item, step="plural_forms_read")


def _files(fixes) -> list[dict]:
    """The ``files`` rows of both documents: path, language and number of texts (files with a change only)."""
    return [{"resource": f.ref.path, "locale": f.ref.locale, "texts": len(f.values)} for f in fixes if f.values]


# Before-and-after rows a preview document carries, in all and per file. The screen shows them in a
# collapsed list; hundreds of rows must neither swell the document nor slow the screen, and the counts
# stay exact either way (``more`` says how many of a file's texts are not listed).
MAX_ROWS = 400
MAX_ROWS_PER_FILE = 100
# Keys listed per file for the texts left for a hand edit.
MAX_LEFT_KEYS = 50


def _preview_files(fixes) -> list[dict]:
    """``files`` of plural-forms.v1: each file's count and its first changes, before and after."""
    out = []
    budget = MAX_ROWS
    for f in fixes:
        # A file with only hand edits is listed in left_files, not here.
        if not f.values:
            continue
        take = max(0, min(budget, MAX_ROWS_PER_FILE, len(f.values)))
        budget -= take
        out.append({"resource": f.ref.path, "locale": f.ref.locale, "texts": len(f.values),
                    "values": [{"key": k, "before": b, "after": a} for k, b, a in f.values[:take]],
                    "more": len(f.values) - take})
    return out


def _left_files(fixes) -> list[dict]:
    """``left_files`` of plural-forms.v1: per file, the texts the fix leaves for a hand edit."""
    return [{"resource": f.ref.path, "locale": f.ref.locale, "count": len(f.left), "keys": list(f.left[:MAX_LEFT_KEYS])}
            for f in fixes if f.left]


def run(args) -> int:
    """Preview or apply; 0 done, 1 something was not read or written, 2 unknown project or bad settings."""
    try:
        target = _common.resolve_project(args.project, _common.hub_root(args))
        # A project registered with its settings in the hub folder has no file of its own.
        config = project_config.load(target.root, target.name, fallback=target.hub_config)
        project = ProjectRef(config.name, Path(target.root), config, args.backup_root)
    except (LookupError, registry.RegistryError, project_config.ConfigError, OSError, ValueError) as exc:
        _common.err(t("plural_forms.error.config", error=str(exc)))
        return _common.USAGE
    try:
        return _apply(args, target, project) if args.apply else _preview(args, project)
    except engine.ScanError as exc:
        # A file that cannot be read must never look like "nothing to remove"; nothing was written.
        _common.err(t("plural_forms.error.read", error=str(exc)))
        return _common.FAILED


def _preview(args, project: ProjectRef) -> int:
    """plural-forms.v1: what would change; writes nothing."""
    fixes = engine.scan(project, _progress)
    files = _preview_files(fixes)
    texts = sum(f["texts"] for f in files)
    left_files = _left_files(fixes)
    left = sum(f["count"] for f in left_files)
    if args.json:
        _common.print_json({"schema": PREVIEW_SCHEMA, "texts": texts, "files": files, "left": left,
                            "left_files": left_files})
        return _common.OK
    # The console shows every change in full, before and after: a person reads it before --apply.
    for fix in fixes:
        if not fix.values:
            continue
        _say(t("plural_forms.row", file=fix.ref.path, count=len(fix.values)))
        for key, before, after in fix.values:
            # "name", not "key": t() takes the catalog key as its own first argument.
            _say(t("plural_forms.preview.key", name=key))
            _say(t("plural_forms.preview.before", text=before))
            _say(t("plural_forms.preview.after", text=after))
    for row in left_files:
        _say(t("plural_forms.preview.left_row", file=row["resource"], count=row["count"], keys=", ".join(row["keys"])))
    _say(t("plural_forms.preview.summary", texts=texts, files=len(files)))
    # Only when some are left: the plain sentence of what to do with them.
    if left:
        _say(t("plural_forms.preview.left", count=left))
    return _common.OK


def _apply(args, target, project: ProjectRef) -> int:
    """plural-forms-apply.v1: write, or refuse with the reason when the project may not be written."""
    refusal = _common.write_refusal(target, _common.hub_root(args))
    if refusal is not None:
        if args.json:
            _common.print_json({"schema": APPLY_SCHEMA, "texts": 0, "files": [], "failed": [], "refused": refusal,
                                "backup": None, "backup_run": None})
        _common.err(refusal)
        return _common.FAILED
    try:
        # Known before any write: no backup root means no write at all (invariant 4).
        backup_root = project.backup_root if project.backup_root is not None else default_root()
    except BackupError as exc:
        _common.err(t("plural_forms.error.backup", error=str(exc)))
        return _common.USAGE
    result = engine.apply(project, Path(backup_root), _progress)
    files = _files(result.written)
    texts = sum(f["texts"] for f in files)
    failed = [{"resource": path, "reason": reason} for path, reason in result.failed]
    if args.json:
        # backup_run: the run the screen's Undo restores (restore --run); null when there is nothing to undo.
        _common.print_json({"schema": APPLY_SCHEMA, "texts": texts, "files": files, "failed": failed, "refused": None,
                            "backup": result.backup, "backup_run": result.backup_run})
    else:
        for row in files:
            _say(t("plural_forms.row", file=row["resource"], count=row["texts"]))
        for row in failed:
            _say(t("plural_forms.apply.failed_row", file=row["resource"], reason=row["reason"]))
        _say(t("plural_forms.apply.summary", texts=texts, files=len(files)))
        # The backup is where the files can be put back from; only when something was written.
        if result.backup:
            _say(t("plural_forms.apply.backup", path=result.backup))
    return _common.FAILED if failed else _common.OK
