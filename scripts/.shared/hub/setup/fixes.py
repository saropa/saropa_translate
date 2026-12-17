"""Fix on click: apply one setup item's fix after confirmation, and log it (WS22 tasks 2-3).

Rules (owner ruling R30, WS22 plan):

* Nothing runs before the click. ``apply`` refuses unless ``confirmed_by``
  is ``"click"`` (the setup screen button) or ``"cli"`` (the owner typed
  the confirmation of ``setup fix``). An agent never confirms on the owner's
  behalf (contributor rule 1).
* ``apply`` re-runs the checks first and acts only on an item that is
  ``fixable`` now, so a stale screen cannot trigger a fix that no longer
  matches its preview.
* Every applied fix appends one JSON line to the fix log with what changed;
  without a log path nothing is applied. A model download first appends a
  go-ahead record (the click is the go-ahead for that one download, D1).
* Administrator-only changes are never fixable (see ``instructions``).

Writers come from the ``SetupContext``: tests pass fakes. ``WindowsEnvWriter``
is the real user-scope variable writer (LOCAL-VERIFY: only the owner's PC
can confirm it).
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from hub.pc_profile import legacy_settings

from . import restart as restart_fix
from .checks import check_all, find_item
from .items import (
    CONFIRMATIONS,
    CREATE_FOLDER,
    DOWNLOAD_MODEL,
    FIXABLE,
    MAKE_DEFAULT,
    RESTART_OLLAMA,
    RUN_INSTALLER,
    SET_USER_ENV,
    START_OLLAMA,
    UPDATE_LEGACY_SETTINGS,
    WRITE_SETTING,
    FixRefused,
    FixResult,
    SetupContext,
)
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# Log record kinds, one place each.
EVENT_GO_AHEAD = "go_ahead"
EVENT_FIX = "fix"
# Fixes that download or start something: each logs its go-ahead record
# before it acts (R30: the click is the go-ahead for that one action).
GO_AHEAD_KINDS = (DOWNLOAD_MODEL, RUN_INSTALLER, START_OLLAMA, RESTART_OLLAMA)
# Name of the fix log inside the hub logs folder.
LOG_FILE = "setup_fixes.jsonl"


def preview(item_id: str, *, profile: dict, settings: dict,
            context: SetupContext) -> list[str] | None:
    """The changes *item_id*'s fix would make, or None when it is not fixable now.

    Read only, like ``check_all``: the screens and ``setup fix --preview``
    call this before the click.
    """
    item = find_item(check_all(profile, settings, context), item_id)
    # Only fixable items have a preview; instructions are not changes the hub makes.
    if item is None or item.state != FIXABLE:
        return None
    return list(item.preview)


def apply(item_id: str, confirmed_by: str, *, profile: dict, settings: dict,
          context: SetupContext) -> FixResult:
    """Apply the fix for *item_id* after the user confirmed it (C16 ``apply``).

    Returns a ``FixResult``; never raises for a refusal or a failed fixer,
    so the screen can always show an outcome.
    """
    # The one gate every fix passes: no confirmation, no change.
    if confirmed_by not in CONFIRMATIONS:
        return FixResult(item_id, False, "setup.fix.refused_unconfirmed")
    item = find_item(check_all(profile, settings, context), item_id)
    # The item vanished (fixed elsewhere, or a wrong id): nothing to do.
    if item is None:
        return FixResult(item_id, False, "setup.fix.unknown_item", {"item_id": item_id})
    # Instructions, admin items, ok and unknown items are never acted on.
    if item.state != FIXABLE or item.needs_admin:
        return FixResult(item_id, False, "setup.fix.not_fixable",
                         {"item_id": item_id, "state": item.state})
    # Every change must be reviewable afterwards; no log, no change.
    if context.log_path is None:
        return FixResult(item_id, False, "setup.fix.no_log")

    base = {"time": context.clock(), "item_id": item_id, "fix_kind": item.fix_kind,
            "confirmed_by": confirmed_by}
    # D1/R30: a download, install or server start records its go-ahead before it acts.
    if item.fix_kind in GO_AHEAD_KINDS:
        try:
            _append(context.log_path, {**base, "event": EVENT_GO_AHEAD,
                                       **_loggable(item.fix_args)})
        except OSError as exc:
            # Without the go-ahead record the download must not start.
            return FixResult(item_id, False, "setup.fix.log_failed",
                             {"error": type(exc).__name__})
    follow_up = None
    try:
        # Only the restart returns something: the proof of the model folder the new server took.
        follow_up = _run(item.fix_kind, item.fix_args, context)
    except FixRefused as exc:
        # The fixer declined for a reason the person can act on (a job is running, a program would
        # not quit): nothing was started, a plain sentence is the outcome, and the refusal is logged.
        record = {**base, "event": EVENT_FIX, "result": "refused", "changes": list(item.preview),
                  "reason": exc.reason}
        try:
            _append(context.log_path, record)
        except OSError:
            record = None
        return FixResult(item_id, False, exc.reason, exc.params, log_record=record)
    except Exception as exc:  # noqa: BLE001 - every fixer failure becomes an outcome on screen
        record = {**base, "event": EVENT_FIX, "result": "failed", "changes": list(item.preview),
                  "error": type(exc).__name__}
        # Log the failure too; a log write error must not hide the fixer's error.
        try:
            _append(context.log_path, record)
        except OSError:
            record = None
        return FixResult(item_id, False, "setup.fix.failed",
                         {"item_id": item_id, "error": type(exc).__name__}, log_record=record)
    record = {**base, "event": EVENT_FIX, "result": "applied", "changes": list(item.preview),
              "args": _loggable(item.fix_args)}
    # The proof state goes in the record: a mismatch means the restart did not settle the folder, so
    # the check offers Restart Ollama again (see restart.restarted_after_env_write).
    if follow_up:
        record["verified"] = follow_up.get("state")
    try:
        _append(context.log_path, record)
    except OSError as exc:
        # The change happened; say so, and say the record could not be written.
        return FixResult(item_id, True, "setup.fix.applied_log_failed",
                         {"item_id": item_id, "error": type(exc).__name__},
                         changes=list(item.preview), follow_up=follow_up)
    # The restart has its own outcome sentence: "Fixed <id>." says nothing about what happened.
    ok_reason = "setup.fix.restarted" if item.fix_kind == RESTART_OLLAMA else "setup.fix.applied"
    return FixResult(item_id, True, ok_reason, {"item_id": item_id},
                     changes=list(item.preview), log_record=record, follow_up=follow_up)


def _run(kind: str | None, args: dict, ctx: SetupContext) -> dict | None:
    """Carry out one fix kind through ``FIX_HANDLERS``; raise on failure (``apply`` turns it into a result).

    Returns the restart's folder proof, None for every other kind. Why a table: each kind is
    handled in exactly one place, so ``test_setup_fix_kinds`` can prove that no kind is unhandled
    or handled twice.
    """
    handler = FIX_HANDLERS.get(kind or "")
    # A kind with no handler here (or none at all) is a bug in a check, never silently skipped.
    if handler is None:
        raise ValueError(f"unknown fix kind {kind!r}")
    return handler(args, ctx)


def _fix_create_folder(args: dict, ctx: SetupContext) -> None:
    """Create a hub folder (or the missing model store folder)."""
    Path(args["path"]).mkdir(parents=True, exist_ok=True)


def _fix_write_setting(args: dict, ctx: SetupContext) -> None:
    """A hub setting goes through the C15 change request, never a direct file edit."""
    if ctx.settings_writer is None:
        raise RuntimeError("no settings writer")
    ctx.settings_writer(args["key"], args["value"])


def _fix_set_user_env(args: dict, ctx: SetupContext) -> None:
    """A user-scope variable (Machine scope is never fixable)."""
    if ctx.env_writer is None:
        raise RuntimeError("no environment writer")
    ctx.env_writer.set_user(args["name"], args["value"])


def _fix_download_model(args: dict, ctx: SetupContext) -> None:
    """The download goes through the hub's client, never a shell command."""
    if ctx.pull_client is None:
        raise RuntimeError("no download client")
    ctx.pull_client.pull(args["tag"])


def _fix_run_installer(args: dict, ctx: SetupContext) -> None:
    """Install or upgrade with the package manager; a non-zero exit is a failure."""
    if ctx.command_runner is None:
        raise RuntimeError("no command runner")
    code = ctx.command_runner.run(list(args["argv"]))
    if code != 0:
        raise RuntimeError("the installer did not finish; its output above says why")


def _fix_start_ollama(args: dict, ctx: SetupContext) -> None:
    """Start the Ollama server detached, so it outlives this command."""
    if ctx.command_runner is None:
        raise RuntimeError("no command runner")
    _start_ollama(args, ctx)


def _fix_restart_ollama(args: dict, ctx: SetupContext) -> dict | None:
    """Quit Ollama (exact program names only) and start it again; refuses while a job runs."""
    return restart_fix.restart(ctx, args)


def _fix_update_legacy_settings(args: dict, ctx: SetupContext) -> None:
    """Point the old app's settings.json at the folder in use.

    The old app's settings.json named a folder the owner moved away from, which kept the model-folder
    warning up with no way to clear it. One value changes, after a backup copy beside the file. The
    backup name is the one the preview showed (apply re-ran the check just now); the fix log records it.
    """
    legacy_settings.write_location(Path(args["path"]), args["value"], backup=args.get("backup"))


# Every fix kind ``setup fix`` applies, one handler each (keys are exactly ``FIX_KINDS``).
FIX_HANDLERS = {
    CREATE_FOLDER: _fix_create_folder,
    WRITE_SETTING: _fix_write_setting,
    SET_USER_ENV: _fix_set_user_env,
    DOWNLOAD_MODEL: _fix_download_model,
    RUN_INSTALLER: _fix_run_installer,
    START_OLLAMA: _fix_start_ollama,
    RESTART_OLLAMA: _fix_restart_ollama,
    UPDATE_LEGACY_SETTINGS: _fix_update_legacy_settings,
}

# Fix kinds the Setup screen runs itself, as the named hub command, because they are one-click and
# reversible rather than confirmed hub fixes: ``setup fix`` never applies them (their item is neutral
# info, not fixable). Disjoint from ``FIX_HANDLERS``: a kind is handled in exactly one of the two.
SCREEN_RUN_KINDS = {MAKE_DEFAULT: ("engines", "make-default")}


# Seam: the pause between checks of a started server (tests replace it).
_sleep = time.sleep


def _start_ollama(args: dict, ctx: SetupContext) -> None:
    """Start the server and wait, under the start lock, until it answers or the time is up.

    Fix: the lock was released right after the program was launched, so a second start during the
    seconds before the server answers launched it again.
    """
    from hub import causes  # noqa: PLC0415
    from hub.engines import startguard  # noqa: PLC0415 - only a clicked start takes the lock

    # The same lock as ``engines ollama start``.
    with startguard.starting() as owned:
        if not owned:
            raise FixRefused("setup.fix.start_under_way")
        ctx.command_runner.spawn(list(args["argv"]))
        # A context with no probe cannot ask; the re-check after the fix then says the state.
        if ctx.ollama_up is None:
            return
        if not startguard.wait_until(lambda: ctx.ollama_up() is True, _sleep, ctx.start_progress):
            causes.report("ollama_no_answer")
            raise FixRefused("setup.fix.start_no_answer")


def _loggable(args: dict) -> dict:
    """Fix arguments safe to log: plain values and lists of text (no key is ever a fix argument)."""
    out: dict = {}
    for k, v in args.items():
        # A command line is logged whole, so the record says exactly what ran.
        if isinstance(v, list) and all(isinstance(x, str) for x in v):
            out[k] = list(v)
        elif isinstance(v, (str, int, float, bool)) or v is None:
            out[k] = v
    return out


def _append(path: Path, record: dict) -> None:
    """Append one JSON line to the fix log, creating its folder."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Append mode keeps earlier records; one line per record keeps the file greppable.
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def read_log(path: Path) -> list[dict]:
    """Every record of the fix log, oldest first (for review); empty when there is none."""
    path = Path(path)
    # No log yet: no fix was applied.
    if not path.is_file():
        return []
    out: list[dict] = []
    for line in safe_read.read_text(path, "fixes.read_log", encoding="utf-8").splitlines():
        # Skip blank lines left by an editor.
        if line.strip():
            out.append(safe_read.loads(line, "fixes.read_log"))
    return out


class WindowsEnvWriter:
    """User-scope environment variable writer: HKCU\\Environment plus a settings broadcast.

    LOCAL-VERIFY: the registry write and the WM_SETTINGCHANGE broadcast run
    only on Windows and are verified on the owner's PC. Running programs
    (Ollama among them) read the new value only after they restart; the
    preview says so.
    """

    def set_user(self, name: str, value: str) -> None:
        """Write *value* for *name* in the user scope; OSError on failure."""
        # Import here: winreg and windll exist only on Windows.
        if sys.platform != "win32":
            raise OSError("user-scope variables are written on Windows only")
        import ctypes
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0,
                            winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        # Single source of truth for the write: every screen and the CLI reach this method. The
        # broadcast below is what makes the change visible to programs started afterwards (Explorer
        # re-reads the user environment on WM_SETTINGCHANGE "Environment"); programs already running,
        # Ollama included, keep their old copy, which is why the outcome text ends with the tray restart.
        # Tell Explorer and new shells the environment changed (HWND_BROADCAST,
        # WM_SETTINGCHANGE, SMTO_ABORTIFHUNG, 5 s), so new programs see the value.
        result = ctypes.c_ulong()
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002,
                                                 5000, ctypes.byref(result))
