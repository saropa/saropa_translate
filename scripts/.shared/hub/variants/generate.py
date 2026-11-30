"""Write rule-made English variant values through the one write path (WS24 task 2).

``plan_variants`` reads every configured resource and, for each rule-made
locale in the project's ``locales`` (``english.is_rule_locale``), works out
which keys need a value: the respelled US English text, where it differs
from the US English text. Everything is read-only until ``apply_plan``,
which writes each planned value with ``commit_value`` (contract C6), so the
values are validated, backed up, written atomically and recorded with
provenance tier ``rule``, exactly like any other machine value.

Rules the plan follows, and why:

* Sparse output. A key whose respelling equals US English gets no value:
  writing the US text would be an English copy (invariant 1), and the app
  falls back to US English for a missing key anyway. This matches the
  contacts project's sparse packs.
* ``english_variants.keep_us_keys`` are skipped (proper nouns).
* A key that already holds the respelled value is left alone (no write).
* A key whose respelling equals US English but that holds some other value
  is reported as ``stale`` and left alone. Only the owner can clear a value
  (C12 ``clear`` row), so the rules never remove one.
* Human (manual, reviewed) and approved values are never overwritten:
  ``commit_value`` refuses them, and the refusal is reported, not raised.
* A configured locale whose file does not exist yet is listed in
  ``missing_files``. ``create_missing`` makes each one as an empty catalog
  through ``hub.write.create`` (the write path's explicit create step);
  the caller then plans again so the new files get their values.
"""
from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from hub.adapters import base as adapter_base
from hub.adapters import get as get_adapter
from hub.memory.provenance import Provenance
from hub.validate import VALIDATOR_VERSION
from hub.write.commit import ProjectRef, RefusedWrite, commit_value
from hub.write.create import create_locale_file

from . import english

# Engine name recorded in provenance for every rule-made value.
ENGINE = "english_variants"


@dataclass(frozen=True)
class PlannedWrite:
    """One value the rules want in a variant file.

    Fields:
        ref: the locale file (C4 ResourceRef).
        key: the string key.
        locale: the project's tag for the locale (as configured).
        previous: the value on disk now (None when absent).
        value: the respelled value.
    """

    ref: adapter_base.ResourceRef
    key: str
    locale: str
    previous: str | None
    value: str


@dataclass
class VariantPlan:
    """What ``plan_variants`` found, per category, for reporting and for ``apply_plan``.

    Fields:
        locales: the rule-made locales the plan covered.
        writes: values to write.
        unchanged: keys that already hold the respelled value.
        same_as_us: keys whose respelling equals US English (no value needed).
        kept_us: keys skipped by ``keep_us_keys``.
        stale: ``(path, key, locale)`` of keys holding a value the rules no longer make.
        missing_files: ``(path, locale)`` of configured variant files that do not exist.
        missing_refs: the same files as ResourceRefs, for ``create_missing``.
        errors: ``(path, key, locale, detail)`` of values the parser could not read.
    """

    locales: tuple[str, ...] = ()
    writes: list[PlannedWrite] = field(default_factory=list)
    unchanged: int = 0
    same_as_us: int = 0
    kept_us: int = 0
    stale: list[tuple[str, str, str]] = field(default_factory=list)
    missing_files: list[tuple[str, str]] = field(default_factory=list)
    missing_refs: list[adapter_base.ResourceRef] = field(default_factory=list)
    errors: list[tuple[str, str, str, str]] = field(default_factory=list)


@dataclass
class ApplyResult:
    """What ``apply_plan`` wrote and what ``commit_value`` refused.

    Fields:
        written: number of values written.
        refused: ``(path, key, locale, reason)`` per refused value.
    """

    written: int = 0
    refused: list[tuple[str, str, str, str]] = field(default_factory=list)


def rules_version(rules_path=english.RULES_PATH) -> str:
    """A short hash of the rule file, recorded as the provenance prompt version.

    A later rescan can then tell which rule set made a value, the way a
    prompt version tells which prompt made a model value.
    """
    digest = hashlib.sha256(rules_path.read_bytes()).hexdigest()[:12]
    return f"rules-{digest}"


def rule_provenance() -> Provenance:
    """Provenance of a rule-made value: machine tier ``rule``, actor ``engine``, no model."""
    return Provenance(tier="rule", engine=ENGINE, model=None, model_digest=None,
                      prompt_version=rules_version(), validator_version=VALIDATOR_VERSION, actor="engine")


def rule_made_locales(config) -> tuple[str, ...]:
    """The locales of a project config that the spelling rules make, in config order.

    Takes the config alone so ``doctor`` can name them without a write-path
    ``ProjectRef``.
    """
    # Off by config: no locale is rule-made.
    if not config.english_variants.enabled:
        return ()
    return tuple(t for t in config.locales if english.is_rule_locale(t))


def variant_locales(project: ProjectRef, only: Sequence[str] = ()) -> tuple[str, ...]:
    """The project's rule-made locales, in config order; *only* narrows them (any casing).

    Empty when ``english_variants.enabled`` is false, so the engines handle
    those locales instead.
    """
    wanted = {t.replace("_", "-").lower() for t in only}
    return tuple(t for t in rule_made_locales(project.config) if not wanted or t.lower() in wanted)


def plan_variants(project: ProjectRef, only: Sequence[str] = ()) -> VariantPlan:
    """Work out every variant value the rules want; reads files, writes nothing."""
    locales = variant_locales(project, only)
    plan = VariantPlan(locales=locales)
    settings = project.config.english_variants
    for res in project.config.resources:
        # A resource narrowed to other locales has no variant files.
        targets = [t for t in locales if t in res.locales]
        if not targets:
            continue
        adapter = get_adapter(res.adapter)
        refs = adapter.discover(project.root, res.cfg)
        sources = [r for r in refs if r.is_source]
        for ref in refs:
            if ref.is_source or ref.locale not in targets:
                continue
            for source in sources:
                _plan_file(project, adapter, res, ref, source, settings, plan)
    return plan


def _plan_file(project, adapter, res, ref, source, settings, plan: VariantPlan) -> None:
    """Add one variant file's writes and counts to *plan*."""
    try:
        entries = adapter.read(project.root, ref, source)
    except adapter_base.MissingResourceError:
        plan.missing_files.append((ref.path, ref.locale))
        plan.missing_refs.append(ref)
        return
    for entry in entries:
        # Proper nouns the project keeps in US spelling: the wanted value is the US text.
        if settings.keeps_us(entry.key):
            plan.kept_us += 1
            _note_stale(entry, ref, plan)
            continue
        try:
            value = english.respell(entry.english, ref.locale, profile=res.profile or entry.profile,
                                    dnt_terms=project.config.dnt_terms,
                                    protected_phrases=settings.protected_phrases)
        except english.VariantError as exc:
            plan.errors.append((ref.path, entry.key, ref.locale, str(exc)))
            continue
        if value == entry.english:
            plan.same_as_us += 1
            _note_stale(entry, ref, plan)
            continue
        if entry.value == value:
            plan.unchanged += 1
            continue
        plan.writes.append(PlannedWrite(ref, entry.key, ref.locale, entry.value, value))


def _note_stale(entry, ref, plan: VariantPlan) -> None:
    """Report a value the rules no longer make (a new keep_us_keys pattern or protected phrase).

    The value is left in place: only the owner clears values (C12 ``clear``).
    """
    if entry.value is not None and entry.value != entry.english:
        plan.stale.append((ref.path, entry.key, ref.locale))


def apply_plan(project: ProjectRef, plan: VariantPlan, run_id: str,
               on_item: Callable[[PlannedWrite], None] | None = None) -> ApplyResult:
    """Write every planned value through ``commit_value``; refusals are collected, not raised.

    The caller ends the run with ``hub.write.commit.end_run(run_id)`` so the
    run-end re-verify (WS09 task 4) checks every value written here.
    *on_item* is called once per planned value, refused ones included, so a
    caller can show done of total.
    """
    result = ApplyResult()
    provenance = rule_provenance()
    for w in plan.writes:
        try:
            done = commit_value(project, w.ref, w.key, w.locale, w.value, provenance, run_id=run_id)
        except RefusedWrite as exc:
            # A protected, approved or blocked string, or a hard finding: keep going.
            result.refused.append((w.ref.path, w.key, w.locale, ", ".join(exc.reasons) or str(exc)))
        else:
            # An unchanged value is handled but not counted as written.
            result.written += int(done.changed)
        # Outside the try: a refused value is still one handled value of the total.
        if on_item is not None:
            on_item(w)
    return result


def create_missing(project: ProjectRef, plan: VariantPlan) -> tuple[list[str], list[tuple[str, str, str]]]:
    """Create every missing variant file of *plan* as an empty catalog.

    Returns (created paths, ``(path, locale, reason)`` per refusal). The
    caller plans again afterwards, because the plan made before the files
    existed holds no values for them.
    """
    created: list[str] = []
    refused: list[tuple[str, str, str]] = []
    for ref in plan.missing_refs:
        try:
            # None means another step made the file meanwhile; it still counts as present.
            if create_locale_file(project, ref) is not None:
                created.append(ref.path)
        except RefusedWrite as exc:
            refused.append((ref.path, ref.locale, str(exc)))
    return created, refused
