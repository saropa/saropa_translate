"""Changelog guard for the git pre-commit hook.

Adapted from saropa_lints ``scripts/hooks/changelog_guard.py``. Keeps only the
guard that applies to this repo: CHANGELOG.md must contain at most one
Unreleased section, because automated sessions must append to the open
section instead of starting a new one. The pubspec/tag drift guard of the
source was dropped: this repo has no pubspec.yaml.

The open heading's accepted forms are defined here, once; ``publish_flow``
imports the same pattern, so a heading the guard accepts is one a release
can read.

``log_link_problems`` checks each section's ``[log]`` link against the
version its heading names. ``build.py check`` runs it, and publish.py runs
that check before it edits a version file; the commit hook does not run it.
``publish_flow.apply_version`` runs it again on the renamed text, which is the
first time a bare ``## Unreleased`` section has a version to compare with.

Exit codes: 0 = clean, 2 = more than one Unreleased section, or an open
heading that publish.py cannot read.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

# Repo root is three levels up: scripts/.shared/hooks/changelog_guard.py
# (moved from scripts/hooks/ when scripts/ was reduced to translate.py and build.py).
_REPO_ROOT = Path(__file__).resolve().parents[3]

# The open section on its own line: "## Unreleased", "## [Unreleased]", or the planned-version
# form "## [0.2.3] - Unreleased" (em dash too). Group 1 is the planned version, when named.
UNRELEASED_HEADING = re.compile(
    r"^## (?:\[?Unreleased\]?|\[(\d+\.\d+\.\d+)\][ \t]*(?:-|\u2014)[ \t]*Unreleased)[ \t]*$",
    re.MULTILINE | re.IGNORECASE)
# Any "## " heading that claims to be open: the "unreleas" stem, so the endings the source
# guard tolerated as typos are still seen (and then rejected as unreadable).
_CLAIMS_OPEN = re.compile(r"^##[ \t].*unreleas.*$", re.MULTILINE | re.IGNORECASE)

# Where every section's "[log]" link points: the version's anchor on the saropa.com changelog
# page of its major line ("0.x" for 0.2.3). Defined once; the check builds the expected URL from it.
LOG_URL_BASE = "https://saropa.com/developers/saropa-translate/changelog/"
# Any "## " heading, which starts a section; group 1 is the line after "## ".
_SECTION_HEADING = re.compile(r"^## (.*)$", re.MULTILINE)
# The version a section heading names: "## 0.1.0", "## [0.2.2] - 2026-11-30", "## [0.2.3] - Unreleased".
# The tail allows "\r" so a file saved with CRLF line endings is read the same.
_HEADING_VERSION = re.compile(r"^\[?(\d+)\.(\d+)\.(\d+)\]?(?:[ \t\r]|$)")
# A "[log](...)" link; group 1 is the target as written.
_LOG_LINK = re.compile(r"\[log\]\(([^)\s]*)\)", re.IGNORECASE)
# HTML comments: the maintenance note shows the link pattern with placeholders, which is no link.
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)


def count_unreleased_sections(text: str) -> int:
    """Count every ``## `` heading that claims to be an Unreleased section, readable or not."""
    return len(_CLAIMS_OPEN.findall(text))


def unreadable_headings(text: str) -> list[str]:
    """Headings that claim to be open but are not in a form publish.py reads.

    Fix: the guard accepted forms such as ``## [Next] - Unreleased``, which
    the release then reported as "no Unreleased section".
    """
    return [m[0].rstrip() for m in _CLAIMS_OPEN.finditer(text) if not UNRELEASED_HEADING.fullmatch(m[0])]


def heading_problems(text: str) -> list[str]:
    """Plain problem lines for the hook and ``build.py check``; empty when the headings are fine."""
    problems: list[str] = []
    count = count_unreleased_sections(text)
    # Two open sections: entries would be split, and a release would take only the first.
    if count > 1:
        problems.append(f"CHANGELOG.md has {count} Unreleased sections; merge them into one.")
    # Named heading by heading so the fix is a direct edit.
    problems += [f"CHANGELOG.md heading {ascii(heading)} cannot be read by publish.py; use '## Unreleased' "
                 "or '## [X.Y.Z] - Unreleased'." for heading in unreadable_headings(text)]
    return problems


def expected_log_url(version: str) -> str:
    """The ``[log]`` target for *version* (``X.Y.Z``): ``<base><major>.x/#vX-Y-Z``."""
    return f"{LOG_URL_BASE}{version.split('.')[0]}.x/#v{version.replace('.', '-')}"


def log_link_problems(text: str) -> list[str]:
    """Problem lines for each ``[log]`` link that does not point at its section's version.

    A copied overview line can keep the previous release's anchor, or a new major
    line keep the old ``<major>.x`` page, and the link then opens the wrong notes.
    A section with no link is allowed. A section whose heading names no version
    (``## Unreleased``) has nothing to compare with until the release names it,
    so its links are not judged here; the release checks the renamed text.
    """
    text = _HTML_COMMENT.sub("", text)
    headings = list(_SECTION_HEADING.finditer(text))
    problems: list[str] = []
    for index, heading in enumerate(headings):
        version = _HEADING_VERSION.match(heading[1])
        # No version in the heading (title-like or bare Unreleased): nothing to compare.
        if not version:
            continue
        expected = expected_log_url(".".join(version.groups()))
        # The section runs to the next "## " heading, or to the end of the file for the last one.
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        for link in _LOG_LINK.finditer(text, heading.end(), end):
            # Exact match only: a different host, page, major line or anchor all open the wrong notes.
            if link[1] != expected:
                problems.append(f"CHANGELOG.md section {ascii(heading[0].rstrip())}: [log] link {ascii(link[1])} "
                                f"should be {expected}")
    return problems


def main() -> int:
    """Check the staged CHANGELOG.md; the hook only calls this when it is staged."""
    changelog = _REPO_ROOT / "CHANGELOG.md"
    if not changelog.is_file():
        return 0
    # ascii() in the messages keeps a cp1252 console from failing on a heading's characters.
    problems = heading_problems(changelog.read_text(encoding="utf-8"))
    if not problems:
        return 0
    sys.stderr.write("\n".join(problems) + "\n")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
