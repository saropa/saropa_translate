"""Hub CLI dispatcher (WS07 task 2; hub plan 6.8), run through ``scripts/translate.py``.

Subcommands are modules of this package, found at run time: every module
whose name does not start with ``_`` and that defines ``NAME``, ``HELP``
(a catalog key), ``configure(parser)`` and ``run(args) -> int`` becomes a
subcommand. Other workstreams add their own module here (``run.py`` WS10,
``set.py`` and ``check.py`` WS09, ``report.py`` WS08, ``setup.py`` WS22) and never edit this
file (WS07 plan, "Subcommand rule").

No subcommand here means read-only status. (Owner ruling R3: the
``translate.py`` entry point itself opens its menu when given no command;
``translate.py status`` reaches this status.) An unknown
subcommand exits 2 (argparse). Every user-facing string goes through
``hub.l10n.t`` (WS21); the UI language comes from ``--ui-locale``, then the
``ui_locale`` setting (C15), then the environment and the OS.
"""
from __future__ import annotations

import argparse
import importlib
import pkgutil
import sys
from collections.abc import Sequence
from types import ModuleType

from hub import envelope, l10n
from hub.l10n import t

# The subcommand used when hub.cli.main gets none (read-only status). Not
# reachable from translate.py, which opens its menu instead (owner ruling R3).
DEFAULT_COMMAND = "status"
# Attributes a module needs to be a subcommand; one place, so the test and
# the dispatcher agree.
REQUIRED = ("NAME", "HELP", "configure", "run")
# The program name argparse prints in usage lines. The hub commands are rows of
# scripts/translate.py (the former scripts/saropa_translate.py entry point was
# folded into it), so usage reads "translate.py audit ...".
PROG = "translate.py"


def discover() -> dict[str, ModuleType]:
    """Subcommand modules by command name, sorted by name.

    A module without the required attributes is a helper and is skipped. Two
    modules claiming one name is a programming error and raises.
    """
    found: dict[str, ModuleType] = {}
    for info in sorted(pkgutil.iter_modules(__path__), key=lambda i: i.name):
        # Private modules (_common) are helpers, never subcommands.
        if info.name.startswith("_"):
            continue
        module = importlib.import_module(f"{__name__}.{info.name}")
        if not all(hasattr(module, attr) for attr in REQUIRED):
            continue
        if module.NAME in found:
            raise RuntimeError(f"subcommand {module.NAME!r} is defined twice")
        found[module.NAME] = module
    return found


def _arg_help(key: str) -> str:
    """Catalog text for an argparse ``help=``, with ``%`` doubled.

    Fix: argparse expands ``help`` with ``%``-formatting, and Python 3.14
    validates it in ``add_argument``. The ``cli.opt.settings_dir`` text names
    ``%LOCALAPPDATA%``, so on 3.14 every hub command raised "badly formed help
    string" before parsing (3.13, where the tests first ran, checks only when
    help is printed). Escaping here keeps the catalog text plain for
    translators instead of putting an argparse escape into every locale.
    """
    return t(key).replace("%", "%%")


def build_parser(commands: dict[str, ModuleType]) -> argparse.ArgumentParser:
    """The argument parser with one subparser per discovered command."""
    parser = argparse.ArgumentParser(prog=PROG, description=t("cli.description"))
    parser.add_argument("--settings-dir", metavar="DIR", help=_arg_help("cli.opt.settings_dir"))
    parser.add_argument("--ui-locale", metavar="TAG", help=_arg_help("cli.opt.ui_locale"))
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")
    for name, module in commands.items():
        # help= is %-expanded by argparse (escaped); description= is printed as is.
        child = sub.add_parser(name, help=_arg_help(module.HELP), description=t(module.HELP))
        module.configure(child)
        # Every leaf command accepts --json (coverage doc gap 4), unless its stdout is a protocol stream.
        if name not in JSON_EXEMPT:
            ensure_json(child, [name])
    return parser


# Commands that do NOT take --json, with the reason. Their stdout is a protocol stream a client reads line by
# line, so a trailing envelope would corrupt it. The guard test (test_cli_json) reads this table.
JSON_EXEMPT: dict[str, str] = {
    "lookup": "stdout is the JSON-lines request/reply stream of the editor hover (docs/contracts/lookup.md)",
    "mcp": "stdout is the MCP JSON-RPC stdio stream of the agent client",
}


def leaves(parser: argparse.ArgumentParser, path: list[str]):
    """Yield ``(path, leaf parser)`` for every parser with no subcommands below it."""
    subs = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]  # noqa: SLF001 - argparse has no public walk
    if not subs:
        yield path, parser
        return
    for action in subs:
        for sub_name, child in action.choices.items():
            yield from leaves(child, [*path, sub_name])


def ensure_json(parser: argparse.ArgumentParser, path: list[str]) -> None:
    """Give every leaf under *parser* a ``--json`` switch, with the cheapest honest behavior.

    A leaf that already has ``--json`` keeps its own output shape (extension code parses it). A leaf with a
    ``--format`` that offers ``json`` gets ``--json`` as the same thing. Any other leaf gets ``--json`` that
    runs it under ``envelope.run_json`` (human text to stderr, one envelope on stdout).
    """
    for leaf_path, leaf in leaves(parser, path):
        flags = {o for a in leaf._actions for o in a.option_strings}  # noqa: SLF001
        if "--json" in flags:
            continue
        fmt = next((a for a in leaf._actions if "--format" in a.option_strings), None)  # noqa: SLF001
        if fmt is not None and fmt.choices and "json" in fmt.choices:
            # The command already prints JSON for --format json; --json is the same switch under the common name.
            leaf.add_argument("--json", dest="json_alias", action="store_true", help=_arg_help("envelope.opt.json"))
            leaf.set_defaults(_format_dest=fmt.dest)
        else:
            leaf.add_argument("--json", dest="envelope_json", action="store_true", help=_arg_help("envelope.opt.json"))
        leaf.set_defaults(_command_path=" ".join(leaf_path))


def _ui_locale(argv: Sequence[str]) -> str | None:
    """``--ui-locale`` from the raw arguments, read before help texts are built."""
    for i, arg in enumerate(argv):
        # Both spellings argparse accepts.
        if arg == "--ui-locale" and i + 1 < len(argv):
            return argv[i + 1]
        if arg.startswith("--ui-locale="):
            return arg.split("=", 1)[1]
    return None


def _settings_dir(argv: Sequence[str]) -> str | None:
    """``--settings-dir`` from the raw arguments (needed to read ``ui_locale`` first)."""
    for i, arg in enumerate(argv):
        if arg == "--settings-dir" and i + 1 < len(argv):
            return argv[i + 1]
        if arg.startswith("--settings-dir="):
            return arg.split("=", 1)[1]
    return None


def _configure_locale(argv: Sequence[str]) -> None:
    """Set the UI language before any message is built (WS21: settings first, then OS)."""
    from hub import (
        settings,  # noqa: PLC0415 - imported late so a broken settings file cannot stop help
    )

    stored = None
    try:
        stored = settings.view(_settings_dir(argv)).get("ui_locale")
    except Exception:  # noqa: BLE001 - a damaged settings file must not stop the CLI; status reports it
        stored = None
    l10n.configure(locale=_ui_locale(argv), settings_locale=stored)


def main(argv: Sequence[str] | None = None) -> int:
    """Parse *argv* (default ``sys.argv[1:]``), run the command, return its exit code."""
    args_list = list(sys.argv[1:] if argv is None else argv)
    _configure_locale(args_list)
    commands = discover()
    parser = build_parser(commands)
    # A rejected command line with --json still gets its one document (argparse's own message is its "why").
    args, usage_code = envelope.parse_args(parser, args_list, lambda argv: next((a for a in argv if a in commands), ""))
    if usage_code is not None:
        return usage_code
    name = args.command or DEFAULT_COMMAND
    module = commands[name]
    # No subcommand: the status subparser never ran, so give it its defaults.
    if args.command is None:
        defaults = build_parser(commands).parse_args([*_globals(args_list), DEFAULT_COMMAND])
        args = defaults
    fill_hub_root(module, args)
    # --json on a command with a --format: the same as --format json.
    if getattr(args, "json_alias", False):
        setattr(args, args._format_dest, "json")  # noqa: SLF001 - set by ensure_json on this leaf
    # --json on a command without its own JSON: human text to stderr, one envelope on stdout.
    if getattr(args, "envelope_json", False):
        return envelope.run_json(getattr(args, "_command_path", name), lambda: int(module.run(args) or 0))
    return int(module.run(args) or 0)


# Option dests that name the hub root under another name. A subcommand with
# one of these must declare HUB_ROOT_DEST so the global --settings-dir reaches
# it (test_cli_dispatch walks every subparser and enforces this).
# The guard matches by dest name only, so a hub-root option must use one of
# these names (or this set must grow with it).
ROOT_STYLE_DESTS = frozenset({"root", "hub", "hub_root", "hub_dir", "hub_folder", "home",
                              "settings_root"})


def fill_hub_root(module: ModuleType, args: argparse.Namespace) -> None:
    """Give a subcommand's own hub-root option the global ``--settings-dir`` when it was not set.

    Fix: ``setup`` reads its own ``--root``, so ``--settings-dir`` was parsed
    and ignored and setup used the default per-user hub folder. A module that
    sets ``HUB_ROOT_DEST`` (the dest of its root option) gets
    ``--settings-dir`` copied there; an explicit value of its own wins.
    Done here, once, rather than in each module, so a new subcommand cannot
    forget it.
    """
    dest = getattr(module, "HUB_ROOT_DEST", None)
    settings_dir = getattr(args, "settings_dir", None)
    # Only fill a missing value; never override what the user typed.
    if dest and settings_dir and getattr(args, dest, None) is None:
        from pathlib import Path  # noqa: PLC0415 - only needed on this path

        setattr(args, dest, Path(settings_dir))


def _globals(argv: Sequence[str]) -> list[str]:
    """The global options of *argv*, to re-parse them in front of the default command."""
    out: list[str] = []
    for value, flag in ((_settings_dir(argv), "--settings-dir"), (_ui_locale(argv), "--ui-locale")):
        # Only options the user gave are repeated.
        if value is not None:
            out += [flag, value]
    return out
