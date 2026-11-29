"""Windows probes for the C14 profile (LOCAL-VERIFY on the owner's PC).

Sources: registry (CPU name, Ollama uninstall entry, user and machine
environment), ``GlobalMemoryStatusEx`` and ``GetPhysicallyInstalledSystemMemory``
via ctypes, ``nvidia-smi`` query (read-only), and the Ollama app files under
``%LOCALAPPDATA%\\Ollama``. ``ollama.exe`` is never run. The registry reader
is injectable so the logic is tested off Windows.
"""
from __future__ import annotations

import os
import platform
from pathlib import Path

from hub.pc_profile.probes_common import Context, filter_env, section

HKCU, HKLM = "HKCU", "HKLM"
CPU_KEY = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
USER_ENV_KEY = "Environment"
MACHINE_ENV_KEY = r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"
NVIDIA_QUERY = ["nvidia-smi", "--query-gpu=name,driver_version,memory.total,memory.free",
                "--format=csv,noheader,nounits"]


class WinRegistry:
    """Read-only registry access through ``winreg`` (opened with KEY_READ only)."""

    def _open(self, hive: str, path: str):
        """Open *path* under *hive* for reading."""
        import winreg
        root = winreg.HKEY_CURRENT_USER if hive == HKCU else winreg.HKEY_LOCAL_MACHINE
        return winreg.OpenKey(root, path, 0, winreg.KEY_READ)

    def values(self, hive: str, path: str) -> dict:
        """All values of one key; empty when the key does not exist."""
        import winreg
        try:
            key = self._open(hive, path)
        except OSError:
            # Missing key: nothing configured there.
            return {}
        out, i = {}, 0
        with key:
            while True:
                try:
                    name, value, _kind = winreg.EnumValue(key, i)
                except OSError:
                    break  # end of the value list
                out[name] = value
                i += 1
        return out

    def subkeys(self, hive: str, path: str) -> list:
        """Names of the subkeys of one key; empty when the key does not exist."""
        import winreg
        try:
            key = self._open(hive, path)
        except OSError:
            return []
        out, i = [], 0
        with key:
            while True:
                try:
                    out.append(winreg.EnumKey(key, i))
                except OSError:
                    break  # end of the subkey list
                i += 1
        return out


def _memory() -> dict:
    """Visible and available RAM plus installed RAM, via kernel32."""
    import ctypes
    from ctypes import wintypes as w

    class _MemStatus(ctypes.Structure):
        """MEMORYSTATUSEX."""

        _fields_ = [("dwLength", w.DWORD), ("dwMemoryLoad", w.DWORD),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    status = _MemStatus()
    status.dwLength = ctypes.sizeof(_MemStatus)
    # A failed call leaves the numbers unknown rather than zero.
    if not k32.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise OSError(ctypes.get_last_error(), "GlobalMemoryStatusEx failed")
    kib = ctypes.c_ulonglong()
    installed = None
    # Installed RAM includes memory reserved by firmware or the GPU.
    if k32.GetPhysicallyInstalledSystemMemory(ctypes.byref(kib)):
        installed = kib.value * 1024
    return {"visible_total_bytes": status.ullTotalPhys, "available_bytes": status.ullAvailPhys,
            "installed_total_bytes": installed, "unified_memory": False}


def parse_nvidia_smi(text: str) -> list:
    """Parse the CSV query output, one GPU per line."""
    devices = []
    for line in text.splitlines():
        cells = [c.strip() for c in line.split(",")]
        # Malformed or empty lines (warnings) are skipped.
        if len(cells) != 4:
            continue
        name, driver, total, free = cells
        devices.append({"name": name, "driver_version": driver,
                        "vram_total_mib": int(total) if total.isdigit() else None,
                        "vram_free_mib": int(free) if free.isdigit() else None})
    return devices


def find_ollama_install(reg, env: dict) -> dict:
    """Ollama version and folder from the per-user uninstall entry; not run."""
    for sub in reg.subkeys(HKCU, UNINSTALL_KEY):
        vals = reg.values(HKCU, UNINSTALL_KEY + "\\" + sub)
        # The installer registers a DisplayName starting with "Ollama".
        if str(vals.get("DisplayName", "")).startswith("Ollama"):
            folder = vals.get("InstallLocation") or ""
            exe = Path(folder) / "ollama.exe" if folder else None
            return {"installed": True, "version": vals.get("DisplayVersion"),
                    "install_dir": folder or None, "executable": str(exe) if exe else None,
                    "executable_exists": bool(exe and exe.is_file()), "app": None}
    # No uninstall entry: check the default per-user folder before saying "absent".
    default = Path(env.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    if env.get("LOCALAPPDATA") and default.is_file():
        return {"installed": True, "version": None, "install_dir": str(default.parent),
                "executable": str(default), "executable_exists": True, "app": None}
    return {"installed": False, "version": None, "install_dir": None, "executable": None,
            "executable_exists": False, "app": None}


def collect(ctx: Context, reg=None) -> dict:
    """Every Windows section except ``model_store`` and ``disk`` (built by the collector)."""
    reg = reg or WinRegistry()
    local = Path(ctx.env.get("LOCALAPPDATA") or ctx.home / "AppData" / "Local")
    roaming = Path(ctx.env.get("APPDATA") or ctx.home / "AppData" / "Roaming")

    def system() -> dict:
        """Platform, CPU name and logical processor count."""
        cpu = reg.values(HKLM, CPU_KEY).get("ProcessorNameString")
        return {"os": "windows", "platform": platform.platform(),
                "cpu": cpu.strip() if isinstance(cpu, str) else None,
                "logical_processors": os.cpu_count(), "arch": platform.machine()}

    def gpu() -> dict:
        """NVIDIA devices; an absent nvidia-smi leaves the list empty with a note."""
        code, out = ctx.run(NVIDIA_QUERY)
        # Non-zero exit: no NVIDIA driver, or the tool is missing.
        if code != 0:
            return {"devices": [], "note": f"nvidia-smi unavailable: {out.strip()[:200]}",
                    "sysmem_fallback": None}
        # Sysmem Fallback policy is stored by the NVIDIA driver profile and has
        # no admin-free reader yet: recorded as unknown (gap rule skips it).
        return {"devices": parse_nvidia_smi(out), "sysmem_fallback": None}

    def environment() -> dict:
        """Filtered variables per scope, so conflicting values stay visible."""
        return {"process": filter_env(ctx.env),
                "user": filter_env(reg.values(HKCU, USER_ENV_KEY)),
                "machine": filter_env(reg.values(HKLM, MACHINE_ENV_KEY))}

    return {
        "system": section(ctx, f"platform.platform(); registry HKLM\\{CPU_KEY}", system),
        "gpu": section(ctx, " ".join(NVIDIA_QUERY), gpu),
        "ram": section(ctx, "GlobalMemoryStatusEx; GetPhysicallyInstalledSystemMemory", _memory),
        "ollama": section(ctx, f"registry HKCU\\{UNINSTALL_KEY} (not run)",
                          lambda: find_ollama_install(reg, ctx.env)),
        "ollama_settings_paths": {"db": local / "Ollama" / "db.sqlite",
                                  "log": local / "Ollama" / "server.log",
                                  "legacy": roaming / "Ollama" / "settings.json"},
        "environment": section(ctx, "os.environ; registry HKCU\\Environment; "
                                    f"HKLM\\{MACHINE_ENV_KEY}", environment),
    }
