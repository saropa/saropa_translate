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

import json
import os
import time
from collections.abc import Callable
from pathlib import Path

from .items import FIXABLE, RESTART_OLLAMA, FixRefused, ProcessController, SetupContext, SetupItem
from .tools import command_text, start_command

# Exact executable names that make up a running Ollama on Windows, in the order they are ended:
# the tray app first (it would otherwise start a new server the moment the server is ended),
# then the server and its runner processes. One place for both the match and the preview text.
OLLAMA_IMAGES = ("ollama app.exe", "ollama.exe")
# How long to wait for the ended programs to be gone before starting again, and how often to look.
EXIT_WAIT_SECONDS = 15.0
EXIT_POLL_SECONDS = 0.5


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
            restart_at = index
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


def restart(ctx: SetupContext, args: dict) -> None:
    """The fixer: refuse while a job runs, quit Ollama, start it again with ``args["argv"]``.

    Raises ``FixRefused`` (plain sentence) or another error (generic failure); ``apply`` turns
    both into an outcome. Called only after the confirmation and the go-ahead record.
    """
    # A missing piece is a programming error (the item is offered only with both); fail loudly.
    if ctx.process_controller is None or ctx.command_runner is None:
        raise RuntimeError("no process controller")
    # A running translation (or a download the helper made) would be killed with the server:
    # refuse, never end it. Checked at click time, since a job may have started since the check.
    if ctx.job_running is not None and ctx.job_running():
        raise FixRefused("setup.fix.restart_job_running")
    quit_ollama(ctx.process_controller)
    # Start with the variables as the registry holds them now (see the helper).
    _adopt_live_user_env(ctx)
    ctx.command_runner.spawn(list(args["argv"]))
