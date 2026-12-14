"""Which files an agent must not edit by hand: the translation catalogs (WS25 task 4).

The Claude Code plugin's PreToolUse hook (``integrations/claude/hooks``)
asks ``check(path)`` before every Edit or Write. A translation file of a
registered project (any configured locale file that is not the US English
source) is refused with a message that names the tool to use instead
(``set_value``, ``start_translation_job``), because a hand edit skips every
check of the write path: the cause of most of the damaged values in the
bug queue (FINDINGS.md section 1, T20). The US English source stays
editable: developers add and change English strings by hand.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Catalog:
    """A translation file the hub manages: project name, path inside it, locale."""

    project: str
    path: str
    locale: str


def _key(path: Path) -> str:
    """A comparable form of *path* (Windows: case and separators do not matter)."""
    return os.path.normcase(os.path.normpath(str(path)))


def catalogs(root: Path) -> dict[str, Catalog]:
    """Every translation file of every registered project, by comparable absolute path.

    A project whose config cannot be read is skipped (the guard must not
    block work on an unrelated file because one project is broken).
    """
    from hub import project_config  # noqa: PLC0415
    from hub.adapters import get as get_adapter  # noqa: PLC0415
    from hub.settings import paths, registry  # noqa: PLC0415
    out: dict[str, Catalog] = {}
    try:
        entries = registry.load(root)
    except registry.RegistryError:
        return out
    for entry in entries:
        try:
            config = project_config.load(entry.path, entry.name, fallback=paths.hub_config_file(root, entry.name))
            for res in config.resources:
                for ref in get_adapter(res.adapter).discover(entry.path, res.cfg):
                    # The US English source is the developers' to edit.
                    if not ref.is_source:
                        out[_key(Path(entry.path).resolve() / ref.path)] = Catalog(entry.name, ref.path, ref.locale)
        except Exception as exc:  # noqa: BLE001 - one unreadable project must not block edits elsewhere
            # Logged with context (was silent): that project's files are then not guarded, which the record explains.
            from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

            crash.note(f"mcp.guard catalog of project {entry.name}", exc)
            continue
    return out


def check(path: str | Path, root: Path) -> Catalog | None:
    """The catalog *path* is, or None when an agent may edit it."""
    return catalogs(root).get(_key(Path(path).resolve()))


def refusal(found: Catalog) -> str:
    """The message the hook shows the agent (catalog text, US English source)."""
    from hub.l10n import t  # noqa: PLC0415
    return t("mcp.guard.refused", path=found.path, project=found.project, locale=found.locale)
