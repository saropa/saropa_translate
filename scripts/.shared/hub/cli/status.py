"""``saropa-translate`` / ``status``: read-only status (owner ruling R3, WS07 task 2).

Lists the registered projects and the last audit file. Writes nothing,
creates no folder and reads no catalog, so it is safe to run any time.
"""
from __future__ import annotations

from hub import audit
from hub.l10n import t
from hub.project_config._io import JsonFileError, read_object
from hub.settings import paths, registry

from . import _common

NAME = "status"
HELP = "cli.status.help"


def configure(parser) -> None:
    """No options: status is always the same read-only view."""


def run(args) -> int:
    """Print the status; returns 0, or 1 when the registry is damaged."""
    root = _common.hub_root(args)
    print(t("cli.status.title"))
    print(t("cli.status.settings_folder", folder=str(root)))
    try:
        projects = registry.load(root)
    except registry.RegistryError as exc:
        # Damage is reported, never shown as "no projects".
        _common.err(t("cli.status.registry_damaged", detail=str(exc)))
        return _common.FAILED
    if not projects:
        print(t("cli.status.no_projects"))
    else:
        print(t("cli.status.projects", count=len(projects)))
        for project in projects:
            state = t("cli.status.active") if project.active else t("cli.status.inactive")
            edit = t("cli.status.editable") if project.migration_approved else t("cli.status.not_editable")
            print(t("cli.status.project_line", name=project.name, state=state, editable=edit))
    latest = audit.latest_audit(paths.audits_folder(root))
    # No audit yet is a normal state with a clear next step.
    if latest is None:
        print(t("cli.status.no_audit"))
        return _common.OK
    try:
        doc = read_object(latest, label=latest.name) or {}
    except JsonFileError as exc:
        _common.err(t("cli.status.audit_damaged", file=latest.name, detail=str(exc)))
        return _common.FAILED
    print(t("cli.status.last_audit", file=latest.name, generated_at=str(doc.get("generated_at", "?")),
            projects=len(doc.get("projects") or [])))
    return _common.OK
