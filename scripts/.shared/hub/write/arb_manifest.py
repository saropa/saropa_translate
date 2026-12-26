"""Rebuild an app's ARB translation manifest from the files on disk (local only; nothing is uploaded).

Why: contacts commits ``assets/l10n/manifest.json`` but only its publish step
regenerates it, so it falls behind the ARB files.

The schema is the consumer's own (contacts
``scripts/build/tools/generate_l10n_manifest.py``, schema v1)::

    {"schemaVersion": 1, "generatedAt": ISO-8601 UTC, "templateKeys": int,
     "locales": [{"code", "file", "keys", "percent", "updated", "hash"}]}

``keys`` counts non-``@`` string members; ``percent`` is floored against the
English template and is 100 for ``en_*`` packs (they fall back to US
English); ``updated`` is the last commit date of a clean tracked file, else
the file time; ``hash`` is the first 16 hex digits of the file's sha256.
Files with no strings are left out.

Deliberate differences: an unreadable ARB stops the run (hub invariant 3)
instead of being counted as empty and dropped from the manifest, and so does
an ARB with a repeated key, which ``catalog_check`` and ``import`` refuse.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path

from hub.adapters._jsontext import _refuse_duplicates
from i18n import target_paths

from .atomic import atomic_write_bytes
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

SCHEMA_VERSION = 1
# Layout defaults (the contacts layout), relative to the project root.
DEFAULT_DIR = "assets/l10n"
DEFAULT_TEMPLATE = "lib/l10n/app_en.arb"
MANIFEST_NAME = "manifest.json"
# ARB files and the part of the name that is the locale code.
_PREFIX, _SUFFIX = "app_", ".arb"
# Changes on every run, so it is ignored when deciding whether the manifest is stale.
_TIMESTAMP = "generatedAt"


class ManifestError(ValueError):
    """The manifest cannot be built or written."""


def _read(path: Path) -> tuple[bytes, int]:
    """(bytes, number of strings) of one ARB; a file that cannot be read or parsed stops the run."""
    try:
        raw = path.read_bytes()
        # Fix: plain json.loads kept the last of two equal keys, so --check passed a file
        # the other commands refuse. Same hook as the adapters, so the rule is one rule.
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_refuse_duplicates)
    except (OSError, ValueError) as exc:
        raise ManifestError(f"cannot read {path.name}: {exc}") from exc
    if not isinstance(data, dict):
        raise ManifestError(f"cannot read {path.name}: top level is not an object")
    # "@key" and "@@locale" are metadata, not translated strings.
    return raw, sum(1 for k, v in data.items() if not k.startswith("@") and isinstance(v, str))


def _git(folder: Path, *args: str) -> str:
    """Output of a read-only git command in *folder*."""
    # --no-optional-locks: "status" must not rewrite the project's index.
    return subprocess.run(["git", "--no-optional-locks", *args], cwd=folder, capture_output=True,
                          text=True, check=True, timeout=30,
                          # Non-UTF-8 bytes (a file name) become replacement characters instead of crashing on cp1252.
                          encoding="utf-8", errors="replace").stdout.strip()


def updated_date(path: Path) -> str:
    """YYYY-MM-DD (UTC): the last commit of a clean tracked file, else the file time.

    A fresh checkout gives every file today's time, which would make devices
    download unchanged languages again; the commit date does not move.
    """
    try:
        # A modified file changed after its last commit, so the commit date would be too old.
        if not _git(path.parent, "status", "--porcelain", "--", path.name):
            stamp = _git(path.parent, "log", "-1", "--format=%ct", "--", path.name)
            # Empty output means untracked or no history.
            if stamp.isdigit():
                return datetime.fromtimestamp(int(stamp), tz=timezone.utc).strftime("%Y-%m-%d")
    except (OSError, subprocess.SubprocessError):
        pass  # no git or not a repository: the file time below is the answer
    return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).strftime("%Y-%m-%d")


def _has_arbs(folder: Path) -> bool:
    """True when *folder* holds at least one ``app_*.arb`` file."""
    return any(Path(folder).glob(f"{_PREFIX}*{_SUFFIX}"))


def layout(root: Path, arb_dir: str | None = None, template: str | None = None) -> tuple[Path, Path]:
    """(ARB folder, English template) of the project at *root*; options given win.

    Fix: the folder was always ``assets/l10n`` (the contacts layout), so a plain Flutter app
    whose ``l10n.yaml`` says ``arb-dir: lib/l10n`` failed with "no app_*.arb files with
    strings in l10n". Without options the default folder is kept when it holds ARB files
    (contacts copies its packs there although its l10n.yaml names lib/l10n), else the
    folder ``l10n.yaml`` names. The template is the one ``l10n.yaml`` names, else the default.
    """
    from hub.configcheck import rules_catalogs  # noqa: PLC0415 - the one l10n.yaml reader
    root = Path(root)
    settings: dict[str, str] = {}
    config = root / rules_catalogs.L10N_YAML
    # A missing or unreadable l10n.yaml leaves the contacts defaults in place.
    if config.is_file():
        try:
            settings = rules_catalogs._yaml_settings(config.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError):
            settings = {}
    yaml_dir = settings.get("arb-dir")
    if arb_dir is not None:
        folder = root / arb_dir
    elif yaml_dir and not _has_arbs(root / DEFAULT_DIR):
        folder = root / yaml_dir
    else:
        folder = root / DEFAULT_DIR
    if template is not None:
        english = root / template
    elif yaml_dir or "template-arb-file" in settings:
        # gen-l10n's own defaults fill whichever of the two settings is left out.
        english = root / (yaml_dir or rules_catalogs.DEFAULT_ARB_DIR) / settings.get(
            "template-arb-file", rules_catalogs.DEFAULT_TEMPLATE)
    else:
        english = root / DEFAULT_TEMPLATE
    return folder, english


def has_text_list(root: Path, arb_dir: str | None = None, template: str | None = None) -> bool:
    """True when the project has Flutter text to list: the one place that decides it.

    Fix: every folder with a pubspec.yaml was taken for a Flutter app, so a pure Dart package
    (saropa_lints) was checked for ``lib/l10n/app_en.arb`` and warned that it was missing. A
    project has a text list when gen-l10n is set up (l10n.yaml), when ARB files or the English
    file are on disk, or when the folder or file was named by hand.
    """
    # A place named by hand says the project expects one, so a wrong name is an error, not silence.
    if arb_dir is not None or template is not None:
        return True
    from hub.configcheck import rules_catalogs  # noqa: PLC0415 - the one l10n.yaml reader
    if (Path(root) / rules_catalogs.L10N_YAML).is_file():
        return True
    folder, english = layout(root)
    # The template's own folder counts too: a lost English file beside its translations is still a text list.
    return english.is_file() or _has_arbs(folder) or _has_arbs(english.parent)


def build(folder: Path, template: Path) -> dict:
    """The manifest of the ARB files in *folder*, measured against *template*."""
    template_keys = _read(template)[1]
    # With no English strings every percentage would be meaningless.
    if template_keys == 0:
        raise ManifestError(f"the English template {template.name} has no strings")
    locales = []
    # sorted(Path) matches the consumer generator's order, so the diff stays small.
    for arb in sorted(Path(folder).glob(f"{_PREFIX}*{_SUFFIX}")):
        raw, keys = _read(arb)
        # An empty pack offers a device nothing.
        if keys == 0:
            continue
        code = arb.stem[len(_PREFIX):]
        # Regional English packs are sparse by design and complete by definition.
        percent = 100 if code.startswith("en_") else keys * 100 // template_keys
        locales.append({"code": code, "file": arb.name, "keys": keys, "percent": percent,
                        "updated": updated_date(arb), "hash": hashlib.sha256(raw).hexdigest()[:16]})
    # An empty list means a wrong folder; writing it would hide every language from the app.
    if not locales:
        raise ManifestError(f"no {_PREFIX}*{_SUFFIX} files with strings in {Path(folder).name}")
    return {"schemaVersion": SCHEMA_VERSION,
            _TIMESTAMP: datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "templateKeys": template_keys, "locales": locales}


def current(path: Path) -> dict | None:
    """The manifest on disk, or None when it is absent or unreadable (so it counts as stale)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def differences(old: Mapping | None, new: Mapping) -> list[str]:
    """What is stale: ``templateKeys`` and locale codes whose entry differs; empty when current."""
    # No usable manifest: everything is new.
    if old is None:
        return ["manifest"]
    out = [name for name in ("schemaVersion", "templateKeys") if old.get(name) != new[name]]
    rows = old.get("locales")
    before = {r.get("code"): r for r in rows if isinstance(r, dict)} if isinstance(rows, list) else {}
    after = {r["code"]: r for r in new["locales"]}
    # Added, removed and changed languages alike.
    out += sorted(str(c) for c in set(before) | set(after) if before.get(c) != after.get(c))
    return out


def require_writable(path: Path) -> None:
    """Refuse an output inside a protected project (saropa_lints is read-only)."""
    if target_paths.is_protected(path):
        raise ManifestError(f"{Path(path).name} is inside a protected project; nothing is written there")


def write(path: Path, manifest: Mapping) -> None:
    """Write the manifest in the consumer's form (indent 2, UTF-8, trailing newline), keeping CRLF."""
    require_writable(path)
    text = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    # Keep the line endings of the file being replaced, so the diff shows only data.
    if Path(path).is_file() and b"\r\n" in safe_read.read_bytes(Path(path), "arb_manifest.write"):
        text = text.replace("\n", "\r\n")
    atomic_write_bytes(Path(path), text.encode("utf-8"))
