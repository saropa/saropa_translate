"""Downloads for the llama.cpp runner: the llama.cpp release and the model files, resumable and checked.

Rules (each tested with a fake opener; ``_hub_env`` blocks real sockets):

* **Known hosts only.** Requests go to GitHub (release list and assets) and
  Hugging Face (file list and files). A redirect to any other host is refused
  before the body is read (``allowed_url``), as the Ollama installer download
  does.
* **Resumable.** A file downloads to ``<name>.part``; a later start asks for
  the rest with a ``Range`` header, so a stopped 12 GB part is not fetched
  again from the start. A server that ignores the range sends the whole file,
  which replaces the part.
* **Checked.** The finished size must equal the listed size, and the sha256
  must equal the listed one when the source lists it (Hugging Face lists it
  for every large file, GitHub for release assets). Only then is the part
  renamed to its real name; a mismatch deletes the part.
* **No go-ahead here.** The caller (``hub.cli.llamacpp``) checks the owner's
  go-ahead before calling; this module only moves bytes.
"""
from __future__ import annotations

import hashlib
import json
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

ALLOWED_SUFFIXES = ("github.com", "githubusercontent.com", "huggingface.co", "hf.co")
USER_AGENT = "saropa-translate-llamacpp/1"
CHUNK = 1 << 20
TIMEOUT = 60.0
# A release or file list is small; a larger answer is not what was asked for.
MAX_JSON_BYTES = 8 << 20


class DownloadError(RuntimeError):
    """A download failed or its result did not match the listing; nothing was kept under the real name."""


@dataclass(frozen=True)
class RemoteFile:
    """One file to fetch: where from, where to, how big, and its sha256 when listed."""

    url: str
    dest: Path
    size: int | None
    sha256: str | None


# opener(url, headers) -> a response with .status, .headers (mapping), .read(n), .geturl(), .close()
Opener = Callable[[str, dict], object]
# progress(file name, bytes done, bytes total or None)
Progress = Callable[[str, int, "int | None"], None]


def allowed_url(url: str) -> bool:
    """True for an https address on GitHub or Hugging Face (or their file hosts)."""
    parts = urllib.parse.urlsplit(url or "")
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host:
        return False
    return any(host == s or host.endswith("." + s) for s in ALLOWED_SUFFIXES)


def urllib_opener(url: str, headers: dict):
    """The real opener: urllib with the hub's user agent. Only reached on the owner's PC after a click."""
    import urllib.error  # noqa: PLC0415 - only a clicked download goes online
    import urllib.request  # noqa: PLC0415

    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **headers})
    try:
        return urllib.request.urlopen(request, timeout=TIMEOUT)  # noqa: S310 - https and host checked by callers
    except urllib.error.HTTPError as exc:
        # An HTTP error is an answer with a status (416 for a finished part, 404 for a missing file).
        return exc


def _status(resp) -> int:
    """The response status (urllib responses call it status or code)."""
    return int(getattr(resp, "status", None) or getattr(resp, "code", 0) or 0)


def get_json(url: str, opener: Opener = urllib_opener, headers: dict | None = None):
    """One JSON answer from an allowed host; ``DownloadError`` on any failure."""
    if not allowed_url(url):
        raise DownloadError(f"not an allowed address: {url}")
    try:
        resp = opener(url, dict(headers or {}))
    except OSError as exc:
        raise DownloadError(f"{url}: {exc}") from exc
    try:
        if not allowed_url(resp.geturl()):
            raise DownloadError(f"redirected to an unexpected address: {resp.geturl()}")
        if _status(resp) >= 400:
            raise DownloadError(f"{url}: HTTP {_status(resp)}")
        raw = resp.read(MAX_JSON_BYTES + 1)
    finally:
        resp.close()
    if len(raw) > MAX_JSON_BYTES:
        raise DownloadError(f"{url}: the answer is larger than expected")
    try:
        return json.loads(raw.decode("utf-8"))
    except ValueError as exc:
        raise DownloadError(f"{url}: the answer is not JSON") from exc


def _hash_of(path: Path) -> "hashlib._Hash":
    """A sha256 already fed with the bytes of *path* (the part a resume continues)."""
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(CHUNK), b""):
            digest.update(chunk)
    return digest


def fetch(item: RemoteFile, opener: Opener = urllib_opener, progress: Progress | None = None) -> Path:
    """Download *item* to its destination (resuming a part); returns the destination.

    A destination that already exists with the listed size is kept as it is
    (a finished earlier download), so running a download again is cheap.
    """
    if not allowed_url(item.url):
        raise DownloadError(f"not an allowed address: {item.url}")
    dest = item.dest
    if dest.is_file() and item.size is not None and dest.stat().st_size == item.size:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    have = part.stat().st_size if part.is_file() else 0
    # A part at or past the listed size cannot be resumed: start again.
    if item.size is not None and have >= item.size:
        part.unlink()
        have = 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    try:
        resp = opener(item.url, headers)
    except OSError as exc:
        raise DownloadError(f"{dest.name}: {exc}") from exc
    try:
        # The address after redirects is known before the body is read: a wrong host keeps nothing.
        if not allowed_url(resp.geturl()):
            raise DownloadError(f"{dest.name}: redirected to an unexpected address: {resp.geturl()}")
        status = _status(resp)
        if status >= 400:
            raise DownloadError(f"{dest.name}: HTTP {status}")
        # 206 continues the part; a 200 is the whole file, which replaces it.
        resume = have > 0 and status == 206
        digest = _hash_of(part) if resume else hashlib.sha256()
        done = have if resume else 0
        with open(part, "ab" if resume else "wb") as out:
            while True:
                chunk = resp.read(CHUNK)
                if not chunk:
                    break
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if progress is not None:
                    progress(dest.name, done, item.size)
    finally:
        resp.close()
    if item.size is not None and done != item.size:
        # A short body is a dropped connection: the part stays for the next resume.
        raise DownloadError(f"{dest.name}: stopped at {done} of {item.size} bytes; run the download again to resume")
    if item.sha256 and digest.hexdigest().lower() != item.sha256.lower():
        part.unlink()
        raise DownloadError(f"{dest.name}: the sha256 does not match the listing; the download was deleted")
    part.replace(dest)
    return dest
