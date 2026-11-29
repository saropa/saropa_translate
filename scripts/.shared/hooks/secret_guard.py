"""Secret scan for the git pre-commit hook (WS20 task 5, owner ruling R26).

Blocks a commit when a staged file holds a key-shaped string: a known
provider prefix, a secret-named assignment of a long literal, or a
high-entropy token. The detection rules live in
``scripts/.shared/hub/keystore/shapes.py`` so ``translate.py keys`` uses the
same ones.

Two modes:
  * ``secret_guard.py PATH...`` scans the files on disk.
  * ``secret_guard.py --staged PATH...`` scans the staged (index) content of
    each path with ``git show :PATH``, which is what the commit will hold.
    This is the mode ``.githooks/pre-commit`` runs.

A report names the file, line, column and kind, never the matched text, so
the hook output (often kept in terminal logs) does not repeat the leak. A
line with ``secret-guard: allow`` is skipped.

Exit codes: 0 = clean, 2 = key-shaped text found (same as spelling_guard).
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

# The repo root is three levels up: scripts/.shared/hooks/secret_guard.py
# (moved from scripts/hooks/ when scripts/ was reduced to translate.py and
# build.py). The old parents[2] would now land on scripts/, so `git show`
# would run from the wrong directory and the shapes import would miss.
_REPO_ROOT = Path(__file__).resolve().parents[3]
_SHARED = _REPO_ROOT / "scripts" / ".shared"
# Put the library folder on sys.path only once, so a test that imports this
# module repeatedly does not grow the path.
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))

from hub.keystore.shapes import Finding, scan_text  # noqa: E402

# Files above this size are skipped: generated data, not hand-written config.
MAX_BYTES = 2 * 1024 * 1024
# A NUL byte in the first block marks a binary file; binary content is not scanned.
SNIFF_BYTES = 8192
# npm lock files carry one Subresource Integrity hash per package, which reads
# as a high-entropy token. Only a whole line of exactly that shape, in a file
# named package-lock.json, is exempt (WS13 tracks extension/package-lock.json);
# any other line of a lock file, and the same line in any other file, is still
# scanned (owner approval, 2026-11-29).
LOCK_FILE = "package-lock.json"
_INTEGRITY_LINE = re.compile(r'^\s*"integrity": "sha(?:256|384|512)-[A-Za-z0-9+/]+={0,2}",?\s*$')


def _lock_exempt(path: str, text: str, finding: Finding) -> bool:
    """True for a finding on an npm integrity-hash line of a package-lock.json."""
    if Path(path).name != LOCK_FILE:
        return False
    lines = text.splitlines()
    # Findings count lines from 1; a line number outside the text is never exempt.
    if not 1 <= finding.line <= len(lines):
        return False
    return bool(_INTEGRITY_LINE.match(lines[finding.line - 1]))


def _decode(data: bytes) -> str | None:
    """UTF-8 text of *data*, or None for binary or oversized content."""
    if len(data) > MAX_BYTES or b"\0" in data[:SNIFF_BYTES]:
        return None
    return data.decode("utf-8", errors="replace")


def _staged_bytes(path: str) -> bytes | None:
    """The index content of *path* (what the commit holds); None when git cannot show it."""
    result = subprocess.run(["git", "show", f":{path}"], cwd=str(_REPO_ROOT), capture_output=True, check=False)
    # A deleted or unmerged path has no single staged blob; nothing to scan.
    if result.returncode != 0:
        return None
    return result.stdout


def scan_paths(paths: list[str], staged: bool = False) -> list[tuple[str, Finding]]:
    """Findings for each path, as (path, finding) pairs in input order."""
    hits: list[tuple[str, Finding]] = []
    for path in paths:
        if staged:
            data = _staged_bytes(path)
        else:
            try:
                data = Path(path).read_bytes()
            except OSError:
                # A path that vanished between staging and the hook has nothing to scan.
                data = None
        text = _decode(data) if data is not None else None
        if text is None:
            continue
        hits.extend((path, f) for f in scan_text(text) if not _lock_exempt(path, text, f))
    return hits


def main(argv: list[str]) -> int:
    """Scan the given paths; print each finding without its text; exit 2 if any."""
    staged = "--staged" in argv
    paths = [a for a in argv if a != "--staged"]
    hits = scan_paths(paths, staged=staged)
    for path, f in hits:
        print(f"{path}:{f.line}:{f.column}: {f.kind} ({f.detail})", file=sys.stderr)
    if hits:
        print(f"\nCommit blocked: {len(hits)} key-shaped string(s) staged. Keys belong in the key store "
              "(py -3 scripts/translate.py keys set ENGINE), never in the repository. For a reviewed false positive, add "
              "'secret-guard: allow' to that line.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
