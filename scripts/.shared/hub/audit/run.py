"""Audit orchestration: adapters to entries, validators to findings, C5 out (WS07 task 4).

Read only, by construction: this module imports adapters (read side),
validators and the project config, and nothing that translates, writes a
catalog or talks to a model (hub plan 11: translate code paths are
unreachable from audit). It needs no daemon, no model and no Ollama.

Counting rules per locale (one row per configured locale, summed over the
project's resources that target it):

* ``total``: English keys.
* ``missing``: keys the locale file lacks, plus every key when the locale
  file itself is missing (reported once as a config finding too).
* ``present``: ``total - missing``.
* ``identical_allowed``: present values equal to English under a config
  ``identical_allowed`` pattern; they are not validated further.
* findings: every C2 finding of every other present value.

Unreadable files fail loudly (:class:`AuditError`): a file that cannot be
read must never count as clean or as missing (hub plan 11.1, invariant 3).
"""
from __future__ import annotations

import datetime as _dt
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from hub import adapters
from hub.adapters import base
from hub.project_config import ProjectConfig, Resource
from hub.validate import VALIDATOR_VERSION, ValidateContext, validate

from . import c5

# The hub has no release number yet; this marks output from the repository
# head. Open item for the owner: where the hub version is defined.
HUB_VERSION = "0.0.0-dev"
MISSING_FILE_RULE = "audit.locale_file_missing"


class AuditError(RuntimeError):
    """A catalog file could not be read or parsed; the audit stops instead of guessing."""


@dataclass
class _LocaleTotals:
    """Running counts for one locale row."""

    total: int = 0
    missing: int = 0
    identical_allowed: int = 0
    by_check: dict[str, int] = field(default_factory=dict)


def utc_stamp(moment: _dt.datetime | None = None) -> str:
    """``YYYY-MM-DDTHH:MM:SSZ`` for *moment* (default now), as C5 writes times."""
    when = moment or _dt.datetime.now(_dt.timezone.utc)
    return when.astimezone(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def audit_project(root: Path, config: ProjectConfig, *, locales: Iterable[str] | None = None) -> dict:
    """One C5 ``projects[]`` block for the project at *root*.

    *locales* narrows the audit to those locales (``scan --locale``); None
    audits every configured locale.
    """
    wanted = set(locales) if locales is not None else None
    rows: dict[str, _LocaleTotals] = {}
    findings: list[dict] = []
    config_findings: list[dict] = []
    for resource in config.resources:
        _audit_resource(Path(root), config, resource, wanted, rows, findings, config_findings)
    locale_rows = []
    for locale in config.locales:
        # Locales outside the filter, or targeted by no resource, get no row.
        if locale not in rows:
            continue
        r = rows[locale]
        locale_rows.append({"locale": locale, "total": r.total, "present": r.total - r.missing,
                            "missing": r.missing, "identical_allowed": r.identical_allowed,
                            "findings_by_check": dict(sorted(r.by_check.items()))})
    return {"name": config.name, "locales": locale_rows, "findings": findings,
            "config_findings": config_findings}


def _audit_resource(root: Path, config: ProjectConfig, resource: Resource, wanted: set[str] | None,
                    rows: dict[str, _LocaleTotals], findings: list[dict], config_findings: list[dict]) -> None:
    """Add one resource's counts and findings."""
    adapter = adapters.get(resource.adapter)
    try:
        refs = adapter.discover(root, resource.cfg)
    except base.MissingResourceError as exc:
        # No English file (or no file matches the glob): nothing can be compared.
        raise AuditError(f"{config.name}/{resource.name}: {exc}") from exc
    except base.AdapterError as exc:
        raise AuditError(f"{config.name}/{resource.name}: {exc}") from exc
    sources = [r for r in refs if r.is_source]
    targets = [r for r in refs if not r.is_source and (wanted is None or r.locale in wanted)]
    for source in sources:
        english = _read(adapter, root, source, source, config.name, resource.name)
        for ref in targets:
            row = rows.setdefault(ref.locale, _LocaleTotals())
            row.total += len(english)
            try:
                entries = adapter.read(root, ref, source)
            except base.MissingResourceError:
                # Configured locale without a file: every key is missing, and
                # the gap is a config finding (config audit: locale gates that
                # list folders pass when a file is absent). Reported once per file.
                row.missing += len(english)
                _missing_file(config_findings, ref, resource.name)
                continue
            except base.AdapterError as exc:
                raise AuditError(f"{config.name}/{resource.name}: {exc}") from exc
            _count_entries(config, resource, ref, entries, row, findings)


def _read(adapter, root: Path, ref: base.ResourceRef, source: base.ResourceRef, project: str,
          resource: str) -> list[base.Entry]:
    """Entries of *ref*; any adapter failure stops the audit with the project and resource named."""
    try:
        return adapter.read(root, ref, source)
    except base.AdapterError as exc:
        raise AuditError(f"{project}/{resource}: {exc}") from exc


def _missing_file(config_findings: list[dict], ref: base.ResourceRef, resource: str) -> None:
    """Record a missing locale file once (several English sources share one locale file)."""
    evidence = ref.path
    # Several registry sources point at one locale bundle; one finding is enough.
    if any(f["rule_id"] == MISSING_FILE_RULE and f["evidence"] == evidence for f in config_findings):
        return
    config_findings.append({"rule_id": MISSING_FILE_RULE, "severity": "high", "evidence": evidence,
                            "detail": f"resource {resource}: configured locale {ref.locale} has no file"})


def _count_entries(config: ProjectConfig, resource: Resource, ref: base.ResourceRef,
                   entries: list[base.Entry], row: _LocaleTotals, findings: list[dict]) -> None:
    """Missing, identical-allowed and finding counts for one locale file."""
    for entry in entries:
        # No value: missing, which is a count, not a finding.
        if entry.value is None:
            row.missing += 1
            continue
        if entry.value == entry.english and config.identical_ok(resource.name, entry.key, ref.locale):
            row.identical_allowed += 1
            continue
        ctx = ValidateContext(locale=ref.locale, profile=resource.profile or entry.profile,
                              dnt_terms=config.dnt_terms,
                              parity_exception=config.parity_exception(resource.name, entry.key, ref.locale))
        for item in validate(entry.english, entry.value, ctx):
            row.by_check[item.check_id] = row.by_check.get(item.check_id, 0) + 1
            findings.append({"resource": ref.path, "key": entry.key, "locale": ref.locale,
                             "check_id": item.check_id, "severity": item.severity,
                             "english": entry.english, "value": entry.value, "detail": item.detail})


def build(projects: list[dict], *, generated_at: str | None = None) -> dict:
    """A full C5 document from project blocks; checked against the contract before return."""
    doc = {"schema": c5.SCHEMA, "generated_at": generated_at or utc_stamp(), "hub_version": HUB_VERSION,
           "validator_version": VALIDATOR_VERSION, "projects": projects}
    problems = c5.check(doc)
    # A producer bug must surface here, not in a report weeks later.
    if problems:
        raise c5.C5Error(problems)
    return doc


def audit_file_name(generated_at: str) -> str:
    """``audit-YYYYMMDDTHHMMSSZ.json``: sorts by time, no characters Windows refuses."""
    return "audit-" + generated_at.replace("-", "").replace(":", "") + ".json"


def latest_audit(folder: Path) -> Path | None:
    """The newest ``audit-*.json`` in *folder* by name (names sort by time), or None."""
    # No folder yet means no audit was ever written.
    if not folder.is_dir():
        return None
    files = sorted(folder.glob("audit-*.json"))
    return files[-1] if files else None
