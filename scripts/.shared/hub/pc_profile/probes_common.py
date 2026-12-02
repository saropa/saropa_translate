"""Probe plumbing shared by the Windows and macOS probes.

Why injectable: the macOS probes cannot run on the owner's Windows PC, and
hub tests block processes and sockets. Every probe receives a ``Context``
holding the environment, home folder, a filesystem root prefix and a
command runner, so tests replay recorded command output from fixtures.
Nothing here runs ``ollama``, opens a socket or writes a setting.
"""
from __future__ import annotations

import os
import re
import shutil
import sqlite3
import subprocess
import sys
import platform
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

def read_sysmem_policy() -> dict:
    """NVIDIA Sysmem Fallback policy from the driver (read-only NVAPI)."""
    # Imported here: only a Windows run with a real context needs NVAPI.
    from hub.pc_profile.nvidia_drs import read_sysmem_fallback
    return read_sysmem_fallback()


def read_windows_memory() -> dict:
    """RAM totals from kernel32 (GlobalMemoryStatusEx; Windows only)."""
    # Imported here: only a Windows run with a real context calls kernel32.
    from hub.pc_profile.probes_windows import _memory
    return _memory()


# A runner takes argv and a timeout and returns (exit code, stdout text).
Runner = Callable[[list, float], tuple]

# Short limit per command: a hung driver tool must not hang the profile.
COMMAND_TIMEOUT = 15.0

# Only these prefixes are copied from any environment scope (WS18 ruling).
ENV_PREFIXES = ("OLLAMA_", "SAROPA_")
# Names that look like credentials are never copied, whatever the prefix (R26).
CREDENTIAL_MARKERS = ("TOKEN", "KEY", "SECRET", "PASSWORD", "PASSWD", "CREDENTIAL", "AUTH")

# Ollama variables whose values the server log reports; read when present.
SERVER_LOG_KEYS = ("OLLAMA_HOST", "OLLAMA_CONTEXT_LENGTH", "OLLAMA_MODELS", "OLLAMA_NUM_PARALLEL",
                   "OLLAMA_MAX_LOADED_MODELS", "OLLAMA_FLASH_ATTENTION", "OLLAMA_KV_CACHE_TYPE",
                   "OLLAMA_KEEP_ALIVE")
# The server config line sits near the start of each log; reading is capped.
SERVER_LOG_MAX_BYTES = 2_000_000

# Columns read from the Ollama app's settings table. Device id, chats and
# user rows are never read.
APP_SETTING_COLUMNS = ("expose", "models", "context_length", "airplane_mode",
                       "auto_update_enabled")

# Tools whose presence matters to the hub; looked up on PATH, never run.
TOOLS = ("ollama", "git", "nvidia-smi", "pwsh", "code", "node", "dart")


def default_runner(argv: list, timeout: float) -> tuple:
    """Run *argv* without a shell; (exit code, stdout). Failures give (-1, reason)."""
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout,
                              encoding="utf-8", errors="replace", check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        # Missing tool or timeout: the probe records it, the profile goes on.
        return -1, f"{type(exc).__name__}: {exc}"
    return done.returncode, done.stdout


@dataclass
class Context:
    """Everything a probe may read; tests replace each part with fixtures."""

    platform_name: str
    env: dict
    home: Path
    runner: Runner = default_runner
    root: Path = Path("/")  # prefix for absolute macOS paths (/Applications ...)
    now: Callable[[], str] = field(default=lambda: datetime.now().astimezone()
                                   .isoformat(timespec="seconds"))
    which: Callable[[str], str | None] = shutil.which
    # Injectable because it calls the NVIDIA driver, which tests must not do.
    sysmem_policy: Callable[[], dict] = read_sysmem_policy
    # Injectable because it calls kernel32, which exists only on Windows.
    memory_status: Callable[[], dict] = read_windows_memory
    # Python facts are injectable so tests do not depend on the interpreter.
    python: dict = field(default_factory=lambda: {
        "executable": sys.executable, "version": platform.python_version()})

    def run(self, argv: list) -> tuple:
        """Run a read-only command through the injected runner."""
        return self.runner(argv, COMMAND_TIMEOUT)

    def abs_path(self, posix: str) -> Path:
        """Map an absolute POSIX path under the fixture root (``/`` in real runs)."""
        return self.root / posix.lstrip("/")


def section(ctx: Context, source: str, probe: Callable[[], dict]) -> dict:
    """Run one probe; failures become ``error`` so each section fails alone."""
    out = {"measured": ctx.now(), "source": source}
    try:
        out.update(probe())
    except Exception as exc:  # noqa: BLE001  one broken probe must not stop the profile
        out["error"] = f"{type(exc).__name__}: {exc}"
    return out


def is_copyable_env(name: str) -> bool:
    """True when *name* has a hub prefix and does not look like a credential."""
    upper = name.upper()
    # Only Ollama and Saropa variables are relevant; others are never copied.
    if not upper.startswith(ENV_PREFIXES):
        return False
    return not any(marker in upper for marker in CREDENTIAL_MARKERS)


def filter_env(values: dict) -> dict:
    """Keep only copyable variables, sorted by name."""
    return {k: values[k] for k in sorted(values) if is_copyable_env(k)}


def python_section(ctx: Context) -> dict:
    """Interpreter running the hub (C14 ``python``)."""
    return section(ctx, "sys.executable; platform.python_version()", lambda: dict(ctx.python))


def tools_section(ctx: Context) -> dict:
    """Which tools are on PATH; nothing is executed."""
    def probe() -> dict:
        """Look up each tool."""
        return {"found": {name: ctx.which(name) for name in TOOLS}}
    return section(ctx, "shutil.which per tool (not run)", probe)


def disk_section(ctx: Context, folders: dict) -> dict:
    """Free and total space for each named folder that exists (snapshot)."""
    def probe() -> dict:
        """Measure every folder; a missing one is listed with a reason."""
        volumes = []
        for role, folder in folders.items():
            # Unset roles (no store configured) are skipped, not errors.
            if not folder:
                continue
            path = Path(folder)
            row = {"role": role, "path": str(path), "free_bytes": None, "total_bytes": None}
            try:
                usage = shutil.disk_usage(path if path.exists() else path.anchor or path)
                row["free_bytes"], row["total_bytes"] = usage.free, usage.total
            except OSError as exc:
                # Drive not ready or not present: free space unknown, reason kept.
                row["error"] = str(exc)
            volumes.append(row)
        return {"volumes": volumes}
    return section(ctx, "shutil.disk_usage", probe)


def read_app_settings(db_path: Path) -> dict:
    """Read the Ollama app's settings row (read-only SQLite open).

    The desktop app (0.10 and later) keeps its switches in ``db.sqlite``:
    ``expose`` is "Expose Ollama to the network", ``models`` the model
    location, ``context_length`` the default context. Only those columns
    are selected.
    """
    # No app database: the app was never started or is an older version.
    if not db_path.is_file():
        return {"app_db": None}
    uri = "file:" + db_path.as_posix() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=2.0)
    try:
        cols = {row[1] for row in con.execute("PRAGMA table_info(settings)")}
        wanted = [c for c in APP_SETTING_COLUMNS if c in cols]
        # Older schema without any known column: report the file only.
        if not wanted:
            return {"app_db": str(db_path), "app": {}}
        row = con.execute(f"SELECT {', '.join(wanted)} FROM settings WHERE id = 1").fetchone()
    finally:
        con.close()
    app = dict(zip(wanted, row)) if row else {}
    # SQLite stores booleans as 0/1; the profile carries real booleans.
    for key in ("expose", "airplane_mode", "auto_update_enabled"):
        if key in app and app[key] is not None:
            app[key] = bool(app[key])
    return {"app_db": str(db_path), "app": app}


_SERVER_CONFIG = re.compile(r'msg="server config" env="map\[(.*)\]"')


def read_server_log(log_path: Path) -> dict:
    """Return the Ollama values from the last ``server config`` line of the log.

    The server prints its effective configuration at start, which shows what
    the running server used (including values the app set).
    """
    # No log: the server has not run under this account.
    if not log_path.is_file():
        return {"server_log": None}
    with log_path.open("rb") as handle:
        text = handle.read(SERVER_LOG_MAX_BYTES).decode("utf-8", errors="replace")
    matches = _SERVER_CONFIG.findall(text)
    # A log without the line (truncated or rotated) gives no values.
    if not matches:
        return {"server_log": str(log_path), "server": {}}
    body = matches[-1]
    values = {}
    for key in SERVER_LOG_KEYS:
        # Values run up to the next space-separated KEY: token.
        m = re.search(rf"(?:^| ){key}:(\S*)", body)
        if m:
            values[key] = m.group(1).replace("\\\\", "\\")
    return {"server_log": str(log_path), "server": values}


def read_last_server_start(log_path: Path) -> tuple[str | None, dict]:
    """The newest ``server config`` line of the log as ``(marker, values)``; ``(None, {})`` when there is none.

    Why a second reader: ``read_server_log`` reads the head of the file, so on a log past the cap it
    would keep returning an old start. A restart check needs the NEWEST start, so this reads the tail.
    The marker is the whole line up to the config (it starts with the log's own time stamp), so two
    starts with the same settings still differ and a new start can be told from the old one.
    """
    # No log: the server has not run under this account.
    if not log_path.is_file():
        return None, {}
    with log_path.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        size = handle.tell()
        # Only the tail: the newest start is at the end, however large the log has grown.
        handle.seek(max(0, size - SERVER_LOG_MAX_BYTES))
        text = handle.read().decode("utf-8", errors="replace")
    found = None
    for found in _SERVER_CONFIG.finditer(text):
        pass
    # A log without the line (rotated just now) gives no start.
    if found is None:
        return None, {}
    line_start = text.rfind("\n", 0, found.start()) + 1
    marker = text[line_start:found.end()]
    values = {}
    for key in SERVER_LOG_KEYS:
        # The value runs to the next "KEY:" (two or more capitals), not to the next space: a model folder
        # with a space in it (a user folder named "Jo Smith") would be cut there and read as a different folder
        # (a false mismatch warning after the restart). A drive letter is one capital, so it never ends a value.
        # The comment avoids a literal drive path on purpose: the packaging check refuses one in bundled files.
        m = re.search(rf"(?:^| ){key}:(.*?)(?= [A-Z][A-Z0-9_]+:|$)", found.group(1))
        if m:
            values[key] = m.group(1).replace("\\\\", "\\")
    return marker, values


def ollama_settings_section(ctx: Context, db_path: Path, log_path: Path,
                            legacy_json: Path | None = None) -> dict:
    """C14 extension: Ollama app settings and server log values read from disk."""
    def probe() -> dict:
        """App database first, then the log; each part fails alone."""
        out: dict = {}
        try:
            out.update(read_app_settings(db_path))
        except (sqlite3.Error, OSError) as exc:
            # Locked or damaged database: keep the log part.
            out["app_error"] = f"{type(exc).__name__}: {exc}"
        try:
            out.update(read_server_log(log_path))
        except OSError as exc:
            out["server_error"] = f"{type(exc).__name__}: {exc}"
        # Older Windows apps stored only the model folder in settings.json.
        if legacy_json is not None and legacy_json.is_file():
            import json

            from hub.pc_profile import legacy_settings  # noqa: PLC0415 - one reader for every caller
            # The file's full path goes in the profile, so the warning can name the file that names a folder
            # (the advice used to name only the variables and the app's setting, so it could not be followed).
            out["legacy_path"] = str(legacy_json)
            try:
                # Parsed here first so a damaged file is reported; the shared reader then gives the value.
                json.loads(legacy_json.read_text(encoding="utf-8-sig"))
                out["legacy_model_location"] = legacy_settings.read_location(legacy_json)
            except (OSError, ValueError) as exc:
                out["legacy_error"] = str(exc)
        return out
    return section(ctx, f"{db_path} (settings table, read-only); {log_path}", probe)


def env_process(ctx: Context) -> dict:
    """Filtered process environment."""
    return filter_env(ctx.env)


def home_from_env() -> Path:
    """Home folder of the current user."""
    return Path(os.path.expanduser("~"))
