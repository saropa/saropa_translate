"""The ``gates`` block of a project's settings, read for the gates (shared by every gate)."""
from __future__ import annotations

import fnmatch
from pathlib import Path

from hub import project_config
from hub.settings import paths

# Folders that hold copies or build output, never the project's own sources: a stale copy there is not a
# disagreement and would only produce noise.
SKIP_PARTS = frozenset({"__pycache__", ".dart_tool", ".git", "node_modules"})


def block(root: Path, name: str, hub: Path | None = None) -> dict[str, tuple[str, ...]]:
    """The project's own lists for gate *name* (``literals`` or ``cdn_urls``), ``{}`` for the defaults.

    A project without settings, or with settings that do not validate, gets the defaults: the gates must still
    run on a project that is not set up for translation (the config problem is the settings screen's to report).
    *hub* is the tool's data folder (default: this PC's), where a project's settings copy may be kept.
    """
    # Imported on use: the command layer imports the gates, so a top-level import would be a cycle.
    from hub.cli._common import held_settings  # noqa: PLC0415
    try:
        # The default name is fixed: the gates never use it, and a folder name with a space would fail validation.
        # Fix: the tool's own copy was not passed, so a project not yet saved into its folder was checked with the
        # default globs instead of its own lists.
        held = held_settings(root, hub if hub else paths.hub_root())
        config = project_config.load(root, "project", fallback=held)
    except (project_config.ConfigError, OSError):
        return {}
    return dict(config.gates.get(name, {}))


def glob_files(root: Path, patterns: tuple[str, ...]) -> list[Path]:
    """Files under *root* matching any of the globs, sorted, without the skipped folders."""
    found: set[Path] = set()
    for pattern in patterns:
        for path in root.glob(pattern):
            # A glob may also match a folder (``lib/**``).
            if path.is_file() and not SKIP_PARTS.intersection(path.relative_to(root).parts):
                found.add(path)
    return sorted(found)


def excluded(rel: str, tokens: tuple[str, ...]) -> bool:
    """True when the project-relative posix path *rel* matches an exclusion.

    An entry with a glob character is matched as a glob on the path; any other entry is a token that excludes
    every path containing it (how the contacts guard wrote its list, e.g. ``/debug/`` or ``lib/data/``).
    """
    # A leading slash lets a token such as "/debug/" match a folder at the project root too.
    path = "/" + rel
    for token in tokens:
        if any(c in token for c in "*?["):
            if fnmatch.fnmatchcase(rel, token):
                return True
        elif token in path:
            return True
    return False
