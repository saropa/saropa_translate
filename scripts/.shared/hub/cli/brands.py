"""``brands``: suggest, accept and reject brand / do-not-translate words (plan Phase 7, Decision 8).

Commands (``scripts/translate.py brands ...``)::

    brands suggest <project> [--json] [--min-count N] [--limit N]
    brands accept  <project> WORD [WORD ...]
    brands reject  <project> WORD [WORD ...]

``suggest`` is read only: it scans the project's English texts (``hub.health.brand_suggest``) and prints the
ranked candidates, as ``brand-suggestions.v1`` JSON with ``--json`` (the form a screen reads). ``accept`` and
``reject`` write only the hub's own decision file (``brand_list.accept`` / ``reject``), never the project.
Runs no model. Exit codes: 0 done, 1 the project could not be read, 2 used wrongly.
"""
from __future__ import annotations

from hub import project_config
from hub.l10n import t
from hub.settings import registry

from . import _common

NAME = "brands"
HELP = "brands.help"


def _help(key: str) -> str:
    """Catalog text for argparse ``help=``, with ``%`` doubled (argparse %-expands help)."""
    return t(key).replace("%", "%%")


def configure(parser) -> None:
    """The three actions and their options."""
    sub = parser.add_subparsers(dest="brands_command", required=True, metavar="ACTION")
    s = sub.add_parser("suggest", help=_help("brands.suggest.help"))
    s.add_argument("project", help=_help("brands.opt.project"))
    s.add_argument("--json", action="store_true", help=_help("brands.opt.json"))
    s.add_argument("--min-count", type=int, default=3, metavar="N", help=_help("brands.opt.min_count"))
    s.add_argument("--limit", type=int, default=50, metavar="N", help=_help("brands.opt.limit"))
    for name in ("accept", "reject"):
        a = sub.add_parser(name, help=_help(f"brands.{name}.help"))
        a.add_argument("project", help=_help("brands.opt.project"))
        a.add_argument("terms", nargs="+", metavar="WORD", help=_help("brands.opt.terms"))


def layer_name(target) -> str:
    """The project name the brand layers are stored and read under: the config's ``name``, else the registry name.

    Fix: accept and reject wrote under the registry name (``target.name``) while the parser, the validator and the
    runner read under ``project.config.name``. A config file with its own ``name`` made the two differ, so an
    accepted term was stored where no reader looked. Every reader uses the config name, so the writers do too; a
    config that cannot be read falls back to the registry name (the config's own default).
    """
    try:
        return project_config.load(target.root, target.name, fallback=target.hub_config).name
    except project_config.ConfigError:
        return target.name


def _record(args, hub, target) -> int:
    """Accept or reject each word; a word the store refuses (control characters) stops the run with exit 2."""
    # Same two functions the future screens call, so a click and the console agree.
    from hub.spans import brand_list  # noqa: PLC0415

    accepting = args.brands_command == "accept"
    action = brand_list.accept if accepting else brand_list.reject
    name = layer_name(target)
    for term in args.terms:
        try:
            changed = action(name, term, root=hub)
        except ValueError as exc:
            _common.err(t("brands.error.bad_term", reason=str(exc)))
            return _common.USAGE
        # An unchanged file means the word was already in the wanted state; say so rather than claim a change.
        key = ("brands.accepted" if accepting else "brands.rejected") if changed else "brands.unchanged"
        print(t(key, project=name, term=term.strip()))
    return _common.OK


def run(args) -> int:
    """Dispatch the action; exit codes in the module doc."""
    hub = _common.hub_root(args)
    try:
        target = _common.resolve_project(args.project, hub)
    except (LookupError, registry.RegistryError) as exc:
        _common.err(str(exc))
        return _common.USAGE
    if args.brands_command != "suggest":
        return _record(args, hub, target)
    # Imported here so listing the commands stays quick.
    from hub.health import brand_suggest  # noqa: PLC0415
    from hub.health import catalogs  # noqa: PLC0415

    try:
        config = project_config.load(target.root, target.name, fallback=target.hub_config)
    except project_config.ConfigError as exc:
        _common.err(t("brands.config.invalid", reason="; ".join(exc.problems)))
        return _common.FAILED
    try:
        doc = brand_suggest.suggest(target.root, config, hub, config.name, min_count=args.min_count,
                                    limit=args.limit)
    except catalogs.ReadError as exc:
        # A resource without an English file: nothing to scan, and the reason names it.
        _common.err(t("brands.scan.failed", reason=str(exc)))
        return _common.FAILED
    if args.json:
        _common.print_json(doc)
        return _common.OK
    rows = doc["suggestions"]
    if not rows:
        print(t("brands.suggest.none", strings=doc["strings"]))
        return _common.OK
    print(t("brands.suggest.head", count=len(rows), strings=doc["strings"], project=target.name))
    for row in rows:
        print(t("brands.suggest.row", term=row["term"], uses=row["count"], kind=row["kind"],
                example=row["examples"][0] if row["examples"] else ""))
    print(t("brands.suggest.next", project=target.name))
    return _common.OK
