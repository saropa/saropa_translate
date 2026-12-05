"""The installed ``llama-server`` build and the minimum a model needs.

``llama-server --version`` prints, on stderr, ``version: 12973 (1a2b3c4)`` in
older releases and ``version: 1.1.1-dev (build 13023, commit 7258196bf)`` in
newer ones (then the compiler line). The build number is what release names carry
(``b12973``), so it is the one number compared. Reading it runs the program
once with ``--version``: no model is loaded and nothing is sent anywhere, so
it is a status read and needs no go-ahead.
"""
from __future__ import annotations

import os
import re
from collections.abc import Callable
from pathlib import Path

_VERSION = re.compile(r"version:\s*(\d+)\s*\(([0-9a-fA-F]+)\)")
# Newer releases lead with a semantic version and give the build number inside the parentheses. Without this the
# freshly installed program read as "no build", so the status said llama.cpp was not installed.
_VERSION_NAMED = re.compile(r"version:[^\r\n]*\(build\s+(\d+)\b")
# Release folders and archives are named llama-b12973-bin-win-cuda-...; the folder name is a fallback.
_RELEASE = re.compile(r"\bb(\d{3,6})\b")
# runner(argv, timeout seconds) -> (exit code, stdout plus stderr text)
Runner = Callable[[list[str], float], "tuple[int, str]"]


def exe_name() -> str:
    """The server program's file name on this platform."""
    # Windows is the product's platform; the bare name keeps tests and other systems readable.
    return "llama-server.exe" if os.name == "nt" else "llama-server"


def parse_version(text: str) -> int | None:
    """The build number in ``--version`` output, None when the text has none."""
    # The newer form is tried first; the older one has no "build" word, so the two never both match.
    m = _VERSION_NAMED.search(text or "") or _VERSION.search(text or "")
    return int(m.group(1)) if m else None


def from_release_name(name: str) -> int | None:
    """The build number in a release folder or archive name (``llama-b12973-bin-...``), else None."""
    m = _RELEASE.search(name or "")
    return int(m.group(1)) if m else None


def subprocess_runner(argv: list[str], timeout: float) -> tuple[int, str]:
    """The real runner: one short process, output captured, no console window."""
    import subprocess  # noqa: PLC0415 - tests inject a runner; _hub_env blocks subprocesses
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, creationflags=flags,
                          check=False, encoding="utf-8", errors="replace")
    return done.returncode, (done.stdout or "") + (done.stderr or "")


def installed_build(exe: Path, runner: Runner = subprocess_runner) -> int | None:
    """The build of the program at *exe*: its ``--version`` answer, else its folder's release name."""
    return probe(exe, runner)[0]


def probe(exe: Path, runner: Runner = subprocess_runner) -> tuple[int | None, str]:
    """(build, what ``--version`` said) for the program at *exe*; the text is what an install log and refusal quote."""
    # No program, nothing to ask.
    if not exe.is_file():
        return None, ""
    try:
        code, text = runner([str(exe), "--version"], 30.0)
        # A program that dies without a word (a missing DLL) is told apart from one that answers oddly.
        text = text if text.strip() else f"(no output, exit code {code})"
    except (OSError, TimeoutError) as exc:
        # A program that will not start says nothing about its build; the folder name may still.
        text = str(exc)
    return parse_version(text) or from_release_name(exe.parent.name), text


def new_enough(build: int | None, minimum: int) -> bool:
    """True when *build* is known and at least *minimum*; an unknown build is not new enough."""
    return build is not None and build >= minimum
