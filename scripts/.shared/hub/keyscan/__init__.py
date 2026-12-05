"""Two-way key scan per project (workstream WS23, contract C17, owner ruling R31).

* ``model``: C17 result types and ``SCANNER_VERSION``.
* ``scan``: the driver (``scan_project``) over C4 catalogs.
* one module per source format: ``dart`` (ARB), ``ts_l10n`` (VS Code
  ``en.json``), ``nls`` (``package.nls``), ``ts_bundle`` (``vscode.l10n``
  bundles and TS registries), ``web`` (web JSON), ``html_hash`` (saropa.com
  hash-keyed TM); shared helpers in ``_scanner`` and ``_lex``.
* ``remove``: the explicit remove-unused action with its preview.

Read-only except through ``remove.apply_removal``, which writes only via an
injected C6 writer.
"""
from __future__ import annotations

from .model import (
    C17_KEY,
    KINDS,
    MISSING,
    POSSIBLY_USED,
    SCANNER_VERSION,
    UNDETERMINED,
    UNUSED,
    KeyScanError,
    KeyScanResult,
    # Settings whose resources cannot be told apart safely; its own cause on a screen.
    ResourceClash,
    # Its own error so a screen can say what clears a resource the settings do not name.
    UnknownResource,
)
from .remove import (
    TARGET_APPROVED,
    TARGET_OTHER,
    TARGET_THIS_REPO,
    AppliedRemoval,
    ChangeSet,
    RemovalPreview,
    RefusedValue,
    RemovalRefused,
    apply_removal,
    c6_writer,
    file_selections,
    plan_removal,
    preview_removal,
)
from .scan import SCANNERS, matching_resources, resource_cfgs, scan_config, scan_project

__all__ = [
    "C17_KEY",
    "KINDS",
    "MISSING",
    "POSSIBLY_USED",
    "SCANNERS",
    "SCANNER_VERSION",
    "TARGET_APPROVED",
    "TARGET_OTHER",
    "TARGET_THIS_REPO",
    "UNDETERMINED",
    "UNUSED",
    "AppliedRemoval",
    "ChangeSet",
    "KeyScanError",
    "KeyScanResult",
    "RemovalPreview",
    "RefusedValue",
    "RemovalRefused",
    "ResourceClash",
    "UnknownResource",
    "apply_removal",
    "c6_writer",
    "matching_resources",
    "file_selections",
    "plan_removal",
    "preview_removal",
    "resource_cfgs",
    "scan_config",
    "scan_project",
]
