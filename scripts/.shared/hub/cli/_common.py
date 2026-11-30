"""Helpers shared by WS07's subcommands: hub root, project lookup, printing.

Not a subcommand (the leading underscore keeps the dispatcher from loading
it as one).
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

from hub import project_config, settings
from hub.l10n import t
from hub.settings import paths, registry

# Exit codes, one place: 0 done, 1 the command ran and found a failure
# (damage, unreadable file), 2 the command was used wrongly.
OK = 0
FAILED = 1
USAGE = 2


@dataclass(frozen=True)
class Target:
    """A project to work on: its name (C5 identity) and root folder (never printed into C5)."""

    name: str
    root: Path
    registered: bool
    # The hub-side settings copy, read only when the project has no file of its own.
    hub_config: Path | None = None


def hub_root(args) -> Path:
    """The per-machine hub folder for this invocation."""
    return settings.hub_root(getattr(args, "settings_dir", None))


def resolve_project(arg: str, root: Path) -> Target:
    """A registered project name, or else a folder holding ``.saropa-translate/``.

    Raises LookupError with a localized message when neither matches.
    """
    entry = registry.find(registry.load(root), arg)
    # Registered names win, so a folder that happens to share a name is not picked by accident.
    if entry is not None:
        return Target(entry.name, entry.path, True, paths.hub_config_file(root, entry.name))
    folder = Path(arg)
    if (folder / project_config.CONFIG_DIR).is_dir():
        return Target(folder.resolve().name, folder, False)
    raise LookupError(t("cli.error.no_project", project=arg))


def err(message: str) -> None:
    """Print one error line to stderr."""
    print(message, file=sys.stderr)


def print_json(data: object) -> None:
    """JSON to stdout, UTF-8, two-space indent (the form tests snapshot)."""
    sys.stdout.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
