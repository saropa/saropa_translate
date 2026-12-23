"""``guard <folder>``: the check that runs before every commit of a project.

Command (``scripts/translate.py guard ...``)::

    guard <folder> status|install|remove [--preview] --json   # guard.v1
    guard <folder> refresh --json   # rewrites an out-of-date check script; never adds a check
    guard <folder> status|install|remove --target publish [--step ID] [--preview] --json
    guard <folder> status|install|remove --target merge [--preview] --json

The check is ``catalog_check <folder> --staged``. ``install`` adds two lines to
the repository's pre-commit hook (an existing hook keeps working) and writes
``saropa-translate-check`` beside it; ``remove`` takes both away. Both need the
owner's approval of the project (D30). ``status`` and ``--preview`` only read.
``status`` says when an installed check needs repair (``install`` repairs it). ``refresh`` is what the extension
runs on start.
``--target publish`` adds the same check, read-only and without ``--staged``, to one of the project's
publish steps (``hub.guard.publish``); it needs the commit check of the project first, because the step
calls its script. ``--target merge`` puts the same marked block in the ``pre-merge-commit`` hook (git runs no
pre-commit hook for a merge without conflicts); it needs the commit check first and shares its script.
The logic is in ``hub.guard``; the document is in ``docs/contracts/guard.v1.md``.

Exit codes: 0 done, 1 refused (the document is still printed), 2 not a folder
or git, the registry or a file could not be used. A preview exits 0.
"""
from __future__ import annotations

from pathlib import Path

from hub.guard import repo, service
from hub.l10n import t
from hub.settings import registry

from . import _common

NAME = "guard"
HELP = "guard.help"
# What can be asked of the commit check (contract C-D).
ACTIONS = (service.STATUS, service.INSTALL, service.REMOVE, service.REFRESH)


def configure(parser) -> None:
    """The folder, the action and the output options."""
    parser.add_argument("folder", help=t("guard.opt.folder"))
    parser.add_argument("action", choices=ACTIONS, help=t("guard.opt.action"))
    parser.add_argument("--preview", action="store_true", help=t("guard.opt.preview"))
    parser.add_argument("--json", action="store_true", help=t("guard.opt.json"))
    # No default: without --target the output is the commit output exactly as before (no "target" field).
    parser.add_argument("--target", choices=service.TARGETS, default=None, help=t("guard.opt.target"))
    parser.add_argument("--step", default=None, help=t("guard.opt.step"))


def _text(document: dict, folder: str) -> None:
    """The result for a person at a console."""
    for item in document["refused"]:
        _common.err(item["reason"])
    change = document["preview"]
    if change:
        # A step this tool cannot edit: the line is for the person to add.
        key = "guard.would.by_hand" if change.get("by_hand") else f"guard.would.{change['action']}"
        print(t(key, file=change["file"]))
        for line in change["lines"]:
            print("  " + line)
    # Without a repository there is no hook to report on.
    if document["hook"] is not None:
        # The publish target speaks of its step, the commit target of its hook.
        # The merge target speaks of the merge hook.
        target = document.get("target")
        prefix = {service.TARGET_PUBLISH: "guard.state.publish", service.TARGET_MERGE: "guard.state.merge"}.get(target)
        state = f"{prefix}_{'on' if document['installed'] else 'off'}" if prefix \
            else ("guard.state.on" if document["installed"] else "guard.state.off")
        print(t(state, file=document["hook"]))
    # The repair is the next thing to do, so it comes last with the command that does it.
    stale = document.get("stale")
    if stale:
        _common.err(stale["reason"])
        _common.err(t("guard.stale.fix", folder=folder))
    if document.get("refreshed"):
        print(t("guard.refreshed"))


def run(args) -> int:
    """Run one ``guard`` action; see the module text for the exit codes."""
    folder = Path(args.folder)
    if not folder.is_dir():
        _common.err(t("guard.error.not_folder", folder=args.folder))
        return _common.USAGE
    try:
        document = service.run(args.action, folder, _common.hub_root(args), preview=args.preview,
                               target=args.target, step=args.step)
    except (repo.GitError, registry.RegistryError, OSError) as exc:
        # No document: a half-known state must not be read as "not installed".
        _common.err(t("guard.error.failed", detail=str(exc)))
        return _common.USAGE
    if args.json:
        _common.print_json(document)
    else:
        _text(document, args.folder)
    # Status and previews only describe; a refusal fails a real install or remove.
    if document["refused"] and not args.preview and args.action != service.STATUS:
        return _common.FAILED
    return _common.OK
