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
* ``english_fallback``: values the project records as English left in place
  (adapter meta ``base.ENGLISH_FALLBACK``); not counted as present. One that
  is exactly the English and allowed by ``identical_allowed`` is present.
  A partly translated one is still validated.
* ``english_fallback_flagged``: fallback keys that have a finding.
* ``present``: ``total - missing - english_fallback``.
* ``identical_allowed``: present values equal to English under a config
  ``identical_allowed`` pattern; they are not validated further.
* findings: every C2 finding of every other present value.

Key findings (``config_findings``):

* ``audit.duplicate_key``: a symbolic key defined in two source files that
  merge into one bundle (adapters with ``MERGED_KEYS``); ``high`` when the
  texts differ, ``medium`` when they are the same.
* ``audit.orphan_key``: one per locale file that holds keys no English
  source of the project has.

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
from hub.memory._common import StringId
from hub.memory._jsonl import StoreReadError
from hub.project_config import ProjectConfig, Resource
from hub.validate import VALIDATOR_VERSION, ValidateContext, validate
from hub.validate.passthrough import fragment_done
from hub.variants import coverage, varieties

from . import c5

# The hub has no release number yet; this marks output from the repository
# head. Open item for the owner: where the hub version is defined.
HUB_VERSION = "0.0.0-dev"
MISSING_FILE_RULE = "audit.locale_file_missing"
# A language file that is not valid JSON (git conflict markers or a grammar error): one high finding, never a stop.
UNREADABLE_FILE_RULE = "audit.locale_file_unreadable"
DUPLICATE_KEY_RULE = "audit.duplicate_key"
ORPHAN_KEY_RULE = "audit.orphan_key"
# Orphan keys named in one finding; the count beside them stays exact.
ORPHANS_SHOWN = 20


class AuditError(RuntimeError):
    """A catalog file could not be read or parsed; the audit stops instead of guessing."""


@dataclass
class _LocaleTotals:
    """Running counts for one locale row."""

    total: int = 0
    missing: int = 0
    identical_allowed: int = 0
    english_fallback: int = 0
    # (locale file, key) of fallback values with a finding; a set, so a key counts once.
    fallback_flagged: set = field(default_factory=set)
    by_check: dict[str, int] = field(default_factory=dict)


@dataclass
class _KeySets:
    """Keys seen across all resources, for the two findings one file cannot show."""

    # (bundle pattern, symbolic key) -> {source path: English}.
    defined: dict = field(default_factory=dict)
    # Locale file path -> file keys any English source expects there.
    expected: dict = field(default_factory=dict)
    # Locale file path -> file keys the file holds, in file order.
    held: dict = field(default_factory=dict)


def utc_stamp(moment: _dt.datetime | None = None) -> str:
    """``YYYY-MM-DDTHH:MM:SSZ`` for *moment* (default now), as C5 writes times."""
    when = moment or _dt.datetime.now(_dt.timezone.utc)
    return when.astimezone(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def audit_project(root: Path, config: ProjectConfig, *, locales: Iterable[str] | None = None,
                  hub: Path | None = None) -> dict:
    """One C5 ``projects[]`` block for the project at *root*.

    *locales* narrows the audit to those locales (``scan --locale``); None
    audits every configured locale.
    """
    # Lazy: hub.health reads the audit package, so a top-level import would be circular.
    from hub.health import labels  # noqa: PLC0415
    from hub.settings import paths  # noqa: PLC0415

    # Fix: a finding a person accepted ("It's Fine", set --accept-finding) came back in every audit, although
    # Problems dropped it. A text kept on purpose (a French "=1" the app never shows for 0) is now silent here too.
    # A read-only project's acceptances live in the hub folder (labels.dismissal_store).
    accepted = labels.dismissal_store(Path(root), paths.hub_root(hub))
    wanted = set(locales) if locales is not None else None
    rows: dict[str, _LocaleTotals] = {}
    findings: list[dict] = []
    config_findings: list[dict] = []
    keys = _KeySets()
    for resource in config.resources:
        _audit_resource(Path(root), config, resource, wanted, rows, findings, config_findings, keys, accepted)
    # Judged after every resource: sources of one bundle can sit in several of them.
    _duplicate_keys(keys, config_findings)
    _orphan_keys(keys, config_findings)
    locale_rows = []
    for locale in config.locales:
        # Locales outside the filter, or targeted by no resource, get no row.
        if locale not in rows:
            continue
        r = rows[locale]
        locale_rows.append({"locale": locale, "total": r.total,
                            "present": r.total - r.missing - r.english_fallback,
                            "missing": r.missing, "identical_allowed": r.identical_allowed,
                            "findings_by_check": dict(sorted(r.by_check.items()))})
        # Optional in C5: written only when there is something to count.
        if r.english_fallback:
            locale_rows[-1]["english_fallback"] = r.english_fallback
        if r.fallback_flagged:
            locale_rows[-1]["english_fallback_flagged"] = len(r.fallback_flagged)
    return {"name": config.name, "locales": locale_rows, "findings": findings,
            "config_findings": config_findings}


def _audit_resource(root: Path, config: ProjectConfig, resource: Resource, wanted: set[str] | None,
                    rows: dict[str, _LocaleTotals], findings: list[dict], config_findings: list[dict],
                    keys: _KeySets, accepted) -> None:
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
        # Only formats whose sources share one key space can silently override a key.
        if getattr(adapter, "MERGED_KEYS", False):
            for entry in english:
                bundle = (resource.cfg.get("pattern"), entry.key)
                keys.defined.setdefault(bundle, {})[source.path] = entry.english
        for ref in targets:
            try:
                entries = adapter.read(root, ref, source)
            except base.MissingResourceError:
                row = rows.setdefault(ref.locale, _LocaleTotals())
                row.total += len(english)
                # Configured locale without a file: every key is missing, and
                # the gap is a config finding (config audit: locale gates that
                # list folders pass when a file is absent). Reported once per file.
                row.missing += len(english)
                _missing_file(config_findings, ref, resource.name)
                continue
            except (base.ConflictMarkersError, base.InvalidJsonError) as exc:
                # Fix (owner bug report, contacts): one language file left with git conflict markers stopped the audit
                # for every language ("invalid JSON at line 26724") and said nothing else. The file is now one high
                # finding that names it and its line, and the other languages are still counted. The file adds no
                # row or count at all: an unreadable file must count neither as clean nor as missing (invariant 3).
                _unreadable_file(config_findings, ref, exc, resource.name)
                continue
            except base.AdapterError as exc:
                raise AuditError(f"{config.name}/{resource.name}: {exc}") from exc
            row = rows.setdefault(ref.locale, _LocaleTotals())
            row.total += len(english)
            _count_entries(config, resource, ref, entries, row, findings, accepted)
            # Union over sources: one locale file may serve several English files.
            keys.expected.setdefault(ref.path, set()).update(base.file_key(e) for e in entries)
            if ref.path not in keys.held:
                try:
                    keys.held[ref.path] = adapter.ADAPTER.locale_keys(root, ref)
                except base.AdapterError as exc:
                    raise AuditError(f"{config.name}/{resource.name}: {exc}") from exc


def _read(adapter, root: Path, ref: base.ResourceRef, source: base.ResourceRef, project: str,
          resource: str) -> list[base.Entry]:
    """Entries of *ref*; any adapter failure stops the audit with the project and resource named."""
    try:
        return adapter.read(root, ref, source)
    except base.AdapterError as exc:
        raise AuditError(f"{project}/{resource}: {exc}") from exc


def _unreadable_file(config_findings: list[dict], ref: base.ResourceRef, exc: base.AdapterError, resource: str) -> None:
    """Record a language file that cannot be read as JSON once (several English sources share one language file).

    The evidence is ``path:line`` (the form every other config finding uses, so the screens open the file at that
    line); the detail says in plain words what is wrong and what to do.
    """
    line = getattr(exc, "line", 0)
    evidence = f"{ref.path}:{line}" if line else ref.path
    # One finding per file: a second English file against the same language file reads the same error.
    if any(f["rule_id"] == UNREADABLE_FILE_RULE and f["evidence"] == evidence for f in config_findings):
        return
    if isinstance(exc, base.ConflictMarkersError):
        detail = (f"resource {resource}: language {ref.locale} cannot be read: the file holds {exc.blocks} unresolved git "
                  f"merge conflict(s), first at line {exc.line}. Resolve Conflict keeps one side of each, or fix it by hand")
    else:
        where = f" at line {exc.line}, column {exc.column}" if exc.line else ""
        detail = (f"resource {resource}: language {ref.locale} cannot be read: the file is not valid JSON{where}. "
                  "There is no automatic fix: correct that place by hand, then check again")
    config_findings.append({"rule_id": UNREADABLE_FILE_RULE, "severity": "high", "evidence": evidence, "detail": detail})


def _missing_file(config_findings: list[dict], ref: base.ResourceRef, resource: str) -> None:
    """Record a missing locale file once (several English sources share one locale file)."""
    evidence = ref.path
    # Several registry sources point at one locale bundle; one finding is enough.
    if any(f["rule_id"] == MISSING_FILE_RULE and f["evidence"] == evidence for f in config_findings):
        return
    config_findings.append({"rule_id": MISSING_FILE_RULE, "severity": "high", "evidence": evidence,
                            "detail": f"resource {resource}: configured locale {ref.locale} has no file"})


def _duplicate_keys(keys: _KeySets, config_findings: list[dict]) -> None:
    """One finding per symbolic key that two or more source files define."""
    for key, paths, same in base.repeated_keys(keys.defined):
        # Different texts mean one is silently lost today; equal ones will drift.
        config_findings.append({"rule_id": DUPLICATE_KEY_RULE, "severity": "medium" if same else "high",
                                "evidence": paths[-1],
                                "detail": f"key {key} is defined in {', '.join(paths)} with "
                                          f"{'the same text' if same else 'different texts'}"})


def _orphan_keys(keys: _KeySets, config_findings: list[dict]) -> None:
    """One finding per locale file holding keys that no English source expects."""
    for path, held in sorted(keys.held.items()):
        orphans = [k for k in held if k not in keys.expected[path]]
        # A clean file says nothing.
        if not orphans:
            continue
        shown = ", ".join(orphans[:ORPHANS_SHOWN])
        rest = len(orphans) - ORPHANS_SHOWN
        # Cut a long list so one stale file cannot flood the report.
        if rest > 0:
            shown += f" and {rest} more"
        config_findings.append({"rule_id": ORPHAN_KEY_RULE, "severity": "low", "evidence": path,
                                "detail": f"{len(orphans)} key(s) not in the English source: {shown}"})


def _count_entries(config: ProjectConfig, resource: Resource, ref: base.ResourceRef,
                   entries: list[base.Entry], row: _LocaleTotals, findings: list[dict], accepted) -> None:
    """Missing, English-fallback, identical-allowed and finding counts for one locale file."""
    # WS27 (Design 11): an "only differences" region file leaves texts to its base on purpose.
    covered_by_base = varieties.base_covers_missing(config, resource, ref.locale)
    english_rules = coverage.english_made(config, ref.locale)
    # Respelling answers by text, so a repeated English text is worked out once.
    seen: dict = {}
    for entry in entries:
        # No value: missing, which is a count, not a finding; unless the base covers it (WS27).
        if entry.value is None:
            # An English variant file holds only the respelled texts: a text the rules would not change is no gap.
            if not covered_by_base and not (english_rules and not coverage.english_pending(
                    config, resource, ref.locale, entry, seen)):
                row.missing += 1
            continue
        if entry.value == entry.english and config.identical_ok(resource.name, entry.key, ref.locale, entry.english):
            row.identical_allowed += 1
            continue
        # A grammar fragment written the way its language needs (empty in ja/zh/ko) is done, not an empty value.
        if fragment_done(ref.locale, entry.key, entry.english, entry.value):
            row.identical_allowed += 1
            continue
        # Recorded English is not a translation. A pure copy has nothing to
        # validate; a partly translated value can still be damaged.
        fallback = bool(entry.meta.get(base.ENGLISH_FALLBACK))
        if fallback:
            row.english_fallback += 1
            if entry.value == entry.english:
                continue
        ctx = ValidateContext(locale=ref.locale, profile=resource.profile or entry.profile,
                              dnt_terms=config.dnt_terms,
                              project=config.name,
                              parity_exception=config.parity_exception(resource.name, entry.key, ref.locale))
        judged = validate(entry.english, entry.value, ctx)
        # The store is read only for a text that has findings.
        try:
            fine = accepted.accepted_findings(StringId(ref.path, entry.key, ref.locale), entry.value) if judged else ()
        except StoreReadError as exc:
            # Fix: a damaged protected.jsonl ended `audit` and `scan` in a traceback. Both word an AuditError as
            # "a file cannot be read"; the chained cause still tells the screens the tool's records are damaged.
            raise AuditError(f"{config.name}/{resource.name}: {exc}") from exc
        for item in judged:
            # Accepted for exactly this text: a later change of the text brings the finding back.
            if item.check_id in fine:
                continue
            # Remembered apart: this key is not in "present", so it must not be taken from it.
            if fallback:
                row.fallback_flagged.add((ref.path, entry.key))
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
