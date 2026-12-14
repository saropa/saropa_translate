"""``brands``: suggest, accept, reject and edit brand / do-not-translate words (plan Phase 7, Decision 8).

Commands (``scripts/translate.py brands ...``)::

    brands suggest    <project> [--json] [--min-count N] [--limit N]
    brands list       <project> [--json]
    brands accept     <project> WORD [WORD ...] [--json]
    brands reject     <project> WORD [WORD ...] [--json]
    brands switch-off <project> WORD [WORD ...] [--json]
    brands switch-on  <project> WORD [WORD ...] [--json]
    brands forget     <project> WORD [WORD ...] [--json]

``suggest`` is read only: it scans the project's English texts (``hub.health.brand_suggest``) and prints the
ranked candidates, as ``brand-suggestions.v1`` JSON with ``--json`` (the form a screen reads). ``list`` is read
only too: it prints the layers of the list (built-in words with their switched-off state, tool-wide words, the
project's own terms, accepted and refused words) as ``brand-list-view.v1`` JSON with ``--json``.

``accept`` and ``reject`` write only the hub's own decision file (``brand_list.accept`` / ``reject``), never the
project. ``accept`` is also how a developer adds a word of their own. ``switch-off`` / ``switch-on`` turn a built-in
word off or on again for this project only. ``forget`` takes a word out of the accepted and refused lists: it is
the Undo of ``accept`` and ``reject``. The five changing actions take ``--json`` and then print one
``brand-change.v1`` document, so a screen knows which words really changed (and so which ones an Undo may touch).
Runs no model. Exit codes: 0 done, 1 the project could not be read, 2 used wrongly.
"""
from __future__ import annotations

from hub import project_config
from hub.l10n import t
from hub.settings import registry

from . import _common

NAME = "brands"
HELP = "brands.help"

# The actions that change the stored decisions. One tuple: the parser, the dispatch and the JSON document read it.
ACTIONS = ("accept", "reject", "switch-off", "switch-on", "forget")
# Schema of the one document the changing actions print with --json.
CHANGE_SCHEMA = "brand-change.v1"


def _help(key: str) -> str:
    """Catalog text for argparse ``help=``, with ``%`` doubled (argparse %-expands help)."""
    return t(key).replace("%", "%%")


def _key(action: str) -> str:
    """The catalog key stem of an action (``switch-off`` is ``switch_off``)."""
    return action.replace("-", "_")


def configure(parser) -> None:
    """The actions and their options."""
    sub = parser.add_subparsers(dest="brands_command", required=True, metavar="ACTION")
    s = sub.add_parser("suggest", help=_help("brands.suggest.help"))
    s.add_argument("project", help=_help("brands.opt.project"))
    s.add_argument("--json", action="store_true", help=_help("brands.opt.json"))
    s.add_argument("--min-count", type=int, default=3, metavar="N", help=_help("brands.opt.min_count"))
    s.add_argument("--limit", type=int, default=50, metavar="N", help=_help("brands.opt.limit"))
    ls = sub.add_parser("list", help=_help("brands.list.help"))
    ls.add_argument("project", help=_help("brands.opt.project"))
    ls.add_argument("--json", action="store_true", help=_help("brands.opt.json_list"))
    for name in ACTIONS:
        a = sub.add_parser(name, help=_help(f"brands.{_key(name)}.help"))
        a.add_argument("project", help=_help("brands.opt.project"))
        a.add_argument("terms", nargs="+", metavar="WORD", help=_help("brands.opt.terms"))
        a.add_argument("--json", action="store_true", help=_help("brands.opt.json_change"))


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


def _apply(action: str, name: str, term: str, hub) -> bool:
    """Run one change on one word; True when the stored file changed. ValueError: the word is refused."""
    # Same functions the screens call, so a click and the console agree.
    from hub.spans import brand_list, brand_view  # noqa: PLC0415

    if action == "accept":
        return brand_list.accept(name, term, root=hub)
    if action == "reject":
        return brand_list.reject(name, term, root=hub)
    if action == "forget":
        return brand_view.forget(name, term, root=hub)
    # A built-in word is switched off for this project only: passing no project would switch it off everywhere.
    return brand_list.set_default_off(term, action == "switch-off", project=name, root=hub)


def _record(args, hub, target) -> int:
    """Run a changing action on each word; a word the store refuses (control characters) stops the run with exit 2."""
    action = args.brands_command
    name = layer_name(target)
    results: list[dict] = []
    for term in args.terms:
        try:
            changed = _apply(action, name, term, hub)
        except ValueError as exc:
            _common.err(t("brands.error.bad_term", reason=str(exc)))
            return _common.USAGE
        results.append({"term": term.strip(), "changed": changed})
        if args.json:
            continue
        # An unchanged file means the word was already in the wanted state; say so rather than claim a change.
        key = f"brands.{_key(action)}_done" if changed else "brands.unchanged"
        print(t(key, project=name, term=term.strip()))
    if args.json:
        _common.print_json({"schema": CHANGE_SCHEMA, "project": name, "action": action, "results": results})
    return _common.OK


def _list(args, hub, target) -> int:
    """Print the layers of the brand list (read only); the project's own config terms are one of them."""
    from hub.spans import brand_view  # noqa: PLC0415

    try:
        config = project_config.load(target.root, target.name, fallback=target.hub_config)
    except project_config.ConfigError as exc:
        _common.err(t("brands.config.invalid", reason="; ".join(exc.problems)))
        return _common.FAILED
    doc = brand_view.view(config.name, tuple(config.dnt_terms), root=hub)
    if args.json:
        _common.print_json(doc)
        return _common.OK
    print(t("brands.list.head", project=config.name, count=len(doc["effective"])))
    for key, field in (("brands.list.accepted", "accepted"), ("brands.list.project", "project_terms"),
                       ("brands.list.tool_wide", "tool_wide")):
        if doc[field]:
            print(t(key, terms=", ".join(doc[field])))
    off = [row["term"] for row in doc["shipped"] if row["off"]]
    if off:
        print(t("brands.list.off", terms=", ".join(off)))
    print(t("brands.list.shipped", count=len(doc["shipped"]) - len(off)))
    return _common.OK


def run(args) -> int:
    """Dispatch the action; exit codes in the module doc."""
    hub = _common.hub_root(args)
    try:
        target = _common.resolve_project(args.project, hub)
    except (LookupError, registry.RegistryError) as exc:
        _common.err(str(exc))
        return _common.USAGE
    if args.brands_command == "list":
        return _list(args, hub, target)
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
