"""Where the per-machine hub files live (hub plan section 11, "Per machine").

Resolution order for the root, the same as ``hub/models/model_settings.py``
so the model choice and the other settings share one folder: an explicit
path, then ``SAROPA_TRANSLATE_SETTINGS_DIR``, then
``%LOCALAPPDATA%\\saropa-translate``, then ``~/.saropa-translate``.

Layout under the root (nothing is created here):

``registry.yaml`` or ``registry.json``
    Project registry (plan 9.3), read only by WS07.
``settings/shared.json``
    Shared settings (contract C15 ``shared`` block).
``settings/projects/<name>.json``
    Hub-side overrides of one project's settings (C15 ``projects[].settings``).
``settings/history.jsonl``
    One record per applied change (who, when, old, new, reason).
``audits/``
    Audit JSON files (contract C5) written by ``audit`` and ``scan``.
``models/``
    Model choice and learned license evidence (WS17, ``model_settings``).
"""
from __future__ import annotations

import os
from pathlib import Path

# Environment override, shared with model_settings.SETTINGS_ENV (one literal
# would be better, but hub/models is imported flat and lazily; a test pins
# the two to the same value).
SETTINGS_ENV = "SAROPA_TRANSLATE_SETTINGS_DIR"
APP_FOLDER = "saropa-translate"
SETTINGS_FOLDER = "settings"
SHARED_FILE = "shared.json"
PROJECTS_FOLDER = "projects"
HISTORY_FILE = "history.jsonl"
AUDITS_FOLDER = "audits"
# Settings detected by "projects add --hub-config", kept out of the project.
CONFIGS_FOLDER = "project_configs"
# Registry names in lookup order: the plan names registry.yaml; JSON content
# is read from either name until a YAML reader is approved (WS07 task 1).
REGISTRY_FILES = ("registry.yaml", "registry.json")


def hub_root(explicit: str | os.PathLike | None = None) -> Path:
    """The per-machine root folder (not created here)."""
    # A path given on the command line overrides every default.
    if explicit:
        return Path(explicit)
    env = os.environ.get(SETTINGS_ENV, "").strip()
    # The environment override is how tests and other tools redirect storage.
    if env:
        return Path(env)
    local = os.environ.get("LOCALAPPDATA", "").strip()
    # Windows per-user application data, as plan section 11 specifies.
    if local:
        return Path(local) / APP_FOLDER
    return Path.home() / f".{APP_FOLDER}"


def settings_folder(root: Path) -> Path:
    """``<root>/settings``."""
    return root / SETTINGS_FOLDER


def shared_file(root: Path) -> Path:
    """``<root>/settings/shared.json``."""
    return settings_folder(root) / SHARED_FILE


def project_file(root: Path, name: str) -> Path:
    """``<root>/settings/projects/<name>.json``; *name* must already be validated."""
    return settings_folder(root) / PROJECTS_FOLDER / f"{name}.json"


def history_file(root: Path) -> Path:
    """``<root>/settings/history.jsonl``."""
    return settings_folder(root) / HISTORY_FILE


def hub_config_file(root: Path, name: str) -> Path:
    """``<root>/project_configs/<name>.json``; *name* must already be validated."""
    return root / CONFIGS_FOLDER / f"{name}.json"


def audits_folder(root: Path) -> Path:
    """``<root>/audits``."""
    return root / AUDITS_FOLDER


def registry_file(root: Path) -> Path | None:
    """The first registry file that exists, or None."""
    for name in REGISTRY_FILES:
        path = root / name
        # The first existing name wins, so a stray second file is ignored, not merged.
        if path.is_file():
            return path
    return None
