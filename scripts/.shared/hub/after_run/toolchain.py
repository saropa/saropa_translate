"""Dart and Flutter discovery for after-run steps (survey gap 4: the old script's "tools check" step).

A project's own scripts generate Dart code (Contacts' ``regen_l10n.py``, ``flutter gen-l10n``). The hub does not
reimplement them; it only makes sure that a step which needs ``flutter`` or ``dart`` starts with the right program
or says plainly why it cannot. Before this, such a step failed with the shell's "not recognized" line in a log.

Two jobs, both read-only:

* :func:`needed_tool` reads a command step's first word and says which of the two it needs.
* :func:`locate` finds the program on the PATH first, then in the places an SDK is usually installed or named by
  its environment variable (``FLUTTER_ROOT``, ``FLUTTER_HOME``, ``DART_SDK``), so a Flutter that is installed but
  not on the PATH of the editor still runs; ``extra_path`` gives the folder the runner puts first on the PATH.

Nothing here starts a program: finding is a file test, never ``flutter --version`` (which can take seconds and
writes a telemetry notice on a first run).
"""
from __future__ import annotations

import os
import re
import shutil
from collections.abc import Callable, Mapping
from pathlib import Path

from hub.l10n import t
from hub.project_config import AfterRunStep

TOOLS = ("flutter", "dart")
# The first word of a command line: an optional PowerShell call operator, an optional quote, then the program.
_FIRST_WORD = re.compile(r"""^\s*(?:&\s*)?["']?([^\s"';|&]+)""")


def needed_tool(step: AfterRunStep) -> str | None:
    """``flutter`` or ``dart`` when the command step starts with that program, else None.

    Only a command step is read. A project script is run by Python, and what that script starts is its own
    business (it reports its own missing tool); guessing from its name would be wrong as often as right.
    """
    if step.script is not None or step.command is None:
        return None
    first = step.command[0] if not isinstance(step.command, str) and step.command else step.command
    if not isinstance(first, str):
        return None
    match = _FIRST_WORD.match(first)
    if not match:
        return None
    # A full path to flutter.bat and the bare word "flutter" are the same program (no drive letter is
    # written here: the package check refuses shipped code that names one).
    base = re.split(r"[\\/]", match.group(1))[-1].lower()
    name = re.sub(r"\.(exe|bat|cmd)$", "", base)
    return name if name in TOOLS else None


def _candidates(tool: str, environ: Mapping[str, str], home: Path) -> list[Path]:
    """The folders (besides the PATH) that may hold *tool*, most specific first."""
    roots: list[Path] = []
    for variable in ("FLUTTER_ROOT", "FLUTTER_HOME"):
        if environ.get(variable):
            roots.append(Path(environ[variable]))
    # The usual places a person unpacks Flutter; a folder that does not exist is simply skipped by the file test.
    roots += [home / "flutter", home / "development" / "flutter"]
    # Fix: the system drive was written as a literal "C:" path, which the package check refuses in shipped code
    # (and which was wrong on a PC whose Windows lives on another drive). SystemDrive names the real one, and is
    # unset off Windows, where there is no such folder to look in.
    system_drive = environ.get("SystemDrive")
    if system_drive:
        roots += [Path(system_drive + "/") / "src" / "flutter", Path(system_drive + "/") / "flutter"]
    folders = [root / "bin" for root in roots]
    # Dart ships inside Flutter's cache, and a stand-alone Dart SDK names its own root.
    if tool == "dart":
        if environ.get("DART_SDK"):
            folders.insert(0, Path(environ["DART_SDK"]) / "bin")
        folders += [root / "bin" / "cache" / "dart-sdk" / "bin" for root in roots]
    return folders


def locate(tool: str, environ: Mapping[str, str] | None = None, home: Path | None = None,
           which: Callable[[str], str | None] | None = None) -> Path | None:
    """Where *tool* is, or None. The PATH is asked first (``which`` honors Windows' ``.bat`` and ``.exe``)."""
    env = os.environ if environ is None else environ
    # Looked up at call time, not bound as a default, so a test (or a later patch) of shutil.which is honored.
    found = (which or shutil.which)(tool)
    if found:
        return Path(found)
    for folder in _candidates(tool, env, home if home is not None else Path.home()):
        # which() with an explicit path list finds ``flutter.bat`` on Windows and the plain file elsewhere.
        hit = shutil.which(tool, path=str(folder))
        if hit:
            return Path(hit)
    return None


def extra_path(step: AfterRunStep, environ: Mapping[str, str] | None = None) -> str | None:
    """The folder to put first on the PATH so *step*'s program starts, or None when the PATH already finds it."""
    tool = needed_tool(step)
    if tool is None or shutil.which(tool):
        return None
    found = locate(tool, environ)
    return str(found.parent) if found else None


def problem_words(step: AfterRunStep, environ: Mapping[str, str] | None = None) -> str | None:
    """Why *step* cannot start for want of Dart or Flutter, with what to do; None when it can (or needs neither)."""
    tool = needed_tool(step)
    if tool is None or locate(tool, environ) is not None:
        return None
    return t(f"after_run.toolchain.missing_{tool}")


def path_with(folder: str, current: str) -> str:
    """*current* PATH with *folder* first (the step finds the SDK the tool found, not an older one)."""
    return folder + os.pathsep + current if current else folder
