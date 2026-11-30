"""``settings show|set|history``: the C15 settings library from the command line (WS07 task 9).

``show`` prints the ``settings.v1`` view as JSON. ``set <scope> <path>
<value> [--reason text]`` sends one change request; *value* is JSON
(``'["fr","de"]'``, ``null``, ``'"23:30"'``), and text that is not JSON is
taken as a plain string. ``history`` prints the change records. A project
that is not editable gets a change set printed instead of a write.
"""
from __future__ import annotations

import json

from hub import settings as _settings
from hub.l10n import t

from . import _common

NAME = "settings"
HELP = "cli.settings.help"
# The history "who" for changes made here (a role, never a user name).
ACTOR = "cli"


def configure(parser) -> None:
    """The three actions."""
    actions = parser.add_subparsers(dest="action", metavar="ACTION", required=True)
    show = actions.add_parser("show", help=t("cli.settings.show.help"))
    change = actions.add_parser("set", help=t("cli.settings.set.help"))
    change.add_argument("scope", help=t("cli.settings.opt.scope"))
    change.add_argument("path", help=t("cli.settings.opt.path"))
    change.add_argument("value", help=t("cli.settings.opt.value"))
    change.add_argument("--reason", default="", help=t("cli.settings.opt.reason"))
    history = actions.add_parser("history", help=t("cli.settings.history.help"))
    # Both already print JSON. The screens pass --json to every read (docs/contracts/settings.v1.md),
    # so it is accepted here and changes nothing.
    for reader in (show, history):
        reader.add_argument("--json", action="store_true", help=t("cli.settings.opt.json"))


def _value(text: str) -> object:
    """JSON when it parses, else the text itself (so ``fr`` works without quotes)."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def run(args) -> int:
    """Run one action; 0 applied or unchanged, 1 invalid, refused or change set, 1 on a damaged file."""
    root = _common.hub_root(args)
    try:
        if args.action == "show":
            _common.print_json(_settings.view(root))
            return _common.OK
        if args.action == "history":
            _common.print_json(_settings.history(root))
            return _common.OK
        result = _settings.apply_change({"scope": args.scope, "path": args.path, "value": _value(args.value),
                                         "reason": args.reason}, root, actor=ACTOR)
    except _settings.SettingsError as exc:
        _common.err(t("cli.settings.damaged", detail=str(exc)))
        return _common.FAILED
    if result.status in (_settings.APPLIED, _settings.UNCHANGED):
        print(t(f"cli.settings.{result.status}", path=result.path))
        return _common.OK
    if result.status == _settings.CHANGE_SET:
        print(t("cli.settings.change_set", path=result.path))
        _common.print_json(result.change_set)
        return _common.FAILED
    for problem in result.problems:
        _common.err(problem)
    return _common.FAILED
