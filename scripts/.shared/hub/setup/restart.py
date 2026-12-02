"""Restart Ollama: quit the running Ollama and start it again, after the owner's click.

Why: Ollama reads OLLAMA_MODELS (and its other variables) only when it starts, so after the
Set Model Folder fix the only open step was "quit Ollama from its tray icon and start it
again". This module is that step as one fix kind, ``RESTART_OLLAMA``, run through the same
``setup fix`` path as every other fix (one confirmation gate, one log, the CLI and both
screens share it).

Safety rules, each pinned by a test:

* Only programs whose executable name is exactly one of ``OLLAMA_IMAGES`` are ended. The
  match is on the whole name (case-insensitive, as Windows treats names), never a substring,
  so ``ollama-helper.exe`` or a script named after Ollama is never touched.
* A running translation job is never ended: the restart refuses with a plain sentence.
* Windows only. Other platforms keep the instruction sentence (no process control there).
* The process controller and the start command are injected; tests never end a real process.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from collections.abc import Callable
from pathlib import Path

from hub.pc_profile import model_store

from .items import FIXABLE, RESTART_OLLAMA, FixRefused, ProcessController, SetupContext, SetupItem
from .tools import command_text, start_command

# Exact executable names that make up a running Ollama on Windows, in the order they are ended:
# the tray app first (it would otherwise start a new server the moment the server is ended),
# then the server and its runner processes. One place for both the match and the preview text.
OLLAMA_IMAGES = ("ollama app.exe", "ollama.exe")
# How long to wait for the ended programs to be gone before starting again, and how often to look.
EXIT_WAIT_SECONDS = 15.0
EXIT_POLL_SECONDS = 0.5
# How long to wait for the new server to print its start line (it lists its settings when it starts),
# and how often to look. Bounded: past it the result is "could not confirm yet", never a failure.
START_WAIT_SECONDS = 20.0
START_POLL_SECONDS = 1.0
# The proof states; one place each (the screens read them from the result, never re-derive them).
STATE_MATCH = "match"
STATE_USES = "uses"
STATE_MISMATCH = "mismatch"
STATE_UNCONFIRMED = "unconfirmed"


def restart_argv(ctx: SetupContext, plat: str, profile: dict) -> list[str] | None:
    """The command that starts Ollama again, or None when the restart button must not be offered.

    Offered only on Windows, with a process controller and a command runner, and a known way to
    start Ollama; anything less leaves the instruction sentence (a button that cannot work is
    never drawn, the same rule every other fix follows).
    """
    # Process control is implemented for Windows only.
    if plat != "windows" or ctx.process_controller is None or ctx.command_runner is None:
        return None
    return start_command(plat, profile.get("ollama") or {})


def restart_item(ctx: SetupContext, plat: str, profile: dict, item_id: str, detail: str,
                 params: dict, lines: list[str] | None = None) -> SetupItem | None:
    """The fixable "Restart Ollama" item for a card whose only open step is the restart, or None.

    None means the button cannot be offered here (not Windows, no process control, no known start
    command), and the caller keeps its instruction sentence about the tray icon: that sentence is
    shown only when the button is not. *lines* are the card's other steps (advice, a folder to
    paste); the one extra line says why a restart is needed, so the button's purpose is clear
    without repeating the confirmation text.
    """
    argv = restart_argv(ctx, plat, profile)
    if argv is None:
        return None
    # What the click does, in the words the confirmation shows. The job warning is stated here,
    # before the click, because the restart ends a download or translation that is running.
    preview = [ctx.t("setup.preview.restart_quit", names=" and ".join(OLLAMA_IMAGES)),
               ctx.t("setup.preview.start", command=command_text(argv)),
               ctx.t("setup.preview.restart_stops")]
    return SetupItem(item_id, FIXABLE, detail, params, preview=preview,
                     instructions=[*(lines or []), ctx.t("setup.instr.restart_why")],
                     fix_kind=RESTART_OLLAMA,
                     fix_args={"argv": argv, "images": list(OLLAMA_IMAGES)})


def matching(processes: list[tuple[int, str]], image: str) -> list[int]:
    """Process ids whose executable name is exactly *image* (whole name, case-insensitive).

    Why exact equality: the Windows task list gives the bare executable name, and a loose match
    ("contains ollama") would also end other programs, such as a helper or an editor window.
    """
    return [pid for pid, name in processes if name.lower() == image.lower()]


def quit_ollama(controller: ProcessController, *, sleep: Callable[[float], None] = time.sleep,
                clock: Callable[[], float] = time.monotonic) -> list[int]:
    """End every Ollama process (exact names only) and wait until they are gone; return the ids ended.

    Raises ``FixRefused`` when one cannot be ended or is still running after the wait, so the
    card says so instead of starting a second Ollama beside the old one.
    """
    ended: list[int] = []
    for image in OLLAMA_IMAGES:
        # Listed again for each image: ending the tray app can change what is left.
        for pid in matching(controller.list_processes(), image):
            try:
                controller.terminate(pid)
            except OSError as exc:
                raise FixRefused("setup.fix.restart_cannot_quit", {"name": image,
                                                                  "error": type(exc).__name__}) from exc
            ended.append(pid)
    deadline = clock() + EXIT_WAIT_SECONDS
    # Starting again while the old server still holds the port would leave it on the old variable.
    while any(matching(controller.list_processes(), image) for image in OLLAMA_IMAGES):
        if clock() >= deadline:
            raise FixRefused("setup.fix.restart_still_running")
        sleep(EXIT_POLL_SECONDS)
    return ended


def restarted_after_env_write(log_path: Path | None) -> bool:
    """True when the fix log shows a Restart Ollama applied after the last OLLAMA_MODELS write.

    Why: the stored profile's process scope is the environment of the program that probed the PC
    (the hub or the editor), so it keeps the old OLLAMA_MODELS for as long as that program lives;
    restarting Ollama cannot change it. Without this, the card re-checked after a successful restart
    showed the same Restart Ollama button again. The log is the hub's own record of what it did, read
    by line order (no clock needed). A missing or unreadable log means "not restarted".
    """
    if log_path is None or not Path(log_path).is_file():
        return False
    write_at = restart_at = -1
    try:
        lines = Path(log_path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    for index, line in enumerate(lines):
        try:
            rec = json.loads(line)
        except ValueError:
            # A damaged line is skipped, never fatal for a check.
            continue
        if not isinstance(rec, dict) or rec.get("event") != "fix" or rec.get("result") != "applied":
            continue
        if rec.get("fix_kind") == RESTART_OLLAMA:
            # A restart whose new server took another folder settled nothing: the card keeps offering
            # Restart Ollama, so its mismatch sentence always has the button beside it.
            # An earlier good restart is canceled too (-1), since the newest one is what counts.
            restart_at = -1 if rec.get("verified") == STATE_MISMATCH else index
        elif rec.get("fix_kind") == "set_user_env" and (rec.get("args") or {}).get("name") == "OLLAMA_MODELS":
            write_at = index
    return restart_at > write_at


def _adopt_live_user_env(ctx: SetupContext) -> None:
    """Copy the live OLLAMA_* user variables into this program's environment, so the new Ollama inherits them.

    Why: a started program inherits the environment of its parent. This program may itself hold the
    old OLLAMA_MODELS (it was started before the write), and that copy would override the value the
    restart is meant to apply. Only OLLAMA_ names are copied; nothing else is touched.
    """
    if ctx.live_user_env is None:
        return
    for name, value in ctx.live_user_env().items():
        if name.upper().startswith("OLLAMA_") and isinstance(value, str):
            os.environ[name] = value


def fingerprint(marker: str | None) -> str | None:
    """A short stable id of a server-start marker, so a later check can tell "still the old start".

    Why a hash: the marker is a whole log line (long, with quotes); the Re-check passes this id on a
    command line instead.
    """
    if marker is None:
        return None
    return hashlib.sha1(marker.encode("utf-8", errors="replace")).hexdigest()[:16]


def expected_folder(ctx: SetupContext) -> str | None:
    """The model folder the restart is meant to apply: the live User OLLAMA_MODELS, or None when unknown.

    Why the live registry value: it is what the Set Model Folder fix just wrote and what the new
    Ollama inherits (see ``_adopt_live_user_env``); the stored profile is stale until re-probed.
    """
    if ctx.live_user_env is None:
        return None
    for name, value in ctx.live_user_env().items():
        if name.upper() == "OLLAMA_MODELS" and isinstance(value, str):
            return model_store.expand_folder(value)
    return None


def classify(expected: str | None, folder: str | None) -> str:
    """The proof state for the folder the new server printed: match, uses, mismatch or unconfirmed.

    ``unconfirmed``: no start line to read yet. ``uses``: the server printed a folder but no folder
    was expected to compare with (nothing to call right or wrong). ``mismatch``: the server took a
    different folder than the one just written (case and trailing slash are ignored).
    """
    if folder is None:
        return STATE_UNCONFIRMED
    if not expected:
        return STATE_USES
    return STATE_MATCH if model_store.same_folder(expected, folder) else STATE_MISMATCH


def _newest_start(ctx: SetupContext) -> tuple[str | None, str | None]:
    """The newest start in Ollama's log, or ``(None, None)`` when it cannot be read.

    Why swallow errors: the proof is extra information; a locked or unreadable log must leave the
    restart result "could not confirm yet", never turn a restart that worked into a failure.
    """
    if ctx.server_start is None:
        return None, None
    try:
        return ctx.server_start()
    except OSError:
        return None, None


def verify_after_restart(ctx: SetupContext, before: str | None, expected: str | None) -> dict | None:
    """Wait (bounded) for the new server's start line and report which folder it took; None without a log reader.

    *before* is the fingerprint of the newest start seen before the restart: a start with that
    fingerprint is the OLD server, never the proof. No new start within ``START_WAIT_SECONDS`` gives
    ``unconfirmed`` (the server may still be starting; the Re-check reads the log again).
    """
    if ctx.server_start is None:
        return None
    sleep, clock = ctx.verify_wait or (time.sleep, time.monotonic)
    deadline = clock() + START_WAIT_SECONDS
    marker = folder = None
    while True:
        marker, folder = _newest_start(ctx)
        # A start line that is not the pre-restart one is the new server's.
        if marker is not None and fingerprint(marker) != before:
            break
        if clock() >= deadline:
            marker = folder = None
            break
        sleep(START_POLL_SECONDS)
    return {"state": classify(expected, folder), "folder": folder, "expected": expected, "since": before}


def verify_now(ctx: SetupContext, expected: str | None, since: str | None) -> dict:
    """The Re-check: one look at the log, no waiting; the same result shape as ``verify_after_restart``.

    *since* is the fingerprint from the restart's result, so an old start is still not taken for the new one.
    """
    marker, folder = _newest_start(ctx)
    if marker is None or fingerprint(marker) == since:
        folder = None
    return {"state": classify(expected, folder), "folder": folder, "expected": expected, "since": since}


def follow_up_line(ctx: SetupContext, follow_up: dict) -> tuple[str, str]:
    """``(level, sentence)`` for a proof result; the one place its words and levels are decided.

    Levels: ``ok`` (match or uses: a plain success), ``neutral`` (could not confirm yet: a fact, not a
    warning; the screens give it a Re-check) and ``attention`` (mismatch: the sentence names the fix).
    """
    state = follow_up.get("state")
    folder = follow_up.get("folder") or ""
    expected = follow_up.get("expected") or ""
    if state == STATE_MISMATCH:
        return "attention", ctx.t("setup.fix.restart_mismatch", folder=folder, expected=expected)
    if state == STATE_UNCONFIRMED:
        return "neutral", ctx.t("setup.fix.restart_unconfirmed")
    return "ok", ctx.t("setup.fix.restart_uses", folder=folder)


def restart(ctx: SetupContext, args: dict) -> dict | None:
    """The fixer: refuse while a job runs, quit Ollama, start it again with ``args["argv"]``.

    Returns the proof of the model folder the new server took (see ``verify_after_restart``), or
    None when this install cannot read Ollama's log. Raises ``FixRefused`` (plain sentence) or
    another error (generic failure); ``apply`` turns both into an outcome. Called only after the
    confirmation and the go-ahead record.
    """
    # A missing piece is a programming error (the item is offered only with both); fail loudly.
    if ctx.process_controller is None or ctx.command_runner is None:
        raise RuntimeError("no process controller")
    # A running translation (or a download the helper made) would be killed with the server:
    # refuse, never end it. Checked at click time, since a job may have started since the check.
    if ctx.job_running is not None and ctx.job_running():
        raise FixRefused("setup.fix.restart_job_running")
    # The old server's newest start, noted before it is ended, so the proof can tell the new start from it.
    before = fingerprint(_newest_start(ctx)[0])
    quit_ollama(ctx.process_controller)
    # Start with the variables as the registry holds them now (see the helper).
    _adopt_live_user_env(ctx)
    ctx.command_runner.spawn(list(args["argv"]))
    return verify_after_restart(ctx, before, expected_folder(ctx))
