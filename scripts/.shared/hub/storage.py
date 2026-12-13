"""Simple storage profiling: which folder should hold engine models, which the cache.

Why this exists: the owner's machines mix SSD, HDD, removable and network
drives. The two kinds of hub data want different storage:

* **Engine model files** (GGUF and similar, gigabytes each) are loaded with
  large sequential reads, so load time follows sequential read speed.
* **Cache, translation memory and other databases** do many small reads and
  writes and commit with ``fsync``, so they follow small random read latency,
  ``fsync`` latency and durability. SQLite-type locking is unsafe on network
  shares, so a network folder is never recommended for them.

What it does: for each candidate folder it detects the drive type (fixed,
removable, network; SSD or HDD where Windows answers without admin rights,
else "unknown"), checks free space, and measures sequential write, sequential
read, small random read and ``fsync`` write latency with temporary files in a
new folder of its own, which it always removes. Reads bypass the OS file cache
where the platform allows it (``FILE_FLAG_NO_BUFFERING`` on Windows); when it
cannot, the number is labeled "possibly cached" so an OS-cache speed is never
reported as a disk speed. Size and time are bounded, with small defaults.

What it never does: move files, change settings, write into another project,
or write anything for ``--list`` and ``--dry-run``. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import random
import shutil
import statistics
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

# target_paths lives in the i18n folder and is imported flat. Putting that
# folder on sys.path here keeps the module usable from any entry point or test
# without each caller repeating the path setup.
_I18N_DIR = Path(__file__).resolve().parents[1] / "i18n"
if str(_I18N_DIR) not in sys.path:
    sys.path.insert(0, str(_I18N_DIR))
import target_paths  # noqa: E402

from hub.l10n import t  # noqa: E402

# Bumped when the JSON layout changes, so old reports stay readable.
REPORT_VERSION = 1

# Default and maximum test sizes. Small defaults keep a run short and light on
# the disk; the caps stop a typo from writing gigabytes.
DEFAULT_SIZE_MIB = 64
MAX_SIZE_MIB = 1024
DEFAULT_MAX_SECONDS = 20.0
MAX_MAX_SECONDS = 300.0
DEFAULT_RANDOM_READS = 200
DEFAULT_FSYNC_WRITES = 30
DEFAULT_MODEL_GIB = 10.0
DEFAULT_CACHE_GIB = 2.0

# Extra free space kept on top of the test file, so the probe can never fill
# a nearly full drive.
FREE_HEADROOM_BYTES = 256 * 1024 * 1024

# Prefix of the probe folder. mkdtemp adds a random suffix, so the folder is
# always new and never an existing folder of the owner's.
PROBE_PREFIX = ".saropa_storage_probe_"

CHUNK = 1024 * 1024  # sequential I/O unit: 1 MiB
SMALL = 4096  # random read and fsync write unit: one page / typical sector

# Share of the per-folder time budget each phase may use.
_BUDGET = {"seq_write": 0.40, "seq_read": 0.30, "random_read": 0.15, "fsync": 0.15}

# File systems without a journal lose more on power loss; a database on them
# is ranked below one on NTFS or ReFS.
_NON_JOURNALED = {"FAT", "FAT32", "EXFAT"}

# Ordering of drive types for the engine role: local first, network last.
_TYPE_RANK = {"fixed": 0, "ramdisk": 0, "removable": 1, "unknown": 2, "network": 3}

# Windows STORAGE_BUS_TYPE values (winioctl.h) that matter for reporting.
_BUS_NAMES = {
    1: "scsi", 2: "atapi", 3: "ata", 4: "1394", 6: "fiber-channel", 7: "usb", 8: "raid",
    9: "iscsi", 10: "sas", 11: "sata", 12: "sd", 13: "mmc", 14: "virtual",
    15: "file-backed-virtual", 16: "spaces", 17: "nvme", 18: "scm", 19: "ufs",
}

# GetDriveTypeW results (fileapi.h).
_DRIVE_TYPES = {2: "removable", 3: "fixed", 4: "network", 5: "cdrom", 6: "ramdisk"}

# Read-mode labels stored in the report.
READ_UNBUFFERED = "unbuffered"  # OS cache bypassed
READ_FADVISE = "fadvise"  # cache drop requested; advisory, so possibly cached
READ_BUFFERED = "buffered"  # OS cache in play: possibly cached
CACHE_SAFE_MODES = {READ_UNBUFFERED}


# ---------------------------------------------------------------------------
# Windows API access (ctypes). Every call is wrapped so a failure yields
# "unknown" instead of an exception: detection is a hint, never a blocker.
# ---------------------------------------------------------------------------

_K32 = None


def _kernel32():
    """kernel32 with typed signatures, or None off Windows or when ctypes fails.

    Loaded once and lazily so importing this module on other platforms, as
    the tests may, does not touch ctypes at all.
    """
    global _K32
    # Only Windows has kernel32; everything else uses the portable fallbacks.
    if os.name != "nt":
        return None
    # Already loaded: reuse the typed handle.
    if _K32 is not None:
        return _K32
    try:
        import ctypes
        from ctypes import wintypes as w
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.GetDriveTypeW.argtypes = [w.LPCWSTR]
        k.GetDriveTypeW.restype = w.UINT
        k.GetLogicalDrives.argtypes = []
        k.GetLogicalDrives.restype = w.DWORD
        k.GetVolumePathNameW.argtypes = [w.LPCWSTR, w.LPWSTR, w.DWORD]
        k.GetVolumePathNameW.restype = w.BOOL
        k.GetVolumeNameForVolumeMountPointW.argtypes = [w.LPCWSTR, w.LPWSTR, w.DWORD]
        k.GetVolumeNameForVolumeMountPointW.restype = w.BOOL
        k.GetVolumeInformationW.argtypes = [
            w.LPCWSTR, w.LPWSTR, w.DWORD, w.LPDWORD, w.LPDWORD, w.LPDWORD, w.LPWSTR, w.DWORD]
        k.GetVolumeInformationW.restype = w.BOOL
        k.GetDiskFreeSpaceW.argtypes = [w.LPCWSTR, w.LPDWORD, w.LPDWORD, w.LPDWORD, w.LPDWORD]
        k.GetDiskFreeSpaceW.restype = w.BOOL
        k.CreateFileW.argtypes = [
            w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
        k.CreateFileW.restype = w.HANDLE
        k.DeviceIoControl.argtypes = [
            w.HANDLE, w.DWORD, w.LPVOID, w.DWORD, w.LPVOID, w.DWORD, w.LPDWORD, w.LPVOID]
        k.DeviceIoControl.restype = w.BOOL
        k.ReadFile.argtypes = [w.HANDLE, w.LPVOID, w.DWORD, w.LPDWORD, w.LPVOID]
        k.ReadFile.restype = w.BOOL
        k.SetFilePointerEx.argtypes = [w.HANDLE, ctypes.c_longlong, w.LPVOID, w.DWORD]
        k.SetFilePointerEx.restype = w.BOOL
        k.CloseHandle.argtypes = [w.HANDLE]
        k.CloseHandle.restype = w.BOOL
        k.VirtualAlloc.argtypes = [w.LPVOID, ctypes.c_size_t, w.DWORD, w.DWORD]
        k.VirtualAlloc.restype = w.LPVOID
        k.VirtualFree.argtypes = [w.LPVOID, ctypes.c_size_t, w.DWORD]
        k.VirtualFree.restype = w.BOOL
        _K32 = k
    except (OSError, AttributeError, ImportError):
        # A locked-down or unusual Python build: fall back to portable paths.
        return None
    return _K32


def _invalid_handle(handle) -> bool:
    """True for a failed CreateFileW result (NULL or INVALID_HANDLE_VALUE)."""
    import ctypes
    return handle is None or handle == ctypes.c_void_p(-1).value


@dataclass
class DriveInfo:
    """What is known about the volume holding a folder; "unknown" where unanswered."""

    root: str
    drive_type: str = "unknown"  # fixed, removable, network, cdrom, ramdisk, unknown
    media: str = "unknown"  # ssd, hdd, unknown
    bus: str = "unknown"  # nvme, sata, usb, ... or unknown
    product: str = ""
    filesystem: str = "unknown"
    total_bytes: int | None = None
    free_bytes: int | None = None
    sector_bytes: int | None = None


def _volume_root(path: Path) -> str:
    """Mount root of *path* (``C:\\``, a mount folder, or a UNC share root)."""
    k = _kernel32()
    # Windows can resolve mount points inside folders; use it when present.
    if k is not None:
        import ctypes
        buf = ctypes.create_unicode_buffer(1024)
        if k.GetVolumePathNameW(str(path), buf, len(buf)):
            return buf.value
    # Portable fallback: the drive or UNC anchor, else the filesystem root.
    return path.anchor or os.sep


def _detect_drive_type(root: str) -> str:
    """fixed / removable / network / ... from GetDriveTypeW; UNC is network."""
    # A UNC path is a network share whatever the API says.
    if root.startswith("\\\\") and not root.startswith("\\\\?\\"):
        return "network"
    k = _kernel32()
    # Off Windows there is no portable, admin-free answer.
    if k is None:
        return "unknown"
    return _DRIVE_TYPES.get(int(k.GetDriveTypeW(root)), "unknown")


def _filesystem_and_sector(root: str) -> tuple[str, int | None]:
    """File system name and bytes per sector for *root*; "unknown"/None on failure."""
    k = _kernel32()
    # Only Windows exposes both without parsing mount tables.
    if k is None:
        return "unknown", None
    import ctypes
    from ctypes import wintypes as w
    fs = ctypes.create_unicode_buffer(64)
    fs_name = "unknown"
    if k.GetVolumeInformationW(root, None, 0, None, None, None, fs, len(fs)):
        fs_name = fs.value or "unknown"
    spc, bps, free_c, total_c = w.DWORD(), w.DWORD(), w.DWORD(), w.DWORD()
    sector = None
    if k.GetDiskFreeSpaceW(root, ctypes.byref(spc), ctypes.byref(bps),
                           ctypes.byref(free_c), ctypes.byref(total_c)):
        sector = int(bps.value) or None
    return fs_name, sector


def _storage_query(handle, property_id: int, out_size: int):
    """One IOCTL_STORAGE_QUERY_PROPERTY call; the raw output bytes or None."""
    import ctypes
    from ctypes import wintypes as w

    class _Query(ctypes.Structure):
        """STORAGE_PROPERTY_QUERY: which property, standard query."""

        _fields_ = [("PropertyId", w.DWORD), ("QueryType", w.DWORD),
                    ("AdditionalParameters", ctypes.c_ubyte * 4)]

    query = _Query(property_id, 0)
    out = ctypes.create_string_buffer(out_size)
    returned = w.DWORD()
    ok = _kernel32().DeviceIoControl(
        handle, 0x002D1400, ctypes.byref(query), ctypes.sizeof(query),
        out, out_size, ctypes.byref(returned), None)
    # Drivers that do not implement the property fail the call: no answer.
    if not ok or returned.value == 0:
        return None
    return out.raw[:returned.value]


def _device_properties(root: str) -> tuple[str, str, str]:
    """(media, bus, product) for a local volume, asked without admin rights.

    Opening the volume with access mask 0 needs no admin rights and allows the
    storage property queries: seek penalty (HDD versus SSD) and the device
    descriptor (bus type, product name). Any failure leaves "unknown".
    """
    k = _kernel32()
    # No Windows API: nothing to ask.
    if k is None:
        return "unknown", "unknown", ""
    import ctypes
    buf = ctypes.create_unicode_buffer(128)
    # Network shares and some virtual volumes have no volume GUID: no answer.
    if not k.GetVolumeNameForVolumeMountPointW(root, buf, len(buf)):
        return "unknown", "unknown", ""
    device = buf.value.rstrip("\\")
    handle = k.CreateFileW(device, 0, 3, None, 3, 0, None)
    # Some volumes refuse even a zero-access open: no answer.
    if _invalid_handle(handle):
        return "unknown", "unknown", ""
    media, bus, product = "unknown", "unknown", ""
    try:
        desc = _storage_query(handle, 0, 1024)  # StorageDeviceProperty
        # STORAGE_DEVICE_DESCRIPTOR: ProductIdOffset at 16, BusType at 28.
        if desc is not None and len(desc) >= 32:
            bus = _BUS_NAMES.get(int.from_bytes(desc[28:32], "little"), "unknown")
            offset = int.from_bytes(desc[16:20], "little")
            # Offset 0 means the driver gave no product string.
            if 0 < offset < len(desc):
                product = desc[offset:].split(b"\0", 1)[0].decode("ascii", "replace").strip()
        seek = _storage_query(handle, 7, 12)  # StorageDeviceSeekPenaltyProperty
        # DEVICE_SEEK_PENALTY_DESCRIPTOR: IncursSeekPenalty byte at offset 8.
        if seek is not None and len(seek) >= 9:
            media = "hdd" if seek[8] else "ssd"
        elif bus == "nvme":
            # NVMe is flash by definition even when the seek query is missing.
            media = "ssd"
    finally:
        k.CloseHandle(handle)
    return media, bus, product


def drive_info(path: Path | str) -> DriveInfo:
    """Everything detectable about the volume that holds *path*; read-only."""
    p = Path(path)
    root = _volume_root(p)
    info = DriveInfo(root=root, drive_type=_detect_drive_type(root))
    info.filesystem, info.sector_bytes = _filesystem_and_sector(root)
    # Device queries only make sense for local volumes; a share has no device.
    if info.drive_type != "network":
        info.media, info.bus, info.product = _device_properties(root)
    try:
        usage = shutil.disk_usage(p if p.exists() else root)
        info.total_bytes, info.free_bytes = usage.total, usage.free
    except OSError:
        # Not ready (empty card reader) or access denied: free space unknown.
        pass
    return info


def list_drives() -> list[DriveInfo]:
    """Every drive letter on this machine (Windows); the root only elsewhere.

    CD-ROM drives and empty readers are listed too, so the owner sees the
    whole picture, but they are never measured unless named as a folder.
    """
    k = _kernel32()
    # Off Windows there are no drive letters; report the root volume.
    if k is None:
        return [drive_info(Path(os.sep))]
    mask = int(k.GetLogicalDrives())
    drives = []
    for i in range(26):
        # One bit per letter, A = bit 0.
        if mask & (1 << i):
            drives.append(drive_info(Path(f"{chr(65 + i)}:\\")))
    return drives


# ---------------------------------------------------------------------------
# Candidate checks: refusals happen before any file is created.
# ---------------------------------------------------------------------------

def _foreign_git_root(path: Path) -> Path | None:
    """The git root of another project containing *path*, or None.

    A probe writes temporary files, and this repo never writes into another
    project, so a folder inside any git repository other than this one is
    refused. This repo itself is allowed.
    """
    repo = target_paths.REPO_ROOT.resolve()
    for folder in (path, *path.parents):
        # The first .git found going up is the repository that owns the path.
        if (folder / ".git").exists():
            return None if folder == repo else folder
    return None


def refusal_reason(path: Path | str) -> str | None:
    """Why *path* must not be probed, or None when it is allowed."""
    p = Path(path).resolve()
    # The probe needs an existing folder; it never creates the candidate.
    if not p.is_dir():
        return t("storage.refused.not_folder")
    # saropa_lints and SAROPA_TRANSLATE_PROTECTED roots are never written.
    if target_paths.is_protected(p):
        return t("storage.refused.protected")
    foreign = _foreign_git_root(p)
    # Any other project's repository is off limits too.
    if foreign is not None:
        return t("storage.refused.other_project", root=str(foreign))
    return None


def free_space_reason(info: DriveInfo, size_mib: int) -> str | None:
    """Why there is not enough room for the test file, or None when there is."""
    # Unknown free space: the write itself will fail safely if there is no room.
    if info.free_bytes is None:
        return None
    need = size_mib * CHUNK + FREE_HEADROOM_BYTES
    if info.free_bytes < need:
        # Numbers are formatted here so every language shows the same precision.
        return t("storage.refused.no_space", free=f"{_gib(info.free_bytes):.2f}", need=f"{_gib(need):.2f}")
    return None


# ---------------------------------------------------------------------------
# Readers: unbuffered where the platform allows it, labeled otherwise.
# ---------------------------------------------------------------------------

class _UnbufferedReader:
    """Windows reader with FILE_FLAG_NO_BUFFERING, so reads come from the disk.

    The flag needs sector-aligned offsets, sizes and buffer addresses;
    VirtualAlloc returns page-aligned memory and every read here is a
    multiple of the block size, which satisfies it.
    """

    mode = READ_UNBUFFERED

    def __init__(self, path: Path, random_access: bool, buf_size: int):
        """Open *path* uncached; raises OSError when the volume refuses the flag."""
        import ctypes
        self._ct = ctypes
        self._k = _kernel32()
        # FILE_FLAG_NO_BUFFERING plus a hint matching the access pattern.
        flags = 0x20000000 | (0x10000000 if random_access else 0x08000000)
        self._h = self._k.CreateFileW(str(path), 0x80000000, 3, None, 3, flags, None)
        if _invalid_handle(self._h):
            raise OSError(ctypes.get_last_error(), "unbuffered open refused")
        self._size = buf_size
        self._buf = self._k.VirtualAlloc(None, buf_size, 0x3000, 0x04)
        # Out of memory for the aligned buffer: give up on this mode cleanly.
        if not self._buf:
            self._k.CloseHandle(self._h)
            raise OSError("VirtualAlloc failed")

    def read_at(self, offset: int, length: int) -> int:
        """Read *length* bytes at *offset*; returns the byte count read."""
        from ctypes import wintypes as w
        # Seeking fails only on a broken handle; surface it as an I/O error.
        if not self._k.SetFilePointerEx(self._h, offset, None, 0):
            raise OSError(self._ct.get_last_error(), "seek failed")
        got = w.DWORD()
        if not self._k.ReadFile(self._h, self._buf, min(length, self._size),
                                self._ct.byref(got), None):
            raise OSError(self._ct.get_last_error(), "read failed")
        return int(got.value)

    def close(self) -> None:
        """Release the handle and the aligned buffer."""
        self._k.VirtualFree(self._buf, 0, 0x8000)
        self._k.CloseHandle(self._h)


class _BufferedReader:
    """Portable reader. Asks the OS to drop cached pages where it can (advisory)."""

    def __init__(self, path: Path, random_access: bool, buf_size: int):
        """Open *path*; request a cache drop when posix_fadvise exists."""
        self._fd = os.open(str(path), os.O_RDONLY | getattr(os, "O_BINARY", 0))
        self.mode = READ_BUFFERED
        # Linux honors DONTNEED for clean pages, but it is advice, not a
        # guarantee, so the result stays labeled as possibly cached.
        if hasattr(os, "posix_fadvise"):
            try:
                os.posix_fadvise(self._fd, 0, 0, os.POSIX_FADV_DONTNEED)
                self.mode = READ_FADVISE
            except OSError:
                pass

    def read_at(self, offset: int, length: int) -> int:
        """Read *length* bytes at *offset*; returns the byte count read."""
        os.lseek(self._fd, offset, os.SEEK_SET)
        return len(os.read(self._fd, length))

    def close(self) -> None:
        """Close the descriptor."""
        os.close(self._fd)


def _open_reader(path: Path, random_access: bool, buf_size: int):
    """Unbuffered reader when possible, else the labeled buffered one."""
    # Windows can bypass the cache; try that first.
    if _kernel32() is not None:
        try:
            return _UnbufferedReader(path, random_access, buf_size)
        except OSError:
            # Some network redirectors or file systems refuse the flag.
            pass
    return _BufferedReader(path, random_access, buf_size)


# ---------------------------------------------------------------------------
# Measurements.
# ---------------------------------------------------------------------------

def _gib(n: int | float) -> float:
    """Bytes to GiB for display and thresholds."""
    return n / (1024 ** 3)


def _ms_stats(samples: list[float]) -> dict:
    """Median and 95th percentile of latency samples (seconds) in milliseconds."""
    # No samples (time ran out at once): report nothing rather than zero.
    if not samples:
        return {"count": 0, "p50_ms": None, "p95_ms": None}
    ordered = sorted(samples)
    p95 = ordered[min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))]
    return {"count": len(samples), "p50_ms": round(statistics.median(ordered) * 1000, 3),
            "p95_ms": round(p95 * 1000, 3)}


def _seq_write(path: Path, size_mib: int, budget: float) -> dict:
    """Write up to *size_mib* MiB in 1 MiB chunks, fsync, and time it all.

    The data is random so compressing or deduplicating file systems cannot
    shrink it. The final fsync is inside the timing so the OS write cache
    does not inflate the number.
    """
    data = os.urandom(CHUNK)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0))
    written, limited = 0, False
    start = time.perf_counter()
    try:
        for _ in range(size_mib):
            # Stop early when the phase budget is spent; the result says so.
            if time.perf_counter() - start > budget:
                limited = True
                break
            written += os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)
    elapsed = time.perf_counter() - start
    mbps = round(written / elapsed / 1e6, 1) if elapsed > 0 and written else None
    return {"bytes": written, "seconds": round(elapsed, 3), "mb_per_s": mbps,
            "time_limited": limited}


def _seq_read(path: Path, size_bytes: int, budget: float) -> dict:
    """Read the test file front to back in 1 MiB chunks and time it."""
    reader = _open_reader(path, random_access=False, buf_size=CHUNK)
    done, limited = 0, False
    start = time.perf_counter()
    try:
        while done < size_bytes:
            # Same early stop as the write phase.
            if time.perf_counter() - start > budget:
                limited = True
                break
            got = reader.read_at(done, CHUNK)
            # End of file reached before the expected size: stop counting.
            if got <= 0:
                break
            done += got
    finally:
        reader.close()
    elapsed = time.perf_counter() - start
    mbps = round(done / elapsed / 1e6, 1) if elapsed > 0 and done else None
    return {"bytes": done, "seconds": round(elapsed, 3), "mb_per_s": mbps,
            "read_mode": reader.mode, "possibly_cached": reader.mode not in CACHE_SAFE_MODES,
            "time_limited": limited}


def _random_read(path: Path, size_bytes: int, count: int, block: int,
                 budget: float, seed: int) -> dict:
    """Time *count* single-block reads at random aligned offsets."""
    blocks = max(1, size_bytes // block)
    rng = random.Random(seed)
    reader = _open_reader(path, random_access=True, buf_size=block)
    samples: list[float] = []
    limited = False
    start = time.perf_counter()
    try:
        for _ in range(count):
            # Stop early when the phase budget is spent.
            if time.perf_counter() - start > budget:
                limited = True
                break
            offset = rng.randrange(blocks) * block
            t0 = time.perf_counter()
            reader.read_at(offset, block)
            samples.append(time.perf_counter() - t0)
    finally:
        reader.close()
    elapsed = time.perf_counter() - start
    result = _ms_stats(samples)
    result.update({"block_bytes": block,
                   "iops": round(len(samples) / elapsed, 1) if elapsed > 0 and samples else None,
                   "read_mode": reader.mode,
                   "possibly_cached": reader.mode not in CACHE_SAFE_MODES,
                   "time_limited": limited})
    return result


def _fsync_latency(path: Path, count: int, budget: float) -> dict:
    """Time append-4-KiB-then-fsync, the pattern of a database commit (WAL append)."""
    data = os.urandom(SMALL)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL
                 | os.O_APPEND | getattr(os, "O_BINARY", 0))
    samples: list[float] = []
    limited = False
    start = time.perf_counter()
    try:
        for _ in range(count):
            # Stop early when the phase budget is spent.
            if time.perf_counter() - start > budget:
                limited = True
                break
            t0 = time.perf_counter()
            os.write(fd, data)
            os.fsync(fd)
            samples.append(time.perf_counter() - t0)
    finally:
        os.close(fd)
    result = _ms_stats(samples)
    result["time_limited"] = limited
    return result


def measure(folder: Path | str, size_mib: int = DEFAULT_SIZE_MIB,
            max_seconds: float = DEFAULT_MAX_SECONDS,
            random_reads: int = DEFAULT_RANDOM_READS,
            fsync_writes: int = DEFAULT_FSYNC_WRITES,
            sector_bytes: int | None = None, seed: int = 0) -> dict:
    """Run all four measurements in a new probe folder inside *folder*.

    The probe folder is created by mkdtemp (always new) and removed in a
    ``finally`` block, so nothing is left behind even when a phase fails.
    ``cleanup_ok`` in the result records whether removal succeeded.
    Callers must check ``refusal_reason`` first; ``measure`` re-checks it
    so a direct call can never write into a refused folder.
    """
    reason = refusal_reason(folder)
    # Defense in depth: a refused folder is never written, whoever calls.
    if reason is not None:
        raise PermissionError(f"{folder}: {reason}")
    size_mib = max(1, min(int(size_mib), MAX_SIZE_MIB))
    max_seconds = max(0.1, min(float(max_seconds), MAX_MAX_SECONDS))
    block = max(SMALL, sector_bytes or 0)
    probe = Path(tempfile.mkdtemp(prefix=PROBE_PREFIX, dir=str(Path(folder).resolve())))
    result: dict = {"probe_folder": str(probe)}
    try:
        seq_file, sync_file = probe / "sequential.bin", probe / "fsync.bin"
        result["seq_write"] = _seq_write(seq_file, size_mib, max_seconds * _BUDGET["seq_write"])
        size_bytes = result["seq_write"]["bytes"]
        result["seq_read"] = _seq_read(seq_file, size_bytes, max_seconds * _BUDGET["seq_read"])
        result["random_read"] = _random_read(seq_file, size_bytes, random_reads, block,
                                             max_seconds * _BUDGET["random_read"], seed)
        result["fsync"] = _fsync_latency(sync_file, fsync_writes, max_seconds * _BUDGET["fsync"])
    except OSError as exc:
        # A failing disk or a full share: keep what was measured, record why.
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        shutil.rmtree(probe, ignore_errors=True)
        result["cleanup_ok"] = not probe.exists()
    return result


# ---------------------------------------------------------------------------
# Recommendation.
# ---------------------------------------------------------------------------

def _num(entry: dict, phase: str, key: str):
    """A measurement value or None when the phase did not run."""
    return (entry.get("measure") or {}).get(phase, {}).get(key)


def _cached_note(entry: dict, phase: str) -> str:
    """Short label for how a read number was obtained."""
    cached = _num(entry, phase, "possibly_cached")
    # True means the OS cache could not be bypassed for this folder.
    return t("storage.read.possibly_cached") if cached else t("storage.read.cache_bypassed")


def recommend(entries: list[dict], model_gib: float = DEFAULT_MODEL_GIB,
              cache_gib: float = DEFAULT_CACHE_GIB) -> dict:
    """Pick a folder for each role from measured candidate entries.

    Each entry holds ``folder``, ``drive`` (DriveInfo as dict) and ``measure``.
    Engines: local before network, then fastest sequential read, among those
    with room for *model_gib*. Cache: never network (SQLite-type locking is
    unsafe there), fixed before removable, journaled file system first, then
    lowest fsync latency and random read latency, among those with room for
    *cache_gib*. Every rejected folder is listed with its reason.
    """
    engines, cache = [], []
    excluded = {"engines": [], "cache": []}
    for e in entries:
        drive, folder = e["drive"], e["folder"]
        free = drive.get("free_bytes")
        seq = _num(e, "seq_read", "mb_per_s")
        fs_p50 = _num(e, "fsync", "p50_ms")
        # Refused or skipped folders were never measured: neither role.
        if e.get("skipped"):
            for role in excluded:
                excluded[role].append({"folder": folder, "reason": e["skipped"]})
            continue
        # Engine role needs a sequential read number and room for the models.
        if seq is None:
            excluded["engines"].append({"folder": folder, "reason": t("storage.reason.no_seq_read")})
        elif free is not None and free < model_gib * 1024 ** 3:
            excluded["engines"].append(
                {"folder": folder,
                 "reason": t("storage.reason.too_full", free=f"{_gib(free):.1f}", need=f"{model_gib:g}")})
        else:
            engines.append(e)
        # Cache role: network is unsafe for database locking, always excluded.
        if drive.get("drive_type") == "network":
            excluded["cache"].append({"folder": folder, "reason": t("storage.reason.network")})
        elif fs_p50 is None:
            excluded["cache"].append({"folder": folder, "reason": t("storage.reason.no_fsync")})
        elif free is not None and free < cache_gib * 1024 ** 3:
            excluded["cache"].append(
                {"folder": folder,
                 "reason": t("storage.reason.too_full", free=f"{_gib(free):.1f}", need=f"{cache_gib:g}")})
        else:
            cache.append(e)

    out: dict = {"excluded": excluded}
    # Engines: drive-type rank first so a fast share never beats a local disk.
    if engines:
        best = min(engines, key=lambda e: (
            _TYPE_RANK.get(e["drive"].get("drive_type"), 2), -_num(e, "seq_read", "mb_per_s")))
        d = best["drive"]
        out["engines"] = {"folder": best["folder"], "reason": t(
            "storage.reason.engines", count=len(engines), speed=_num(best, "seq_read", "mb_per_s"),
            cached=_cached_note(best, "seq_read"), drive_type=d.get("drive_type"), media=d.get("media"),
            free=_free_text(d), need=f"{model_gib:g}")}
    else:
        out["engines"] = {"folder": None, "reason": t("storage.reason.no_engines")}

    # Cache: removable and non-journaled rank below, then the fastest commits.
    if cache:
        def cache_key(e):
            """Durability first, then commit latency, then random read latency."""
            d = e["drive"]
            rand = _num(e, "random_read", "p50_ms")
            return (d.get("drive_type") == "removable",
                    str(d.get("filesystem", "")).upper() in _NON_JOURNALED,
                    _num(e, "fsync", "p50_ms"),
                    rand if rand is not None else float("inf"))
        best = min(cache, key=cache_key)
        d = best["drive"]
        notes = []
        # Say plainly when the winner still carries a durability drawback.
        if d.get("drive_type") == "removable":
            notes.append(t("storage.reason.removable"))
        if str(d.get("filesystem", "")).upper() in _NON_JOURNALED:
            notes.append(t("storage.reason.no_journal", filesystem=d.get("filesystem")))
        reason = t("storage.reason.cache", count=len(cache), fsync=_num(best, "fsync", "p50_ms"),
                   random=_num(best, "random_read", "p50_ms"), cached=_cached_note(best, "random_read"),
                   drive_type=d.get("drive_type"), media=d.get("media"), filesystem=d.get("filesystem"),
                   free=_free_text(d))
        # Drawbacks of the winner are appended only when there are any.
        if notes:
            reason += "; " + t("storage.reason.warning", notes="; ".join(notes))
        out["cache"] = {"folder": best["folder"], "reason": reason}
    else:
        out["cache"] = {"folder": None, "reason": t("storage.reason.no_cache")}
    return out


def _free_text(drive: dict) -> str:
    """Free space phrase, or 'free space unknown'."""
    free = drive.get("free_bytes")
    return t("storage.free.unknown") if free is None else t("storage.free.value", free=f"{_gib(free):.1f}")


# ---------------------------------------------------------------------------
# Output.
# ---------------------------------------------------------------------------

def _fmt(value, cached: bool = False) -> str:
    """Table cell: '-' for missing, '*' suffix for a possibly cached number."""
    if value is None:
        return "-"
    return f"{value}*" if cached else str(value)


def _table(headers: list[str], rows: list[list[str]]) -> str:
    """Plain left-aligned text table."""
    widths = [max(len(h), *(len(r[i]) for r in rows)) if rows else len(h)
              for i, h in enumerate(headers)]
    lines = ["  ".join(h.ljust(w) for h, w in zip(headers, widths)),
             "  ".join("-" * w for w in widths)]
    lines += ["  ".join(c.ljust(w) for c, w in zip(r, widths)) for r in rows]
    return "\n".join(lines)


def _headers(*columns: str) -> list[str]:
    """Column titles from the catalog (``storage.col.<name>``), in the order given."""
    return [t(f"storage.col.{column}") for column in columns]


def drives_table(drives: list[DriveInfo]) -> str:
    """Table of drives for --list and the report header."""
    rows = [[d.root, d.drive_type, d.media, d.bus, d.filesystem,
             "-" if d.free_bytes is None else f"{_gib(d.free_bytes):.1f}",
             "-" if d.total_bytes is None else f"{_gib(d.total_bytes):.1f}",
             d.product or "-"] for d in drives]
    return _table(_headers("root", "type", "media", "bus", "fs", "free", "total", "product"), rows)


def results_table(entries: list[dict]) -> str:
    """Table of measured candidates; '*' marks a possibly cached read number."""
    rows = []
    for e in entries:
        d = e["drive"]
        rows.append([
            e["folder"], d.get("drive_type", "?"), d.get("media", "?"), d.get("filesystem", "?"),
            _fmt(_num(e, "seq_write", "mb_per_s")),
            _fmt(_num(e, "seq_read", "mb_per_s"), bool(_num(e, "seq_read", "possibly_cached"))),
            _fmt(_num(e, "random_read", "p50_ms"),
                 bool(_num(e, "random_read", "possibly_cached"))),
            _fmt(_num(e, "fsync", "p50_ms")),
            e.get("skipped") or (e.get("measure") or {}).get("error") or "",
        ])
    return _table(_headers("folder", "type", "media", "fs", "seq_write", "seq_read", "random", "fsync",
                           "note"), rows)


def _platform_text() -> str:
    """OS description for the report, read without starting a process.

    Fix (WS18 task 2, found on Linux): ``platform.platform()`` unpacks
    ``platform.uname()``, whose ``processor`` field runs ``uname -p`` as a
    subprocess off Windows. The profiler promises no side effects, and the hub
    test guard blocks processes, so off Windows the text is built from the
    fields that need no process. Windows keeps ``platform.platform()``, which
    reads the processor from the environment and the registry, so the owner's
    reports keep their existing format.
    """
    # Windows: no subprocess involved; keep the established format.
    if os.name == "nt":
        return platform.platform()
    return "-".join(part for part in (platform.system(), platform.release(),
                                      platform.machine()) if part)


def default_report_path() -> Path:
    """storage_profile_<timestamp>.json in the tool's reports folder (see data_paths)."""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return target_paths.TOOL_REPORTS / f"storage_profile_{stamp}.json"


def save_report(report: dict, path: Path) -> Path:
    """Write the JSON report; refuses a protected output path first."""
    out = target_paths.require_writable(path, "profile_storage report")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    # Write-then-rename so a crash never leaves half a report.
    tmp.write_text(json.dumps(report, indent=2), encoding="utf-8")
    os.replace(tmp, out)
    return out


# ---------------------------------------------------------------------------
# Report schema (version 1). Documented in plans/history/2026.12/2026.12.13/ws18_storage_profile.md,
# "Storage report schema". The pc_profile `storage` section and WS08's setup
# screen read these reports, so the layout is checked here, next to the code
# that writes it, instead of in each reader.
# ---------------------------------------------------------------------------

_INT = (int,)
_NUM = (int, float)
_STR = (str,)
_BOOL = (bool,)
_LIST = (list,)
_DICT = (dict,)
_NONE = (type(None),)

# Field specs: name -> (allowed types, required). bool is a subclass of int in
# Python, so _check rejects a bool where an int or number is expected.
_SETTINGS_SPEC = {
    "size_mib": (_INT, True), "max_seconds": (_NUM, True), "random_reads": (_INT, True),
    "fsync_writes": (_INT, True), "model_gib": (_NUM, True), "cache_gib": (_NUM, True),
}
_DRIVE_SPEC = {
    "root": (_STR, True), "drive_type": (_STR, True), "media": (_STR, True),
    "bus": (_STR, True), "product": (_STR, True), "filesystem": (_STR, True),
    "total_bytes": (_INT + _NONE, True), "free_bytes": (_INT + _NONE, True),
    "sector_bytes": (_INT + _NONE, True),
}
_PHASE_SPECS = {
    "seq_write": {"bytes": (_INT, True), "seconds": (_NUM, True),
                  "mb_per_s": (_NUM + _NONE, True), "time_limited": (_BOOL, True)},
    "seq_read": {"bytes": (_INT, True), "seconds": (_NUM, True),
                 "mb_per_s": (_NUM + _NONE, True), "read_mode": (_STR, True),
                 "possibly_cached": (_BOOL, True), "time_limited": (_BOOL, True)},
    "random_read": {"count": (_INT, True), "p50_ms": (_NUM + _NONE, True),
                    "p95_ms": (_NUM + _NONE, True), "block_bytes": (_INT, True),
                    "iops": (_NUM + _NONE, True), "read_mode": (_STR, True),
                    "possibly_cached": (_BOOL, True), "time_limited": (_BOOL, True)},
    "fsync": {"count": (_INT, True), "p50_ms": (_NUM + _NONE, True),
              "p95_ms": (_NUM + _NONE, True), "time_limited": (_BOOL, True)},
}
_PICK_SPEC = {"folder": (_STR + _NONE, True), "reason": (_STR, True)}
_EXCLUDED_SPEC = {"folder": (_STR, True), "reason": (_STR, True)}
_TOP_SPEC = {
    "version": (_INT, True), "created": (_STR, True), "platform": (_STR, True),
    "settings": (_DICT, True), "drives": (_LIST, True), "candidates": (_LIST, True),
    "recommendation": (_DICT, True), "notes": (_LIST, True),
}

# Closed value sets: the readers branch on these labels.
DRIVE_TYPES = {"fixed", "removable", "network", "cdrom", "ramdisk", "unknown"}
MEDIA_TYPES = {"ssd", "hdd", "unknown"}
READ_MODES = {READ_UNBUFFERED, READ_FADVISE, READ_BUFFERED}


def _type_ok(value, types: tuple) -> bool:
    """isinstance, except a bool never passes as an int or a number."""
    # JSON true/false must not satisfy a count or a byte size.
    if isinstance(value, bool) and bool not in types:
        return False
    return isinstance(value, types)


def _check(obj, spec: dict, where: str, errors: list[str]) -> bool:
    """Check *obj* against a field spec; append one message per problem.

    Unknown extra keys are allowed so a newer writer with an added field
    still validates under the same version (additions only; a removal or a
    type change bumps REPORT_VERSION). Returns False when *obj* is not a dict.
    """
    # A non-object here makes every field check meaningless: one message.
    if not isinstance(obj, dict):
        errors.append(f"{where}: expected an object")
        return False
    for key, (types, required) in spec.items():
        # Absent field: an error only when the spec requires it.
        if key not in obj:
            if required:
                errors.append(f"{where}.{key}: missing")
            continue
        if not _type_ok(obj[key], types):
            names = "/".join("null" if t is type(None) else t.__name__ for t in types)
            errors.append(f"{where}.{key}: expected {names}, got {type(obj[key]).__name__}")
    return True


def _check_drive(drive, where: str, errors: list[str]) -> None:
    """A DriveInfo dict: field types plus the closed drive and media labels."""
    # Labels are checked only when the object itself is well formed.
    if not _check(drive, _DRIVE_SPEC, where, errors):
        return
    if isinstance(drive.get("drive_type"), str) and drive["drive_type"] not in DRIVE_TYPES:
        errors.append(f"{where}.drive_type: unknown value {drive['drive_type']!r}")
    if isinstance(drive.get("media"), str) and drive["media"] not in MEDIA_TYPES:
        errors.append(f"{where}.media: unknown value {drive['media']!r}")


def _check_measure(result, where: str, errors: list[str]) -> None:
    """A measure() result: probe folder, cleanup flag, phases, optional error."""
    spec = {"probe_folder": (_STR, True), "cleanup_ok": (_BOOL, True),
            "error": (_STR, False)}
    # Phase checks need a dict to look into.
    if not _check(result, spec, where, errors):
        return
    failed = "error" in result
    for phase, phase_spec in _PHASE_SPECS.items():
        # measure() stops at the first failing phase, so after an error the
        # later phases are legitimately absent; without one all four exist.
        if phase not in result:
            if not failed:
                errors.append(f"{where}.{phase}: missing")
            continue
        _check(result[phase], phase_spec, f"{where}.{phase}", errors)
        mode = result[phase].get("read_mode") if isinstance(result[phase], dict) else None
        # Read phases must carry one of the three known modes.
        if mode is not None and mode not in READ_MODES:
            errors.append(f"{where}.{phase}.read_mode: unknown value {mode!r}")


def validate_report(report) -> list[str]:
    """Problems found in a saved storage report; an empty list means valid.

    Checks the version-1 layout written by main(): top-level fields, settings,
    every drive, every candidate (exactly one of ``skipped`` or ``measure``,
    because main() saves only real runs, never a dry run) and the
    recommendation. Readers call this before trusting a report from disk.
    """
    errors: list[str] = []
    # Nothing below makes sense for a non-object.
    if not _check(report, _TOP_SPEC, "report", errors):
        return errors
    # A different version has a different layout: stop before misreading it.
    if report.get("version") != REPORT_VERSION:
        errors.append(f"report.version: expected {REPORT_VERSION}, got {report.get('version')!r}")
        return errors
    _check(report.get("settings"), _SETTINGS_SPEC, "report.settings", errors)
    for i, drive in enumerate(report.get("drives") or []):
        _check_drive(drive, f"report.drives[{i}]", errors)
    for i, cand in enumerate(report.get("candidates") or []):
        where = f"report.candidates[{i}]"
        spec = {"folder": (_STR, True), "drive": (_DICT, True),
                "skipped": (_STR, False), "measure": (_DICT, False)}
        # Field checks below need a dict.
        if not _check(cand, spec, where, errors):
            continue
        if isinstance(cand.get("drive"), dict):
            _check_drive(cand["drive"], f"{where}.drive", errors)
        has_skip, has_measure = "skipped" in cand, "measure" in cand
        # Each saved candidate was either refused or measured, never both or neither.
        if has_skip == has_measure:
            errors.append(f"{where}: needs exactly one of skipped or measure")
        elif has_measure:
            _check_measure(cand["measure"], f"{where}.measure", errors)
    rec = report.get("recommendation")
    if isinstance(rec, dict):
        for role in ("engines", "cache"):
            _check(rec.get(role), _PICK_SPEC, f"report.recommendation.{role}", errors)
        excluded = rec.get("excluded")
        # excluded always has both role lists, possibly empty.
        if _check(excluded, {"engines": (_LIST, True), "cache": (_LIST, True)},
                  "report.recommendation.excluded", errors):
            for role in ("engines", "cache"):
                for i, item in enumerate(excluded.get(role) or []):
                    _check(item, _EXCLUDED_SPEC,
                           f"report.recommendation.excluded.{role}[{i}]", errors)
    for i, note in enumerate(report.get("notes") or []):
        # Notes are shown verbatim to the owner: text only.
        if not isinstance(note, str):
            errors.append(f"report.notes[{i}]: expected str")
    return errors


# ---------------------------------------------------------------------------
# CLI.
# ---------------------------------------------------------------------------

def _parser() -> argparse.ArgumentParser:
    """Command-line options; every size and time has a small default and a cap."""
    p = argparse.ArgumentParser(
        # The command as typed through scripts/translate.py (the old
        # scripts/profile_storage.py entry point was folded into it).
        prog="translate.py profile_storage",
        description=t("storage.help.description"))
    p.add_argument("folders", nargs="*", help=t("storage.help.folders"))
    p.add_argument("--list", action="store_true", help=t("storage.help.list"))
    p.add_argument("--dry-run", action="store_true", help=t("storage.help.dry_run"))
    p.add_argument("--size-mib", type=int, default=DEFAULT_SIZE_MIB,
                   help=t("storage.help.size_mib", default=DEFAULT_SIZE_MIB, max=MAX_SIZE_MIB))
    p.add_argument("--max-seconds", type=float, default=DEFAULT_MAX_SECONDS,
                   help=t("storage.help.max_seconds", default=f"{DEFAULT_MAX_SECONDS:g}",
                          max=f"{MAX_MAX_SECONDS:g}"))
    p.add_argument("--random-reads", type=int, default=DEFAULT_RANDOM_READS,
                   help=t("storage.help.random_reads", default=DEFAULT_RANDOM_READS))
    p.add_argument("--fsync-writes", type=int, default=DEFAULT_FSYNC_WRITES,
                   help=t("storage.help.fsync_writes", default=DEFAULT_FSYNC_WRITES))
    p.add_argument("--model-gib", type=float, default=DEFAULT_MODEL_GIB,
                   help=t("storage.help.model_gib", default=f"{DEFAULT_MODEL_GIB:g}"))
    p.add_argument("--cache-gib", type=float, default=DEFAULT_CACHE_GIB,
                   help=t("storage.help.cache_gib", default=f"{DEFAULT_CACHE_GIB:g}"))
    p.add_argument("--out", type=Path, default=None, help=t("storage.help.out"))
    p.add_argument("--json", action="store_true", help=t("storage.opt.json"))
    return p


def main(argv: list[str] | None = None) -> int:
    """Entry point logic; returns the process exit code."""
    args = _parser().parse_args(argv)
    size_mib = max(1, min(args.size_mib, MAX_SIZE_MIB))
    max_seconds = max(0.1, min(args.max_seconds, MAX_MAX_SECONDS))

    # --json is the document of a test or of its dry run: both need folders, and a drive list has none.
    if args.json and (args.list or not args.folders):
        print(t("storage.json_needs_folders"), file=sys.stderr)
        return 2

    # --list, or no folders at all: show drives only, never measure or save.
    if args.list or not args.folders:
        print(drives_table(list_drives()))
        if not args.folders and not args.list:
            print("\n" + t("storage.no_folders"))
            return 2
        return 0

    entries = []
    for raw in args.folders:
        folder = Path(raw).expanduser().resolve()
        info = drive_info(folder)
        entry = {"folder": str(folder), "drive": asdict(info)}
        skip = refusal_reason(folder) or free_space_reason(info, size_mib)
        # A refused or full folder is reported and never written.
        if skip:
            entry["skipped"] = skip
        elif not args.dry_run:
            # stdout holds only the document in JSON mode.
            if not args.json:
                print(t("storage.measuring", folder=str(folder), size=size_mib, seconds=f"{max_seconds:g}"),
                      flush=True)
            entry["measure"] = measure(folder, size_mib, max_seconds, args.random_reads,
                                       args.fsync_writes, info.sector_bytes)
            # Loud warning if the probe folder could not be removed.
            if not entry["measure"].get("cleanup_ok", False):
                print(t("storage.cleanup_failed", folder=entry["measure"]["probe_folder"]),
                      file=sys.stderr)
        entries.append(entry)

    # Dry run: report the plan and stop before any file is created.
    if args.dry_run:
        # The screen reads the size and the skipped folders from this before it asks to write.
        # Not a report: nothing was measured, so it is never saved or validated as one.
        if args.json:
            print(json.dumps({"version": REPORT_VERSION, "dry_run": True,
                              "settings": {"size_mib": size_mib, "max_seconds": max_seconds,
                                           "fsync_writes": args.fsync_writes},
                              "candidates": entries}))
            return 0
        for e in entries:
            plan = e.get("skipped") or t("storage.dry_run.plan", size=size_mib, writes=args.fsync_writes,
                                         prefix=PROBE_PREFIX, seconds=f"{max_seconds:g}")
            d = e["drive"]
            print(f"{e['folder']}\n  {d['drive_type']} {d['media']} {d['filesystem']}, "
                  f"{_free_text(d)}\n  {plan}")
        print("\n" + t("storage.dry_run.done"))
        return 0

    rec = recommend(entries, args.model_gib, args.cache_gib)
    # The tables are the text form of the report; JSON mode prints the report itself.
    if not args.json:
        print()
        print(results_table(entries))
        # Blank lines and indents are layout, so they stay out of the catalog values.
        print("\n" + t("storage.cached_footnote"))
        print("\n" + t("storage.pick.engines", folder=rec["engines"]["folder"] or t("storage.pick.none"))
              + f"\n  {rec['engines']['reason']}")
        print(t("storage.pick.cache", folder=rec["cache"]["folder"] or t("storage.pick.none"))
              + f"\n  {rec['cache']['reason']}")
        for role, items in rec["excluded"].items():
            for item in items:
                print("  " + t("storage.excluded", role=role, folder=item["folder"], reason=item["reason"]))

    report = {
        "version": REPORT_VERSION,
        "created": datetime.now().isoformat(timespec="seconds"),
        "platform": _platform_text(),
        "settings": {"size_mib": size_mib, "max_seconds": max_seconds,
                     "random_reads": args.random_reads, "fsync_writes": args.fsync_writes,
                     "model_gib": args.model_gib, "cache_gib": args.cache_gib},
        "drives": [asdict(d) for d in list_drives()],
        "candidates": entries,
        "recommendation": rec,
        "notes": [t("storage.note.drive_cache")],
    }
    # --out inside a protected project goes to the tool's reports folder instead.
    path = save_report(report, target_paths.redirect_output(args.out or default_report_path()))
    if args.json:
        # Added to the printed copy only: the saved file keeps the version 1 layout.
        print(json.dumps({**report, "saved_to": str(path.resolve())}, indent=2, ensure_ascii=False))
        return 0
    print("\n" + t("storage.saved", path=str(path)))
    return 0
