"""The folder Ollama really keeps its models in, and where that answer came from.

Why this exists: the hub used to read only its own ``OLLAMA_MODELS`` variable.
The Ollama desktop app has its own "Model location" setting that its server
uses instead, so the Models header showed the free space of a drive Ollama
never writes to (the shell said D:, the app used F:). Ollama's server prints
the store it started with in its log and the app keeps the setting in its
database; both are read here, with the variable as the fallback. Nothing is
started, written or downloaded.
"""
from __future__ import annotations

import os
from pathlib import Path

from hub.pc_profile import model_store
from hub.pc_profile.probes_common import read_app_settings, read_last_server_start, read_server_log

# Where the answer came from; the page words each one.
SOURCE_SERVER = "server"     # the store the running or last-run server printed at start
SOURCE_APP = "app"           # the Ollama app's "Model location" setting
SOURCE_ENV = "env"           # OLLAMA_MODELS in this process
SOURCE_DEFAULT = "default"   # ~/.ollama/models


def _app_files(env: dict, home: Path) -> tuple[Path, Path]:
    """The Ollama app's settings database and server log for this platform."""
    local = env.get("LOCALAPPDATA")
    # Windows keeps both beside each other under %LOCALAPPDATA%\Ollama.
    if os.name == "nt" and local:
        return Path(local) / "Ollama" / "db.sqlite", Path(local) / "Ollama" / "server.log"
    return home / ".ollama" / "db.sqlite", home / ".ollama" / "logs" / "server.log"


def resolve(env: dict | None = None, home: Path | None = None,
            files: tuple[Path, Path] | None = None) -> tuple[Path, str]:
    """The model folder Ollama uses and its source, most trustworthy first.

    Order: what the server printed at its last start (what it actually used),
    then the app's Model location (what its next start will use), then this
    process's OLLAMA_MODELS, then the per-user default. Each reader fails
    alone: a locked database or an unreadable log just moves to the next.
    """
    env = dict(os.environ if env is None else env)
    home = home or Path(os.path.expanduser("~"))
    # Tests pass the two files so a real Ollama install on the test PC is never read.
    db, log = files or _app_files(env, home)
    try:
        value = model_store.expand_folder((read_server_log(log).get("server") or {}).get("OLLAMA_MODELS"))
    except OSError:
        value = None
    if value:
        return Path(value), SOURCE_SERVER
    try:
        value = model_store.expand_folder((read_app_settings(db).get("app") or {}).get("models"))
    except Exception:  # noqa: BLE001 - sqlite3.Error, OSError: the app database is optional
        value = None
    if value:
        return Path(value), SOURCE_APP
    value = model_store.expand_folder(env.get("OLLAMA_MODELS"))
    if value:
        return Path(value), SOURCE_ENV
    return home / ".ollama" / "models", SOURCE_DEFAULT


def server_start(env: dict | None = None, home: Path | None = None,
                 files: tuple[Path, Path] | None = None) -> tuple[str | None, str | None]:
    """The newest server start in Ollama's own log as ``(marker, model folder it printed)``.

    Why: Ollama has no API that names its model folder, but it prints it when the server starts.
    After a restart this is the proof of which folder the new server took. ``(None, None)``: no log
    or no start line yet. A start whose ``OLLAMA_MODELS`` is empty used the per-user default, so the
    default folder is returned (an empty value is an answer, not "unknown"). Read only.
    """
    env = dict(os.environ if env is None else env)
    home = home or Path(os.path.expanduser("~"))
    _db, log = files or _app_files(env, home)
    marker, values = read_last_server_start(log)
    # No start line: the caller waits or says it could not confirm.
    if marker is None:
        return None, None
    folder = model_store.expand_folder(values.get("OLLAMA_MODELS"))
    return marker, folder or str(home / ".ollama" / "models")


def all_named(env: dict | None = None, home: Path | None = None,
              files: tuple[Path, Path] | None = None) -> list[str]:
    """Every folder any source names for Ollama (server log, app setting, variable), not only the winner.

    Why: ``resolve`` returns the one the server printed at its LAST start. The app setting or the variable may
    already name another folder that Ollama reads at its NEXT start; deleting or moving that one whole would
    break the next start. Callers protect all of them. Each reader fails alone, like ``resolve``.
    """
    env = dict(os.environ if env is None else env)
    home = home or Path(os.path.expanduser("~"))
    db, log = files or _app_files(env, home)
    named: list[str | None] = []
    try:
        named.append(model_store.expand_folder((read_server_log(log).get("server") or {}).get("OLLAMA_MODELS")))
    except OSError:
        pass
    try:
        named.append(model_store.expand_folder((read_app_settings(db).get("app") or {}).get("models")))
    except Exception:  # noqa: BLE001 - sqlite3.Error, OSError: the app database is optional
        pass
    named.append(model_store.expand_folder(env.get("OLLAMA_MODELS")))
    return [n for n in named if n]
