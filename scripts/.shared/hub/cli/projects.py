"""``projects add|list|approve|revoke``: register projects with the hub and record the owner's approval.

``add PATH [PATH ...] [--name NAME]`` registers each folder in the
per-machine registry and, when the project has no
``.saropa/translate/config.yaml`` yet, keeps the settings it detects from the
catalogs (``hub.project_config.detect``) in the tool's data folder: a project
is never approved when it is registered, so nothing is written into it
(``--hub-config`` is accepted and is now the only behavior; ``projconf save
--apply`` writes the settings into an approved project). Registered projects start with
``migration_approved: false``, so nothing can write their catalogs until the
owner approves (ruling D30). ``list`` prints the registry. ``status`` prints
each project's saved count and newest files (``hub.health.status``).

``approve NAME [--yes]`` records the owner's approval; it replaces the hand
edit of ``migration_approved`` in the registry. It refuses in an agent
session and for protected folders (saropa_lints), and asks for a typed
``yes`` unless ``--yes`` is given or the run carries the extension's
confirm-click signal (owner ruling O1). ``revoke NAME`` sets the approval back to false.

``set-active NAME on|off`` and ``set-locales NAME [TAG ...]`` (settings UI
plan step 8, rows E1 and E3) change the tool's own registry only: whether
the project takes part in background and idle runs, and which languages
those runs cover (no tag: every language). Neither is an approval.

``move NAME up|down`` changes the owner's priority order of projects (the
central Setup > Projects page): background and idle jobs are queued in that
order. Only the registry is written.
"""
from __future__ import annotations

import os
import sys

from hub.engines.gate import _target_paths, agent_variables
from hub.l10n import t
from hub.project_config.schema import LOCALE_TAG
from hub.settings import lock, register, registry

from . import _common

NAME = "projects"
HELP = "projects.help"
# The two words of set-active, in one place (the screens send them).
ON_OFF = ("on", "off")


def configure(parser) -> None:
    """The four actions: add, list, approve, revoke."""
    actions = parser.add_subparsers(dest="action", metavar="ACTION", required=True)
    add = actions.add_parser("add", help=t("projects.add.help"))
    add.add_argument("folders", nargs="+", metavar="PATH", help=t("projects.opt.path"))
    add.add_argument("--name", default=None, help=t("projects.opt.name"))
    add.add_argument("--hub-config", action="store_true", help=t("projects.opt.hub_config"))
    listing = actions.add_parser("list", help=t("projects.list.help"))
    listing.add_argument("--json", action="store_true", help=t("projects.opt.json"))
    # D30: the owner's explicit approval of writes into one project. Never set
    # by anything else; a screen runs it only from a click on its confirm button.
    # The Status screen: one row per project from the saved checks; reads only.
    status = actions.add_parser("status", help=t("projects.status.help"))
    status.add_argument("--json", action="store_true", help=t("projects.opt.json"))
    approve = actions.add_parser("approve", help=t("projects.approve.help"))
    approve.add_argument("name", metavar="NAME", help=t("projects.opt.registered"))
    approve.add_argument("--yes", action="store_true", help=t("projects.opt.yes"))
    revoke = actions.add_parser("revoke", help=t("projects.revoke.help"))
    revoke.add_argument("name", metavar="NAME", help=t("projects.opt.registered"))
    # Settings UI plan step 8: the project list rows E1 and E3, changed where they are used (Run > Translate,
    # Audit > Overview). Both write only the tool's own registry, never the project.
    active = actions.add_parser("set-active", help=t("projects.set_active.help"))
    active.add_argument("name", metavar="NAME", help=t("projects.opt.registered"))
    active.add_argument("state", choices=ON_OFF, help=t("projects.opt.state"))
    limit = actions.add_parser("set-locales", help=t("projects.set_locales.help"))
    limit.add_argument("name", metavar="NAME", help=t("projects.opt.registered"))
    limit.add_argument("locales", nargs="*", metavar="TAG", help=t("projects.opt.locales"))
    # Owner ruling (central Projects page): one sort order of projects, the priority of unattended runs.
    move = actions.add_parser("move", help=t("projects.move.help"))
    move.add_argument("name", metavar="NAME", help=t("projects.opt.registered"))
    move.add_argument("direction", choices=register.MOVES, help=t("projects.opt.direction"))


def _confirmed(args, name: str) -> bool:
    """True when the owner confirmed the approval: the confirm click, --yes, or a typed yes."""
    # The click is read first so the signal is used up even when --yes is also given.
    if _common.click_confirmed() or args.yes:
        return True
    # Without --yes only a person at a console can confirm; a pipe never approves.
    if not sys.stdin.isatty():
        _common.err(t("projects.approve.needs_yes"))
        return False
    try:
        answer = input(t("projects.approve.prompt", name=name))
    except (EOFError, KeyboardInterrupt):
        answer = ""
    return answer.strip().lower() == "yes"


def _approval(root, args, approved: bool) -> int:
    """``approve`` / ``revoke``: change one project's migration approval (D30)."""
    entry = registry.find(registry.load(root), args.name)
    if entry is None:
        _common.err(t("projects.approve.unknown", name=args.name))
        return _common.USAGE
    if approved:
        # An agent session never approves a project, whatever flags it passes:
        # the approval is the owner's own act (contributor rule 1, ruling D30).
        found = agent_variables(os.environ)
        if found:
            _common.err(t("projects.approve.agent", names=", ".join(found)))
            return _common.USAGE
        # saropa_lints and other protected folders are never write targets.
        if _target_paths().is_protected(entry.path):
            _common.err(t("projects.approve.protected", name=entry.name))
            return _common.USAGE
        if not _confirmed(args, entry.name):
            print(t("projects.approve.canceled"))
            return _common.FAILED
    register.set_approval(root, entry.name, approved)
    print(t("projects.approve.done" if approved else "projects.revoke.done", name=entry.name))
    return _common.OK


def _set_active(root, args) -> int:
    """``set-active NAME on|off``: include the project in checks and background runs, or leave it out."""
    entry = registry.find(registry.load(root), args.name)
    if entry is None:
        _common.err(t("projects.approve.unknown", name=args.name))
        return _common.USAGE
    register.set_active(root, entry.name, args.state == ON_OFF[0])
    print(t("projects.set_active.on" if args.state == ON_OFF[0] else "projects.set_active.off", name=entry.name))
    return _common.OK


def _set_locales(root, args) -> int:
    """``set-locales NAME [TAG ...]``: limit background runs to these languages; no tag means every language."""
    entry = registry.find(registry.load(root), args.name)
    if entry is None:
        _common.err(t("projects.approve.unknown", name=args.name))
        return _common.USAGE
    tags = list(dict.fromkeys(args.locales))
    # The same tag rule as everywhere else: a typo never becomes a limit that matches nothing.
    bad = [tag for tag in tags if not LOCALE_TAG.match(tag) or tag.lower() == "en"]
    if bad:
        _common.err(t("projects.set_locales.invalid", tags=", ".join(bad)))
        return _common.FAILED
    register.set_locales(root, entry.name, tags)
    if tags:
        print(t("projects.set_locales.some", name=entry.name, locales=", ".join(tags)))
    else:
        print(t("projects.set_locales.all", name=entry.name))
    return _common.OK


def _move(root, args) -> int:
    """``move NAME up|down``: one place up or down in the priority order; prints the new order."""
    entry = registry.find(registry.load(root), args.name)
    if entry is None:
        _common.err(t("projects.approve.unknown", name=args.name))
        return _common.USAGE
    order = register.move(root, entry.name, args.direction)
    print(t("projects.move.done", names=", ".join(p.name for p in order)))
    return _common.OK


def _list(root, as_json: bool = False) -> int:
    """One line per registered project, or the ``projects-list.v1`` document."""
    projects = registry.load(root)
    # JSON comes before the "no projects" text: an empty registry is an empty list, not a sentence.
    if as_json:
        # "protected": the tool never writes this project (target_paths), so Setup > Settings shows a plain
        # read-only sentence instead of an Allow Changes button that the approve command would always refuse.
        protected = _target_paths().is_protected
        # "protected_by": the rule or folder behind it (null when writable), for the screens' "why" tooltip.
        reason = _target_paths().protected_reason
        _common.print_json({"schema": "projects-list.v1", "projects": [
            # "rank": 1 is the owner's first priority; the list is already in that order (registry.load).
            {"name": p.name, "path": str(p.path), "active": p.active, "migration_approved": p.migration_approved,
             "protected": protected(p.path),
             "protected_by": reason(p.path), "locales": list(p.locales), "rank": i}
            for i, p in enumerate(projects, start=1)]})
        return _common.OK
    if not projects:
        print(t("projects.list.empty"))
        return _common.OK
    for p in projects:
        approved = t("projects.list.approved") if p.migration_approved else t("projects.list.not_approved")
        print(t("projects.list.row", name=p.name, path=str(p.path), approved=approved))
    return _common.OK


def _status(root, as_json: bool) -> int:
    """Each project's saved count and newest files (``projects-status.v1``); nothing is checked here."""
    from hub.health import status  # noqa: PLC0415 - loaded only for this action

    doc = status.document(root, registry.load(root))
    if as_json:
        _common.print_json(doc)
        return _common.OK
    if not doc["projects"]:
        print(t("projects.list.empty"))
    for row in doc["projects"]:
        counted = row["coverage"]
        # No saved count (or no text to translate) has no percent to print.
        if counted is None or counted["pct"] is None:
            print(t("projects.status.unchecked", name=row["name"]))
        else:
            print(t("projects.status.row", name=row["name"], pct=counted["pct"], left=counted["left"],
                    warnings=counted["warnings"]))
    return _common.OK


def _report(result: register.AddResult) -> bool:
    """Print one folder's outcome; True when it is usable for an audit."""
    if result.status == register.REFUSED:
        _common.err(t("projects.add.refused", path=str(result.path), detail="; ".join(result.problems)))
        return False
    print(t(f"projects.add.{result.status}", name=result.name, path=str(result.path)))
    print("  " + t(f"projects.config.{result.config}"))
    for r in result.resources:
        print("    " + t("projects.config.resource", resource=r["name"], adapter=r["adapter"],
                         locales=", ".join(r["locales"])))
    for problem in result.problems:
        _common.err("    " + problem)
    return result.config in (register.CONFIG_WRITTEN, register.CONFIG_KEPT, register.CONFIG_HUB)


def run(args) -> int:
    """0 when every folder is registered with a usable config, else 1 (2 for a bad --name use)."""
    root = _common.hub_root(args)
    try:
        if args.action == "list":
            return _list(root, args.json)
        if args.action == "status":
            return _status(root, args.json)
        # The owner's approval switch (D30); see _approval for its gates.
        if args.action in ("approve", "revoke"):
            return _approval(root, args, args.action == "approve")
        # Plan step 8: the tool's own registry fields, no approval needed (nothing is written into the project).
        if args.action == "set-active":
            return _set_active(root, args)
        if args.action == "set-locales":
            return _set_locales(root, args)
        # The owner's priority order (Setup > Projects); also only the registry.
        if args.action == "move":
            return _move(root, args)
        if args.name and len(args.folders) > 1:
            _common.err(t("projects.add.name_one"))
            return _common.USAGE
        ok = True
        for folder in args.folders:
            # Fix: add wrote a detected .saropa/translate/config.yaml into the project, which is never
            # approved at registration (D30). Detected settings now always stay in the tool's data
            # folder (--hub-config is the only behavior); Save to Project (projconf save --apply)
            # writes them into an approved project.
            ok = _report(register.add(root, folder, args.name, hub_config=True)) and ok
    except registry.RegistryError as exc:
        _common.err(t("projects.damaged", detail=str(exc)))
        return _common.FAILED
    except lock.HubBusy as exc:
        # Another change held the lock for the whole wait; nothing was written.
        _common.err(str(exc))
        return _common.FAILED
    return _common.OK if ok else _common.FAILED
