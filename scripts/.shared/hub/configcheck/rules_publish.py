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

# Script names that belong to a publish, release or deploy path.
_PUBLISH_NAME = re.compile(r"publish|release|deploy", re.IGNORECASE)

# Workflow files are part of the release path too (CI jobs that gate a release).
_WORKFLOW_DIR = ".github/workflows/"

# A line that runs or names a localization step.
_L10N_STEP = re.compile(r"l10n|locale|i18n|\bnls\b|translat", re.IGNORECASE)

# Signs that a failure of the nearby step is ignored, only warned about, or optional.
_IGNORABLE = re.compile(
    r"""check\s*=\s*False|\|\|\s*true\b|continue-on-error:\s*true|SilentlyContinue|\bignore\b|"""
    r"""except\s+Exception|except\s*:|\bon_warn\b|\bwarn(?:ing)?\s*\(|advisory|non-?fatal""",
    re.IGNORECASE)

# Lines on each side of a localization line searched for an ignorable marker:
# a try/except or a prompt sits a few lines from the call it wraps.
_WINDOW = 3

# ``git add`` with a staging-everything flag, as shell text or an argument
# list: ``git add -u``, ``["git", "add", "-A"]``, ``git add --all``, ``git add .``.
_ADD_ALL = re.compile(r"""\bgit["']?\s*,?\s*["']?add["']?\s*,?\s*["']?(-u|-A|--all|--update|\.)(?=["'\s,\])]|$)""")


def _always(_root: Path) -> bool:
    """These rules scan every project; one without publish scripts yields nothing."""
    return True


def _release_files(root: Path):
    """(relative path, path) for publish, release and deploy scripts and CI workflow files."""
    for path in files.walk(root):
        name = files.rel(root, path)
        is_workflow = name.startswith(_WORKFLOW_DIR) and path.suffix.lower() in {".yml", ".yaml"}
        is_script = path.suffix.lower() in files.CODE_SUFFIXES and _PUBLISH_NAME.search(path.name)
        # Only release-path files can make a release ignore a localization
        # failure; test code that mentions them is not the release path.
        if (is_workflow or is_script) and not files.is_test_path(name):
            yield name, path


def _check_ignorable(root: Path) -> list[ConfigFinding]:
    """A localization step in a release file with an ignore, warn-only or optional marker nearby."""
    out = []
    for name, path in _release_files(root):
        text_lines = files.lines(path)
        reported: set[int] = set()
        for index, line in enumerate(text_lines):
            # Only localization steps are in scope; comments are not steps.
            if files.is_comment(line) or not _L10N_STEP.search(line):
                continue
            low, high = max(0, index - _WINDOW), min(len(text_lines), index + _WINDOW + 1)
            for near in range(low, high):
                match = _IGNORABLE.search(text_lines[near])
                # One finding per marker line, even when several l10n lines share it.
                if match and near not in reported and not files.is_comment(text_lines[near]):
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
        for number, line in files.code_lines(path):
            match = _ADD_ALL.search(line)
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
