"""Contract C8: configuration-check types, rule registry and runner (WS06 task 1).

A rule is a read-only check over one project tree. ``run`` applies every
registered rule (or the ones given) whose ``applies`` predicate holds, and
fills in the project name and the audit reference on each finding, so a rule
module only states what it saw and where.

The registry is built from the ``rules_*`` modules listed in ``RULE_MODULES``,
imported on first use rather than at import time: the rule modules import the
types from here, and a lazy import keeps that from being circular.
"""
from __future__ import annotations

import dataclasses
import importlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from . import files

# Severity names, most severe first; the order sorts findings in a report.
SEVERITIES = ("critical", "high", "medium", "low")

Severity = Literal["critical", "high", "medium", "low"]

# Rule modules, by theme, in report order. A new theme is one more name here.
RULE_MODULES = ("rules_engine", "rules_locales", "rules_locale_codes", "rules_publish", "rules_packaging",
                "rules_hooks", "rules_interactive", "rules_manifest", "rules_catalogs", "rules_code",
                "rules_code_flow", "rules_qa_code", "rules_qa_data", "rules_gates")


@dataclass(frozen=True)
class ConfigFinding:
    """One configuration issue in one project (contract C8).

    ``evidence`` is ``path:line`` (or a bare path for a missing-file finding)
    relative to the project root with forward slashes. ``audit_ref`` points
    at the finding in ``docs/CONFIG_AUDIT_2026-11-29.md`` that the rule was
    written for, when this project and rule match one there.
    """

    rule_id: str
    severity: Severity
    project: str
    evidence: str
    detail: str
    audit_ref: str | None = None


@dataclass(frozen=True)
class Rule:
    """A read-only check (contract C8). ``rule_id`` is stable once merged.

    ``applies`` is a cheap test (a file or folder exists) that lets a rule
    skip projects it is not about; ``check`` returns findings whose
    ``project`` may be empty, because ``run`` fills it in.
    """

    rule_id: str
    severity: str
    summary: str
    applies: Callable[[Path], bool]
    check: Callable[[Path], list[ConfigFinding]]
    # Per-project references into the 2026-11-29 audit, keyed by the project
    # folder name used there. Not part of C8's call signature; it defaults to
    # empty so a rule written to the bare contract still works.
    audit_refs: dict[str, str] = dataclasses.field(default_factory=dict)


def split_evidence(evidence: str | None) -> tuple[str | None, int | None]:
    """``(file, line)`` of a finding's *evidence* (``path:line`` or a bare path); the one parser.

    Screens, the Problems panel and the commit check open a note at its file and line, so the
    split lives here, beside the type that defines the format, and no consumer parses the text
    again. Only the last ``:`` counts and only when a positive whole number follows it, so a
    folder name with a colon stays part of the path. A bare path gives line None; empty
    evidence gives ``(None, None)`` because there is nothing to open.
    """
    text = (evidence or "").strip()
    # No evidence (a settings check that could not run at all): nothing to open.
    if not text:
        return None, None
    head, sep, tail = text.rpartition(":")
    # "path:12": a real line number after the last colon. Line 0 is not a line (lines are 1-based).
    if sep and head and tail.isdigit() and int(tail) > 0:
        return head, int(tail)
    # A bare path, or a colon that is part of the path (no number after it).
    return text, None


def finding(rule: Rule, evidence: str, detail: str) -> ConfigFinding:
    """A finding of *rule*; ``run`` fills in the project and the audit reference."""
    return ConfigFinding(rule_id=rule.rule_id, severity=rule.severity, project="", evidence=evidence,
                         detail=detail)


def all_rules() -> list[Rule]:
    """Every registered rule, in module order then the order each module lists them.

    Fails on a duplicate ``rule_id``: ids are stable keys in reports and in
    the audit JSON (C5), so two rules sharing one would merge their history.
    """
    rules: list[Rule] = []
    for name in RULE_MODULES:
        module = importlib.import_module(f"hub.configcheck.{name}")
        rules.extend(module.RULES)
    seen: set[str] = set()
    for rule in rules:
        # Duplicate ids are a programming error, caught on the first run.
        if rule.rule_id in seen:
            raise ValueError(f"duplicate rule_id {rule.rule_id!r}")
        if rule.severity not in SEVERITIES:
            raise ValueError(f"rule {rule.rule_id!r} has unknown severity {rule.severity!r}")
        seen.add(rule.rule_id)
    return rules


def checked_rules(project_root: Path, rules: Sequence[Rule] | None = None,
                  failures: list[tuple[str, str]] | None = None) -> list[str]:
    """Ids of the *rules* (default: all registered) that apply to *project_root*, in registry order.

    ``run`` skips a rule whose ``applies`` is false, so its silence is not a
    pass. The QA engine closes a report only when every linked rule ran and
    found nothing; the audit stores this list beside the findings
    (``config_checks``) so that "ran and clean" can be told from "never ran".

    *failures*, when given, works as in ``run``: a rule whose ``applies``
    raises is recorded there and left out of the list, because it never ran.
    """
    root = Path(project_root)
    # Same missing-root rule as run: no list must never mean "could not look".
    if not root.is_dir():
        raise FileNotFoundError(f"project root is not a folder: {root}")
    chosen = all_rules() if rules is None else list(rules)
    # Same shared walk as run: applies() predicates list the tree too.
    with files.session():
        # Callers that do not collect failures keep the old behavior: a raising predicate raises.
        if failures is None:
            return [rule.rule_id for rule in chosen if rule.applies(root)]
        out: list[str] = []
        for rule in chosen:
            try:
                applied = rule.applies(root)
            except Exception as exc:  # noqa: BLE001 - recorded; the rule is not listed as having run
                failures.append((rule.rule_id, f"{type(exc).__name__}: {exc}"))
                continue
            # Only a rule that applies ran; its silence is then a pass.
            if applied:
                out.append(rule.rule_id)
        return out


def run(project_root: Path, project: str, rules: Sequence[Rule] | None = None,
        failures: list[tuple[str, str]] | None = None) -> list[ConfigFinding]:
    """Findings of *rules* (default: all registered) over *project_root*, sorted by severity.

    Read-only: rules read files under *project_root* and never execute,
    import or write anything there. A missing root raises
    ``FileNotFoundError`` rather than returning no findings, because "no
    findings" must mean "checked and clean", never "could not look".

    *failures*, when given, collects ``(rule_id, "Type: message")`` for each
    rule that raised, and the other rules still run: one broken rule must not
    hide every other finding. Without it a raising rule raises, as before, so
    callers that never asked for this keep their behavior.
    """
    root = Path(project_root)
    # A wrong path must not read as a clean project.
    if not root.is_dir():
        raise FileNotFoundError(f"project root is not a folder: {root}")
    chosen = all_rules() if rules is None else list(rules)
    results: list[ConfigFinding] = []
    # One walk and one read per file for all rules (files.session); the rules only read.
    with files.session():
        for rule in chosen:
            # Only callers that collect failures get the isolation; the others see the crash itself.
            if failures is None:
                _run_rule(rule, root, project, results)
                continue
            # The rule's own findings are added only when it finished, so a half run never reads as done.
            own: list[ConfigFinding] = []
            try:
                _run_rule(rule, root, project, own)
            except Exception as exc:  # noqa: BLE001 - any rule bug is recorded, never fatal to the others
                failures.append((rule.rule_id, f"{type(exc).__name__}: {exc}"))
                continue
            results.extend(own)
    return _sorted(results)


def _run_rule(rule: Rule, root: Path, project: str, results: list[ConfigFinding]) -> None:
    """Add one rule's findings to *results*, with the project and audit reference filled in."""
    # Rules that do not apply (no matching files) are skipped quietly.
    if rule.applies(root):
        for item in rule.check(root):
            ref = item.audit_ref if item.audit_ref is not None else rule.audit_refs.get(project)
            results.append(dataclasses.replace(item, project=project, audit_ref=ref))


def _sorted(results: list[ConfigFinding]) -> list[ConfigFinding]:
    """Most severe first, then by rule and evidence, so output is stable."""
    results.sort(key=lambda f: (SEVERITIES.index(f.severity), f.rule_id, f.evidence))
    return results
