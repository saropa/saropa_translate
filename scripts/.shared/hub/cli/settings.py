"""``settings show|set|history``: the C15 settings library from the command line (WS07 task 9).

``show`` prints the ``settings.v1`` view as JSON. ``set <scope> <path>
<value> [--reason text]`` sends one change request; *value* is JSON
(``'["fr","de"]'``, ``null``, ``'"23:30"'``), and text that is not JSON is
taken as a plain string. ``history`` prints the change records. A project
that is not editable gets a change set printed instead of a write.

``set`` changes only what the settings catalog allows (plan
``settings_ui.md`` step 3, ``hub.settings.allowlist``): read-only settings
and unknown paths are refused before anything is read. A change that widens
what the tool may do (a catalog row with a confirm sentence) needs the
person's yes: the screen's confirm click (owner ruling O1), ``--yes``, or
``yes`` typed at a console. An agent session never confirms one, the same
rule as a project approval.

``pause-preset sooner|recommended|later`` (UI plan 9.7) writes the nine
"Pause when the PC is busy" thresholds of one preset word in one change
(``daemon.admission.preset``); the daily cap and the battery rule saved
beside them are kept. ``show`` reports the word in force as ``pause_preset``.
"""
from __future__ import annotations

import json
import os
import sys

from daemon import admission
from hub import settings as _settings
from hub.l10n import t
from hub.settings import allowlist, lock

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
    # The typed yes for a change that widens what the tool may do (plan step 3); refused in agent sessions.
    change.add_argument("--yes", action="store_true", help=t("cli.settings.opt.yes"))
    history = actions.add_parser("history", help=t("cli.settings.history.help"))
    # UI plan 9.7: the one-word busy preset; the word list is the daemon's own, so the two cannot drift.
    preset = actions.add_parser("pause-preset", help=t("cli.settings.pause_preset.help"))
    preset.add_argument("name", choices=admission.PRESETS, help=t("cli.settings.opt.pause_preset"))
    preset.add_argument("--reason", default="", help=t("cli.settings.opt.reason"))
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


def _confirmed(args, verdict: allowlist.Verdict, clicked: bool) -> bool:
    """True when the person confirmed a widening change: the click, --yes, or a typed yes; never an agent."""
    # Imported on use, as the other confirming commands do: only a widening change needs the gate module.
    from hub.engines.gate import agent_variables  # noqa: PLC0415

    sentence = allowlist.confirm_text(verdict.confirm)
    # An agent session never widens what the tool may do, whatever flags it passes (as for approvals).
    found = agent_variables(os.environ)
    if found:
        _common.err(t("cli.settings.allow.agent", path=args.path, names=", ".join(found)))
        return False
    if clicked or args.yes:
        return True
    # Without --yes only a person at a console can confirm; a pipe never does.
    if not sys.stdin.isatty():
        _common.err(t("cli.settings.allow.needs_yes", path=args.path, confirm=sentence))
        return False
    try:
        answer = input(t("cli.settings.allow.prompt", path=args.path, confirm=sentence))
    except (EOFError, KeyboardInterrupt):
        answer = ""
    # Anything but "yes" leaves the setting as it was, and says so.
    if answer.strip().lower() != "yes":
        _common.err(t("cli.settings.allow.canceled", path=args.path))
        return False
    return True


# The parent path the busy thresholds sit under (catalog rows B19-B29).
PAUSE_PATH = "shared.daemon.auto_pause"


def _pause_request(root, args) -> dict:
    """The change request of ``pause-preset``: the saved thresholds with the preset's nine laid over them.

    Written as one object at the parent path, so the nine never stand half
    changed; keys the preset does not name (the daily cap, the battery rule)
    keep their saved values, because a parent write replaces the whole object.
    """
    daemon = _settings.stored_section(root, "daemon")
    saved = daemon.get("auto_pause") if isinstance(daemon, dict) else None
    # A missing or damaged block has nothing to keep.
    saved = saved if isinstance(saved, dict) else {}
    return {"scope": "shared", "path": PAUSE_PATH, "value": {**saved, **admission.preset(args.name)},
            "reason": args.reason}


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
        # Read (and so used up) first: the click signal must never outlive this one command.
        clicked = _common.click_confirmed()
        if args.action == "pause-preset":
            # The preset lays its nine values over the saved block: read and write under one lock.
            with lock.writing(root):
                request = _pause_request(root, args)
                # The same catalog gate as set: every row under the parent must be changeable.
                verdict = allowlist.check(request["scope"], request["path"], request["value"])
                for problem in verdict.problems:
                    _common.err(problem)
                if verdict.problems:
                    return _common.FAILED
                result = _settings.apply_change(request, root, actor=ACTOR)
            return _outcome(result)
        value = _value(args.value)
        # Plan step 3: only what the catalog allows; refused before any file is read or written.
        verdict = allowlist.check(args.scope, args.path, value)
        for problem in verdict.problems:
            _common.err(problem)
        if verdict.problems:
            return _common.FAILED
        if verdict.confirm and not _confirmed(args, verdict, clicked):
            return _common.FAILED
        result = _settings.apply_change({"scope": args.scope, "path": args.path, "value": value,
                                         "reason": args.reason}, root, actor=ACTOR)
    except _settings.SettingsError as exc:
        _common.err(t("cli.settings.damaged", detail=str(exc)))
        return _common.FAILED
    except lock.HubBusy as exc:
        # Another change held the lock for the whole wait; nothing was written.
        _common.err(str(exc))
        return _common.FAILED
    return _outcome(result)


def _outcome(result) -> int:
    """Print one change result the way ``set`` always has; 0 applied or unchanged, else 1."""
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
