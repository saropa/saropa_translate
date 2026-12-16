"""Where the tool writes its own data: the one answer for every writable default.

The tool runs from two kinds of folder:

* a checkout of this repository: data stays beside the code, as it always has
  (``scripts/.shared/i18n/.cache``, ``reports/``, ``bugs/qa_queue/``);
* the copy bundled inside an installed VS Code extension: that folder is
  replaced on every extension update, so nothing may be written there. All
  data goes to the tool's data folder instead, the per-machine hub folder of
  ``hub/settings/paths.py`` ``hub_root()``.

``cmd_package.copy_tool`` writes the marker file ``BUNDLE_MARKER`` into the
bundled copy only; its presence is what "bundled" means. The extension's twin
of this rule is ``extension/src/paths.ts`` ``writableRoot``.

Imports nothing but the standard library, because ``target_paths`` loads it
before the rest of the tool exists on ``sys.path``.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

SHARED = Path(__file__).resolve().parent
# scripts/.shared -> the tool root (checkout or bundled copy) is two levels up.
TOOL_ROOT = SHARED.parents[1]
# File name of the marker, directly in scripts/.shared so it passes the package's copy rule.
BUNDLE_MARKER = "bundled.json"
# MT cache folder name inside the data folder (bundled only).
BUNDLED_CACHE = "mt_cache"


def is_bundled() -> bool:
    """True when this code is the copy shipped inside the install file."""
    return (SHARED / BUNDLE_MARKER).is_file()


# The cached module behind _hub_paths().
_hub_paths_module = None


def _hub_root(environ: dict | None = None) -> Path:
    """``hub_root()`` of hub/settings/paths.py, loaded by file path.

    Importing it as ``hub.settings.paths`` would run the package's ``__init__``
    modules, which pull in the settings store and can import ``target_paths``
    while ``target_paths`` is still asking this module for its cache folder.
    The file itself needs only the standard library.
    """
    return _hub_paths().hub_root(environ=environ)


def _hub_paths():
    """The loaded ``hub/settings/paths.py`` module (loaded once: its functions read the environment on each call)."""
    global _hub_paths_module  # noqa: PLW0603 - one cached module object
    # Loading by file path costs a disk read and an exec; the module holds no per-call state, so one copy is enough.
    if _hub_paths_module is None:
        spec = importlib.util.spec_from_file_location("_data_paths_hub", SHARED / "hub" / "settings" / "paths.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _hub_paths_module = module
    return _hub_paths_module


def temp_dir() -> Path:
    """Folder for short-lived files (locks, flags): ``<hub root>/tmp``, so none lands on the system drive; not created here."""
    return _hub_paths().temp_folder()


def hub_root(environ: dict | None = None) -> Path:
    """The per-machine hub folder (public name of ``_hub_root``), for readers that must not import the hub package."""
    return _hub_root(environ)


# Settings UI ruling O-S5: the shared setting (``settings/shared.json`` ``shared.<name>``) that lists more
# folders the tool must never change. Spelled here because target_paths reads it before the rest of the
# tool is importable; hub.settings.fields and the catalog use this name.
PROTECTED_SETTING = "protected_folders"
# The last read of the setting: (file, mtime_ns, size) and its folders, so is_protected stays cheap.
_protected_cache: tuple[tuple, tuple[str, ...]] | None = None


def protected_folders() -> tuple[str, ...]:
    """The folders the person added on Setup > Settings > Folders as never changed (ruling O-S5).

    Read straight from the shared settings file with the standard library
    only. A missing, damaged or wrongly shaped file gives no extra folders:
    the folders protected in code (saropa_lints) and by the environment
    variable stay protected either way, so a damaged file never unprotects them.
    """
    global _protected_cache  # noqa: PLW0603 - one small cache for a function called on every write check
    import json  # noqa: PLC0415 - only this reader needs it

    path = _hub_root() / "settings" / "shared.json"
    try:
        stat = path.stat()
    except OSError:
        return ()
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    # Same file as last time: the same folders, without reading it again.
    if _protected_cache is not None and _protected_cache[0] == key:
        return _protected_cache[1]
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        items = raw["shared"].get(PROTECTED_SETTING, [])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        items = []
    # Only real, non-empty text paths count; anything else is ignored rather than guessed at.
    folders = tuple(x.strip() for x in items if isinstance(x, str) and x.strip()) if isinstance(items, list) else ()
    _protected_cache = (key, folders)
    return folders


def writable_root() -> Path:
    """The folder that takes the tool's own data (not created here)."""
    # A bundled copy is wiped on update; a checkout keeps its data beside the code.
    return _hub_root() if is_bundled() else TOOL_ROOT


def cache_dir() -> Path:
    """Default MT cache folder (``SAROPA_TRANSLATE_CACHE_DIR`` is applied by the caller)."""
    # The checkout keeps its historical place so an existing cache stays in use.
    return writable_root() / BUNDLED_CACHE if is_bundled() else SHARED / "i18n" / ".cache"


def reports_dir() -> Path:
    """The tool's ``reports`` folder (logs, exports, benchmark and nightly output)."""
    return writable_root() / "reports"


def qa_queue_dir() -> Path:
    """The default QA queue folder, ``bugs/qa_queue`` under the writable root."""
    return writable_root() / "bugs" / "qa_queue"


def beside_tool(name: str) -> Path:
    """A data folder that a checkout keeps next to itself (not inside the repository).

    Next to a bundled copy is still inside the installed extension, so there it
    goes into the data folder.
    """
    return writable_root() / name if is_bundled() else TOOL_ROOT.parent / name
