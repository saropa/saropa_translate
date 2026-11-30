"""Instruction lines for setup items the hub does not change itself (WS22 task 4).

Why a module of its own: anything needing administrator rights is shown as
instructions with the exact command or click path, never run (owner ruling
R30). Keeping every such text builder here makes it easy to check that no
code path for these items calls a writer: this module only renders lines.

Each function returns rendered lines (through the context's localizer,
catalog area ``setup``). Windows is the target platform; macOS lines exist
where the hub's WS18 probes cover macOS.
"""
from __future__ import annotations

from .items import SetupContext

# Registry keys that hold environment variables, one place each (Windows).
MACHINE_ENV_KEY = r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment"
USER_ENV_KEY = r"HKCU\Environment"
# The address Ollama listens on when it is not exposed (local only).
LOCAL_HOST = "127.0.0.1:11434"


def _windows(ctx: SetupContext, plat: str) -> bool:
    """True when the Windows text applies; other platforms get the macOS (POSIX) text."""
    return plat == "windows"


def restart_ollama(ctx: SetupContext, plat: str) -> str:
    """How to restart Ollama so it reads new settings or variables."""
    # Ollama reads its variables only at start, on both platforms.
    if _windows(ctx, plat):
        return ctx.t("setup.instr.restart_ollama.windows")
    return ctx.t("setup.instr.restart_ollama.macos")


def admin_prompt(ctx: SetupContext) -> str:
    """How to open an administrator command prompt (Windows)."""
    return ctx.t("setup.instr.admin_prompt")


def machine_env_set(ctx: SetupContext, plat: str, name: str, value: str) -> list[str]:
    """Set a Machine-scope variable: needs administrator rights, so instructions only."""
    # Windows: setx /M writes the System scope and needs an elevated prompt.
    if _windows(ctx, plat):
        return [admin_prompt(ctx),
                ctx.t("setup.instr.machine_env.set", name=name, value=value),
                ctx.t("setup.instr.machine_env.or_remove", regkey=MACHINE_ENV_KEY, name=name),
                restart_ollama(ctx, plat)]
    # macOS has no Machine scope in the profile; launchctl sets the GUI session value.
    return [ctx.t("setup.instr.launchctl.set", name=name, value=value),
            restart_ollama(ctx, plat)]


def machine_env_remove(ctx: SetupContext, plat: str, name: str) -> list[str]:
    """Remove a Machine-scope variable (administrator rights, instructions only)."""
    # Windows: delete the value from the System environment key in an elevated prompt.
    if _windows(ctx, plat):
        return [admin_prompt(ctx),
                ctx.t("setup.instr.machine_env.remove", regkey=MACHINE_ENV_KEY, name=name)]
    return [ctx.t("setup.instr.launchctl.unset", name=name)]


def user_env_remove(ctx: SetupContext, plat: str, name: str) -> list[str]:
    """Remove a user-scope variable; no administrator rights needed."""
    # Windows: the per-user environment key, no elevation needed.
    if _windows(ctx, plat):
        return [ctx.t("setup.instr.user_env.remove", regkey=USER_ENV_KEY, name=name)]
    return [ctx.t("setup.instr.launchctl.unset", name=name)]


def user_env_set(ctx: SetupContext, plat: str, name: str, value: str) -> list[str]:
    """Set a user-scope variable by hand (shown when the hub has no writer)."""
    # Windows: setx without /M writes the user scope.
    if _windows(ctx, plat):
        return [ctx.t("setup.instr.user_env.set", name=name, value=value),
                restart_ollama(ctx, plat)]
    return [ctx.t("setup.instr.launchctl.set", name=name, value=value),
            restart_ollama(ctx, plat)]


def sysmem_fallback(ctx: SetupContext, plat: str) -> list[str]:
    """D10: NVIDIA Sysmem Fallback Policy; a driver setting behind administrator rights."""
    # Only the Windows NVIDIA driver has this policy; the WS18 gap fires only there.
    return [ctx.t("setup.instr.sysmem.open"),
            ctx.t("setup.instr.sysmem.set"),
            ctx.t("setup.instr.sysmem.apply"),
            restart_ollama(ctx, plat)]


def network_exposure(ctx: SetupContext, plat: str, app_expose: bool,
                     host_scopes: list[str]) -> list[str]:
    """Stop Ollama accepting connections from other machines.

    *host_scopes* lists the scopes (``machine``, ``user``) whose
    ``OLLAMA_HOST`` binds every interface. A Machine-scope value needs
    administrator rights; the app switch and a user-scope value do not.
    """
    lines: list[str] = []
    # The app's own switch: a click path in its settings window.
    if app_expose or not host_scopes:
        key = ("setup.instr.network.app.windows" if _windows(ctx, plat)
               else "setup.instr.network.app.macos")
        lines.append(ctx.t(key))
    # A System variable can only be removed from an elevated prompt.
    if "machine" in host_scopes:
        lines.extend(machine_env_remove(ctx, plat, "OLLAMA_HOST"))
    # A user variable needs no elevation.
    if "user" in host_scopes:
        lines.extend(user_env_remove(ctx, plat, "OLLAMA_HOST"))
    lines.append(ctx.t("setup.instr.network.check", host=LOCAL_HOST))
    lines.append(restart_ollama(ctx, plat))
    return lines


def pull_command(ctx: SetupContext, tag: str, size_text: str) -> list[str]:
    """Download a model by hand (shown when the hub has no download client)."""
    return [ctx.t("setup.instr.pull", tag=tag, size=size_text)]


def free_space(ctx: SetupContext, size_text: str, free_text: str) -> str:
    """The model store drive lacks room for a download."""
    return ctx.t("setup.instr.free_space", size=size_text, free=free_text)


def set_key(ctx: SetupContext, engine: str) -> list[str]:
    """Store an engine's API key: only through the key store (C13), with hidden input."""
    # Keys never pass through a fix or a command-line argument (R26).
    return [ctx.t("setup.instr.keys.set", engine=engine)]


def choose_model(ctx: SetupContext) -> list[str]:
    """No model is selected yet."""
    return [ctx.t("setup.instr.choose_model")]


def install_ollama(ctx: SetupContext, plat: str) -> list[str]:
    """Ollama is missing; its installer is the user's to run."""
    key = ("setup.instr.install_ollama.windows" if _windows(ctx, plat)
           else "setup.instr.install_ollama.macos")
    return [ctx.t(key)]


def install_python(ctx: SetupContext, plat: str) -> list[str]:
    """Python is older than the hub needs."""
    key = ("setup.instr.install_python.windows" if _windows(ctx, plat)
           else "setup.instr.install_python.macos")
    return [ctx.t(key)]


def install_nvidia_driver(ctx: SetupContext) -> list[str]:
    """nvidia-smi is missing (Windows): it ships with the NVIDIA driver."""
    return [ctx.t("setup.instr.nvidia_driver")]


def _parts(current: str, parts: list[str] | None) -> str:
    """The store subfolders to name: those found on disk, else blobs and manifests of *current*."""
    # A folder not on this disk still gets the two core names, never the folder itself.
    if not parts:
        sep = "\\" if "\\" in current else "/"
        base = current.rstrip("\\/")
        parts = [f"{base}{sep}blobs", f"{base}{sep}manifests"]
    return ", ".join(parts)


def move_store(ctx: SetupContext, plat: str, current: str, target: str,
               machine_scope: bool, parts: list[str] | None = None) -> list[str]:
    """Move the model store to another folder (the drive recommendation, C10).

    Moving gigabytes of weights while Ollama runs breaks it, and the
    variable may sit in the Machine scope, so this is always instructions.
    Only the store subfolders (*parts*) are named: the store folder can be
    the Ollama install folder, which holds ollama.exe and its uninstaller.
    """
    lines = [ctx.t("setup.instr.move_store.stop"),
             ctx.t("setup.instr.move_store.move", current=current, target=target,
                   parts=_parts(current, parts))]
    # Where the variable lives decides whether elevation is needed.
    if machine_scope:
        lines.extend(machine_env_set(ctx, plat, "OLLAMA_MODELS", target))
    else:
        lines.extend(user_env_set(ctx, plat, "OLLAMA_MODELS", target))
    return lines


def move_store_out_of_project(ctx: SetupContext, plat: str, current: str,
                              parts: list[str] | None = None) -> list[str]:
    """The model store in use sits inside a source project: move its subfolders out, never the project."""
    return [ctx.t("setup.instr.move_store.stop"),
            ctx.t("setup.instr.move_store.out_of_project", current=current,
                  parts=_parts(current, parts)),
            restart_ollama(ctx, plat)]


def remove_project_variable(ctx: SetupContext, plat: str, scope: str, current: str) -> list[str]:
    """An OLLAMA_MODELS value names a source project but is not the store in use: remove the variable.

    Why: a stale Machine value naming a project folder was answered with
    "move the folder", which would have moved the project. The variable is
    the problem, so only the variable is removed; the folder is never named
    as something to move or delete.
    """
    lines = [ctx.t("setup.instr.env_project.keep_folder", path=current)]
    # Machine scope: an elevated prompt; user scope: no elevation; process: the launcher.
    if scope == "machine":
        lines.extend(machine_env_remove(ctx, plat, "OLLAMA_MODELS"))
    elif scope == "user":
        lines.extend(user_env_remove(ctx, plat, "OLLAMA_MODELS"))
    else:
        lines.append(ctx.t("setup.instr.env_project.process"))
    lines.append(restart_ollama(ctx, plat))
    return lines


def from_profile(ctx: SetupContext, fix_text: str) -> list[str]:
    """A WS18 gap without a dedicated setup item: its own "what to do" text."""
    # The text is already localized: WS18 renders it from the ``profile`` catalog area.
    return [ctx.t("setup.instr.from_profile", fix=fix_text)]
