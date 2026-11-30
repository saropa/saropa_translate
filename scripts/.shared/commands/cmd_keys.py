#!/usr/bin/env python3
"""Command ``keys``: API keys for engines that need them (WS20, owner requirement R26).

Usage:
    py -3 scripts/translate.py keys list                     # each stored engine: present
    py -3 scripts/translate.py keys list --json              # engines with a key or needing one
    py -3 scripts/translate.py keys set deepl                # type the key at a hidden prompt, twice
    py -3 scripts/translate.py keys set deepl --stdin        # the extension's confirm button only
    py -3 scripts/translate.py keys delete deepl
    py -3 scripts/translate.py keys list --file D:\\path\\keys.dpapi   # another store file

Formerly ``scripts/keys.py``; moved here when ``scripts/`` was reduced to the
``translate.py`` and ``build.py`` entry points. ``translate.py`` runs this
file as ``__main__`` with the arguments after ``keys`` unchanged, so the
flags, messages and exit codes are the same as the old entry script.

A key is never accepted on the command line: the shell history and the
process list would keep it (proposal P2). Any extra argument is refused
with a message that does not repeat it. ``set --stdin`` reads the key from
stdin instead of the prompt, and only when the run carries the extension's
confirm-click signal (owner ruling O1), so a pipe or an agent cannot use it.
The store is the per-machine file
of ``hub.keystore`` (Windows DPAPI); nothing here prints a key.
"""
from __future__ import annotations

import getpass
import json
import sys
from pathlib import Path
from typing import Callable, TextIO

# Library code lives in scripts/.shared (Saropa convention); the folder goes on sys.path.
# This file is scripts/.shared/commands/cmd_keys.py, so .shared is parents[1]
# (the old scripts/keys.py used parent / ".shared"). Guarded so a test that
# loads this file as a module does not stack duplicate path entries.
_SHARED = Path(__file__).resolve().parents[1]
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))
from hub.cli import _common  # noqa: E402
from hub.keystore import shapes  # noqa: E402
from hub.keystore.redaction import install_excepthook, redact  # noqa: E402
from hub.keystore.store import KeyStore, KeyStoreError, check_engine_id, default_path  # noqa: E402
from hub.l10n import t  # noqa: E402
from hub.models import model_registry  # noqa: E402

# Exit codes: success, a store failure, a refused or malformed command line.
OK, FAILED, USAGE = 0, 1, 2
COMMANDS = ("list", "set", "delete")
# More than the store accepts (4096): an oversized input is read enough to be refused, never whole.
STDIN_LIMIT = 8192


def _split(argv: list[str]) -> tuple[list[str], str | None, bool, bool, bool, bool]:
    """Split *argv* into positionals, the ``--file`` path, help, unknown-option, ``--json`` and ``--stdin`` flags.

    Hand-parsed rather than argparse: argparse repeats an unrecognized
    argument in its error message, and that argument may be a key.
    """
    positionals: list[str] = []
    file_path: str | None = None
    help_flag = unknown = json_flag = stdin_flag = False
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("-h", "--help"):
            help_flag = True
        # Matched exactly: "--json=..." stays unknown, so no value can ride along with it.
        elif arg == "--json":
            json_flag = True
        # Matched exactly too: "--stdin=<key>" must stay refused.
        elif arg == "--stdin":
            stdin_flag = True
        elif arg == "--file" and i + 1 < len(argv):
            file_path = argv[i + 1]
            i += 1
        elif arg.startswith("--file="):
            file_path = arg[len("--file="):]
        elif arg.startswith("-"):
            # Any other option (--key, --value, -k) is refused without being echoed.
            unknown = True
        else:
            positionals.append(arg)
        i += 1
    return positionals, file_path, help_flag, unknown, json_flag, stdin_flag


def _read_key(engine: str, prompt: Callable[[str], str]) -> str | None:
    """Ask for the key twice at a hidden prompt; None when empty or the two entries differ."""
    first = prompt(t("keys.prompt", engine=engine))
    # An empty entry is a cancel, not a key.
    if not first:
        print(t("keys.empty"), file=sys.stderr)
        return None
    second = prompt(t("keys.prompt_again"))
    if first != second:
        print(t("keys.mismatch"), file=sys.stderr)
        return None
    return first


def _read_stdin_key(stream: TextIO) -> str | None:
    """The key sent on stdin by the confirm click; None (and a message) when nothing came."""
    # Only the line end a sender may add is cut; anything else is left for the store to refuse.
    value = stream.read(STDIN_LIMIT).rstrip("\r\n")
    if not value:
        print(t("keys.empty"), file=sys.stderr)
        return None
    return value


def main(argv: list[str] | None = None, *, store: KeyStore | None = None,
         prompt: Callable[[str], str] = getpass.getpass, out: TextIO | None = None,
         stdin: TextIO | None = None) -> int:
    """Run one command; *store*, *prompt*, *out* and *stdin* are injectable for tests."""
    out = out or sys.stdout
    argv = list(sys.argv[1:] if argv is None else argv)
    positionals, file_path, help_flag, unknown, json_flag, stdin_flag = _split(argv)
    if help_flag:
        print(t("keys.usage"), file=out)
        return OK
    # Nothing to run: show usage on stderr so a script sees the failure.
    if not positionals:
        print(t("keys.usage"), file=sys.stderr)
        return USAGE
    command, rest = positionals[0], positionals[1:]
    # An unknown option, or anything after the engine name, may be a key: refuse, do not echo.
    # --json belongs to list only; with set or delete it is refused before any prompt.
    # --stdin likewise belongs to set only.
    if unknown or (json_flag and command != "list") or (stdin_flag and command != "set") or (command == "list" and rest) or (command in ("set", "delete") and len(rest) > 1):
        print(t("keys.refused_argument"), file=sys.stderr)
        return USAGE
    # The command word itself is not echoed either: a key may have been typed in its place.
    if command not in COMMANDS:
        print(t("keys.unknown_command"), file=sys.stderr)
        return USAGE
    try:
        if store is None:
            store = KeyStore(Path(file_path) if file_path else default_path())
        if command == "list":
            return _list_json(store, out) if json_flag else _list(store, out)
        if not rest:
            print(t("keys.missing_engine"), file=sys.stderr)
            return USAGE
        engine = rest[0]
        # A key typed where the engine name goes must not be echoed or stored as a name.
        if shapes.looks_like_key(engine):
            print(t("keys.looks_like_key"), file=sys.stderr)
            return USAGE
        check_engine_id(engine)
        if command == "set":
            if not stdin_flag:
                return _set(store, engine, lambda: _read_key(engine, prompt), out)
            # Without the click, stdin is just a pipe: refused before a single byte is read.
            if not _common.click_confirmed():
                print(t("keys.stdin_needs_click"), file=sys.stderr)
                return FAILED
            return _set(store, engine, lambda: _read_stdin_key(stdin or sys.stdin), out)
        return _delete(store, engine, out)
    except KeyStoreError as exc:
        # Store errors never hold a value; redact anyway as the last line of defense.
        print(redact(t("keys.failed", reason=str(exc))), file=sys.stderr)
        return FAILED


def _list(store: KeyStore, out: TextIO) -> int:
    """Print each stored engine with its status; never a value."""
    engines = store.engines()
    if not engines:
        print(t("keys.list_none"), file=out)
    for engine in engines:
        print(t("keys.list_row", engine=engine, status=t("keys.status.present")), file=out)
    return OK


def _keyed_engines() -> set[str]:
    """Key store ids of the engines the model table says need a key."""
    # key_engine names the store id when it differs from the engine (as models_cli does).
    return {m.get("key_engine") or m.get("engine") for m in model_registry.load_registry() if m.get("needs_key")}


def _list_json(store: KeyStore, out: TextIO) -> int:
    """The key list of docs/contracts/keys-list.md: engine names and flags only, never a value."""
    stored = set(store.engines())
    needed = _keyed_engines()
    # Both sets: an engine that needs a key and has none must show, and so must a key nothing needs.
    rows = [{"engine": e, "stored": e in stored, "needs_key": e in needed} for e in sorted(stored | needed)]
    out.write(json.dumps(rows, indent=2) + "\n")  # l10n-ignore: machine output (JSON)
    return OK


def _set(store: KeyStore, engine: str, read: Callable[[], str | None], out: TextIO) -> int:
    """Get the key from *read* (hidden prompt or stdin) and store it."""
    # "Replaced" only when the store file already held a key: status() also says present for a key
    # supplied by the environment variable, and saving one then replaces nothing. A missing file is
    # not read, so no protector is needed for a first save.
    existed = store.path.exists() and engine in store.engines()
    value = read()
    if value is None:
        return FAILED
    store.set(engine, value)
    print(t("keys.replaced" if existed else "keys.saved", engine=engine), file=out)
    return OK


def _delete(store: KeyStore, engine: str, out: TextIO) -> int:
    """Delete one engine's key; a missing key is reported, not an error."""
    removed = store.delete(engine)
    print(t("keys.deleted" if removed else "keys.not_found", engine=engine), file=out)
    return OK


if __name__ == "__main__":
    # Uncaught errors are printed redacted, so a crash cannot print a key.
    install_excepthook()
    raise SystemExit(main())
