"""Tool prerequisites: install, upgrade and start, after the user's click.

Why: the old translation scripts provisioned what a run needed. They checked
for Ollama, started ``ollama serve`` when the server was down and pulled the
model when it was missing. The owner expects the hub to do at least that,
always with the user's permission (owner request 2026-11-29, ruling R30).
This module builds the setup items for those prerequisites. ``fixes``
carries them out only after a click or a typed yes.

Installs and upgrades go through winget, the Windows package manager, from
its own ``winget`` source and only for the package ids below. Without winget
(or on macOS) the same step is shown as instructions. Every command is shown
in full in the preview before the click.
"""
from __future__ import annotations

from pathlib import Path

from . import instructions as ins
from .items import FIXABLE, INSTRUCTIONS, OK, RUN_INSTALLER, START_OLLAMA, UNKNOWN, SetupContext, SetupItem

# winget package ids, one place each.
OLLAMA_PACKAGE = "Ollama.Ollama"
PYTHON_PACKAGE = "Python.Python.3.14"
WINGET = "winget"
# Flags for an unattended run. The agreements are accepted on the user's
# behalf, which is why the preview names them before the click.
_WINGET_FLAGS = ("--exact", "--source", "winget", "--accept-package-agreements",
                 "--accept-source-agreements", "--disable-interactivity")
# The Ollama tray app, which starts and keeps the server running (Windows).
OLLAMA_APP = "ollama app.exe"


def winget_install(package_id: str) -> list[str]:
    """The install command for *package_id*."""
    return [WINGET, "install", "--id", package_id, *_WINGET_FLAGS]


def winget_upgrade(package_id: str) -> list[str]:
    """The upgrade command for *package_id*."""
    return [WINGET, "upgrade", "--id", package_id, *_WINGET_FLAGS]


def command_text(argv: list[str]) -> str:
    """*argv* as one line a person can paste; arguments with spaces are quoted."""
    return " ".join(f'"{a}"' if " " in a else a for a in argv)


def _winget(ctx: SetupContext, plat: str) -> bool:
    """True when the hub can run winget here: Windows, winget on PATH, a runner."""
    # winget exists only on Windows; the runner is what actually starts it.
    return (plat == "windows" and ctx.command_runner is not None and ctx.which is not None
            and bool(ctx.which(WINGET)))


def _installer_item(ctx: SetupContext, item_id: str, detail: str, params: dict,
                    argv: list[str], needs_restart: str | None) -> SetupItem:
    """A fixable winget item, with its full command in the preview."""
    preview = [ctx.t("setup.preview.run", command=command_text(argv)),
               ctx.t("setup.preview.winget_agreements"),
               ctx.t("setup.preview.winget_download")]
    # Some installs only take effect for programs started after them.
    if needs_restart:
        preview.append(ctx.t(needs_restart))
    return SetupItem(item_id, FIXABLE, detail, params, preview=preview,
                     fix_kind=RUN_INSTALLER, fix_args={"argv": argv})


def ollama_items(ctx: SetupContext, plat: str, profile: dict, ok_section: bool) -> list[SetupItem]:
    """Ollama installed (install it), up to date (upgrade it), server running (start it)."""
    ollama = profile.get("ollama") or {}
    # The probe failed: nothing about Ollama is known.
    if not ok_section:
        return [SetupItem("ollama.installed", UNKNOWN, "setup.ollama.unknown")]
    if not ollama.get("installed"):
        manual = ins.install_ollama(ctx, plat)
        # winget available: install after the click; else the download page.
        if _winget(ctx, plat):
            return [_installer_item(ctx, "ollama.installed", "setup.ollama.missing", {},
                                    winget_install(OLLAMA_PACKAGE), None)]
        return [SetupItem("ollama.installed", INSTRUCTIONS, "setup.ollama.missing",
                          instructions=manual)]
    version = str(ollama.get("version") or "")
    out = [SetupItem("ollama.installed", OK, "setup.ollama.installed", {"version": version})]
    out.extend(_upgrade_items(ctx, plat, "ollama.update", OLLAMA_PACKAGE, version,
                              "setup.instr.restart_ollama.windows"))
    out.append(_running_item(ctx, plat, ollama))
    return out


def _upgrade_items(ctx: SetupContext, plat: str, item_id: str, package_id: str, current: str,
                   restart_key: str | None) -> list[SetupItem]:
    """An upgrade item when the user asked for updates and the package manager offers one."""
    # Updates are looked up only on request (setup check --updates): the
    # lookup asks winget's online source.
    if ctx.upgrade_available is None:
        return []
    newer = ctx.upgrade_available(package_id)
    # Up to date, or the package manager does not know the package.
    if not newer:
        return [SetupItem(item_id, OK, "setup.update.current", {"package": package_id,
                                                               "version": current})]
    params = {"package": package_id, "version": current, "newer": newer}
    argv = winget_upgrade(package_id)
    manual = [ctx.t("setup.instr.run", command=command_text(argv))]
    if _winget(ctx, plat):
        return [_installer_item(ctx, item_id, "setup.update.available", params, argv,
                                restart_key)]
    return [SetupItem(item_id, INSTRUCTIONS, "setup.update.available", params,
                      instructions=manual)]


def start_command(plat: str, ollama: dict) -> list[str] | None:
    """The command that starts the Ollama server for this install, or None when unknown.

    Windows: ``ollama serve`` from the probed executable, so its output can be sent to a log file in the tool's
    logs folder (the tray app ignores that and writes its own ``server.log`` under the system drive, which is the
    log growth this avoids); the tray app only when no executable is known. macOS: ``open -a Ollama``.
    """
    if plat == "macos":
        return ["open", "-a", "Ollama"]
    exe = ollama.get("executable")
    # Fix: the tray app used to come first, so a start through the tool still wrote multi-gigabyte logs to the
    # system drive. The server itself is started whenever its program is known, with its output redirected.
    if exe:
        return [str(exe), "serve"]
    install_dir = ollama.get("install_dir")
    # No executable known: the tray app is still a way to start Ollama.
    if install_dir and (Path(install_dir) / OLLAMA_APP).is_file():
        return [str(Path(install_dir) / OLLAMA_APP)]
    return None


def _running_item(ctx: SetupContext, plat: str, ollama: dict) -> SetupItem:
    """The Ollama server answers on 127.0.0.1; if not, start it after the click."""
    # No live probe in this context: the server state is unknown.
    up = ctx.ollama_up() if ctx.ollama_up is not None else None
    # No probe, or the probe could not ask (no go-ahead): unknown, never fixable.
    if up is None:
        return SetupItem("ollama.running", UNKNOWN, "setup.ollama.running_unknown")
    if up:
        return SetupItem("ollama.running", OK, "setup.ollama.running")
    argv = start_command(plat, ollama)
    # The executable is unknown: say how to start it by hand.
    if argv is None or ctx.command_runner is None:
        key = ("setup.instr.start_ollama.windows" if plat == "windows"
               else "setup.instr.start_ollama.macos")
        return SetupItem("ollama.running", INSTRUCTIONS, "setup.ollama.not_running",
                         instructions=[ctx.t(key)])
    return SetupItem("ollama.running", FIXABLE, "setup.ollama.not_running",
                     preview=[ctx.t("setup.preview.start", command=command_text(argv)),
                              ctx.t("setup.preview.start_local")],
                     fix_kind=START_OLLAMA, fix_args={"argv": argv})


def python_items(ctx: SetupContext, plat: str, version: str, old: bool) -> list[SetupItem]:
    """Python new enough; when old, install Python 3.14 with winget after the click."""
    # Recent enough: nothing to do.
    if not old:
        return [SetupItem("python.version", OK, "setup.python.ok", {"version": version})]
    manual = ins.install_python(ctx, plat)
    if _winget(ctx, plat):
        return [_installer_item(ctx, "python.version", "setup.python.old", {"version": version},
                                winget_install(PYTHON_PACKAGE), "setup.preview.python_restart")]
    return [SetupItem("python.version", INSTRUCTIONS, "setup.python.old", {"version": version},
                      instructions=manual)]
