"""Where llama.cpp and the model files come from, and installing the llama.cpp release.

* **llama.cpp**: the newest numbered build (``b<N>``) among the recent GitHub releases of
  ggml-org/llama.cpp. The numbered builds are marked pre-release, so GitHub's "latest release"
  is a versioned release (v0.7.0) with no Windows files; the list is read instead. On Windows
  the hub takes the CUDA build for x64 (``llama-b<N>-bin-win-cuda-<V>-x64.zip``)
  and its CUDA runtime (``cudart-llama-bin-win-cuda-<V>-x64.zip``), with the
  highest CUDA version the graphics driver supports (``nvidia-smi`` prints
  ``CUDA Version: 12.8``). Both archives are unpacked into ``bin.new``; only
  when ``llama-server`` is there does ``bin.new`` replace ``bin``, so a failed
  upgrade leaves the working build in place.
* **Model files**: the Hugging Face repository's file list
  (``/api/models/<repo>/tree/main?recursive=true``), filtered to the quant's
  parts (``files.matches_quant``), each with its size and sha256.

Asset names are matched by pattern, not stored: a release that renames them
is reported as "no Windows CUDA build found", never guessed.
"""
from __future__ import annotations

import re
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path

from . import build, download, files

# The recent releases, newest first. Not /releases/latest: that skips the pre-release builds.
RELEASE_URL = "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=20"
HF_TREE = "https://huggingface.co/api/models/{repo}/tree/main?recursive=true"
HF_FILE = "https://huggingface.co/{repo}/resolve/main/{path}"
_MAIN = re.compile(r"^llama-b(\d+)-bin-win-cuda-(\d+)\.(\d+)-x64\.zip$", re.IGNORECASE)
_CUDART = re.compile(r"^cudart-llama-bin-win-cuda-(\d+)\.(\d+)-x64\.zip$", re.IGNORECASE)
_DRIVER_CUDA = re.compile(r"CUDA Version:\s*(\d+)\.(\d+)")
_SHA = re.compile(r"^[0-9a-fA-F]{64}$")


class NoBuild(RuntimeError):
    """The release has no Windows CUDA build this PC's driver can run."""


class ForeignBin(OSError):
    """The folder's ``bin`` (or ``bin.old``) holds files that are not llama.cpp; nothing is replaced."""

    def __init__(self, path: Path):
        """Keep the path, so the refusal names it."""
        super().__init__(f"{path} is not a llama.cpp install")
        self.path = path


@dataclass(frozen=True)
class Release:
    """The release's build number and the two archives to install."""

    build: int
    cuda: tuple[int, int]
    main: download.RemoteFile
    cudart: download.RemoteFile | None


def driver_cuda(runner: build.Runner = build.subprocess_runner) -> tuple[int, int] | None:
    """The highest CUDA version the graphics driver supports, from ``nvidia-smi``; None when unknown."""
    try:
        _code, text = runner(["nvidia-smi"], 30.0)
    except (OSError, TimeoutError):
        return None
    m = _DRIVER_CUDA.search(text or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def _sha(asset: dict) -> str | None:
    """The asset's sha256 (GitHub lists ``digest: sha256:...``), None when absent."""
    digest = str(asset.get("digest") or "")
    value = digest.split(":", 1)[1] if digest.lower().startswith("sha256:") else ""
    return value if _SHA.match(value) else None


def pick(release: dict, folder: Path, cuda_limit: tuple[int, int] | None) -> Release:
    """The Windows CUDA archives of *release* for a driver supporting *cuda_limit*; ``NoBuild`` otherwise."""
    assets = [a for a in release.get("assets") or [] if isinstance(a, dict)]
    mains = []
    for a in assets:
        m = _MAIN.match(str(a.get("name") or ""))
        if m:
            mains.append(((int(m.group(2)), int(m.group(3))), int(m.group(1)), a))
    # Only builds the driver can run; an unknown driver version allows any (the start then reports a failure).
    usable = [x for x in mains if cuda_limit is None or x[0] <= cuda_limit]
    if not usable:
        raise NoBuild("no Windows CUDA build in the release" if not mains else
                      f"every Windows CUDA build needs a newer driver than CUDA {cuda_limit[0]}.{cuda_limit[1]}")
    cuda, number, asset = max(usable, key=lambda x: x[0])
    downloads = folder / "downloads"
    main = download.RemoteFile(asset["browser_download_url"], downloads / asset["name"], asset.get("size"), _sha(asset))
    cudart = None
    for a in assets:
        m = _CUDART.match(str(a.get("name") or ""))
        if m and (int(m.group(1)), int(m.group(2))) == cuda:
            cudart = download.RemoteFile(a["browser_download_url"], downloads / a["name"], a.get("size"), _sha(a))
    return Release(number, cuda, main, cudart)


def newest(releases: list, folder: Path, cuda_limit: tuple[int, int] | None) -> Release:
    """The newest build among *releases* that has a Windows CUDA build for this driver; ``NoBuild`` otherwise."""
    found: list[Release] = []
    reasons: list[str] = []
    for rel in releases:
        # A draft is not published yet; anything that is not an object is not a release.
        if not isinstance(rel, dict) or rel.get("draft"):
            continue
        try:
            found.append(pick(rel, folder, cuda_limit))
        except NoBuild as exc:
            reasons.append(str(exc))
    if not found:
        # A driver too old for every build is the useful reason; else no release had Windows CUDA files.
        raise NoBuild(next((r for r in reasons if "driver" in r), "no Windows CUDA build in the recent releases"))
    return max(found, key=lambda r: r.build)


def latest(folder: Path, cuda_limit: tuple[int, int] | None, opener: download.Opener = download.urllib_opener) -> Release:
    """The newest release's archives for this PC."""
    data = download.get_json(RELEASE_URL, opener, {"Accept": "application/vnd.github+json"})
    # One release object (an older answer shape) is read as a list of one.
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        raise download.DownloadError("the release answer is not a list")
    return newest(data, folder, cuda_limit)


def _unpack(archive: Path, target: Path) -> None:
    """Unpack *archive* into *target*, refusing any entry that would land outside it."""
    root = target.resolve()
    with zipfile.ZipFile(archive) as z:
        for member in z.infolist():
            out = (target / member.filename).resolve()
            # A name such as ../../x would write outside the folder (zip slip).
            if out != root and root not in out.parents:
                raise download.DownloadError(f"{archive.name}: an entry points outside the folder: {member.filename}")
        z.extractall(target)


def _server_in(folder: Path) -> Path | None:
    """The llama-server program in an unpacked release (at the top or one folder down)."""
    name = build.exe_name()
    direct = folder / name
    if direct.is_file():
        return direct
    return next(iter(sorted(folder.glob(f"*/{name}"))), None)


def install(folder: Path, release: Release, opener: download.Opener = download.urllib_opener,
            progress: download.Progress | None = None) -> Path:
    """Download and unpack *release* into ``<folder>/bin``, keeping the old build until the new one is there.

    Refused before anything is downloaded when ``bin`` or ``bin.old`` is not a llama.cpp install, or ``bin.new`` /
    ``bin.moving`` was not made by the tool (``files.foreign_bin``): the swap below would rename and delete it.
    """
    foreign = files.foreign_bin(folder)
    # Fix (data loss): a person's own bin folder in a chosen folder was renamed to bin.old and deleted.
    if foreign is not None:
        raise ForeignBin(foreign)
    archives = [download.fetch(release.main, opener, progress)]
    if release.cudart is not None:
        archives.append(download.fetch(release.cudart, opener, progress))
    staging = folder / files.STAGING_NEW
    # Checked again after the download: a bin.new made while it ran must not be deleted either.
    if not files.staging_is_ours(staging):
        raise ForeignBin(staging)
    if staging.exists():
        # Marked by an earlier, stopped install (or empty): the tool's own, so it is cleared.
        shutil.rmtree(staging)
    # Marked, so a later install knows this folder is the tool's and may clear it.
    files.mark_staging(staging)
    for archive in archives:
        _unpack(archive, staging)
    exe = _server_in(staging)
    if exe is None:
        shutil.rmtree(staging, ignore_errors=True)
        raise download.DownloadError(f"{release.main.dest.name} holds no {build.exe_name()}")
    # A release that unpacks into one subfolder: its files move up, so bin/llama-server.exe is the path.
    if exe.parent != staging:
        inner = exe.parent
        for item in list(inner.iterdir()):
            item.replace(staging / item.name)
        inner.rmdir()
    target = files.server_exe(folder).parent
    old = folder / "bin.old"
    # Checked again after the download: a folder made while it ran must not be replaced either.
    foreign = files.foreign_bin(folder)
    if foreign is not None:
        shutil.rmtree(staging, ignore_errors=True)
        raise ForeignBin(foreign)
    if old.exists():
        shutil.rmtree(old)
    # The swap: the working build becomes bin.old only once the new one is complete.
    if target.exists():
        target.replace(old)
    staging.replace(target)
    # The folder is bin now, no longer staging: the marker goes, so bin holds only the release's files.
    files.unmark(target)
    shutil.rmtree(old, ignore_errors=True)
    for archive in archives:
        archive.unlink(missing_ok=True)
    return files.server_exe(folder)


def model_files(repo: str, quant: str, folder: Path,
                opener: download.Opener = download.urllib_opener) -> list[download.RemoteFile]:
    """The quant's files in the repository, with size and sha256, and where each goes; empty when none match."""
    data = download.get_json(HF_TREE.format(repo=repo), opener)
    if not isinstance(data, list):
        raise download.DownloadError("the file list answer is not a list")
    root = files.repo_folder(folder, repo)
    out = []
    for entry in data:
        path = str(entry.get("path") or "") if isinstance(entry, dict) else ""
        if entry.get("type") != "file" or not files.matches_quant(path.rsplit("/", 1)[-1], quant):
            continue
        lfs = entry.get("lfs") or {}
        sha = str(lfs.get("oid") or "")
        size = lfs.get("size") or entry.get("size")
        out.append(download.RemoteFile(HF_FILE.format(repo=repo, path=path), root / Path(path),
                                       int(size) if size is not None else None, sha if _SHA.match(sha) else None))
    return sorted(out, key=lambda f: f.dest.name)


def remaining_bytes(items: list[download.RemoteFile]) -> int:
    """Bytes still to download: listed sizes minus finished files and parts already on disk."""
    left = 0
    for item in items:
        if item.size is None:
            continue
        if item.dest.is_file() and item.dest.stat().st_size == item.size:
            continue
        part = item.dest.with_name(item.dest.name + ".part")
        left += max(0, item.size - (part.stat().st_size if part.is_file() else 0))
    return left


def download_models(items: list[download.RemoteFile], opener: download.Opener = download.urllib_opener,
                    progress: download.Progress | None = None) -> list[Path]:
    """Download every file in *items*, in order; stops at the first failure (finished files stay)."""
    return [download.fetch(item, opener, progress) for item in items]

