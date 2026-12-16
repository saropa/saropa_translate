"""Where ``profile.json`` lives and how it is written and read.

Why outside the repository: the profile holds machine paths and values that
must never be committed (R23). Windows: ``%LOCALAPPDATA%\\saropa-translate``;
macOS: ``~/Library/Application Support/saropa-translate``; other systems:
``$XDG_DATA_HOME`` or ``~/.local/share``.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import data_paths  # noqa: E402 - scripts/.shared: the single data-root definition
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

APP_FOLDER = "saropa-translate"
PROFILE_FILE = "profile.json"


def default_profile_path(platform_name: str, env: dict, home: Path) -> Path:
    """Return the per-user profile path for *platform_name* (``windows``, ``macos``, other)."""
    # Windows keeps per-machine app data under LOCALAPPDATA (not roamed).
    if platform_name == "windows":
        # The data root (a non-system drive when one exists), derived from this environment in one place.
        return data_paths.hub_root(environ=env) / PROFILE_FILE
    # macOS convention for app data.
    if platform_name == "macos":
        return home / "Library" / "Application Support" / APP_FOLDER / PROFILE_FILE
    # Linux and others: XDG data folder.
    base = env.get("XDG_DATA_HOME") or str(home / ".local" / "share")
    return Path(base) / APP_FOLDER / PROFILE_FILE


def save_profile(profile: dict, path: Path) -> Path:
    """Write *profile* atomically (temp file, then replace) and return the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(profile, indent=2), encoding="utf-8")
    # Replace in one step so a reader never sees half a profile.
    os.replace(tmp, path)
    return path


def load_profile(path: Path) -> dict | None:
    """Read a stored profile; None when there is none yet."""
    # No profile yet is a normal first-run state.
    if not path.is_file():
        return None
    return safe_read.read_json(path, "loader.load_profile", encoding="utf-8")
