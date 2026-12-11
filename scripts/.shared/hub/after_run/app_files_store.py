"""Where ``app_files`` keeps its two files, and the only writes it makes.

Why a module of its own: ``app_files`` imports the catalog adapters to read a
project's translation files, and a module that knows catalog formats must not
also write files (the one-write-path rule, test_write_source_scan). The writes
live here, which knows no catalog format. Both files are in the tool's data
folder, never in a project, and the paths are fixed here so no caller can aim
a write anywhere else.
"""
from __future__ import annotations

from pathlib import Path

from hub.project_config._io import write_json_atomic

from . import steps

# The record of each project's app copies, beside the after-run records.
LINK_FILE = "app_files.json"
# The comparison's results per language, kept until a file they came from changes (a check runs often).
CACHE_FILE = "app_files_cache.json"


def record_path(hub: Path) -> Path:
    """``<data>/after_run/app_files.json``: one record for every project folder on this PC."""
    return steps.data_folder(hub) / LINK_FILE


def cache_path(hub: Path) -> Path:
    """``<data>/after_run/app_files_cache.json``: the last comparison of each language, by file signatures."""
    return steps.data_folder(hub) / CACHE_FILE


def save_record(hub: Path, data: dict) -> None:
    """Replace the record of app copies atomically, so a stopped run never leaves half of the owner's choices."""
    write_json_atomic(record_path(hub), data)


def save_cache(hub: Path, data: dict) -> None:
    """Replace the comparison cache atomically; raises OSError when the file is locked (the caller decides)."""
    write_json_atomic(cache_path(hub), data)
