"""Machine-specific folders, each a setting with a default: the one place for drive paths in code.

Workstream WS19 task 3 (public release): code and command examples used to name the
owner's own folders (the scratch folder, the Python install folder, the Windows folder).
An outside user's PC has none of them, so every such folder is now read here:

* an environment variable, when set, always wins;
* else the default below, used only when that folder exists on this PC;
* else a portable answer (the system temp folder, no extra Python folders).

The defaults keep the original development PC working as before, with no setting to add.
This is the only code file allowed to hold a drive-letter literal: ``build.py package``
(``cmd_package.TOOL_PATH_DEFAULTS_FILE``) and ``tests/test_no_drive_paths.py`` exempt it
by name, and refuse such a literal anywhere else in the shipped code.

Imports nothing but the standard library, so the copied pipeline modules in ``i18n/``
can load it as soon as ``scripts/.shared`` is on ``sys.path``.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path, PureWindowsPath

# Folder for throwaway output (report files of the old pipeline commands, benchmark runs
# outside the checkout). Overrides the default below and the system temp folder.
SCRATCH_ENV = "SAROPA_TRANSLATE_SCRATCH_DIR"
# The original development PC's scratch folder; used only on Windows and only when it exists.
DEFAULT_SCRATCH = r"D:\tmp"

# More folders that hold versioned Python installs, joined with os.pathsep (";" on Windows).
# Added in front of the defaults below, so a person's own folder is asked first.
PYTHON_ROOTS_ENV = "SAROPA_TRANSLATE_PYTHON_ROOTS"
# Fixed install folders the Python scan looks in on Windows (Saropa Workspace's list): the drive
# root (for C:\PythonNNN), the two common hand-made folders and the development PC's tools folder.
# A folder that does not exist costs one failed lookup and is skipped.
DEFAULT_PYTHON_ROOTS = ("C:\\", r"C:\Python", r"D:\Tools\Python", r"D:\Python")

# Windows sets SystemRoot in every process; the literal is only the answer when it is unset.
SYSTEM_ROOT_ENV = "SystemRoot"
DEFAULT_SYSTEM_ROOT = r"C:\Windows"


def _on_windows() -> bool:
    """True on Windows, the only system with drive letters; a function so tests can pick a system."""
    return os.name == "nt"


def scratch_dir(environ: dict | None = None) -> Path:
    """The folder for throwaway output: the setting, else the existing default, else the temp folder."""
    env = os.environ if environ is None else environ
    raw = (env.get(SCRATCH_ENV) or "").strip()
    if raw:
        return Path(raw)
    # Only Windows has drive letters; elsewhere the default would be a relative folder named "D:\tmp".
    if _on_windows() and Path(DEFAULT_SCRATCH).is_dir():
        return Path(DEFAULT_SCRATCH)
    return Path(tempfile.gettempdir())


def scratch_file(name: str, environ: dict | None = None) -> str:
    """Full path of *name* in the scratch folder, as text for an argparse default."""
    return str(scratch_dir(environ) / name)


def python_roots(environ: dict | None = None) -> list[Path]:
    """Extra Python install folders on Windows: the setting's folders first, then the defaults."""
    env = os.environ if environ is None else environ
    raw = env.get(PYTHON_ROOTS_ENV) or ""
    # Empty parts (a trailing separator) are skipped, never read as the current folder.
    extra = [Path(part.strip()) for part in raw.split(os.pathsep) if part.strip()]
    return extra + [Path(p) for p in DEFAULT_PYTHON_ROOTS]


def system_root(environ: dict | None = None) -> Path:
    """The Windows folder (``%SystemRoot%``), with the usual folder when the variable is unset."""
    env = os.environ if environ is None else environ
    return Path(env.get(SYSTEM_ROOT_ENV) or DEFAULT_SYSTEM_ROOT)


def system32(environ: dict | None = None) -> Path:
    """``System32`` of the Windows folder, where the NVIDIA driver puts nvidia-smi and taskkill lives.

    Joined with Windows rules, so the text shown in a setup instruction reads the same on any
    machine the tests run on (``C:\\Windows\\System32``, never a forward slash).
    """
    return Path(str(PureWindowsPath(system_root(environ)) / "System32"))
