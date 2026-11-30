"""``projects add|list``: register projects with the hub.

``add PATH [PATH ...] [--name NAME]`` registers each folder in the
per-machine registry and, when the project has no
``.saropa-translate/config.yaml`` yet, writes one from the catalogs it finds
(``hub.project_config.detect``). Registered projects start with
``migration_approved: false``, so nothing can write their catalogs until the
owner approves (ruling D30). ``list`` prints the registry.
"""
from __future__ import annotations

from hub.l10n import t
from hub.settings import register, registry

from . import _common

NAME = "projects"
HELP = "projects.help"


def configure(parser) -> None:
    """The two actions."""
    actions = parser.add_subparsers(dest="action", metavar="ACTION", required=True)
    add = actions.add_parser("add", help=t("projects.add.help"))
    add.add_argument("folders", nargs="+", metavar="PATH", help=t("projects.opt.path"))
    add.add_argument("--name", default=None, help=t("projects.opt.name"))
    add.add_argument("--hub-config", action="store_true", help=t("projects.opt.hub_config"))
    actions.add_parser("list", help=t("projects.list.help"))


def _list(root) -> int:
    """One line per registered project."""
    projects = registry.load(root)
    if not projects:
        print(t("projects.list.empty"))
        return _common.OK
    for p in projects:
        approved = t("projects.list.approved") if p.migration_approved else t("projects.list.not_approved")
        print(t("projects.list.row", name=p.name, path=str(p.path), approved=approved))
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
            return _list(root)
        if args.name and len(args.folders) > 1:
            _common.err(t("projects.add.name_one"))
            return _common.USAGE
        ok = True
        for folder in args.folders:
            ok = _report(register.add(root, folder, args.name, hub_config=args.hub_config)) and ok
    except registry.RegistryError as exc:
        _common.err(t("projects.damaged", detail=str(exc)))
        return _common.FAILED
    return _common.OK if ok else _common.FAILED
