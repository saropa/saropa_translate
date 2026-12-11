"""Would a project's old generator put its cached values back over the hub's? (reads project code only)

The old generators (``generate_locales.py`` and its copies) rebuild each
language file from their cache: a cached value is served first, a live
machine translation fills what the cache lacks, and the shipped value is
used only when both fail. So once the hub writes a new value, the next run
of the old generator puts the cached old value back for every string its
cache holds, and translates the rest again.

``scan`` reads the project's script files as text and reports each file
that both names a cache file (``mt_strings.json``, ``mt_provenance.json``
or ``machine_translate``) and writes files (``write_text``, ``json.dump``,
``writeFileSync`` and similar). Nothing is imported or run. This is a text
check: a file it names may be dead code, and a generator written another way
is not found; the report says it was found by reading the code.

``at_risk`` is the per-string part of the warning: a string whose old cache
entry differs from the value the hub is about to write would be put back.
"""
from __future__ import annotations

import os
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from hub.project_folder import OLD_PROJECT_FOLDER, SHARED_FOLDER

from . import oldcache

# Script files an old generator is written in.
_SUFFIXES = frozenset({".py", ".js", ".mjs", ".cjs", ".ts", ".ps1", ".sh", ".bat", ".cmd"})
# Text that shows a file reads the old cache or calls the old translator.
CACHE_MARKERS: tuple[str, ...] = ("mt_strings.json", "mt_provenance.json", "machine_translate(",
                                  "prefetch_machine_translations")
# Text that shows a file writes files.
WRITE_MARKERS: tuple[str, ...] = ("write_text(", "json.dump(", "writeFileSync(", "writeFile(",
                                  "_write_json", "write_json", "Set-Content", "Out-File")
# Largest script read; anything bigger is data, not a generator.
_MAX_BYTES = 2 * 1024 * 1024
# Folders never read: build output, dependencies, version control, the
# hub's own state folder and the cache folders themselves (data, not code).
_SKIP_DIRS = frozenset({".git", "node_modules", ".dart_tool", "build", "dist", "out", ".venv", "venv",
                        "__pycache__", "worktrees", SHARED_FOLDER, OLD_PROJECT_FOLDER, ".cache"})
MAX_DEPTH = 8


@dataclass
class GeneratorReport:
    """What the code scan found in one project.

    Fields:
        files: project-relative paths of scripts that read the old cache and write files.
        caches: old cache folders found in the project (``oldcache.discover``).
    """

    files: list[str] = field(default_factory=list)
    caches: list[Path] = field(default_factory=list)

    @property
    def would_overwrite(self) -> bool:
        """True when a script that rebuilds language files from the old cache was found."""
        return bool(self.files)


def scan(project_root: Path) -> GeneratorReport:
    """Read the project's script files and list the old generators (read only)."""
    root = Path(project_root)
    report = GeneratorReport(caches=oldcache.discover(root))
    base_depth = len(root.parts)
    for current, dirs, files in os.walk(root):
        here = Path(current)
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
        # Depth limit: deep folders are vendored code, not the project's generator.
        if len(here.parts) - base_depth >= MAX_DEPTH:
            dirs[:] = []
        for name in sorted(files):
            path = here / name
            if path.suffix.lower() in _SUFFIXES and _is_generator(path):
                report.files.append(path.relative_to(root).as_posix())
    report.files.sort()
    return report


def _is_generator(path: Path) -> bool:
    """True when the file text names the old cache and writes files."""
    try:
        if path.stat().st_size > _MAX_BYTES:
            return False
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        # An unreadable file cannot be judged; it is not reported as a generator.
        return False
    return any(m in text for m in CACHE_MARKERS) and any(m in text for m in WRITE_MARKERS)


def at_risk(caches: Iterable[oldcache.OldCache], locale: str, english: str, new_value: str | None) -> bool:
    """True when an old cache entry for the string holds a value other than *new_value*.

    That entry is what the old generator serves first, so it would replace
    the hub's value the next time the generator runs.
    """
    hit = oldcache.any_hit(caches, locale, english)
    return hit is not None and hit.value != new_value
