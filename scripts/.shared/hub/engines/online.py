"""Online check: a newer build of an installed tag, and watched tags that came out (PLAN_engine_upgrade.md B4).

The only part of the Engines page that uses the internet. It sends public
model tag names to ``registry.ollama.ai`` and nothing else: no file, no
machine detail, no project text. Each request is written to the engine log
(``eventlog``), and the page's spinner line names the site, so the check is
never silent. A result cache in the hub folder (``engines/online_cache.json``)
keeps a page that opens often from asking again within ``max_age``.

Two questions, one request each:

* **Newer build of the same tag.** The public manifest
  (``https://registry.ollama.ai/v2/<namespace>/<model>/manifests/<tag>``)
  is fetched and its SHA-256 compared with the local ``/api/tags`` digest.
  The endpoint is undocumented, and that the two hashes are the same thing
  is **unverified**. Until the registry's ``digest_check.proven`` is true
  (one manual proof on an up-to-date model), the hashes are reported but
  ``newer_build`` stays None, so the page offers no Update button on a guess.
* **Watched tags.** For each ``watch`` name (``qwen4:8b``), 200 means it is
  out and 404 means not yet; anything else is unknown.

Hugging Face tags (``hf.co/...``) are not on the Ollama registry and are
skipped with the reason said.
"""
from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timedelta
from pathlib import Path

from hub.engines import eventlog

SCHEMA = "engines-online.v1"
REGISTRY_HOST = "registry.ollama.ai"
# The media type Ollama's own client asks for; the hash is of these exact bytes.
ACCEPT = "application/vnd.docker.distribution.manifest.v2+json"
TIMEOUT_S = 15.0
# A manifest is a few kilobytes; anything larger is not a manifest.
MAX_BYTES = 1_000_000
CACHE_FILE = "online_cache.json"
DEFAULT_MAX_AGE_HOURS = 12.0
# fetch(url, timeout) -> (HTTP status, body bytes); raises OSError when there is no connection.
Fetcher = Callable[[str, float], "tuple[int, bytes]"]


class OnlineError(OSError):
    """No answer from the registry (no connection, DNS, timeout)."""


def manifest_url(tag: str) -> str | None:
    """The public manifest URL of an Ollama library tag, or None for a tag not on that registry.

    ``qwen3:8b`` -> ``.../library/qwen3/manifests/8b``; ``user/model:tag``
    keeps its namespace; a tag with no ``:`` is ``latest``.
    """
    name = tag.strip()
    # Hugging Face pulls and other hosts are not on the Ollama registry.
    first = name.split("/", 1)[0]
    if "." in first or not name:
        return None
    repo, _, version = name.partition(":")
    namespace, _, model = repo.rpartition("/")
    return f"https://{REGISTRY_HOST}/v2/{namespace or 'library'}/{model}/manifests/{version or 'latest'}"


def urllib_fetch(url: str, timeout: float) -> tuple[int, bytes]:
    """The real fetcher: HTTPS to the Ollama registry only. Only reached on the owner's PC."""
    # The host is fixed: this code path must never send tag names anywhere else.
    if not url.startswith(f"https://{REGISTRY_HOST}/"):
        raise ValueError(f"online check goes to {REGISTRY_HOST} only")
    request = urllib.request.Request(url, headers={"Accept": ACCEPT, "User-Agent": "saropa-translate-engines/1"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        # 404 is an answer (not out yet / unknown tag), not a connection failure.
        return exc.code, b""
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise OnlineError(str(exc)) from exc


def _plain_digest(digest: str | None) -> str | None:
    """A digest without its ``sha256:`` prefix, lowercase; None stays None."""
    if not digest:
        return None
    return digest.split(":", 1)[-1].strip().lower()


def _ask(url: str, fetch: Fetcher, timeout: float) -> tuple[int | None, bytes, str | None]:
    """One request, logged; ``(status, body, error)`` with status None when there was no answer."""
    try:
        status, body = fetch(url, timeout)
    except OSError as exc:
        eventlog.write("engines.online.request", {"url": url, "error": str(exc)})
        return None, b"", str(exc) or "no connection"
    eventlog.write("engines.online.request", {"url": url, "http": status})
    return status, body, None


def check(installed: Mapping[str, str | None], watch: Iterable[str], *, proven: bool, fetch: Fetcher = urllib_fetch,
          now: datetime | None = None, timeout: float = TIMEOUT_S) -> dict:
    """Ask the registry about each installed tag (``tag -> local digest``) and each watched tag."""
    now = now or datetime.now().astimezone()
    builds: list[dict] = []
    failures = 0
    asked = 0
    for tag, local in sorted(installed.items()):
        url = manifest_url(tag)
        # Not an Ollama library tag: nothing to compare, and nothing is sent.
        if url is None:
            builds.append({"tag": tag, "url": None, "skipped": "not_on_ollama_registry", "http": None,
                           "remote_sha256": None, "local_digest": _plain_digest(local), "same": None,
                           "newer_build": None, "error": None})
            continue
        asked += 1
        status, body, error = _ask(url, fetch, timeout)
        failures += error is not None
        remote = hashlib.sha256(body).hexdigest() if status == 200 and body and len(body) <= MAX_BYTES else None
        local_plain = _plain_digest(local)
        same = None if remote is None or local_plain is None else remote == local_plain
        builds.append({"tag": tag, "url": url, "skipped": None, "http": status, "remote_sha256": remote,
                       "local_digest": local_plain, "same": same,
                       # Unproven hash match: report the hashes, decide nothing (module doc).
                       "newer_build": (not same) if (proven and same is not None) else None,
                       "error": error})
    released: list[dict] = []
    for tag in watch:
        url = manifest_url(tag)
        if url is None:
            continue
        asked += 1
        status, _body, error = _ask(url, fetch, timeout)
        failures += error is not None
        released.append({"tag": tag, "url": url, "http": status,
                         "released": True if status == 200 else False if status == 404 else None, "error": error})
    # Every request failed: the page says "online check failed" and keeps the local status.
    offline = asked > 0 and failures == asked
    result = {"schema": SCHEMA, "checked_at": now.isoformat(timespec="seconds"), "from_cache": False,
              "digest_check_proven": proven, "offline": offline, "requests": asked, "failed": failures,
              "builds": builds, "watch": released}
    eventlog.write("engines.online", {"requests": asked, "failed": failures, "offline": offline,
                                      "released": [w["tag"] for w in released if w["released"]],
                                      "newer_builds": [b["tag"] for b in builds if b["newer_build"]]})
    return result


def cache_path(hub_root: Path) -> Path:
    """The result cache in the hub folder."""
    return Path(hub_root) / "engines" / CACHE_FILE


def load_cache(hub_root: Path, *, max_age_hours: float, now: datetime) -> dict | None:
    """The last result when it is younger than *max_age_hours*, marked ``from_cache``; else None."""
    path = cache_path(hub_root)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        age = now - datetime.fromisoformat(data["checked_at"])
    except (OSError, ValueError, KeyError, TypeError):
        # A damaged cache (or a time without a zone) is ignored; the check runs again.
        return None
    # A failed (offline) result is never reused: the next open should try again.
    if data.get("offline") or age > timedelta(hours=max_age_hours):
        return None
    return {**data, "from_cache": True}


def save_cache(hub_root: Path, result: Mapping) -> None:
    """Keep *result* for the next page open (an offline result is not worth keeping)."""
    if result.get("offline"):
        return
    path = cache_path(hub_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dict(result), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
