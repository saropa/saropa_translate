"""The old Ollama app's settings file (Windows ``%APPDATA%\\Ollama\\settings.json``) and its model folder.

Why this exists: older Windows Ollama apps kept the "Model location" in this small JSON file
(``{"modelLocation": "<folder>"}``); newer apps keep it in their database. The file stays behind
after an upgrade, so it can still name a folder the owner moved away from. The setup check counted
that folder as "named by a setting" (so it was protected and warned about) while its advice named
only the variables and the app's Model location, which the owner had already fixed: the warning
could not be cleared by following it. One reader here serves the profile probe, the delete
protection and the setup fix, so all three agree on what the file says.

Writing happens only from the setup fix after a click (``hub.setup.fixes``): a backup copy is
made first and every other key in the file is kept.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# The key the old app reads; the only one this module ever changes.
LOCATION_KEY = "modelLocation"
# The backup name beside the file; a numbered name is used when this one is taken.
BACKUP_SUFFIX = ".bak"
# Highest numbered backup tried before giving up (a folder full of backups is not worth overwriting).
MAX_BACKUPS = 99


def default_path(env: dict | None = None) -> Path | None:
    """Where the old app keeps the file on this PC, or None off Windows (the file never existed there).

    *env* is the environment to read ``APPDATA`` from (tests pass their own); None reads this process's.
    """
    # Only the Windows app ever wrote this file.
    if os.name != "nt":
        return None
    env = os.environ if env is None else env
    appdata = env.get("APPDATA")
    # Without APPDATA there is no roaming folder to look in.
    if not appdata:
        return None
    return Path(appdata) / "Ollama" / "settings.json"


def read_location(path: Path | str | None) -> str | None:
    """The folder the file names, or None when there is no file, no entry, or the file cannot be read.

    Why None on a damaged file: a reader that cannot tell what the file says must not invent a folder;
    the profile probe reports the error itself (``legacy_error``).
    """
    # No path, or no file at that path: nothing names a folder.
    if path is None or not Path(path).is_file():
        return None
    try:
        # utf-8-sig: a file saved by a Windows editor may start with a byte-order mark, which plain utf-8 refuses.
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    value = data.get(LOCATION_KEY) if isinstance(data, dict) else None
    # Only a non-empty text value is a folder.
    return value if isinstance(value, str) and value.strip() else None


def backup_path(path: Path | str) -> Path:
    """A backup name beside *path* that does not exist yet: ``settings.json.bak``, else ``.bak2`` and up.

    Why never overwrite: an earlier backup may be the only copy of an older value the owner wants back.
    Raises FileExistsError when every name up to ``MAX_BACKUPS`` is taken.
    """
    path = Path(path)
    first = path.with_name(path.name + BACKUP_SUFFIX)
    # The plain name first, so the common case reads "settings.json.bak".
    if not first.exists():
        return first
    for n in range(2, MAX_BACKUPS + 1):
        candidate = path.with_name(f"{path.name}{BACKUP_SUFFIX}{n}")
        # The first free number wins.
        if not candidate.exists():
            return candidate
    raise FileExistsError(f"no free backup name beside {path}")


def write_location(path: Path | str, folder: str, backup: Path | str | None = None) -> Path:
    """Point the file's model folder at *folder*, keeping every other key; returns the backup made first.

    The backup is a byte copy made before anything is written, so a failed write leaves the original
    and its copy. A file that is not a JSON object is refused (ValueError): rewriting it would drop
    whatever it holds. Nothing is moved or deleted; only this one file changes.

    *backup*: the name the preview promised; None picks one with ``backup_path``. A name that exists
    by now is refused (FileExistsError), so an earlier backup is never overwritten.
    """
    path = Path(path)
    raw = safe_read.read_bytes(path, "legacy_settings.write_location")
    # utf-8-sig for the same reason as read_location (a byte-order mark).
    # Path passed so a bad-JSON error names the settings file.
    data = safe_read.loads(raw.decode("utf-8-sig"), "legacy_settings.write_location", path)
    # Only an object can carry the key; anything else is not the file this module knows.
    if not isinstance(data, dict):
        raise ValueError(f"{path} is not a JSON object")
    backup = Path(backup) if backup else backup_path(path)
    # The promised name was taken between the preview and the click: never overwrite an earlier copy.
    if backup.exists():
        raise FileExistsError(f"{backup} already exists")
    # copy2 keeps the time stamps, so the backup shows when the old value was last written.
    shutil.copy2(path, backup)
    data[LOCATION_KEY] = folder
    # Same layout the app writes (two-space indent); ensure_ascii off keeps non-English folder names readable.
    text = json.dumps(data, indent=2, ensure_ascii=False)
    # Keep the file's own line endings and final newline, so the only difference is the one value.
    newline = "\r\n" if b"\r\n" in raw else "\n"
    text = text.replace("\n", newline) + (newline if raw.endswith(b"\n") else "")
    path.write_bytes(text.encode("utf-8"))
    return backup
