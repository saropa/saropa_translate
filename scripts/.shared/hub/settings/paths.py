"""Where the per-machine hub files live (hub plan section 11, "Per machine").

Resolution order for the root, the same as ``hub/models/model_settings.py``
so the model choice and the other settings share one folder: an explicit
path, then ``SAROPA_TRANSLATE_SETTINGS_DIR``, then the derived default of
``default_root`` (never the system drive when another fixed drive exists).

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

import ntpath
import os
import re
from collections.abc import Callable
from pathlib import Path

# Environment override, shared with model_settings.SETTINGS_ENV (one literal
# would be better, but hub/models is imported flat and lazily; a test pins
# the two to the same value).
SETTINGS_ENV = "SAROPA_TRANSLATE_SETTINGS_DIR"
APP_FOLDER = "saropa-translate"
# The checkout (or bundled copy) this file belongs to: scripts/.shared/hub/settings/paths.py is four folders deep.
_TOOL_ROOT = Path(__file__).resolve().parents[4]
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


# Drive that holds Windows; nothing the tool writes may live there while another fixed drive exists.
SYSTEM_DRIVE_DEFAULT = "C:"
# The model-folder variable Ollama reads; its drive is where the owner already keeps the big files.
OLLAMA_MODELS_ENV = "OLLAMA_MODELS"
# Subfolder of the Ollama model folder that holds the data root by default (beside ``saropa-llamacpp``).
DATA_SUBFOLDER = "saropa-translate-data"
# Folder holding short-lived files (lock files, pause flags, handoff files) so no temp file lands on the system drive.
TEMP_FOLDER = "tmp"
# A drive written as "X:"; a UNC path or a relative path has no drive letter the tool can use.
_DRIVE = re.compile(r"^[A-Za-z]:$")


def _drive_of(text: str) -> str | None:
    """The upper-case drive letter with a colon of a Windows path (``F:``), or None for a path without one."""
    drive = ntpath.splitdrive(text.strip())[0]
    # A UNC share or an empty drive cannot hold the root: only "X:" counts.
    return drive.upper() if _DRIVE.fullmatch(drive) else None


def _saved_ollama_models() -> str | None:
    """OLLAMA_MODELS as saved in the Windows registry (user scope, then machine), or None.

    Why: a program inherits its environment when it starts, so a VS Code window or daemon started before the
    folder moved to another drive still holds the old (or no) value; the registry holds what Ollama reads next.
    """
    if os.name != "nt":
        return None
    import winreg  # noqa: PLC0415 - Windows only

    for hive, key in ((winreg.HKEY_CURRENT_USER, "Environment"),
                      (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
        try:
            with winreg.OpenKey(hive, key) as handle:
                value, _kind = winreg.QueryValueEx(handle, OLLAMA_MODELS_ENV)
        except OSError:
            # No such value (or no right to read it) in this scope: try the next one.
            continue
        if isinstance(value, str) and value.strip():
            return value
    return None


def default_root(environ: dict | None = None, *, checkout: str | os.PathLike | None = None,
                 saved_models: Callable[[], str | None] | None = None,
                 drive_exists: Callable[[str], bool] | None = None, windows: bool | None = None) -> Path:
    """The data root when nobody chose one: never the system drive while a better place exists.

    Order (the TypeScript twin is ``defaultRoot`` in extension/src/paths.ts; a shared case table pins both):
    1. ``saropa-translate-data`` inside the configured Ollama model folder (``OLLAMA_MODELS``, process value first,
       then the saved one), next to the folders the tool already keeps there (``saropa-llamacpp``);
    2. ``<drive>\\saropa-translate`` on the checkout's drive;
    3. ``%LOCALAPPDATA%\\saropa-translate`` (then ``~/.saropa-translate``): no usable drive, or not Windows.

    A model folder or checkout on the system drive, on a drive that is not mounted, or on a network share is skipped.
    The user's own choice (``hub_root``'s explicit path or the override variable) wins over all of this. Every
    argument but *environ* is a seam for tests.
    """
    env = os.environ if environ is None else environ
    on_windows = os.name == "nt" if windows is None else windows
    system = (env.get("SystemDrive") or SYSTEM_DRIVE_DEFAULT).strip().upper()
    exists = drive_exists or (lambda d: os.path.isdir(d + "\\"))

    def usable(drive: str | None) -> bool:
        # A letter that is not the system drive and is mounted now (an unplugged F: must not be written to).
        return bool(drive) and drive != system and exists(drive)

    # Drive letters exist only on Windows; elsewhere the old defaults stand.
    if on_windows:
        # The process value first (what Ollama was started with), then what the registry saved since. A caller that
        # passes its own environment reads no registry unless it also passes a reader (tests never touch the real one).
        saved = saved_models if saved_models is not None else (_saved_ollama_models if environ is None else (lambda: None))
        models = (env.get(OLLAMA_MODELS_ENV) or "").strip() or saved() or ""
        # A subfolder of the model folder keeps the tool's data beside the big files the owner already put on that drive.
        if usable(_drive_of(models)):
            return Path(ntpath.join(models.rstrip("\\/"), DATA_SUBFOLDER))
        drive = _drive_of(str(checkout if checkout is not None else _TOOL_ROOT))
        # The checkout's drive: the code and its data stay together.
        if usable(drive):
            return Path(f"{drive}\\{APP_FOLDER}")
    local = env.get("LOCALAPPDATA", "").strip()
    # Last resort (no usable drive, or not Windows): the per-user application data folder.
    if local:
        return Path(local) / APP_FOLDER
    return Path.home() / f".{APP_FOLDER}"


def hub_root(explicit: str | os.PathLike | None = None, environ: dict | None = None) -> Path:
    """The per-machine root folder (not created here): explicit path, override variable, then ``default_root``."""
    # A path given on the command line overrides every default.
    if explicit:
        return Path(explicit)
    env = os.environ if environ is None else environ
    override = env.get(SETTINGS_ENV, "").strip()
    # The environment override is how tests and other tools redirect storage.
    if override:
        return Path(override)
    return default_root(environ)


def temp_folder(root: Path | None = None) -> Path:
    """``<root>/tmp``: where short-lived files go instead of the system temp folder (not created here)."""
    return (root or hub_root()) / TEMP_FOLDER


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
