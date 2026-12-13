"""Publish and commit rules: l10n steps that can be ignored, ``git add -u``/``-A`` auto-commits (WS06 task 2).

Source: the audit's pattern "Publish-time l10n steps can be ignored or are
advisory in lints, workspace, log-capture, drift and saropa.com" and the
saropa.com high finding (#4) where the translation auto-commit runs
``git add -u`` and stages every tracked change in the repository.
"""
from __future__ import annotations

import re
from pathlib import Path

from hub.configcheck import files
from hub.configcheck.runner import ConfigFinding, Rule, finding

# Script names that belong to a publish, release or deploy path. Public: the guard's publish target finds
# the steps it can extend with the same names (one finder, so the rule and the guard agree).
PUBLISH_NAME = re.compile(r"publish|release|deploy", re.IGNORECASE)

# Workflow files are part of the release path too (CI jobs that gate a release).
_WORKFLOW_DIR = ".github/workflows/"

# A line that runs or names a localization step.
# "locale" is matched case-sensitively (locale, Locale, LOCALE) so PowerShell's
# Save-LocalEdits ("LocalE...") is not read as a locale step.
_L10N_STEP = re.compile(r"l10n|(?-i:[Ll]ocale|LOCALE)|i18n|\bnls\b|translat", re.IGNORECASE)

# Signs that a failure of the nearby step is ignored, only warned about, or optional.
_IGNORABLE = re.compile(
    r"""check\s*=\s*False|\|\|\s*true\b|continue-on-error:\s*true|SilentlyContinue|\bignore\b|"""
    r"""except\s+Exception|except\s*:|\bon_warn\b|\bwarn(?:ing)?\s*\(|advisory|non-?fatal|"""
    # A printed "WARN:" after a failed step means the release only warns
    # (contacts: print_yellow("    WARN: manifest regeneration failed")).
    r"""["'\s]WARN(?:ING)?:""",
    re.IGNORECASE)

# A descriptive keyword argument holding a string (``summary="..."``,
# ``help="..."``). Fix: the marker words were found inside such text, so the
# rule reported its own summary ("can be ignored or is advisory"). A
# description says something about a step; it cannot make a failure ignored.
_DESCRIPTION = re.compile(r"""\b(?:summary|description|help)\s*=\s*(["'])(?:(?!\1).)*\1""")

# Lines on each side of a localization line searched for an ignorable marker:
# a try/except or a prompt sits a few lines from the call it wraps.
_WINDOW = 3

# ``git add`` with a staging-everything flag as an argument list:
# ``["git", "add", "-A"]``, ``("git", "add", "-u")``. A list always runs.
_ADD_ALL_ARGS = re.compile(
    r"""(?:["']git(?:\.exe)?["']|\bgit\w*)\s*,\s*["']add["']\s*,\s*["'](-u|-A|--all|--update|\.)["']""")

# The same as shell text: ``git add -u``, ``git add --all``, ``git add .``.
# It counts only where it runs (files.runs_text): bare in a shell script or
# inside a command-running call. Fix: a printed hint ("Would run: git add -A")
# and a comment beside an unrelated call were reported as auto-commits.
_ADD_ALL_TEXT = re.compile(r"""\bgit\s+add\s+(-u|-A|--all|--update|\.)(?=["'`\s;)&|]|$)""")


def _always(_root: Path) -> bool:
    """These rules scan every project; one without publish scripts yields nothing."""
    return True


def release_files(root: Path):
    """(relative path, path) for publish, release and deploy scripts and CI workflow files.

    Public: the guard's publish target lists the same files (``hub.guard.publish``).
    """
    # Only these suffixes can be a release file; other files need no relative path.
    suffixes = files.CODE_SUFFIXES | {".yml", ".yaml"}
    for path in files.walk(root, suffixes):
        name = files.rel(root, path)
        is_workflow = name.startswith(_WORKFLOW_DIR) and path.suffix.lower() in {".yml", ".yaml"}
        # The release path is named by the file or by a folder it sits in. Fix:
        # only the base name was tested, so scripts/modules/publish/orchestrator.py
        # (saropa-log-capture) was never read.
        is_script = path.suffix.lower() in files.CODE_SUFFIXES and PUBLISH_NAME.search(name)
        # Only release-path files can make a release ignore a localization
        # failure; test code that mentions them is not the release path.
        if (is_workflow or is_script) and not files.is_test_path(name):
            yield name, path


def _check_ignorable(root: Path) -> list[ConfigFinding]:
    """A localization step in a release file with an ignore, warn-only or optional marker nearby."""
    out = []
    for name, path in release_files(root):
        # Comments and docstrings are blanked (files.code_text): a "# type: ignore"
        # or a docstring describing the ignore option is not a step or a marker.
        text_lines = files.code_text(path).splitlines()
        reported: set[int] = set()
        for index, line in enumerate(text_lines):
            # Only localization steps are in scope.
            if not _L10N_STEP.search(line):
                continue
            low, high = max(0, index - _WINDOW), min(len(text_lines), index + _WINDOW + 1)
            for near in range(low, high):
                # Descriptive strings are removed first (see _DESCRIPTION).
                match = _IGNORABLE.search(_DESCRIPTION.sub("", text_lines[near]))
                # One finding per marker line, even when several l10n lines share it.
                if match and near not in reported:
                    reported.add(near)
                    out.append(finding(IGNORABLE, f"{name}:{index + 1}",
                                       f"Localization step can be skipped or only warns "
                                       f"('{match.group(0)}' at line {near + 1})"))
                    break
    return out


def _check_add_all(root: Path) -> list[ConfigFinding]:
    """``git add -u``, ``-A``, ``--all`` or ``.`` in a script (stages unrelated changes)."""
    out = []
    for name, path, _text in files.code_files(root):
        # Both patterns need "git"; a file whose code lacks it is not read line by line (fix for a
        # slow settings check: every code line was tested for a command).
        if "git" not in files.code_text(path):
            continue
        # Lines with comments and docstrings blanked: prose about git add is not a call.
        for number, line, bare in files.command_lines(path):
            match = _ADD_ALL_ARGS.search(line) or files.runs_text(path, line, bare, _ADD_ALL_TEXT)
            if match:
                out.append(finding(ADD_ALL, f"{name}:{number}",
                                   f"Auto-commit stages with 'git add {match.group(1)}', which picks up every "
                                   "tracked change, not only the files this step wrote"))
    return out


IGNORABLE = Rule(
    rule_id="publish.l10n_step_ignorable", severity="medium",
    summary="Publish-time localization step can be ignored or is advisory",
    applies=_always, check=_check_ignorable,
    audit_refs={"saropa_lints": "saropa_lints #5", "saropa_workspace": "saropa_workspace #10",
                "saropa-log-capture": "saropa-log-capture #6", "saropa_drift_advisor": "saropa_drift_advisor #19",
                "saropa.com": "saropa.com #3", "contacts": "contacts #3"})

ADD_ALL = Rule(
    rule_id="git.add_all_in_autocommit", severity="high",
    summary="Script stages with git add -u or -A",
    applies=_always, check=_check_add_all,
    audit_refs={"saropa.com": "saropa.com #4"})

RULES = [IGNORABLE, ADD_ALL]
