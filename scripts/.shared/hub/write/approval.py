"""The one gate in front of every write into a project's own files (ruling D30, contributor rule 3.1).

A command may write into a project only when all of these hold:

* the project is not read only (``target_paths.is_protected``: saropa_lints
  and any ``SAROPA_TRANSLATE_PROTECTED`` root);
* it was named by its registered name, not by a folder path: a path carries
  no recorded approval, so a command given a path never writes the project
  (the same rule ``levels``, ``redo`` and ``restore`` always had);
* the owner approved changes to it (``migration_approved`` in the registry,
  set only by ``projects approve``).

Writes into the tool's own data folder (the redo journal, the hub's copy of
the settings, "It's fine" records of a read-only project) are not project
writes and do not pass through here.

``repair``, ``restore``, ``redo`` and ``levels`` had their own copies of
this check; they now call :func:`write_refusal`, and so do ``set``,
``import``, ``variants``, ``run``, ``manifest``, ``catalog_check
--init-baseline/--shrink-baseline``, ``findings accept/unaccept`` and
``projects add``, which wrote into any registered project before.
"""
from __future__ import annotations

from pathlib import Path

# Why a write is refused. Callers map these to their own message keys.
NOT_REGISTERED = "not_registered"
PROTECTED_FOLDER = "protected_folder"
NOT_APPROVED = "not_approved"

# The localized line of each reason (hub/l10n/locales/en/write.json).
_TEXT_KEYS = {
    NOT_REGISTERED: "write.approval.not_registered",
    PROTECTED_FOLDER: "write.approval.protected",
    NOT_APPROVED: "write.approval.not_approved",
}


def is_read_only(root: Path) -> bool:
    """True when nothing may ever be written into the project at *root* (``target_paths.is_protected``)."""
    # Imported late: the gate module sits in the i18n folder, imported flat (as hub.health.labels does).
    from hub.engines.gate import _target_paths  # noqa: PLC0415

    return _target_paths().is_protected(Path(root))


def write_refusal(target, hub_root: Path) -> str | None:
    """Why the project *target* may not be written, or None when it may.

    *target* is a ``hub.cli._common.Target`` (``name``, ``root``,
    ``registered``). A read-only folder is named first, whatever the way it
    was named, so the person learns it can never be changed rather than being
    sent to approve it.
    """
    from hub.settings import registry  # noqa: PLC0415 - settings imports the write layer's neighbors

    # A read-only project is never written, approved or not.
    if is_read_only(target.root):
        return PROTECTED_FOLDER
    # A folder given by path has no recorded approval, so it is never written (D30).
    if not target.registered:
        return NOT_REGISTERED
    entry = registry.find(registry.load(hub_root), target.name)
    # Registered but the owner has not allowed changes yet (or the entry vanished since).
    if entry is None or not entry.migration_approved:
        return NOT_APPROVED
    return None


def refusal_text(reason: str, project: str) -> str:
    """The plain line a command prints for *reason* about *project*."""
    from hub.l10n import t  # noqa: PLC0415

    return t(_TEXT_KEYS[reason], project=project)
