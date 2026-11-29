"""Changelog guard for the git pre-commit hook.

Adapted from saropa_lints ``scripts/hooks/changelog_guard.py``. Keeps only the
guard that applies to this repo: CHANGELOG.md must contain at most one
Unreleased section, because automated sessions must append to the open
section instead of starting a new one. The pubspec/tag drift guard of the
source was dropped: this repo has no pubspec.yaml and no release tags yet.

Exit codes: 0 = clean, 2 = more than one Unreleased section.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

# Repo root is three levels up: scripts/.shared/hooks/changelog_guard.py
# (moved from scripts/hooks/ when scripts/ was reduced to translate.py and build.py).
_REPO_ROOT = Path(__file__).resolve().parents[3]

# Matches " - Unreleased" or " — Unreleased" (em-dash) with typo tolerance,
# same pattern as the saropa_lints source.
_UNRELEASED_SUFFIX_PAT = r"\s*(?:-|—)\s*unreleas\w*"


def count_unreleased_sections(text: str) -> int:
    """Count ``## Unreleased``, ``## [Unreleased]`` and ``## [X.Y.Z] — Unreleased`` headings."""
    # Bare headings: this repo's CHANGELOG starts with "## Unreleased" (no
    # brackets), which the saropa_lints pattern did not count.
    pure = len(re.findall(r"^## \[?Unreleased\]?\s*$", text, re.MULTILINE | re.IGNORECASE))
    suffixed = len(re.findall(
        rf"^## \[[^\]]+\]{_UNRELEASED_SUFFIX_PAT}", text, re.MULTILINE | re.IGNORECASE,
    ))
    return pure + suffixed


def main() -> int:
    """Check the staged CHANGELOG.md; the hook only calls this when it is staged."""
    changelog = _REPO_ROOT / "CHANGELOG.md"
    if not changelog.is_file():
        return 0
    count = count_unreleased_sections(changelog.read_text(encoding="utf-8"))
    if count <= 1:
        return 0
    sys.stderr.write(
        f"CHANGELOG.md has {count} Unreleased sections; merge them into one.\n"
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
