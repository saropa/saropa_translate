"""The Python installs on this PC and the Python each project script runs with (work item 18b).

A project script (an ``after_run`` step with ``script``) is started by a
Python chosen on this PC, never by a path in the project's settings: the
settings travel with the project, and an install folder differs per PC.

Detection follows Saropa Workspace's interpreter scan
(``extension/src/exec/interpreterDetect.ts``): the names on PATH, then the
versioned install folders Windows installers leave off PATH
(``%LOCALAPPDATA%\\Programs\\Python``, ``Program Files\\Python``,
pyenv-win, the drive root's ``PythonNNN`` folders, and the fixed folders of
``machine_defaults.python_roots`` (setting ``SAROPA_TRANSLATE_PYTHON_ROOTS``)). Workspace shows the
folder name only; here each install is asked its version (``-I -c``, a
few milliseconds, no site packages, nothing written), because a version
requirement needs the real number, and the free-threaded build (``3.14t``)
is named so the owner can tell it from the standard one.

The choice per script is kept in ``<data>/after_run/python.json``; only the
owner's act changes it (``hub.cli.after_run python``), as with enabling.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import machine_defaults
from hub.project_config._io import JsonFileError, read_object, write_json_atomic

from . import presets
from . import steps as _steps

PYTHON_FILE = "python.json"
PYTHON_SCHEMA = "after-run-python.v1"
# A probe that takes longer than this is a broken or hanging install, shown as unusable rather than waited on.
PROBE_SECONDS = 10
# What the probe prints: the version, whether it is the free-threaded build, and the executable it really is.
_PROBE = ("import json,sys,sysconfig;print(json.dumps({'version':list(sys.version_info[:3]),"
          "'free_threaded':bool(sysconfig.get_config_var('Py_GIL_DISABLED')),'executable':sys.executable}))")
# Folder names that hold one Python each ("Python314", "Python314t", "3.12.1", "python3.13"); anything else in a
# root is skipped. Fix (review): the old pattern took any name starting with "python" or a digit ("PythonTools",
# "1stuff"), and every hit is started to ask its version; a version is now required in the name, so fewer folders
# a person never meant as a Python are ever started.
_VERSION_FOLDER = re.compile(r"^(python)?\d[\w.\-]*$", re.IGNORECASE)
# The file names a Python interpreter has: python, python3, python3.14, python3.14t, pythonw (with .exe on
# Windows). Fix (review): probe() starts the file it is given, and "python STEP PATH" takes any path, so a path to
# cmd.exe or a project's own program was started (with -I -c) before any check. A file not named like a Python
# is now refused without being started.
_PYTHON_NAME = re.compile(r"^pythonw?(\d+(\.\d+)*)?t?(\.exe)?$", re.IGNORECASE)


def looks_like_python(path: str) -> bool:
    """True when *path* names an existing file called like a Python interpreter (nothing is started)."""
    candidate = Path(path)
    # The name first: it costs nothing and keeps a non-Python program from ever being started by probe().
    return bool(_PYTHON_NAME.match(candidate.name)) and candidate.is_file()


@dataclass(frozen=True)
class Install:
    """One Python on this PC, as asked: its path, version and build; ``problem`` when it could not be asked."""

    path: str
    version: tuple[int, ...] | None
    free_threaded: bool
    problem: str | None = None

    @property
    def version_text(self) -> str:
        """``3.14.0``, or "" when the install could not be asked."""
        return ".".join(str(n) for n in self.version) if self.version else ""

    def view(self) -> dict:
        """The JSON form the screens read."""
        return {"path": self.path, "version": self.version_text, "free_threaded": self.free_threaded,
                "problem": self.problem}


# One probe per path per process: ``list`` asks every script's Python, and several scripts share one.
_probed: dict[str, Install] = {}


def probe(path: str, runner: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> Install:
    """Ask the Python at *path* its version; a missing file or a failed answer is said in ``problem``."""
    # Absolute first, so the cache and the kept choice never depend on the folder this process was started in.
    path = os.path.abspath(path)
    key = os.path.normcase(path)
    if key in _probed:
        return _probed[key]
    if not Path(path).is_file():
        found = Install(path, None, False, "not_found")
    elif not looks_like_python(path):
        # Not named like a Python: refused without being started (see _PYTHON_NAME).
        found = Install(path, None, False, "not_python")
    else:
        try:
            # -I: no site packages, no user folder, no PYTHON* variables, so a broken setting cannot change the answer.
            done = runner([path, "-I", "-c", _PROBE], capture_output=True, text=True, timeout=PROBE_SECONDS,
                          # Bytes that are not UTF-8 become replacement characters; the locale code page (cp1252) crashed on 0xd7.
                          encoding="utf-8", errors="replace",
                          stdin=subprocess.DEVNULL,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0)
            info = json.loads(done.stdout.strip().splitlines()[-1]) if done.returncode == 0 and done.stdout else None
        except (OSError, subprocess.SubprocessError, ValueError, IndexError):
            info = None
        version = _version_of(info)
        if version is None:
            # Not a Python, or one that cannot start (a Store alias without an install, a damaged folder).
            found = Install(path, None, False, "not_python")
        else:
            found = Install(path, version, bool(info.get("free_threaded")))
    _probed[key] = found
    return found


def _version_of(info: object) -> tuple[int, ...] | None:
    """The version a probe answered, as whole numbers; None when the answer is not a Python's.

    Fix (review): the answer was turned into numbers outside any check, so a
    program printing ``{"version": ["x"]}`` (or a bool) crashed ``list`` with a
    ValueError instead of reading as "not a Python".
    """
    # A Python prints a dict whose version is a list of 3 whole numbers; anything else is refused.
    if not isinstance(info, dict) or not isinstance(info.get("version"), list):
        return None
    parts = info["version"]
    # bool is an int subclass in Python, so it is refused by name; at least major and minor are needed to compare.
    if len(parts) < 2 or not all(isinstance(n, int) and not isinstance(n, bool) and n >= 0 for n in parts):
        return None
    return tuple(parts)


def forget_probes() -> None:
    """Drop the probe cache (tests; an install added while a long-lived process runs)."""
    _probed.clear()


def _install_roots() -> list[Path]:
    """Windows folders that hold versioned Python installs (Saropa Workspace's list); none elsewhere."""
    if os.name != "nt":
        return []
    roots: list[Path] = []
    # Per-user and all-users installer locations; each is read only when set.
    for env, tail in (("LOCALAPPDATA", ("Programs", "Python")), ("ProgramFiles", ("Python",)),
                      ("ProgramFiles(x86)", ("Python",))):
        base = os.environ.get(env)
        if base:
            roots.append(Path(base, *tail))
    roots.append(Path.home() / ".pyenv" / "pyenv-win" / "versions")
    # The person's own folders (SAROPA_TRANSLATE_PYTHON_ROOTS), then the fixed defaults; one place for both.
    roots.extend(machine_defaults.python_roots())
    return roots


def _candidates(which: Callable[[str], str | None], roots: Iterable[Path]) -> list[str]:
    """Every python executable path worth asking, the tool's own first, without repeats."""
    exe = "python.exe" if os.name == "nt" else "python3"
    found = [presets._translation_python()]
    for name in ("python", "python3"):
        hit = which(name)
        # The Store's WindowsApps alias opens the Store when Python is not installed: never offered or started.
        if hit and "windowsapps" not in hit.lower():
            found.append(hit)
    for root in roots:
        found.append(str(root / exe))
        # A drive root holds every program folder of the PC: only "Python..." folders count there, never a
        # bare number, so a folder such as 1Password at the root is not started to ask its version.
        # (Written without a drive path: this file ships in the .vsix, whose check refuses drive paths.)
        is_drive_root = Path(root).parent == Path(root)
        try:
            children = sorted(os.listdir(root))
        except OSError:
            # A missing or unreadable root is simply not a place with installs.
            continue
        found.extend(str(root / child / exe) for child in children if _VERSION_FOLDER.match(child)
                     and not (is_drive_root and not child.lower().startswith("python")))
    seen: set[str] = set()
    out: list[str] = []
    for path in found:
        key = os.path.normcase(os.path.abspath(path))
        if key not in seen and Path(path).is_file():
            seen.add(key)
            out.append(os.path.abspath(path))
    return out


def detect(which: Callable[[str], str | None] = shutil.which, roots: Iterable[Path] | None = None) -> list[Install]:
    """The Pythons on this PC that answer, newest version first (the tool's own Python leads its version)."""
    installs = [probe(p) for p in _candidates(which, _install_roots() if roots is None else roots)]
    usable = [i for i in installs if i.version]
    # Newest first, so the likeliest choice for a "needs 3.x or newer" script is on top; ties keep scan order.
    return sorted(usable, key=lambda i: tuple(-n for n in i.version))


# ---- the version requirement ----------------------------------------------------------


def _parse(text: str) -> tuple[int, ...]:
    """``3.10`` as (3, 10)."""
    return tuple(int(n) for n in text.split("."))


def meets(spec: str, version: tuple[int, ...]) -> bool:
    """True when *version* meets every clause of *spec* (the schema already checked its form).

    A bare version means that version or newer, the usual meaning of "needs
    Python 3.12". Each clause compares only as many parts as it names, so
    ``==3.12`` matches 3.12.4.
    """
    for clause in (c.strip() for c in spec.split(",") if c.strip()):
        op = re.match(r"(>=|<=|==|!=|>|<)?", clause).group(1) or ">="
        want = _parse(clause[len(op):].strip() if clause.startswith(op) else clause)
        have = tuple(version[:len(want)])
        ok = {">=": have >= want, ">": have > want, "<=": have <= want, "<": have < want,
              "==": have == want, "!=": have != want}[op]
        if not ok:
            return False
    return True


# ---- the choice per script on this PC -------------------------------------------------


def _read(hub: Path) -> dict | None:
    """The whole choice record, or None when absent, damaged or of another shape."""
    try:
        data = read_object(_steps.data_folder(hub) / PYTHON_FILE, label=f"{_steps.DATA_FOLDER}/{PYTHON_FILE}")
    except JsonFileError:
        # A damaged choice file falls back to the default Python; the version check still guards every run.
        return None
    if not isinstance(data, dict) or data.get("schema") != PYTHON_SCHEMA or not isinstance(data.get("projects"), dict):
        return None
    return data


def chosen(hub: Path, folder: Path) -> dict:
    """``{step name folded: {"name", "path"}}``: the Python chosen per script of one folder (absent = the default)."""
    data = _read(hub)
    # No record: every script uses the default.
    if data is None:
        return {}
    found = data["projects"].get(_steps.folder_key(folder))
    return found if isinstance(found, dict) else {}


def choose(hub: Path, folder: Path, name: str, path: str | None) -> None:
    """Keep *path* as the Python of the script called *name*; None goes back to the default."""
    target = _steps.data_folder(hub) / PYTHON_FILE
    # A damaged record is replaced: it holds only interpreter choices, which the screen shows again at once.
    data = _read(hub) or {"schema": PYTHON_SCHEMA, "projects": {}}
    rows = data["projects"].setdefault(_steps.folder_key(folder), {})
    if path is None:
        rows.pop(name.casefold(), None)
    else:
        rows[name.casefold()] = {"name": name, "path": os.path.abspath(path)}
    # No choice left for the folder: its entry goes, so the file lists only real choices.
    if not rows:
        data["projects"].pop(_steps.folder_key(folder), None)
    write_json_atomic(target, data)


def for_step(hub: Path, folder: Path, step) -> dict | None:
    """The Python a project script runs with, and whether it may: None for a command step.

    ``{"path", "chosen", "version", "free_threaded", "ok", "problem"}``;
    ``problem`` is ``not_found``, ``not_python`` or ``wrong_version`` (the
    version does not meet ``requires_python``), each worded with its fix by
    the CLI.
    """
    if step.script is None:
        return None
    kept = chosen(hub, folder).get(step.name.casefold())
    path = kept.get("path") if isinstance(kept, dict) and isinstance(kept.get("path"), str) else None
    install = probe(path or presets._translation_python())
    problem = install.problem
    # Only an install that answered can be compared; one that did not keeps its own problem.
    if problem is None and step.requires_python and not meets(step.requires_python, install.version):
        problem = "wrong_version"
    return {"path": install.path, "chosen": path is not None, "version": install.version_text,
            "free_threaded": install.free_threaded, "ok": problem is None, "problem": problem,
            "requires": step.requires_python}
