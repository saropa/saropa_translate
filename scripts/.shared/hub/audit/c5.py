"""Contract C5: the audit JSON ``audit.v1`` (WS07; read by WS08 reports, WS11, WS16).

Shape (WS07 plan, "Interface it provides")::

    {"schema": "audit.v1", "generated_at": "2026-12-01T10:00:00Z", "hub_version": "...",
     "validator_version": "...",
     "projects": [{"name": "saropa_lints",
                   "locales": [{"locale": "de", "total": 2427, "present": 2418, "missing": 9,
                                "identical_allowed": 0, "findings_by_check": {"parity.count": 3}}],
                   "findings": [{"resource": "...", "key": "...", "locale": "de",
                                 "check_id": "parity.count", "severity": "hard",
                                 "english": "...", "value": "...", "detail": "..."}],
                   "config_findings": []}]}

A locale row may also hold ``english_fallback``: keys whose value the
project records as English left in place. They are not in ``present``, so
``present + english_fallback + missing = total``. Written only above 0.
``english_fallback_flagged`` is how many of those keys have a finding (a
partly translated value is still validated), so readers do not subtract them
from ``present``. Written only above 0.

No absolute paths anywhere (projects by name, resources relative), so a
report can be shared. ``check(doc)`` returns every way a document breaks
this contract, so producers (``audit``, ``scan``) and consumers (WS08
fixtures) test against one definition. It is hand-written because a JSON
Schema validator would be a new dependency (contributor rule 3.6).
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path

from hub.project_config._io import read_object, write_json_atomic
from hub.validate import CHECKS

SCHEMA = "audit.v1"
# Fields of each object level, in the order the contract lists them.
TOP_FIELDS = ("schema", "generated_at", "hub_version", "validator_version", "projects")
PROJECT_FIELDS = ("name", "locales", "findings", "config_findings")
LOCALE_FIELDS = ("locale", "total", "present", "missing", "identical_allowed", "findings_by_check")
# Locale counts written only when above zero, so older audits stay valid.
OPTIONAL_LOCALE_FIELDS = ("english_fallback", "english_fallback_flagged")
FINDING_FIELDS = ("resource", "key", "locale", "check_id", "severity", "english", "value", "detail")
# Config findings follow C8 (WS06) without the project, which is the parent.
CONFIG_FINDING_FIELDS = ("rule_id", "severity", "evidence", "detail")
# Optional keys a producer may add; consumers ignore what they do not know.
# ``config_checks``: ids of the WS06 rules that ran over the project (written
# by ``audit --doctor``); the QA engine needs it to tell "ran and found
# nothing" from "never ran", since only the first may close a report.
# ``old_findings`` and ``missing_texts`` (written by the project check, R-P12): the old checks'
# warnings and the ID of each missing text, so a reader of the audit file has what the Problems
# screen counts. Absent in audits written before them and by ``audit``.
OPTIONAL_PROJECT_FIELDS = ("key_scan", "config_checks", "old_findings", "missing_texts")
# One old-check warning: the text, its kind (project-check.v1 kinds) and which old check found it.
OLD_FINDING_FIELDS = ("resource", "key", "locale", "kind", "found_by", "english", "value", "detail")
# One missing text: where it should be and its English.
MISSING_TEXT_FIELDS = ("resource", "key", "locale", "english")
_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
# Absolute path shapes: POSIX root, drive letter, UNC share.
_ABSOLUTE = re.compile(r"^(?:/|[A-Za-z]:[\\/]|\\\\)")


def is_absolute(text: str) -> bool:
    """True when *text* starts like an absolute path on POSIX or Windows."""
    return bool(_ABSOLUTE.match(text))


def check(doc: object) -> list[str]:
    """Every contract problem in *doc* (empty when it is a valid ``audit.v1``)."""
    problems: list[str] = []
    if not isinstance(doc, Mapping):
        return ["top: must be an object"]
    _fields(doc, TOP_FIELDS, (), "top", problems)
    if doc.get("schema") != SCHEMA:
        problems.append(f"schema: must be {SCHEMA!r}")
    if not isinstance(doc.get("generated_at"), str) or not _STAMP.match(doc["generated_at"]):
        problems.append("generated_at: must be UTC written YYYY-MM-DDTHH:MM:SSZ")
    for key in ("hub_version", "validator_version"):
        if not isinstance(doc.get(key), str) or not doc[key]:
            problems.append(f"{key}: must be non-empty text")
    projects = doc.get("projects")
    if not isinstance(projects, list):
        problems.append("projects: must be a list")
        return problems
    names: set[str] = set()
    for i, project in enumerate(projects):
        _project(project, f"projects[{i}]", names, problems)
    return problems


def _fields(obj: Mapping, required: tuple, optional: tuple, where: str, problems: list[str]) -> None:
    """Report missing and unknown keys of one object."""
    for key in required:
        if key not in obj:
            problems.append(f"{where}.{key}: missing")
    for key in obj:
        # Unknown keys usually mean a renamed field; consumers would miss it.
        if key not in required and key not in optional:
            problems.append(f"{where}.{key}: unknown field")


def _count(value: object) -> bool:
    """True for a non-negative whole number (bool excluded: JSON true is not a count)."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _project(project: object, where: str, names: set[str], problems: list[str]) -> None:
    """Problems of one project block."""
    if not isinstance(project, Mapping):
        problems.append(f"{where}: must be an object")
        return
    _fields(project, PROJECT_FIELDS, OPTIONAL_PROJECT_FIELDS, where, problems)
    name = project.get("name")
    if not isinstance(name, str) or not name or is_absolute(name) or "/" in name or "\\" in name:
        problems.append(f"{where}.name: must be a project name, not a path")
    elif name in names:
        problems.append(f"{where}.name: {name!r} appears twice")
    else:
        names.add(name)
    counted: dict[str, dict[str, int]] = {}
    for i, row in enumerate(project.get("locales") or []):
        _locale(row, f"{where}.locales[{i}]", counted, problems)
    findings = project.get("findings")
    if not isinstance(findings, list):
        problems.append(f"{where}.findings: must be a list")
        findings = []
    seen: dict[str, dict[str, int]] = {}
    for i, item in enumerate(findings):
        _finding(item, f"{where}.findings[{i}]", seen, problems)
    # The per-locale counts must be the findings list summed, or a report
    # built from one would disagree with a report built from the other.
    for locale, by_check in counted.items():
        if seen.get(locale, {}) != by_check:
            problems.append(f"{where}: findings_by_check of {locale!r} does not match its findings")
    for locale in seen:
        if locale not in counted:
            problems.append(f"{where}: findings for {locale!r} have no locales row")
    config = project.get("config_findings")
    if not isinstance(config, list):
        problems.append(f"{where}.config_findings: must be a list")
        config = []
    for i, item in enumerate(config):
        _config_finding(item, f"{where}.config_findings[{i}]", problems)
    # Optional, but when present it is evidence the QA engine closes reports
    # on, so a malformed list must fail here rather than read as "ran".
    if "config_checks" in project:
        checks = project["config_checks"]
        if not isinstance(checks, list) or not all(isinstance(c, str) and c for c in checks):
            problems.append(f"{where}.config_checks: must be a list of rule ids")
    # Optional lists: checked only when present, with the same path rule as findings.
    for name, fields in (("old_findings", OLD_FINDING_FIELDS), ("missing_texts", MISSING_TEXT_FIELDS)):
        if name in project:
            _text_rows(project[name], fields, f"{where}.{name}", problems)


def _text_rows(items: object, fields: tuple, where: str, problems: list[str]) -> None:
    """Problems of an ``old_findings`` or ``missing_texts`` list: objects of text fields, relative paths.

    Every field is text (``found_by`` names the one old check that found the warning).
    """
    if not isinstance(items, list):
        problems.append(f"{where}: must be a list")
        return
    for i, item in enumerate(items):
        at = f"{where}[{i}]"
        if not isinstance(item, Mapping):
            problems.append(f"{at}: must be an object")
            continue
        _fields(item, fields, (), at, problems)
        resource = item.get("resource")
        # Same rule as a finding: the file is project-relative, so a report can be shared.
        if not isinstance(resource, str) or not resource or is_absolute(resource) or "\\" in resource:
            problems.append(f"{at}.resource: must be a relative path with forward slashes")
        for key in fields:
            # resource has its own rule above; a missing field is already named by _fields.
            if key == "resource" or key not in item:
                continue
            if not isinstance(item[key], str):
                problems.append(f"{at}.{key}: must be text")


def _locale(row: object, where: str, counted: dict, problems: list[str]) -> None:
    """Problems of one locale row; its findings_by_check goes into *counted*."""
    if not isinstance(row, Mapping):
        problems.append(f"{where}: must be an object")
        return
    _fields(row, LOCALE_FIELDS, OPTIONAL_LOCALE_FIELDS, where, problems)
    for key in ("total", "present", "missing", "identical_allowed"):
        if not _count(row.get(key)):
            problems.append(f"{where}.{key}: must be a whole number of 0 or more")
    # An absent optional count is zero.
    fallback = row.get("english_fallback", 0)
    if not _count(fallback):
        problems.append(f"{where}.english_fallback: must be a whole number of 0 or more")
        fallback = 0
    flagged = row.get("english_fallback_flagged", 0)
    # A subset of the fallback keys, so it can never exceed them.
    if not _count(flagged) or flagged > fallback:
        problems.append(f"{where}.english_fallback_flagged: must be a whole number from 0 to english_fallback")
    # Each key is exactly one of present, English fallback or missing.
    if all(_count(row.get(k)) for k in ("total", "present", "missing")) \
            and row["present"] + fallback + row["missing"] != row["total"]:
        problems.append(f"{where}: present + english_fallback + missing must equal total")
    by_check = row.get("findings_by_check")
    if not isinstance(by_check, Mapping) or not all(k in CHECKS and _count(v) and v > 0
                                                    for k, v in by_check.items()):
        problems.append(f"{where}.findings_by_check: must map known check ids to counts above 0")
        by_check = {}
    locale = row.get("locale")
    if not isinstance(locale, str) or not locale:
        problems.append(f"{where}.locale: must be a locale tag")
        return
    if locale in counted:
        problems.append(f"{where}.locale: {locale!r} appears twice")
    counted[locale] = dict(by_check)


def _finding(item: object, where: str, seen: dict, problems: list[str]) -> None:
    """Problems of one finding; its check is counted into *seen*."""
    if not isinstance(item, Mapping):
        problems.append(f"{where}: must be an object")
        return
    _fields(item, FINDING_FIELDS, (), where, problems)
    check_id = item.get("check_id")
    if check_id not in CHECKS:
        problems.append(f"{where}.check_id: unknown check {check_id!r}")
    elif item.get("severity") != CHECKS[check_id]:
        problems.append(f"{where}.severity: {check_id} is {CHECKS[check_id]}")
    resource = item.get("resource")
    if not isinstance(resource, str) or not resource or is_absolute(resource) or "\\" in resource:
        problems.append(f"{where}.resource: must be a relative path with forward slashes")
    for key in ("key", "locale", "english", "detail"):
        if not isinstance(item.get(key), str):
            problems.append(f"{where}.{key}: must be text")
    # A missing value is not a finding (it is counted in "missing"), so value is text.
    if not isinstance(item.get("value"), str):
        problems.append(f"{where}.value: must be text")
    if isinstance(item.get("locale"), str) and check_id in CHECKS:
        bucket = seen.setdefault(item["locale"], {})
        bucket[check_id] = bucket.get(check_id, 0) + 1


def _config_finding(item: object, where: str, problems: list[str]) -> None:
    """Problems of one configuration finding (C8 shape, project implied)."""
    if not isinstance(item, Mapping):
        problems.append(f"{where}: must be an object")
        return
    _fields(item, CONFIG_FINDING_FIELDS, ("audit_ref",), where, problems)
    evidence = item.get("evidence")
    if not isinstance(evidence, str) or is_absolute(evidence):
        problems.append(f"{where}.evidence: must be a project-relative path")
    for key in ("rule_id", "severity", "detail"):
        if not isinstance(item.get(key), str) or not item[key]:
            problems.append(f"{where}.{key}: must be non-empty text")


class C5Error(ValueError):
    """A C5 document breaks the contract; ``problems`` lists why."""

    def __init__(self, problems: list[str], label: str = "audit") -> None:
        """Keep the list; the message shows the first few."""
        self.problems = problems
        super().__init__(f"{label}: " + "; ".join(problems[:5]) + (" ..." if len(problems) > 5 else ""))


def write(path: Path, doc: dict) -> None:
    """Check *doc* and write it atomically; a document that breaks C5 is never written."""
    problems = check(doc)
    if problems:
        raise C5Error(problems)
    write_json_atomic(path, doc)


def read(path: Path) -> dict:
    """Read and check a C5 file; raises C5Error (or JsonFileError when not JSON)."""
    doc = read_object(path, label=path.name)
    # A named file that is absent is a caller error, reported like damage.
    if doc is None:
        raise C5Error(["file not found"], path.name)
    problems = check(doc)
    if problems:
        raise C5Error(problems, path.name)
    return doc
