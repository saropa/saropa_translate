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
import sqlite3
from pathlib import Path

from hub.pc_profile import legacy_settings, model_store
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


def _live_scopes() -> dict[str, dict[str, str]]:
    """The saved ``OLLAMA_*`` variables per scope (``user``, ``machine``), read from the live Windows registry.

    Why: a program inherits its environment when it starts and never sees later changes, so this process's copy of
    OLLAMA_MODELS can be stale (a VS Code window kept the old folder after the saved variable moved to another
    drive). The registry holds what Ollama's next start reads. Off Windows there is no saved scope to read, so both
    are empty and the process value stays the answer. Read only (KEY_READ). No literal drive path here on purpose:
    the packaging check refuses one in bundled files.
    """
    if os.name != "nt":
        return {"user": {}, "machine": {}}
    from hub.pc_profile import probes_windows  # noqa: PLC0415 - Windows only

    reg = probes_windows.WinRegistry()
    out: dict[str, dict[str, str]] = {}
    for scope, hive, key in (("user", probes_windows.HKCU, probes_windows.USER_ENV_KEY),
                             ("machine", probes_windows.HKLM, probes_windows.MACHINE_ENV_KEY)):
        try:
            values = reg.values(hive, key)
        except OSError:
            # An unreadable hive counts as unset: the process value then stays the answer, as before this fix.
            values = {}
        # Only Ollama's own variables matter here; names compare without case (Windows variables ignore case).
        out[scope] = {str(k).upper(): str(v) for k, v in values.items() if str(k).upper().startswith("OLLAMA_") and v}
    return out


def _scopes_for(env: dict | None, scopes: dict | None) -> dict[str, dict[str, str]]:
    """The saved scopes to judge with: the given ones, none for an injected *env*, else the live registry.

    Why an injected *env* reads no registry: a caller that passes its own environment (the tests, a profile
    snapshot) describes a whole world; mixing in this PC's real registry would make the answer depend on the PC.
    """
    if scopes is not None:
        return scopes
    if env is not None:
        return {"user": {}, "machine": {}}
    return _live_scopes()


def env_folders_in_force(env: dict, scopes: dict) -> list[str]:
    """The OLLAMA_MODELS folders Ollama's next start may read: user, then machine; the process copy only when alone.

    Same rule as ``gaps.env_models_in_force`` (one rule for every reader): a saved scope names the folder, so the
    process copy is a stale snapshot whenever user or machine sets it. Expanded; empty when nothing names a folder.
    """
    user = model_store.expand_folder((scopes.get("user") or {}).get("OLLAMA_MODELS"))
    machine = model_store.expand_folder((scopes.get("machine") or {}).get("OLLAMA_MODELS"))
    # The process copy counts only when neither saved scope sets the variable (a launcher exported it).
    process = None if (user or machine) else model_store.expand_folder(env.get("OLLAMA_MODELS"))
    return [v for v in (user, process, machine) if v]


def live_ollama_env(base: dict | None = None, scopes: dict | None = None) -> dict:
    """A copy of *base* (default: this process's environment) with the saved ``OLLAMA_*`` values put in.

    Why: anything this hub starts (the Ollama server or app) inherits the hub's environment, and the hub inherits a
    possibly stale one from VS Code. Started with the stale OLLAMA_MODELS, Ollama would read and write the old
    folder, which is how a deleted model folder can come back. Machine values first, then user values over them
    (user wins, as on Windows). A variable no saved scope sets keeps its process value (a launcher exported it).
    """
    env = dict(os.environ if base is None else base)
    saved = scopes if scopes is not None else _live_scopes()
    for scope in ("machine", "user"):
        for name, value in (saved.get(scope) or {}).items():
            # Saved values may be REG_EXPAND_SZ text (%USERPROFILE%...): expanded so Ollama gets a real folder.
            env[name] = os.path.expandvars(value)
    return env


def resolve(env: dict | None = None, home: Path | None = None,
            files: tuple[Path, Path] | None = None, scopes: dict | None = None) -> tuple[Path, str]:
    """The model folder Ollama uses and its source, most trustworthy first.

    Order: what the server printed at its last start (what it actually used),
    then the app's Model location (what its next start will use), then the
    saved OLLAMA_MODELS (user, machine; this process's copy only when neither
    is set), then the per-user default. Each reader fails
    alone: a locked database or an unreadable log just moves to the next.
    """
    explicit_env = env is not None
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
    except (OSError, sqlite3.Error, ValueError) as exc:
        # The app database is optional: absent (OSError) or locked (OperationalError) is normal and, being read on
        # every call, flooded errors.log, so those two are not logged. A damaged file or bad value still is.
        # Narrowed from Exception so a programming error surfaces instead of reading as "no folder".
        if not isinstance(exc, (OSError, sqlite3.OperationalError)):
            from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

            crash.note(f"active_store models folder from the app database ({db})", exc)
        value = None
    if value:
        return Path(value), SOURCE_APP
    # Fix: this read the raw process OLLAMA_MODELS, which is a snapshot taken when the parent program (VS Code)
    # started and can name a folder the owner moved away from. The saved scopes outrank it (env_folders_in_force).
    in_force = env_folders_in_force(env, _scopes_for(env if explicit_env else None, scopes))
    if in_force:
        return Path(in_force[0]), SOURCE_ENV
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
              files: tuple[Path, Path] | None = None, scopes: dict | None = None,
              legacy: Path | None = None) -> list[str]:
    """Every folder any source names for Ollama (server log, app setting, saved variables, the old app's
    settings file), not only the winner.

    Why: ``resolve`` returns the one the server printed at its LAST start. The app setting or the variable may
    already name another folder that Ollama reads at its NEXT start; deleting or moving that one whole would
    break the next start. Callers protect all of them. Each reader fails alone, like ``resolve``.

    *legacy*: the old app's ``settings.json``. None with *files* given reads none (tests describe their own
    world); None without *files* reads this PC's (``legacy_settings.default_path``).
    """
    explicit_env = env is not None
    env = dict(os.environ if env is None else env)
    home = home or Path(os.path.expanduser("~"))
    # The old settings file is looked up only for a real run: injected files mean a test's own world.
    if legacy is None and files is None:
        legacy = legacy_settings.default_path(env)
    db, log = files or _app_files(env, home)
    named: list[str | None] = []
    try:
        named.append(model_store.expand_folder((read_server_log(log).get("server") or {}).get("OLLAMA_MODELS")))
    except OSError:
        # No server log yet is normal on a fresh install; the next read covers the app database.
        pass
    try:
        named.append(model_store.expand_folder((read_app_settings(db).get("app") or {}).get("models")))
    except (OSError, sqlite3.Error, ValueError) as exc:
        # The app database is optional (absent or locked is normal); anything else is a damaged file worth a trace.
        # Narrowed from Exception: a programming error here should surface, not vanish.
        from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

        crash.note(f"active_store app database models folder read ({db})", exc)
    # Fix (a leftover model folder could not be deleted): this appended the raw process OLLAMA_MODELS. The hub runs
    # with VS Code's environment, which still held the old folder after the saved variable moved to another drive,
    # so the old one was "protected" and every Delete was refused as "the store Ollama uses" while the card said it
    # was not in use. Now the saved scopes decide; the process copy counts only when neither is set.
    named.extend(env_folders_in_force(env, _scopes_for(env if explicit_env else None, scopes)))
    # Fix (the setup warning and Delete disagreed): the setup check counted the old app's settings.json as a
    # setting that names a folder, so it warned "keep it", while Delete here did not protect that folder. Both now
    # read the file through legacy_settings, so a folder the file names is protected exactly while it is warned about.
    named.append(model_store.expand_folder(legacy_settings.read_location(legacy)))
    return [n for n in named if n]
