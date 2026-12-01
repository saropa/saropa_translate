"""Remember a clean test pass and reuse it when nothing the tests depend on has changed.

Why: a publish ran every unit test again even when the same files had just
passed (a dry run, then the full run). A clean pass is now recorded under a
fingerprint of everything the tests can see; the next run with the same
fingerprint reuses it and says so on the terminal. ``--force-tests`` always
runs everything.

What the fingerprint covers (any change means a full run):

* every tracked and every untracked, not ignored file: its path and the
  SHA-256 of its content (a tracked file deleted from disk counts too);
* ignored files that tests can read (``bugs/qa_queue/``, the local plans and
  docs, ``CLAUDE.md``): path, size and modification time. Left out are only
  folders that hold generated output or editor state, listed in
  ``IGNORED_SKIPPED``; a test that read those would be a defect;
* the suites asked for, this Python (version, executable, platform), the
  ``git`` and ``node`` versions (tests run both), and the values of the
  ``SAROPA_*``, ``PYTHON*`` and ``NODE_*`` variables the tests receive (hashed,
  never stored or shown; the per-run temporary cache folder is left out).

Release edits: the version and changelog edits of a release are ordinary file
changes. Nothing is exempt, so a test run after them is a full run. In a
publish the test step runs before those edits, so a dry run followed by the
full release reuses the dry run's pass; the package step after the edits
always runs the extension tests again.

Only a run with no failed, errored or missing test is recorded, and only when
the files did not change while it ran (the fingerprint is taken before and
after). The record lives in ``reports/test_passes.json`` (git-ignored, never
part of the fingerprint). The npm suite is never reused: its packages
(``node_modules``) are outside the fingerprint.
"""
from __future__ import annotations

import hashlib
import json
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

import data_paths

# Ignored paths that hold generated output, caches or editor and agent state, never test input.
# Fingerprinting them would make every run look new (a log written, an editor index updated).
IGNORED_SKIPPED_PREFIXES = (".claude/", ".saropa/", ".vscode/", "reports/", "extension/out/",
                            "extension/tool/", "extension/node_modules/", "docs/handover/",
                            "handover/", "handovers/")
# Folder names skipped at any depth: Python and test caches.
IGNORED_SKIPPED_PARTS = frozenset({"__pycache__", ".pytest_cache", "node_modules"})
# Ignored files made by the package step: the .vsix and the extension's generated changelog copy.
IGNORED_SKIPPED_SUFFIXES = (".vsix", ".pyc")
IGNORED_SKIPPED_FILES = frozenset({"extension/CHANGELOG.md"})
# Environment names whose values reach the fingerprint (hashed).
ENV_PREFIXES = ("SAROPA_", "PYTHON", "NODE_")
# Set fresh for every run, so its value says nothing about the code.
ENV_LEFT_OUT = frozenset({"SAROPA_TRANSLATE_CACHE_DIR"})
# How many passes the record keeps (the newest); older ones are dropped.
KEPT = 20
RECORD_NAME = "test_passes.json"


def record_path() -> Path:
    """Where passes and file timings are kept (tests replace this with a temporary file)."""
    return data_paths.reports_dir() / RECORD_NAME


def _git_files(repo: Path, *flags: str) -> list[str] | None:
    """``git ls-files -z`` with *flags*; None when git is missing or fails."""
    try:
        result = subprocess.run(["git", "-C", str(repo), "ls-files", "-z", *flags], capture_output=True,
                                check=True, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        return None
    return sorted({name for name in result.stdout.decode("utf-8", "replace").split("\0") if name})


def _ignored_is_input(name: str) -> bool:
    """True when an ignored file may be read by a test (everything but generated output and state)."""
    if name in IGNORED_SKIPPED_FILES or name.startswith(IGNORED_SKIPPED_PREFIXES):
        return False
    if name.endswith(IGNORED_SKIPPED_SUFFIXES):
        return False
    return not any(part in IGNORED_SKIPPED_PARTS for part in name.split("/")[:-1])


def _tool_version(name: str) -> str:
    """``<tool> --version``, or a note that it is missing; tests behave differently without it."""
    path = shutil.which(name)
    if not path:
        return f"{name}: missing"
    try:
        shown = subprocess.run([path, "--version"], capture_output=True, text=True, errors="replace",
                               timeout=30, check=False, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"{name}: {type(error).__name__}"
    return f"{name}: {shown.stdout.strip()}"


def fingerprint(repo: Path, suites: list[str], env: dict[str, str]) -> str | None:
    """SHA-256 of everything the unit tests depend on (see the module text); None without git."""
    tracked = _git_files(repo, "-c", "-o", "--exclude-standard")
    ignored = _git_files(repo, "-o", "-i", "--exclude-standard")
    # Without git the inputs cannot be listed, so nothing can be reused.
    if tracked is None or ignored is None:
        return None
    digest = hashlib.sha256()

    def add(*parts: str) -> None:
        """One record; NUL separators keep two records from reading as one."""
        digest.update("\0".join(parts).encode("utf-8", "surrogatepass") + b"\n")

    for name in tracked:
        path = repo / name
        try:
            add("F", name, hashlib.sha256(path.read_bytes()).hexdigest())
        except FileNotFoundError:
            # A tracked file deleted from disk changes what the tests see.
            add("M", name)
        except OSError as error:
            # An unreadable file can never match a recorded pass.
            add("E", name, type(error).__name__, str(time.time_ns()))
    for name in ignored:
        if not _ignored_is_input(name):
            continue
        try:
            stat = (repo / name).stat()
        except OSError:
            continue
        add("I", name, str(stat.st_size), str(stat.st_mtime_ns))
    add("S", *sorted(suites))
    add("P", sys.version, sys.executable, platform.platform())
    add("T", _tool_version("git"), _tool_version("node"))
    for key in sorted(env):
        # Only variables that can change a test's behavior; the temp cache is new every run.
        if key.upper().startswith(ENV_PREFIXES) and key.upper() not in ENV_LEFT_OUT:
            add("V", key, env[key])
    return digest.hexdigest()


def _load(path: Path) -> dict:
    """The record file, or an empty record when it is missing or damaged."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    # Anything but an object is a damaged record and is started over.
    return data if isinstance(data, dict) else {}


def _save(path: Path, data: dict) -> None:
    """Write the record through a temporary file, so a crash never leaves half a file."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        temp.replace(path)
    except OSError:
        # The record only saves time; a run never fails because it could not be written.
        pass


def find_pass(key: str, path: Path | None = None) -> dict | None:
    """The recorded clean pass with this fingerprint, or None."""
    for entry in _load(path or record_path()).get("passes", []):
        if isinstance(entry, dict) and entry.get("key") == key:
            return entry
    return None


def record_pass(key: str, summary: dict, path: Path | None = None) -> None:
    """Remember a clean pass under *key*: *summary* holds its counts and suites."""
    path = path or record_path()
    data = _load(path)
    passes = [p for p in data.get("passes", []) if isinstance(p, dict) and p.get("key") != key]
    passes.append({"key": key, "at": time.time(), **summary})
    data["passes"] = passes[-KEPT:]
    _save(path, data)


def timings(path: Path | None = None) -> dict[str, float]:
    """Seconds per test file from the last run (``suite/file`` -> seconds); empty when unknown."""
    raw = _load(path or record_path()).get("timings", {})
    return {k: float(v) for k, v in raw.items() if isinstance(v, (int, float))} if isinstance(raw, dict) else {}


def save_timings(seconds: dict[str, float], path: Path | None = None) -> None:
    """Keep the seconds each file took, so the next run starts the slowest files first."""
    path = path or record_path()
    data = _load(path)
    known = data.get("timings") if isinstance(data.get("timings"), dict) else {}
    data["timings"] = {**known, **{k: round(v, 2) for k, v in seconds.items()}}
    _save(path, data)


def short(key: str) -> str:
    """The first characters of a fingerprint, enough to tell two apart in a message."""
    return key[:12]


def when(entry: dict) -> str:
    """When a recorded pass ran, as a date and a 12-hour time."""
    moment = time.localtime(float(entry.get("at", 0)))
    return time.strftime("%Y-%m-%d ", moment) + time.strftime("%I:%M %p", moment).lstrip("0")
