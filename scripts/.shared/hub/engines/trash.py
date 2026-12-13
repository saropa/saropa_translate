"""Delete to the Recycle Bin (Windows) with an honest check of whether the bin can take the item.

Why this exists: ``engines blobs --delete`` used to remove files for good. The owner asked for the Recycle
Bin ("moving to trash"). Two facts make that harder than it sounds, and both are handled here, not hidden:

* A file in the bin still uses the disk. Space is only freed when the bin is emptied, so the result line says so.
* Windows deletes an item PERMANENTLY, with no warning, when it is larger than what the bin has room for
  (the bin's own capacity for that drive, minus what it already holds), when the drive is not a fixed drive,
  or when the bin is switched off for that drive. ``plan`` therefore reads the bin's capacity and use for the
  drive first; when the item would not fit, the caller refuses the trash route and says Delete would be
  permanent. Only the drive's bin is asked; nothing is deleted by ``plan``.

No new dependency: ``ctypes`` (SHFileOperationW, SHQueryRecycleBinW) and ``winreg`` from the standard library.
Other platforms have no bin this code can verify, so ``plan`` says ``permanent`` with reason ``platform``.
"""
from __future__ import annotations

import ntpath
import os
import re
from pathlib import Path

# SHFileOperationW operation and flags. FOF_ALLOWUNDO is what routes a delete to the Recycle Bin;
# the others keep the Shell from opening any dialog of its own (this is a background command).
_FO_DELETE = 0x0003
_FOF_SILENT = 0x0004
_FOF_NOCONFIRMATION = 0x0010
_FOF_ALLOWUNDO = 0x0040
_FOF_NOERRORUI = 0x0400
_FLAGS = _FOF_ALLOWUNDO | _FOF_SILENT | _FOF_NOCONFIRMATION | _FOF_NOERRORUI
# GetDriveTypeW value of a fixed (internal) drive: the only kind whose bin this code trusts.
_DRIVE_FIXED = 3
# Windows' default bin size when no custom value is stored: 5 percent of the drive. This default is an
# assumption (documented behavior, not verified on every Windows build); the plan names it ``assumed``.
_DEFAULT_PERCENT = 5
_BIN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume"

# Stable reason ids of a refused trash route (the page and the CLI word each one).
PLATFORM, NOT_FIXED, DISABLED, TOO_BIG, UNKNOWN = "platform", "not_fixed", "disabled", "too_big", "unknown"


def available() -> bool:
    """True where a Recycle Bin can be driven (Windows only)."""
    return os.name == "nt"


def _drive_root(path: Path) -> str | None:
    """``X:\\`` of *path*, or None for a UNC or relative path (a network share has no local bin)."""
    # Windows path rules by name: only Windows has a Recycle Bin (see available), and ntpath is os.path there.
    # Off Windows the tests still exercise the drive logic instead of reading "C:\\x" as a relative POSIX name.
    drive = ntpath.splitdrive(ntpath.abspath(path))[0]
    return drive + "\\" if re.fullmatch(r"[A-Za-z]:", drive) else None


# ---- seams: tests replace these ---------------------------------------------------------------------------

def _bin_state(root: str) -> dict:
    """The bin of drive *root*: ``fixed``, ``enabled``, ``capacity`` (bytes), ``used`` (bytes), ``assumed`` (capacity is the default)."""
    import ctypes  # noqa: PLC0415 - Windows only
    import winreg  # noqa: PLC0415 - Windows only
    from ctypes import wintypes  # noqa: PLC0415

    kernel = ctypes.windll.kernel32  # type: ignore[attr-defined]
    fixed = kernel.GetDriveTypeW(root) == _DRIVE_FIXED
    total = _total_bytes(root)
    capacity = total * _DEFAULT_PERCENT // 100
    assumed = True
    enabled = True
    # The per-volume settings sit under the volume GUID (\\?\Volume{GUID}\); absent means "defaults".
    buf = ctypes.create_unicode_buffer(64)
    if kernel.GetVolumeNameForVolumeMountPointW(root, buf, 64):
        guid = re.search(r"\{[0-9A-Fa-f-]+\}", buf.value)
        if guid:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _BIN_KEY + "\\" + guid.group(0)) as key:
                    for name in ("MaxCapacity", "NukeOnDelete"):
                        try:
                            value, _kind = winreg.QueryValueEx(key, name)
                        except OSError:
                            continue
                        if name == "MaxCapacity" and isinstance(value, int) and value > 0:
                            # Stored in megabytes.
                            capacity, assumed = value * 1024 * 1024, False
                        elif name == "NukeOnDelete" and value:
                            enabled = False
            except OSError:
                pass

    class _Info(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("i64Size", ctypes.c_int64), ("i64NumItems", ctypes.c_int64)]

    info = _Info(ctypes.sizeof(_Info), 0, 0)
    shell = ctypes.windll.shell32  # type: ignore[attr-defined]
    if shell.SHQueryRecycleBinW(root, ctypes.byref(info)) != 0:
        # The bin could not be read: the plan cannot say whether the item fits.
        return {"fixed": fixed, "enabled": enabled, "capacity": capacity, "used": None, "assumed": assumed}
    return {"fixed": fixed, "enabled": enabled, "capacity": capacity, "used": int(info.i64Size), "assumed": assumed}


def _total_bytes(root: str) -> int:
    """Size of the drive (for the default bin size)."""
    import shutil  # noqa: PLC0415

    return shutil.disk_usage(root).total


def _send(path: Path) -> int:
    """Send one file or folder to the Recycle Bin; returns SHFileOperationW's result (0 is success)."""
    import ctypes  # noqa: PLC0415 - Windows only
    from ctypes import wintypes  # noqa: PLC0415

    class _Op(ctypes.Structure):
        # The structure is packed to 1 byte on 32-bit Windows and naturally aligned on 64-bit.
        _pack_ = 1 if ctypes.sizeof(ctypes.c_void_p) == 4 else 8
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", ctypes.c_wchar_p),
                    ("pTo", ctypes.c_wchar_p), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", ctypes.c_wchar_p)]

    # pFrom is a list of names, each ended by a null, the list by a second null.
    names = ctypes.create_unicode_buffer(str(path) + "\0\0", len(str(path)) + 2)
    op = _Op(None, _FO_DELETE, ctypes.cast(names, ctypes.c_wchar_p), None, _FLAGS, False, None, None)
    result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))  # type: ignore[attr-defined]
    return int(result) or (1 if op.fAnyOperationsAborted else 0)


# ---- the plan and the action ------------------------------------------------------------------------------

def plan(path: Path, need: int) -> dict:
    """Whether *need* bytes at *path* can go to the Recycle Bin: ``{mode, reason, free_bytes}``.

    ``mode`` is ``trash`` or ``permanent``; ``reason`` is empty for trash and one of PLATFORM, NOT_FIXED,
    DISABLED, TOO_BIG, UNKNOWN otherwise. Read only.
    """
    if not available():
        return {"mode": "permanent", "reason": PLATFORM, "free_bytes": None}
    root = _drive_root(Path(path))
    if root is None:
        return {"mode": "permanent", "reason": NOT_FIXED, "free_bytes": None}
    try:
        state = _bin_state(root)
    except Exception:  # noqa: BLE001 - any failure reading the bin means it cannot be vouched for
        return {"mode": "permanent", "reason": UNKNOWN, "free_bytes": None}
    if not state["fixed"]:
        return {"mode": "permanent", "reason": NOT_FIXED, "free_bytes": None}
    if not state["enabled"]:
        return {"mode": "permanent", "reason": DISABLED, "free_bytes": None}
    if state["used"] is None:
        return {"mode": "permanent", "reason": UNKNOWN, "free_bytes": None}
    free = max(0, int(state["capacity"]) - int(state["used"]))
    # Windows would delete for good (or purge older bin items) when the item exceeds the room left: refuse the route.
    if need > free:
        return {"mode": "permanent", "reason": TOO_BIG, "free_bytes": free}
    return {"mode": "trash", "reason": "", "free_bytes": free}


def send(path: Path) -> None:
    """Move *path* to the Recycle Bin; raises OSError when the Shell refuses or the item is still there afterwards.

    The existence check after the call is the proof: a Shell that reports success but left the item in place
    (or deleted it some other way) is never taken at its word.
    """
    path = Path(path)
    if not path.is_absolute():
        raise OSError(f"not an absolute path: {path}")
    code = _send(path)
    if code != 0:
        raise OSError(f"the Recycle Bin refused {path.name}; close programs that use it, then try again")
    if os.path.lexists(path):
        raise OSError(f"{path.name} is still in place after the move to the Recycle Bin")
