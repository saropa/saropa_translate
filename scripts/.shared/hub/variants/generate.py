"""Write rule-made variety values through the one write path (WS24 task 2, WS27 task 8).

English (WS24) is planned by ``plan_variants`` from the US English source,
as described below. Every other language's region varieties (WS27) are
planned by ``plan_varieties`` from the bare catalog, the base, and applied
by ``apply_varieties``; see the section comment above ``plan_varieties``
for its rules (current base only, human and approved values never
rewritten, engine values adopted now that the engines skip base-covered
tags, task 9). The same run reapplies the vocabulary rows of script
varieties (zh-TW, zh-HK) to their engine values (Design 3a).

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
from hub.locale_tags import fold, language_of
from hub.memory._common import StringId, value_hash
from hub.memory.levels import (OUTDATE_ACTIONS, OUTDATE_BASE, OUTDATE_VARIETY, LevelStore, TransitionRefused,
                               is_approved, net_history, was_approved)
from hub.memory.protected import ProtectedStore
from hub.memory.provenance import HUMAN_TIERS, VARIETY_UNKNOWN, Provenance, latest_by_key
from hub.validate import VALIDATOR_VERSION
from hub.write.commit import (
    ENGINE_BASE_COPY,
    ENGINE_VARIETY_RULES,
    REMOVAL_PRUNE,
    TIER_ADAPTED,
    VARIETY_ENGINES,
    ProjectRef,
    RefusedWrite,
    commit_value,
    is_read_only,
)
from hub.write.create import create_locale_file

from . import english, script_edit, varieties
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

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
    digest = hashlib.sha256(safe_read.read_bytes(rules_path, "generate.rules_version")).hexdigest()[:12]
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


def engine_skip(project: ProjectRef) -> tuple[str | tuple[str, str], ...]:
    """Everything the translation engines skip: WS24's English rule tags plus WS27's base-covered pairs.

    The one list every engine path passes as ``skip_locales`` (``run``,
    ``redo``, the daemon's jobs and the Issues count), so none of them can
    forget a kind. English tags stay plain tags (every resource, as before
    WS27); region varieties are ``(resource name, tag)`` pairs of active
    languages only (``varieties.engine_skip_pairs``), so a project without a
    ``varieties.<lang>`` block with an explicit base skips nothing new.
    """
    return (*variant_locales(project), *varieties.engine_skip_pairs(project.config))


def engine_rows(rows, config) -> list:
    """*rows* (level rows) without the texts no engine translates (the :func:`engine_skip` kinds).

    Fix: the helper's counts left out only the WS27 pairs while its model plan also left out rule-made English,
    so those texts were handed to the job, set aside one by one and queued again.
    """
    tags = set(rule_made_locales(config))
    pairs = set(varieties.engine_skip_pairs(config))
    # English tags are skipped in every resource; region varieties per (resource, tag).
    return [r for r in rows if r.locale not in tags and (r.resource_name, r.locale) not in pairs]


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
                                    protected_phrases=settings.protected_phrases,
                                    project=project.config.name)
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


def create_missing(project: ProjectRef, plan: VariantPlan,
                   run_id: str | None = None) -> tuple[list[str], list[tuple[str, str, str]]]:
    """Create every missing variant file of *plan* as an empty catalog.

    Returns (created paths, ``(path, locale, reason)`` per refusal). The
    caller plans again afterwards, because the plan made before the files
    existed holds no values for them. With *run_id* each file is recorded
    in that run's backup first, so an Undo of the run removes it again.
    """
    created: list[str] = []
    refused: list[tuple[str, str, str]] = []
    for ref in plan.missing_refs:
        try:
            # None means another step made the file meanwhile; it still counts as present.
            if create_locale_file(project, ref, run_id) is not None:
                created.append(ref.path)
        except RefusedWrite as exc:
            refused.append((ref.path, ref.locale, str(exc)))
    return created, refused


# ---- regional varieties of every other language (WS27 task 8) -----------------------------------
#
# A region tag listed beside its bare tag (pt-PT beside pt) is derived from the bare catalog,
# the base: rules and glossary over the base text, never a model here. Design 3, 6, 6a, 6b.
#
# Safety rules this section keeps, whatever the plan finds:
#
# * Human (manual, reviewed), protected, approved and formerly approved values are never
#   written, pruned or recopied; they are only outdated (a level record) when their base moved.
# * ``adapted`` values (the model pass, task 10) are skipped by a rules-only run unless the
#   caller asks to remake them: the rules cannot reproduce a model edit.
# * A value whose file text no longer matches its newest record (edited by hand) is of unknown
#   origin and is never touched without an explicit per-tag adoption.
# * A key without a current base value leaves its variety value untouched (``waiting``).
# * Plans only compute; ``apply_varieties`` writes, every value through ``commit_value``.

# Adoption of engine-made values (Design 6a). Before task 9 the engines translated every region
# tag, so adopting their values would have made ``variants`` and the engines take turns on one
# text. Task 9 makes the engines skip exactly the tags derived here (``engine_skip``, same
# ``varieties.active`` gate), so engine values in a region file are now the hub's own machine
# values: the next real run rewrites, prunes or recopies them, counted first as ``engine_values``
# (the dry run shows the count before anything is written). ``enabled: false`` ("keep engine
# translations") turns the language off for both sides at once.
ADOPT_ENGINE_VALUES = True

# What a planned item does.
ACTION_WRITE = "write"            # a rule-made value (differs from the base)
ACTION_COPY = "copy"              # a full-file copy of the base value
ACTION_REMOVE = "remove"          # prune a machine value equal to the base ("only differences")
ACTION_REVALIDATE = "revalidate"  # same text, new stamps or level (Design 5)
ACTION_OUTDATE = "outdate_base"   # adapted or human value whose base moved: level record only
ACTION_POST_EDIT = "post_edit"    # script variety: new vocabulary rows applied to an engine value (Design 3a)

# Why a key gets no derived value (Design 8 causes; each has its own fix in the UI, task 12).
WAIT_BASE_NOT_TRANSLATED = "base_not_translated"  # base missing, failed, outdated or blocked
WAIT_WRITTEN_IN_UNSET = "written_in_unset"        # unstamped base, detection other or mixed
WAIT_VARIETY_UNKNOWN = "variety_unknown"          # a restored base text of unknown variety
WAIT_BASE_OLD_VARIETY = "base_old_variety"        # a machine base value in another variety

# Waiting causes whose fix acts on the named base texts (task 12): Translate Again (redo) for the
# first two. A person's text in the old base never waits: review is optional, so it is a source as it is.
_NAMED_WAITS = frozenset({WAIT_VARIETY_UNKNOWN, WAIT_BASE_OLD_VARIETY})
# Levels a base value must hold to be a source (Design 3).
_CURRENT_BASE_LEVELS = frozenset({"translated", "blind_approved", "native_approved"})
# Levels at which a machine variety value may be rewritten, pruned or revalidated (Design 6).
_MANAGED_LEVELS = frozenset({"translated", "outdated", "failed"})
# Levels outdate_base moves from (levels.OUTDATE_BASE sources).
_OUTDATABLE_LEVELS = frozenset({"translated", "blind_approved", "native_approved"})
# Machine tiers of an engine translation (Design 6a "engine-made").
_ENGINE_TIERS = frozenset({"llm_api", "local_model"})


@dataclass(frozen=True)
class VarietyItem:
    """One change a variety run makes.

    Fields:
        ref: the region file (C4 ResourceRef).
        key: the string key.
        locale: the region tag as configured.
        action: one of the ``ACTION_*`` words.
        previous: the value on disk when planned (None when absent).
        value: the value to write (None for a removal or an outdate).
        base_text: the base value the decision was made from (None for a script-variety
            post-edit, which has no base).
        rule_rows: ids of the rule (and glossary) rows that changed the base text.
        rule_set_hash: hash of the tag's rule set (rule-made values only).
        base_hash_before: the stored record's base hash (outdate only).
        engine: the provenance engine of the write (rule value or base copy).
        prompt_version: the rule file plus glossary hash recorded with the write.
        provenance: the record to write with instead of a rule provenance (script-variety
            post-edits keep the engine's tier, engine and model, Design 5).
        english: the English source text (task 13: the preview shows it beside base and result).
    """

    ref: adapter_base.ResourceRef
    key: str
    locale: str
    action: str
    previous: str | None
    value: str | None
    base_text: str | None
    rule_rows: tuple[str, ...] = ()
    rule_set_hash: str | None = None
    base_hash_before: str | None = None
    engine: str = ""
    prompt_version: str = ""
    provenance: Provenance | None = None
    english: str | None = None


@dataclass(frozen=True)
class AdaptCandidate:
    """One text the model "adapt to variety" pass may edit (WS27 task 10; Design 3, 4).

    Only planned for a variety-made tag of a language whose config turns
    ``adapt`` on, with a current base value, and never for a human,
    protected, approved, formerly approved or unknown-origin value. The
    adapt pass (``hub.variants.adapt``) writes from a plan made *after* the
    rule layer was applied, so *previous* is the text on disk the model's
    answer replaces (``commit_value`` refuses the write when it changed).

    Fields:
        ref: the region file (C4 ResourceRef).
        key: the string key.
        locale: the region tag as configured.
        code: the language (``pt``).
        base: the base variety tag (``pt-BR``).
        english: the English source text.
        base_text: the base value the draft was made from.
        draft: the rule-made text (rules and glossary over the base; the base itself when no rule fired).
        previous: the value on disk when planned (None when absent).
        fallback: the resource's ``variety_fallback`` (``full`` or ``base``).
        required_terms: the target variety's glossary terms for English terms in this text.
    """

    ref: adapter_base.ResourceRef
    key: str
    locale: str
    code: str
    base: str
    english: str
    base_text: str
    draft: str
    previous: str | None
    fallback: str
    required_terms: tuple[str, ...] = ()


@dataclass
class VarietyPlan:
    """What ``plan_varieties`` found; read only until ``apply_varieties``.

    Fields:
        locales: region tags the plan covered, config order.
        bases: language -> base variety.
        written_in: language -> detection result (Design 6b).
        items: changes to make.
        unchanged: keys already right (no item).
        same_as_base: keys whose derived value equals the base and that need no value
            ("only differences" files).
        waiting: cause -> keys left untouched because the base is not current.
        engine_values: engine translations found and adopted (Design 6a): each is planned
            like a machine value (rewritten, pruned, recopied or revalidated).
        unknown_origin: values of unknown origin found and kept.
        adapted_kept: adapted values a rules-only run left as they are.
        human_kept: human, protected, approved or formerly approved values kept.
        stale: ``(path, key, locale)`` of kept values equal to the base in an "only
            differences" file.
        missing_files / missing_refs / errors: as in :class:`VariantPlan`.
        script_locales: script-variety tags whose vocabulary rows were checked (Design 3a).
        rules_changed: ``(path, key, locale)`` of script-variety engine values made with a
            row that has since changed or gone; kept as they are, fixed by Translate Again
            (``redo run <project> --engine hub --select FILE``, the file a JSON list of
            ``{resource, key, locale}``).
        adapt_candidates: texts the model adapt pass would edit (languages with ``adapt`` on;
            task 10). Planned on every run so a preview can count them; only ``variants
            --adapt`` with the owner's go-ahead sends them to a model.
        per_locale: region tag -> the counts above for that tag alone (``waiting`` by cause,
            ``engine_values``, ``unknown_origin``, ``adapted_kept``, ``human_kept``,
            ``outdated``, ``same_as_base``, ``unchanged``), for the ``variants-dry.v1``
            per-locale rows (task 11); items, candidates and ``rules_changed`` are counted
            from their own lists.
        resources: ``(resource name, region tag, fallback)`` of every planned region tag.
        fix_keys: task 12. The texts behind each count whose fix acts on named texts:
            ``variety_unknown`` and ``base_old_variety`` list the
            *base* texts (``(path, key, bare tag)``; Translate Again or Review fixes the base,
            not the region value), ``outdated_human`` and ``outdated_adapted`` the region
            texts. Each base text is listed once, however many region tags wait on it.
    """

    locales: tuple[str, ...] = ()
    bases: dict[str, str] = field(default_factory=dict)
    written_in: dict = field(default_factory=dict)
    items: list[VarietyItem] = field(default_factory=list)
    unchanged: int = 0
    same_as_base: int = 0
    waiting: dict[str, int] = field(default_factory=dict)
    engine_values: int = 0
    unknown_origin: int = 0
    adapted_kept: int = 0
    human_kept: int = 0
    stale: list[tuple[str, str, str]] = field(default_factory=list)
    missing_files: list[tuple[str, str]] = field(default_factory=list)
    missing_refs: list[adapter_base.ResourceRef] = field(default_factory=list)
    errors: list[tuple[str, str, str, str]] = field(default_factory=list)
    script_locales: tuple[str, ...] = ()
    rules_changed: list[tuple[str, str, str]] = field(default_factory=list)
    adapt_candidates: list[AdaptCandidate] = field(default_factory=list)
    per_locale: dict[str, dict] = field(default_factory=dict)
    resources: list[tuple[str, str, str]] = field(default_factory=list)
    fix_keys: dict[str, list[tuple[str, str, str]]] = field(default_factory=dict)

    def count(self, action: str) -> int:
        """How many planned items do *action*."""
        return sum(1 for i in self.items if i.action == action)

    def tally(self, locale: str, name: str, cause: str | None = None) -> None:
        """Add one to *locale*'s count *name* (``waiting`` takes its *cause*), beside the plan-wide totals."""
        row = self.per_locale.setdefault(locale, {"waiting": {}})
        # Waiting is split by cause (Design 8): each cause has its own fix on screen.
        if cause is not None:
            row[name][cause] = row[name].get(cause, 0) + 1
        else:
            row[name] = row.get(name, 0) + 1

    def note_fix(self, name: str, path: str, key: str, locale: str) -> None:
        """List one text under fix list *name* (see ``fix_keys``), once."""
        rows = self.fix_keys.setdefault(name, [])
        # A base text shared by several region tags is one text to fix.
        if (path, key, locale) not in rows:
            rows.append((path, key, locale))


@dataclass
class VarietyApplyResult:
    """What ``apply_varieties`` did: counts per action and ``(path, key, locale, reason)`` refusals."""

    written: int = 0
    removed: int = 0
    revalidated: int = 0
    outdated: int = 0
    refused: list[tuple[str, str, str, str]] = field(default_factory=list)


def variety_rules_version(code: str, glossary_rows: Sequence[tuple[str, str, str]] = ()) -> str:
    """Prompt version of a rule-made variety value: the language's rule file plus its glossary rows (Design 5)."""
    from . import rules as _rules  # noqa: PLC0415

    digest = hashlib.sha256()
    name = _rules.RULE_FILES.get(code)
    # A language without a rule file still records which glossary rows made its values.
    if name:
        digest.update(safe_read.read_bytes(_rules._HERE / name, "generate.variety_rules_version"))
    for row in sorted(glossary_rows):
        digest.update("\x1f".join(row).encode("utf-8") + b"\x1e")
    return f"rules-{digest.hexdigest()[:12]}"


def variety_provenance(engine: str, prompt_version: str) -> Provenance:
    """Provenance of a variety value: machine tier ``rule``, actor ``engine``, no model (Design 5)."""
    return Provenance(tier="rule", engine=engine, model=None, model_digest=None, prompt_version=prompt_version,
                      validator_version=VALIDATOR_VERSION, actor="engine")


def _glossary_pairs(glossary: Sequence, bare: str, base: str, tag: str) -> list[tuple[str, str, str]]:
    """``(English term, base term, variety term)`` of every glossary entry that differs between the two."""
    out: list[tuple[str, str, str]] = []
    for item in glossary or ():
        term = item.get("term") if hasattr(item, "get") else None
        found = dict(item.get("translations") or {}) if term else {}
        folded = {fold(k): v for k, v in found.items() if isinstance(v, str) and v}
        # The base side is the bare tag's translation (what the bare catalog uses), else the base's own.
        source = folded.get(fold(bare)) or folded.get(fold(base))
        target = folded.get(fold(tag))
        # Both sides needed, and a pair that changes nothing is not a row.
        if term and source and target and source.lower() != target.lower():
            out.append((term, source, target))
    return out


def _glossary_layer(text: str, english: str, tag: str, pairs, profile: str, dnt_terms,
                    protected_phrases, project: str | None = None) -> tuple[str, tuple[str, ...]]:
    """*text* with every glossary base term present in *english* replaced by its variety term (Design 3)."""
    from . import rules as _rules  # noqa: PLC0415

    rows = [_rules.Row(tag, source, target) for term, source, target in pairs if term in english]
    # Only terms of this string count (as the engines' glossary line does).
    if not rows:
        return text, ()
    rule_set = _rules.build_rule_set(tag, rows)
    return _rules.apply_rules_traced(text, tag, rule_set, profile=profile, dnt_terms=dnt_terms,
                                     protected_phrases=protected_phrases, project=project)


def _wanted(only: Sequence[str]) -> set[str]:
    """Folded tags of a ``--locale`` narrowing (any casing, ``_`` or ``-``)."""
    return {fold(t) for t in only}


def plan_varieties(project: ProjectRef, only: Sequence[str] = (), *, glossary: Sequence = (),
                   adopt_unknown: Sequence[str] = (), remake_adapted: bool = False,
                   languages: Sequence[str] = ()) -> VarietyPlan:
    """Work out every region value derived from its base (Design 3, 6, 6a, 6b); reads files, writes nothing.

    Covers every base-covered tag (variety-made and same-as-base) of a
    language whose varieties are active (``varieties.active``). *only*
    narrows the tags; *glossary* is the merged shared and project glossary;
    *adopt_unknown* lists tags whose unknown-origin values are treated as
    machine values for this run (``--adopt-unknown``); *remake_adapted*
    treats ``adapted`` values as rule values for this run. *languages*
    (``--language``, task 11) narrows to those languages' tags, like *only*.
    """
    plan = VarietyPlan()
    wanted = _wanted(only)
    langs = {fold(code) for code in languages}
    adopt = _wanted(adopt_unknown)
    config = project.config
    locales: list[str] = []
    detections: dict[str, varieties.WrittenIn] = {}
    newest: dict[str, dict] = {}
    store = LevelStore.for_project(project.root)
    protected = ProtectedStore.for_project(project.root)
    script_locales: list[str] = []
    for res in config.resources:
        for tag in res.locales:
            kind = varieties.classify(config, res, tag)
            code = language_of(tag)
            # --language narrows by language before anything else is decided.
            if langs and code not in langs:
                continue
            # Script varieties (zh-TW, zh-HK) are engine targets; only their vocabulary rows are reapplied.
            if kind == varieties.SCRIPT_VARIETY:
                if varieties.active(config, code) and (not wanted or fold(tag) in wanted):
                    _plan_script(project, res, tag, plan, store, protected, newest, script_locales)
                continue
            # Only base-covered tags of an active language, narrowed by --locale.
            if kind not in (varieties.VARIETY_MADE, varieties.SAME_AS_BASE) or not varieties.active(config, code):
                continue
            if wanted and fold(tag) not in wanted:
                continue
            base = varieties.base_for(config, code)
            plan.bases[code] = base
            # Detection reads the whole bare catalog: once per language and plan.
            if code not in detections:
                detections[code] = varieties.detect_written_in(project, code)
                plan.written_in[code] = detections[code]
            if tag not in locales:
                locales.append(tag)
            # The fallback is a resource setting (Design 7): the document reports it per resource and tag.
            plan.resources.append((res.name, tag, varieties.variety_fallback(res)))
            plan.per_locale.setdefault(tag, {"waiting": {}})
            ctx = _Ctx(project, res, tag, code, kind, base, varieties.bare_tag(res, code),
                       varieties.written_in(config, code, detections[code]), glossary,
                       fold(tag) in adopt, remake_adapted, store, protected, newest)
            _plan_region(ctx, plan)
    plan.locales = tuple(locales)
    plan.script_locales = tuple(script_locales)
    return plan


@dataclass
class _Ctx:
    """Everything one region tag of one resource needs while planned (kept together, passed once)."""

    project: ProjectRef
    res: object
    tag: str
    code: str
    kind: str
    base: str
    bare: str
    written_in: str | None
    glossary: Sequence
    adopt_unknown: bool
    remake_adapted: bool
    store: LevelStore
    protected: ProtectedStore
    newest: dict

    def latest(self, locale: str) -> dict:
        """Newest provenance record per ``(path, key)`` of *locale*, read once per plan."""
        if locale not in self.newest:
            self.newest[locale] = latest_by_key(self.project.root, locale)
        return self.newest[locale]


def _plan_region(ctx: _Ctx, plan: VarietyPlan) -> None:
    """Add one resource's region tag to *plan*."""
    from . import rules as _rules  # noqa: PLC0415

    adapter = get_adapter(ctx.res.adapter)
    refs = adapter.discover(ctx.project.root, ctx.res.cfg)
    sources = [r for r in refs if r.is_source]
    rule_set = None
    # A same-as-base tag copies the base; only a variety-made tag has rules.
    if ctx.kind == varieties.VARIETY_MADE:
        try:
            rule_set = _rules.rule_set_for(ctx.base, ctx.tag)
        except (KeyError, ValueError, _rules.RulesError) as exc:
            # A broken or missing table must stop this tag, never mean "no rules" (writes would prune).
            plan.errors.append(("", "", ctx.tag, f"rules: {exc}"))
            return
    pairs = _glossary_pairs(ctx.glossary, ctx.bare, ctx.base, ctx.tag)
    version = variety_rules_version(ctx.code, pairs)
    base_values: dict[str, tuple[str | None, str]] = {}
    for ref in refs:
        # The bare tag's own files hold the base texts.
        if ref.is_source or ref.locale != ctx.bare:
            continue
        for source in sources:
            try:
                entries = adapter.read(ctx.project.root, ref, source)
            except adapter_base.AdapterError:
                # A missing bare file: every key waits for its base.
                continue
            for entry in entries:
                base_values.setdefault(entry.key, (entry.value, ref.path))
    for ref in refs:
        if ref.is_source or ref.locale != ctx.tag:
            continue
        for source in sources:
            try:
                entries = adapter.read(ctx.project.root, ref, source)
            except adapter_base.MissingResourceError:
                plan.missing_files.append((ref.path, ref.locale))
                plan.missing_refs.append(ref)
                break
            except adapter_base.AdapterError as exc:
                # An unreadable region file is reported; nothing in it is planned.
                plan.errors.append((ref.path, "", ref.locale, str(exc)))
                continue
            for entry in entries:
                _plan_key(ctx, plan, ref, entry, base_values.get(entry.key), rule_set, pairs, version)


def _known_english(store: LevelStore, sid: StringId) -> str | None:
    """Newest English hash a level record holds for *sid* (as ``commit._known_source`` reads it), or None."""
    for rec in reversed(store.history(sid)):
        # Records without a source hash (block, queue, WS27 rows) say nothing about the English.
        if rec.get("source_hash_after"):
            return rec["source_hash_after"]
    return None


def _outdated_by_switch(store: LevelStore, sid: StringId) -> bool:
    """True when what outdated *sid* was a base variety switch, not a change of the English."""
    # Undone records no longer speak for the level, so they are canceled first.
    for rec in reversed(net_history(store.history(sid))):
        if rec.get("action") in OUTDATE_ACTIONS:
            return rec.get("action") == OUTDATE_VARIETY
    # No record says why: treated as a text that is really out of date.
    return False


def _base_wait(ctx: _Ctx, key: str, english: str, found: tuple[str | None, str] | None) -> str | None:
    """Why *key*'s base value is not a source, or None when it is current (Design 3)."""
    # No bare file or no value: Translate makes the base first.
    if found is None or found[0] is None:
        return WAIT_BASE_NOT_TRANSLATED
    value, path = found
    sid = StringId(path, key, ctx.bare)
    rec = ctx.latest(ctx.bare).get((path, key))
    stamped = rec.get("variety") if rec is not None and rec.get("value_hash") == value_hash(value) else None
    # A stamp only speaks for the text it was written with; a hand-edited text falls back to written_in.
    variety = stamped if stamped is not None else ctx.written_in
    level = ctx.store.level(sid, "translated")
    # A person's text is used as it is, in whatever variety it was written: nothing waits on a review, and
    # Translate refuses to remake it, so a wait here would never clear. It is only read, never overwritten.
    by_person = ctx.protected.protection(sid) is not None
    # Missing, failed, outdated or blocked: not a source. A person's text that only a base switch (or a moved
    # written_in) marked outdated still says what the English says, so it stays a source.
    if level not in _CURRENT_BASE_LEVELS and not (level == "outdated" and by_person
                                                  and _outdated_by_switch(ctx.store, sid)):
        return WAIT_BASE_NOT_TRANSLATED
    known = _known_english(ctx.store, sid)
    # The base was written for another English and no scan has outdated it yet: deriving from it
    # would stamp an old translation with the new English hash, hiding it from levels detect.
    if known is not None and known != value_hash(english):
        return WAIT_BASE_NOT_TRANSLATED
    if variety is None:
        return WAIT_WRITTEN_IN_UNSET
    if variety == VARIETY_UNKNOWN:
        return WAIT_VARIETY_UNKNOWN
    # A machine text in another variety is made again by Translate first; a person's is used as it is.
    if variety != ctx.base and not by_person:
        return WAIT_BASE_OLD_VARIETY
    return None


def _derive(ctx: _Ctx, entry, base_text: str, rule_set, pairs) -> tuple[str, tuple[str, ...], bool]:
    """``(derived text, fired row ids, made by rules)`` for one key; VariantError or RulesError on bad input."""
    from . import rules as _rules  # noqa: PLC0415

    settings = ctx.project.config.varieties.get(ctx.code)
    keep_phrases = settings.protected_phrases if settings else ()
    # keep_base_keys: the text never differs from the base (proper nouns).
    if ctx.kind == varieties.SAME_AS_BASE or (settings is not None and settings.keeps_base(entry.key)):
        return base_text, (), False
    profile = ctx.res.profile or entry.profile
    text, fired = _rules.apply_rules_traced(base_text, ctx.tag, rule_set, profile=profile,
                                            dnt_terms=ctx.project.config.dnt_terms, protected_phrases=keep_phrases,
                                            project=ctx.project.config.name)
    text, glossary_fired = _glossary_layer(text, entry.english, ctx.tag, pairs, profile,
                                           ctx.project.config.dnt_terms, keep_phrases, ctx.project.config.name)
    return text, tuple(sorted({*fired, *glossary_fired})), True


def _origin(ctx: _Ctx, sid: StringId, value: str, level: str, rec: dict | None) -> str:
    """Which Design 6a class an existing region value is in: human, adapted, machine, engine or unknown."""
    # Approved, formerly approved, protected or written by a person: never touched by the machine.
    if (is_approved(level) or ctx.protected.protection(sid) is not None
            or (rec is not None and rec.get("tier") in HUMAN_TIERS) or was_approved(ctx.store.history(sid))):
        return "human"
    # No record, a removal record, or a record of another text: the file was edited outside the hub.
    if rec is None or rec.get("removed") or rec.get("value_hash") != value_hash(value):
        return "unknown"
    tier, actor, engine = rec.get("tier"), rec.get("actor"), rec.get("engine")
    if tier == TIER_ADAPTED:
        return "adapted"
    # The hub's own variety output (rule values and base copies).
    if actor == "engine" and tier == "rule" and engine in VARIETY_ENGINES:
        return "machine"
    if actor == "engine" and tier in _ENGINE_TIERS:
        return "engine"
    return "unknown"


def _plan_key(ctx: _Ctx, plan: VarietyPlan, ref, entry, found, rule_set, pairs, version: str) -> None:
    """Plan one key of one region file (Design 6 and 6a)."""
    from . import rules as _rules  # noqa: PLC0415

    sid = StringId(ref.path, entry.key, ref.locale)
    current = entry.value
    level = ctx.store.level(sid, "translated" if current is not None else "missing")
    # Blocked strings are never written or cleared (C12); nothing to plan.
    if level == "blocked":
        return
    rec = ctx.latest(ref.locale).get((ref.path, entry.key))
    origin = _origin(ctx, sid, current, level, rec) if current is not None else None
    waiting = _base_wait(ctx, entry.key, entry.english, found)
    if waiting is not None:
        # The variety value is left exactly as it is until the base is current again.
        plan.waiting[waiting] = plan.waiting.get(waiting, 0) + 1
        plan.tally(ref.locale, "waiting", waiting)
        # Task 12: these causes are fixed on the base text itself (Translate Again or Review), so the
        # screen needs the base texts by name; a missing base has no text to name (Translate makes it).
        if waiting in _NAMED_WAITS and found is not None:
            plan.note_fix(waiting, found[1], entry.key, ctx.bare)
        return
    base_text = found[0]
    base_hash = value_hash(base_text)
    # Kept classes: outdated when their base moved (adapted, human), otherwise only counted.
    if origin in ("human", "adapted") and not (origin == "adapted" and ctx.remake_adapted):
        _plan_kept(ctx, plan, ref, entry, origin, level, rec, base_text, base_hash)
        # An adapted value whose base moved (or that failed) is the adapt pass's own work to redo
        # (Design 6): never the rules', which cannot reproduce a model edit.
        if origin == "adapted" and _adapt_on(ctx, entry.key) and _adapt_stale(rec, current, level, base_hash):
            _add_candidate(ctx, plan, ref, entry, base_text, rule_set, pairs, current)
        return
    if origin == "engine":
        # Counted either way, so the dry run shows how many engine translations the run replaces.
        plan.engine_values += 1
        plan.tally(ref.locale, "engine_values")
        # Off only by a code switch (tests); engine values are then kept as they are.
        if not ADOPT_ENGINE_VALUES:
            return
    if origin == "unknown" and not ctx.adopt_unknown:
        plan.unknown_origin += 1
        plan.tally(ref.locale, "unknown_origin")
        return
    # A machine value is managed only at the levels the write rows take.
    if current is not None and level not in _MANAGED_LEVELS:
        plan.unchanged += 1
        plan.tally(ref.locale, "unchanged")
        return
    try:
        derived, fired, by_rules = _derive(ctx, entry, base_text, rule_set, pairs)
    except (_rules.VariantError, _rules.RulesError) as exc:
        # A value the parser cannot read, or glossary rows that chain: never guessed at.
        plan.errors.append((ref.path, entry.key, ref.locale, str(exc)))
        return
    copy = derived == base_text
    fallback = varieties.variety_fallback(ctx.res)
    # Task 10: the adapt pass looks at every text the rules made or left equal to the base (grammar the
    # rules cannot reach), unless the model already answered for exactly this base text.
    if by_rules and _adapt_on(ctx, entry.key) and not _adapt_answered(rec, base_hash):
        plan.adapt_candidates.append(_candidate(ctx, ref, entry, base_text, derived, current, pairs, fallback))
    if copy and fallback == varieties.FALLBACK_BASE:
        # "Only differences": the app shows the base, so no value is needed.
        if current is None:
            plan.same_as_base += 1
            plan.tally(ref.locale, "same_as_base")
        else:
            plan.items.append(VarietyItem(ref, entry.key, ref.locale, ACTION_REMOVE, current, None, base_text,
                                          engine=ENGINE_VARIETY_RULES, prompt_version=version,
                                          english=entry.english))
        return
    rows = () if copy else fired
    set_hash = rule_set.rule_set_hash if (by_rules and not copy) else None
    # A copy of the base is recorded as one (full files), a rule-made text as a rule value.
    engine = ENGINE_BASE_COPY if copy else ENGINE_VARIETY_RULES
    if current == derived:
        # Same text: revalidate only when a stamp, the tier or the level would change (no item otherwise).
        if _stamps_match(rec, engine, base_hash, rows, set_hash) and level == "translated":
            plan.unchanged += 1
            plan.tally(ref.locale, "unchanged")
            return
        plan.items.append(VarietyItem(ref, entry.key, ref.locale, ACTION_REVALIDATE, current, current, base_text,
                                      rows, set_hash, engine=engine, prompt_version=version, english=entry.english))
        return
    action = ACTION_COPY if copy else ACTION_WRITE
    plan.items.append(VarietyItem(ref, entry.key, ref.locale, action, current, derived, base_text, rows, set_hash,
                                  engine=engine, prompt_version=version, english=entry.english))


def _adapt_on(ctx: _Ctx, key: str) -> bool:
    """True when the adapt pass covers *key* of this tag: variety-made, adapt on, not a kept-as-base text."""
    settings = ctx.project.config.varieties.get(ctx.code)
    # Same-as-base tags copy the base, and keep_base_keys never differ from it: nothing to adapt.
    return (ctx.kind == varieties.VARIETY_MADE and settings is not None and bool(settings.adapt)
            and not settings.keeps_base(key))


def _adapt_answered(rec: dict | None, base_hash: str | None) -> bool:
    """True when the newest record is an adapt answer (a write, a recheck or a prune) for this base text.

    Without it every adapt run would ask the model again about texts it
    already judged; a base that moved since asks again.
    """
    return rec is not None and rec.get("tier") == TIER_ADAPTED and rec.get("base_hash") == base_hash


def _adapt_stale(rec: dict | None, current: str | None, level: str, base_hash: str | None) -> bool:
    """True when a kept adapted value needs the adapt pass again: its base moved, or it is outdated or failed."""
    # Only a record of exactly this text speaks for it (the _origin rule already required that).
    stored = rec.get("base_hash") if rec is not None and rec.get("value_hash") == value_hash(current) else None
    return level in ("outdated", "failed") or (stored is not None and stored != base_hash)


def _required_terms(pairs, english: str) -> tuple[str, ...]:
    """The variety's glossary terms for English terms present in *english* (the adapt glossary check)."""
    # Same rule as the glossary layer: only terms of this string count.
    return tuple(dict.fromkeys(target for term, _source, target in pairs if term in english))


def _candidate(ctx: _Ctx, ref, entry, base_text: str, draft: str, current: str | None, pairs,
               fallback: str) -> AdaptCandidate:
    """The adapt candidate of one key (see :class:`AdaptCandidate`)."""
    return AdaptCandidate(ref, entry.key, ref.locale, ctx.code, ctx.base, entry.english, base_text, draft, current,
                          fallback, _required_terms(pairs, entry.english))


def _add_candidate(ctx: _Ctx, plan: VarietyPlan, ref, entry, base_text: str, rule_set, pairs,
                   current: str | None) -> None:
    """Plan a kept adapted value for the adapt pass, with the rule-made text of today's base as its draft."""
    from . import rules as _rules  # noqa: PLC0415

    try:
        draft, _fired, _by_rules = _derive(ctx, entry, base_text, rule_set, pairs)
    except (_rules.VariantError, _rules.RulesError) as exc:
        # The parser cannot read the base: no draft, so nothing for the model either.
        plan.errors.append((ref.path, entry.key, ref.locale, str(exc)))
        return
    plan.adapt_candidates.append(_candidate(ctx, ref, entry, base_text, draft, current, pairs,
                                            varieties.variety_fallback(ctx.res)))


def _stamps_match(rec: dict | None, engine: str, base_hash: str | None, rows, set_hash) -> bool:
    """True when the newest record already says what a revalidation would (no record needed)."""
    if rec is None:
        return False
    want = {"base_hash": base_hash, "rule_rows": sorted(rows) or None, "rule_set_hash": set_hash}
    return (rec.get("tier") == "rule" and rec.get("engine") == engine
            and all(rec.get(k) == v for k, v in want.items()))


def _plan_kept(ctx: _Ctx, plan: VarietyPlan, ref, entry, origin: str, level: str, rec: dict | None,
               base_text: str, base_hash: str | None) -> None:
    """A human, approved or adapted value: never rewritten; outdated when its base moved (Design 6)."""
    if origin == "adapted":
        plan.adapted_kept += 1
        plan.tally(ref.locale, "adapted_kept")
    else:
        plan.human_kept += 1
        plan.tally(ref.locale, "human_kept")
    stored = rec.get("base_hash") if rec is not None and rec.get("value_hash") == value_hash(entry.value) else None
    # No base hash: no evidence (written before WS27), never called outdated by this rule.
    if stored and stored != base_hash and level in _OUTDATABLE_LEVELS:
        plan.items.append(VarietyItem(ref, entry.key, ref.locale, ACTION_OUTDATE, entry.value, None, base_text,
                                      base_hash_before=stored, english=entry.english))
        _tally_outdated(plan, ref, entry.key, origin)
    elif level == "outdated":
        # Already outdated (by the English, the base or the variety): still waiting for its fix (Design 9).
        _tally_outdated(plan, ref, entry.key, origin)
    settings = ctx.project.config.varieties.get(ctx.code)
    same = entry.value == base_text or (settings is not None and settings.keeps_base(entry.key))
    # Human values equal to the base are reported (WS24 rule 7), "only differences" files only.
    if origin == "human" and same and varieties.variety_fallback(ctx.res) == varieties.FALLBACK_BASE:
        plan.stale.append((ref.path, entry.key, ref.locale))


def _tally_outdated(plan: VarietyPlan, ref, key: str, origin: str) -> None:
    """Count one kept outdated value, split by who made it (task 12: each kind has its own fix).

    ``outdated`` stays the total; ``outdated_adapted`` (fix: Adapt with the Model or Remake with
    Rules) and ``outdated_human`` (fix: Review) split it, with the texts named for their fixes.
    """
    plan.tally(ref.locale, "outdated")
    kind = "outdated_adapted" if origin == "adapted" else "outdated_human"
    plan.tally(ref.locale, kind)
    plan.note_fix(kind, ref.path, key, ref.locale)


def _plan_script(project: ProjectRef, res, tag: str, plan: VarietyPlan, store: LevelStore,
                 protected: ProtectedStore, newest: dict, script_locales: list[str]) -> None:
    """Reapply the vocabulary rows of script variety *tag* to its engine values (Design 3a staleness).

    Only values at level ``translated`` whose newest record is an engine
    translation of exactly this text (tier ``llm_api`` or ``local_model``,
    actor ``engine``), never protected, approved or formerly approved:
    a reapply writes through ``WRITE`` with the current English hash, which
    would turn an ``outdated`` or ``failed`` value into ``translated``
    without a new translation. Per value:

    * same ``rule_set_hash`` as now: nothing to do;
    * every stored ``rule_rows`` id still in the set (rows were only added,
      or the value predates WS27 and has none): the current rows are applied
      to the stored text and the result written (or, when no row changes it,
      revalidated) with the old ids plus the newly fired ones;
    * a stored id gone (its row changed or was removed): the edit cannot be
      undone on the stored text, so the value is listed in ``rules_changed``
      and left as is.
    """
    from . import rules as _rules  # noqa: PLC0415

    try:
        rule_set = script_edit.rule_set_for(project.config, res, tag)
    except _rules.RulesError as exc:
        # A broken table stops this tag, never means "no rules".
        plan.errors.append(("", "", tag, f"rules: {exc}"))
        return
    # A spelling or language without vocabulary rows: nothing to reapply.
    if rule_set is None:
        return
    if tag not in script_locales:
        script_locales.append(tag)
    current_ids = frozenset(rule_set.row_ids)
    settings = project.config.varieties.get(language_of(tag))
    phrases = settings.protected_phrases if settings is not None else ()
    adapter = get_adapter(res.adapter)
    refs = adapter.discover(project.root, res.cfg)
    sources = [r for r in refs if r.is_source]
    if tag not in newest:
        newest[tag] = latest_by_key(project.root, tag)
    for ref in refs:
        if ref.is_source or ref.locale != tag:
            continue
        for source in sources:
            try:
                entries = adapter.read(project.root, ref, source)
            except adapter_base.MissingResourceError:
                # The engines create a script variety's file with its first translation; nothing to edit yet.
                break
            except adapter_base.AdapterError as exc:
                plan.errors.append((ref.path, "", ref.locale, str(exc)))
                continue
            for entry in entries:
                item = _script_item(project, res, ref, entry, rule_set, current_ids, phrases, store, protected,
                                    newest[tag], plan)
                if item is not None:
                    plan.items.append(item)


def _script_item(project: ProjectRef, res, ref, entry, rule_set, current_ids: frozenset, phrases, store: LevelStore,
                 protected: ProtectedStore, latest: dict, plan: VarietyPlan) -> VarietyItem | None:
    """The reapply item of one script-variety value, or None when the value is left as it is."""
    from . import rules as _rules  # noqa: PLC0415

    value = entry.value
    # A missing text has nothing to post-edit; the engines translate it (post-edited on write).
    if value is None:
        return None
    sid = StringId(ref.path, entry.key, ref.locale)
    # Only translated values: outdated and failed ones wait for Translate, whose output is post-edited.
    if store.level(sid, "translated") != "translated":
        return None
    rec = latest.get((ref.path, entry.key))
    # Engine translations of exactly this text only; a hand edit, an import or a person's value is never touched.
    if (rec is None or rec.get("removed") or rec.get("value_hash") != value_hash(value)
            or rec.get("actor") != "engine" or rec.get("tier") not in _ENGINE_TIERS):
        return None
    # Protected and formerly approved values are human decisions (commit_value would not stop the latter here).
    if protected.protection(sid) is not None or was_approved(store.history(sid)):
        return None
    # Fix (task 9 review): a value written for an older English still reads "translated" until a
    # levels scan outdates it; a reapply would record the current English hash and hide that the
    # text is stale forever. Such values wait for Translate, whose output is post-edited anyway.
    known = _known_english(store, sid) or rec.get("source_hash")
    if known is not None and known != value_hash(entry.english):
        return None
    # Already made with exactly today's rows.
    if rec.get("rule_set_hash") == rule_set.rule_set_hash:
        return None
    stored = frozenset(rec.get("rule_rows") or ())
    # A row this value used changed or went: its edit cannot be undone on the text (Translate Again).
    if not stored <= current_ids:
        plan.rules_changed.append((ref.path, entry.key, ref.locale))
        return None
    try:
        text, fired = _rules.apply_rules_traced(value, rule_set.tag, rule_set, profile=res.profile or entry.profile,
                                                dnt_terms=project.config.dnt_terms, protected_phrases=phrases,
                                                project=project.config.name)
    except _rules.VariantError as exc:
        plan.errors.append((ref.path, entry.key, ref.locale, str(exc)))
        return None
    # The record keeps the engine that made the value; only the rule fields change (Design 5).
    provenance = Provenance(tier=rec["tier"], engine=rec.get("engine"), model=rec.get("model"),
                            model_digest=rec.get("model_digest"), prompt_version=rec.get("prompt_version"),
                            validator_version=VALIDATOR_VERSION, actor="engine")
    action = ACTION_POST_EDIT if text != value else ACTION_REVALIDATE
    return VarietyItem(ref, entry.key, ref.locale, action, value, text, None, tuple(sorted(stored | set(fired))),
                       rule_set.rule_set_hash, provenance=provenance, english=entry.english)


def apply_varieties(project: ProjectRef, plan: VarietyPlan, run_id: str, *,
                    on_item: Callable[[VarietyItem], None] | None = None) -> VarietyApplyResult:
    """Make every planned change through ``commit_value`` (and outdate rows through the level store).

    Refusals are collected, not raised. The caller ends the run with
    ``end_run(run_id)``. *on_item* is called once per item, refused ones
    included, so a caller can show done of total.
    """
    result = VarietyApplyResult()
    store = LevelStore.for_project(project.root)
    read_only = is_read_only(project.root)
    for item in plan.items:
        try:
            _apply_one(project, item, run_id, store, read_only, result)
        except RefusedWrite as exc:
            # A protected, approved, blocked or changed string, or a hard finding: keep going.
            result.refused.append((item.ref.path, item.key, item.locale, ", ".join(exc.reasons) or str(exc)))
        # Outside the try: a refused item is still one handled item of the total.
        if on_item is not None:
            on_item(item)
    return result


def _apply_one(project: ProjectRef, item: VarietyItem, run_id: str, store: LevelStore, read_only: bool,
               result: VarietyApplyResult) -> None:
    """Make one planned change; RefusedWrite when the write path or the level rules refuse it."""
    if item.action == ACTION_OUTDATE:
        # The level store has no project gate of its own; the write path's rule applies here too.
        if read_only:
            raise RefusedWrite(f"{project.name} is read only", reasons=["protected_folder"])
        sid = StringId(item.ref.path, item.key, item.locale)
        try:
            store.transition(sid, OUTDATE_BASE, "scan", "variants", value_before=item.previous,
                             value_after=item.previous, initial="translated",
                             base_hash_before=item.base_hash_before, base_hash_after=value_hash(item.base_text))
        except TransitionRefused as exc:
            raise RefusedWrite(str(exc), reasons=["level_refused"]) from exc
        result.outdated += 1
        return
    # A script-variety post-edit keeps its engine record; every other item is a rule-layer write.
    provenance = item.provenance or variety_provenance(item.engine, item.prompt_version)
    if item.action == ACTION_REMOVE:
        # check_previous: the prune was decided about the planned text; a hand edit since is kept.
        done = commit_value(project, item.ref, item.key, item.locale, None, provenance, run_id=run_id,
                            removal=REMOVAL_PRUNE, base_text=item.base_text, expect_previous=item.previous,
                            check_previous=True)
        result.removed += int(done.changed)
        return
    # check_previous: the write was decided about the planned text (often none); a hand edit since is kept.
    done = commit_value(project, item.ref, item.key, item.locale, item.value, provenance, run_id=run_id,
                        base_text=item.base_text, rule_rows=item.rule_rows, rule_set_hash=item.rule_set_hash,
                        revalidate=item.action == ACTION_REVALIDATE, expect_previous=item.previous,
                        check_previous=True)
    if item.action == ACTION_REVALIDATE:
        result.revalidated += 1
    else:
        result.written += int(done.changed)
