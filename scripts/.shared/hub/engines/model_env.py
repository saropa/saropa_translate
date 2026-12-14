"""Set or clear the user's OLLAMA_MODELS variable for the Folders and disk row, with an exact Undo.

Why: the row's Change and Use Default buttons act at once (owner ruling D1: the hub manages Ollama's model
folder; reversible actions run on the first click and offer Undo). Ollama reads the variable only when it
starts, so a change takes effect at its next start; nothing here starts, stops or moves anything. Existing model
files stay where they are (moving them is the Unused model files row's job).

The real registry write is ``hub.setup.fixes.WindowsEnvWriter`` (one writer for every screen). The reader and the
remover are here. Tests pass a fake ``UserEnv``: they never touch the real variable.

Result shape (``set_folder`` / ``clear`` / ``undo``): ``{"ok": bool, "code": str | None, "folder": str | None,
"previous": str | None, "changed": bool}``. ``code`` names a refusal: ``not_absolute``, ``not_supported``,
``not_found`` (the folder does not exist), ``write_failed``, ``changed`` (Undo refused: a later choice replaced the value).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from collections.abc import Callable
from typing import Protocol

VARIABLE = "OLLAMA_MODELS"


class UserEnv(Protocol):
    """The user-scope variable store (the seam tests replace)."""

    def get(self) -> str | None:
        """The saved value, or None when unset."""

    def put(self, value: str) -> None:
        """Save *value*; OSError on failure."""

    def remove(self) -> None:
        """Delete the saved value; OSError on failure."""


class RegistryEnv:
    """The real user-scope variable: HKCU\\Environment on Windows; nothing elsewhere."""

    def get(self) -> str | None:
        """Read the saved user value (read only)."""
        if os.name != "nt":
            return None
        from hub.pc_profile import active_store  # noqa: PLC0415 - Windows registry reader
        return (active_store._live_scopes().get("user") or {}).get(VARIABLE) or None

    def put(self, value: str) -> None:
        """Write through the one shared writer (registry plus settings broadcast)."""
        from hub.setup.fixes import WindowsEnvWriter  # noqa: PLC0415
        WindowsEnvWriter().set_user(VARIABLE, value)

    def remove(self) -> None:
        """Delete the value and tell Explorer and new shells."""
        if sys.platform != "win32":
            raise OSError("user-scope variables are written on Windows only")
        import ctypes
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as key:
            try:
                winreg.DeleteValue(key, VARIABLE)
            except FileNotFoundError:
                # Already unset: the goal state, not a failure.
                pass
        result = ctypes.c_ulong()
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 5000, ctypes.byref(result))


def _result(ok: bool, code: str | None, folder: str | None, previous: str | None, changed: bool) -> dict:
    """One result shape for every path out."""
    return {"ok": ok, "code": code, "folder": folder, "previous": previous, "changed": changed}


def _same(a: str | None, b: str | None) -> bool:
    """Equal folders ignoring case, a trailing separator and ``%VAR%`` spelling (Windows paths).

    Fix: a REG_EXPAND_SZ value (``%USERPROFILE%\\models``) was compared raw against the expanded folder the
    person picked, so the same folder read as a change and offered a pointless Undo (and Undo refused it).
    """
    from hub.pc_profile import model_store  # noqa: PLC0415 - loaded on use

    norm = lambda s: (model_store.expand_folder(s) or "").rstrip("\\/").lower()  # noqa: E731
    return norm(a) == norm(b)


def set_folder(env: UserEnv, folder: str, windows: bool, exists: Callable[[str], bool] = os.path.isdir) -> dict:
    """Make *folder* Ollama's model folder (user variable). The folder must be an absolute path that exists.

    *exists* is the folder test (a parameter so tests need no real folder).
    """
    if not windows:
        return _result(False, "not_supported", None, None, False)
    # A relative value would resolve against whatever folder Ollama starts in.
    if not Path(folder).is_absolute():
        return _result(False, "not_absolute", folder, None, False)
    # A path that is not there would leave Ollama with no models folder at its next start, silently.
    if not exists(folder):
        return _result(False, "not_found", folder, None, False)
    previous = env.get()
    if _same(previous, folder):
        # Nothing to take back: the caller offers no Undo for an unchanged value.
        return _result(True, None, folder, previous, False)
    try:
        env.put(folder)
    except OSError:
        return _result(False, "write_failed", folder, previous, False)
    return _result(True, None, folder, previous, True)


def clear(env: UserEnv, windows: bool) -> dict:
    """Use Default: remove the user variable so Ollama uses its own default folder."""
    if not windows:
        return _result(False, "not_supported", None, None, False)
    previous = env.get()
    if previous is None:
        return _result(True, None, None, None, False)
    try:
        env.remove()
    except OSError:
        return _result(False, "write_failed", None, previous, False)
    return _result(True, None, None, previous, True)


def undo(env: UserEnv, current: str | None, previous: str | None, windows: bool) -> dict:
    """Put back *previous* (None or empty: unset). Refused when the saved value is no longer *current*."""
    if not windows:
        return _result(False, "not_supported", None, None, False)
    saved = env.get()
    # A later change (by the person, in Windows settings) owns the value now; Undo must not overwrite it.
    if not _same(saved, current):
        return _result(False, "changed", saved, previous, False)
    try:
        if previous:
            env.put(previous)
        else:
            env.remove()
    except OSError:
        return _result(False, "write_failed", previous or None, current, False)
    return _result(True, None, previous or None, current, True)
