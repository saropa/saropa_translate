"""One translation run over a project's strings (WS10 task 6; hub plan 3.9, 4.2, 5.6).

Two phases, so nothing runs before the owner has seen what will:

1. ``plan_run``: read the project (adapters C4, levels C12), pick the strings
   at the asked levels and locales, and build one C7 request per string with
   its context (description, register, the project's language name for
   the locale, glossary terms present in the string) and the model's adapter and modes from the engine settings. No
   model, no socket; the dry run prints this and stops.
2. ``execute``: send each request through an ``Engine`` (the ladder; with
   ``batch_size`` above 1, consecutive strings of one locale and model go
   through ``translate_many`` together), store every answer in the holding
   database, audit it and write what passes through ``hub.write.commit_value``
   (C6, the only catalog writer), keep and park what fails
   (``hub.translate.holding``), and stop at the first transient failure
   (plan 3.9: not an attempt; the run is resumed later).
   ``end_run`` re-verifies the run's writes.

   The next request starts while the previous answer is checked and saved
   (``_Request``), so the model does not wait for the disk. Only one request
   runs at a time, requests go out in plan order, and every write, park and
   report line stays on the calling thread, in plan order.

Strings never planned: ``blocked`` ones (C12), levels the owner did not
ask for, English variants made by rules (WS24 ``variant_locales``:
en-GB and the others come from respelling rules, not a model), and WS27
base-covered region tags (``(resource name, tag)`` pairs such as
``("app", "pt-PT")``, from ``generate.engine_skip``): ``variants`` makes
those from the base, and a run must not refill a text it pruned.

WS27 (task 9), only for a language whose varieties are active: the bare
tag's prompt names the base variety (``varieties.prompt_name``), and the
engine's answer for a script variety (``zh-TW``, ``zh-HK``) gets the
vocabulary post-edit (``script_edit``) before ``commit_value`` judges it.
"""
from __future__ import annotations

import dataclasses
import threading
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from hub import adapters
from hub.adapters import base as adapter_base
from hub.audit import levels as audit_levels
from hub.engines import base as eb
from hub.engines.settings import EngineSettings, ModelPlan
from hub.l10n import t
from hub.memory._common import StringId, value_hash
from hub.memory.echoes import EchoStore
from hub.memory.known_bad import KnownBadStore
from hub.memory.provenance import Provenance
from hub.prompts import PLAIN_TEXT_SAME_AS, PROMPT_VERSION, builder, element_notes
from hub.prompts import profiles as model_profiles  # the local name "profiles" is a dict in _nearby_pool
from hub.settings import paths as hub_paths
from hub.spans import SpanParseError, brand_list, parse
from hub.validate import VALIDATOR_VERSION, ValidateContext, validate
from hub.validate.icu import without_fixed_number
from hub.validate.passthrough import is_grammar_fragment
from hub.variants import script_edit, varieties
from hub.write.commit import MISSING_FILE, ProjectRef, RefusedWrite, blocking_findings, end_run, singular_refusal

from . import holding_store, ladder, nearby as nearby_texts, second_tries, tm_reuse
# newest_parks: the one reading of the park store by time (third review round, item 4), shared with set and the dry run.
from .parking import (HOLD_CODES, HOLD_NUMBER_OUTSIDE, HOLD_REPEAT, HOLD_SINGULAR_KEPT, ParkingLot, hold_in,
                      newest_parks, tries_of)

ENGINE_NAME = "ollama"
# C12 levels a run translates by default (the queueable ones, WS11 schema).
DEFAULT_LEVELS: tuple[str, ...] = ("missing", "failed", "outdated")
BLOCKED = "blocked"
# How often a wait for the model wakes up, so Ctrl+C is answered on Windows too.
_WAIT_SECONDS = 0.1
# Item outcomes in a run report.
WRITTEN, UNCHANGED, REFUSED, PARKED, NOT_SENT = "written", "unchanged", "refused", "parked", "not_sent"
# Outcome of a preview run's answer that passed: kept for the person to see, not written (UI plan 4.8).
KEPT = "kept"
# RunReport.stopped when the owner paused the run (execute's should_pause): not a failure, the
# rest of the run waits for a resume.
PAUSED = "paused"
# plan.skipped reason of a text held back because its request already parked on a fixed number in a plural
# form shown for other counts (held_reason); never sent again until its English, model or prompt changes.
HELD_SHARED = "plural_number_held"
# The cause of texts held because their answer dropped a plural form's own words (parking.HOLD_SINGULAR_KEPT).
HELD_SINGULAR = "plural_singular_held"
# The cause of texts held because their answer said a word twice or more (parking.HOLD_REPEAT).
HELD_REPEAT = "repeated_words_held"
# The `why` of a held row whose refusal has no hold code of its own: its second tries failed too (second_tries).
TRIES_USED = "tries_used"
# The cause of texts held for that reason.
HELD_TRIES = "second_tries_held"


class RunRefused(RuntimeError):
    """The run cannot be planned (no model chosen, a source that does not parse).

    *fixed*: language files already fixed before the refusal (duplicate texts; ``hub.write.duplicate_keys`` results).
    Fix (review): a refusal raised after those writes lost them, so a file was rewritten with no notice and no Undo;
    ``plan_run`` now hands them over here and the command reports them as it does for a run that went ahead.
    """

    fixed: list = []
    # The project's name, so the refusal's fixes name the project their Undo restores.
    project: str = ""


# The command that stores a model choice (hub.models.models_cli "choose"). Fix: the refusal
# below named "translate.py models select", which does not exist.
CHOOSE_MODEL_COMMAND = "translate.py models choose <model> --version <tag>"


@dataclass(frozen=True)
class WorkItem:
    """One string of a run: where it goes and the C7 request for it."""

    ref: adapter_base.ResourceRef
    key: str
    locale: str
    level: str
    request: eb.TranslateRequest
    est_prompt_tokens: int
    est_output_tokens: int
    # WS27 (task 9): the config resource the string belongs to, so the write step can find the
    # script-variety post-edit rows. Defaulted, so an item built without it still works (no post-edit).
    resource_name: str = ""
    # The text on disk when the run was planned (None: missing). A preview keeps it, so accepting the
    # preview later writes only where the text is still what the preview was made against (UI plan 4.8).
    previous: str | None = None
    # True for a text the project check counts as left (missing or broken); False for one that is done and is only
    # translated again (its English changed). The dry run counts them apart, so "to translate" is a part of "left".
    left: bool = True
    # Set when this item is a second try of a held text (hub.translate.second_tries); None for the normal request.
    # The request itself stays the normal one until it is sent (second_tries.prepared).
    second_try: second_tries.SecondTry | None = None


@dataclass
class RunPlan:
    """Every work item of a run, with what was left out and why."""

    project: ProjectRef
    items: list[WorkItem] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)
    models: dict[str, str] = field(default_factory=dict)   # locale -> model tag
    # Strings of locales with no model chosen, kept only when plan_run was told to count them
    # (the dry run): one request_list-shaped row each, model None. A real run never gets here.
    unassigned: list[dict] = field(default_factory=list)
    # Strings not sent again because the same request already parked on a plural form with a fixed
    # number (held_reason): {resource, key, locale, model, english, file, line, why}, one row each, in plan
    # order. `why` is the park's stable hold code (parking.HOLD_NUMBER_OUTSIDE); `line` is null when the
    # language file does not hold the key (a missing text) or the adapter cannot place it.
    held: list[dict] = field(default_factory=list)
    # The work item of each held row with the digest its park recorded (None when unknown), in the same
    # order. Not printed: release_held sends a held text after all once the loaded model proves different.
    held_work: list[tuple[WorkItem, str | None]] = field(default_factory=list)
    # The run's --limit (None: none). Held texts a run releases after all count against it (release_held).
    limit: int | None = None
    # The run's --per-language (None: none) and the texts each language has taken under it so far. Held texts
    # released later count against it too (release_held).
    per_language: int | None = None
    taken: dict[str, int] = field(default_factory=dict)
    # The trusted translations shown as nearby texts (hub.translate.nearby.Pool); None when the project turned
    # them off. execute adds each translation the run writes, so later requests of the run can show it.
    nearby: nearby_texts.Pool | None = None
    # Language files left out because they cannot be read (audit_levels.Unreadable), in plan order. Fix (owner bug
    # report, contacts): one damaged Arabic file stopped the run of every language; now only that language is left
    # out, and the run and its count name it with its error (hub.cli.run), so nothing is hidden.
    unreadable: list = field(default_factory=list)
    # Language files the run fixed before translating (duplicate texts; hub.write.duplicate_keys.settle results).
    fixed: list = field(default_factory=list)
    # True when this plan's run fixes duplicate-text files itself (a writing run): a duplicate still listed in
    # *unreadable* then is one whose fix failed, so it is skipped; else (a count) the real run fixes it.
    fixes_duplicates: bool = False
    # The project's holding database a writing run opened before any model step (None: not opened yet), and the
    # run id its recovered texts were written under, so one Undo covers them and the run.
    holding: object = None
    run_id: str | None = None
    # (language, its model) -> the other models the settings name for it (engine.settings.other_models), for the
    # second tries; None: a run without them asks no other model.
    other_models: Callable[[str, str], list[str]] | None = None

    def no_model_locales(self) -> list[str]:
        """Locales that have strings to translate but no model chosen (sorted)."""
        return sorted({row["locale"] for row in self.unassigned})

    def estimate(self) -> dict:
        """Counts and token totals per locale (estimates; seconds per string are not measured yet)."""
        per: dict[str, dict] = {}
        for item in self.items:
            slot = per.setdefault(item.locale, {"strings": 0, "prompt_tokens": 0, "output_tokens": 0,
                                                "model": self.models.get(item.locale)})
            slot["strings"] += 1
            slot["prompt_tokens"] += item.est_prompt_tokens
            slot["output_tokens"] += item.est_output_tokens
        return {"strings": len(self.items), "locales": dict(sorted(per.items())), "skipped": dict(self.skipped)}

    def would_create(self) -> list[dict]:
        """Locale files the run would create: ``{path, locale}`` of each planned file not on disk yet.

        Read only, so the dry run can list them. A file is created only when
        its first translation passes every check, so a run that parks every
        string of a language creates nothing for it.
        """
        seen: dict[str, str] = {}
        for item in self.items:
            # One row per file, however many strings go into it.
            if item.ref.path not in seen and not (Path(self.project.root) / item.ref.path).exists():
                seen[item.ref.path] = item.locale
        return [{"path": path, "locale": locale} for path, locale in sorted(seen.items())]

    def request_list(self) -> list[dict]:
        """One line per request for the dry run (no prompt text, so nothing private is printed twice)."""
        out = []
        for item in self.items:
            req = item.request
            out.append({"resource": item.ref.path, "key": item.key, "locale": item.locale, "level": item.level,
                        "left": item.left, "model": req.model, "adapter": req.adapter, "mode": req.mode,
                        "kind_modes": dict(sorted(req.kind_modes.items())), "structured": req.structured,
                        "num_ctx": req.options["num_ctx"], "est_prompt_tokens": item.est_prompt_tokens,
                        # Additive, only on a text held back before that is tried once more in another way.
                        **({"second_try": item.second_try.id} if item.second_try else {})})
        return out


@dataclass
class RunReport:
    """What ``execute`` did, per string, and how it ended."""

    run_id: str
    outcomes: list[tuple[WorkItem, str, str | None]] = field(default_factory=list)
    stopped: str | None = None
    restored: tuple[str, ...] = ()

    def counts(self) -> dict[str, int]:
        """Outcome -> number of strings."""
        out: dict[str, int] = {}
        for _item, outcome, _detail in self.outcomes:
            out[outcome] = out.get(outcome, 0) + 1
        return dict(sorted(out.items()))


def _refs(project: ProjectRef) -> dict[tuple[str, str], adapter_base.ResourceRef]:
    """Locale refs by (path, locale), from config only (same rule as the audit's)."""
    out = {}
    for resource in project.config.resources:
        for ref in adapters.get(resource.adapter).discover(project.root, resource.cfg):
            # Only locale files take a translation.
            if not ref.is_source:
                out[(ref.path, ref.locale)] = ref
    return out


def _english_entries(project: ProjectRef) -> dict[tuple[str, str], adapter_base.Entry]:
    """English entries (with their description metadata) by (resource name, key)."""
    out = {}
    for resource in project.config.resources:
        adapter = adapters.get(resource.adapter)
        for source in (r for r in adapter.discover(project.root, resource.cfg) if r.is_source):
            for entry in adapter.read(project.root, source, source):
                out[(resource.name, entry.key)] = entry
    return out


def merged_glossary(shared: Sequence[Mapping], project: Sequence[Mapping]) -> list[dict]:
    """The shared glossary (C15 ``shared.glossary``) with the project's block over it (plan 4.2).

    A project entry for a term the shared glossary also has wins per
    locale: its translations replace the shared ones for those locales, and
    the shared ones stay for the others.
    """
    out: dict[str, dict] = {}
    for item in list(shared or []) + list(project or []):
        term = item.get("term") if isinstance(item, Mapping) else None
        if not term:
            continue
        slot = out.setdefault(term, {"term": term, "translations": {}})
        slot["translations"].update(dict(item.get("translations") or {}))
    return list(out.values())


def project_settings(hub_root, name: str) -> dict:
    """One project's C15 settings (glossary, cloud opt-in); empty when unknown or the file is damaged."""
    from hub import settings as hub_settings  # noqa: PLC0415 - the settings view, loaded on use
    try:
        view = hub_settings.view(hub_root)
    except hub_settings.SettingsError:
        return {}
    return next((dict(p.get("settings") or {}) for p in view.get("projects") or [] if p.get("name") == name), {})


def glossary_for(english: str, locale: str, glossary: Sequence[Mapping]) -> str:
    """Approved terms present in *english* with their *locale* translation (plan 4.2: only those)."""
    found = {}
    for item in glossary:
        term = item.get("term")
        text = (item.get("translations") or {}).get(locale)
        # Only terms in this string and with a translation for this locale go in.
        if term and text and term in english:
            found[term] = text
    return builder.glossary_line(english, found)


def plan_run(project: ProjectRef, **kwargs) -> RunPlan:
    """The run's work items; see ``_plan_run``. A refusal carries the files fixed before it (``RunRefused.fixed``)."""
    fixed: list = []
    try:
        return _plan_run(project, fixed_out=fixed, **kwargs)
    except RunRefused as exc:
        # The fixes are written already: the caller must still say them and offer their Undo.
        exc.fixed = list(fixed)
        exc.project = project.name
        raise


def _plan_run(project: ProjectRef, *, locales: Iterable[str], settings: EngineSettings,
             model_for: Callable[[str], str | None], levels: Iterable[str] = DEFAULT_LEVELS,
             keys: Sequence[str] = (), glossary: Sequence[Mapping] = (),
             skip_locales: Iterable[str | tuple[str, str]] = (),
             limit: int | None = None, rows: Iterable | None = None, count_unassigned: bool = False,
             per_language: int | None = None,
             resources: Sequence[str] = (), hub: Path | None = None, nearby: bool = False,
             duplicates=None, fixed_out: list | None = None, hold: bool = True) -> RunPlan:
    """The run's work items (see the module doc). Raises ``RunRefused`` with the reason.

    *nearby* sends each string with a few trusted translations of its screen
    as reference only (``hub.translate.nearby``), and an ICU branch or
    sentence part with its whole message. The callers pass the project's
    ``nearby_texts`` setting (``nearby.enabled``, default on); off here, so a
    caller that does not ask builds the requests exactly as before. With
    *rows* (Redo), only those rows can be neighbors: no second read of the
    whole project is made for them.

    *hub* is the tool's settings folder the run uses (None: the default). Fix (review): the level rows read
    "It's Fine" acceptances from the default folder only, so a run under ``--settings-dir`` judged texts
    against another folder's acceptances.

    *hold* False plans a held text like any other (``translate.py try``, which asks what the model does now
    and writes nothing).

    *per_language* caps each language on its own (``run --per-language``): *limit* is one cap over the whole plan,
    which the first language would take.

    *count_unassigned* is for the dry run only: a string whose locale has no model is
    counted in ``plan.unassigned`` instead of refusing, so a screen can show what waits
    and ask for a model, rather than failing to count anything.

    *resources* narrows the run to those language files (path or resource
    name). With *keys* it names exactly one text, so Translate Again on the
    Problems tab never also sends a text with the same ID in another file.

    *duplicates* (``hub.write.duplicate_keys.Policy``) is what the run may do
    about a language file that lists a text twice (owner decision: fixed,
    never skipped): a real run fixes it before planning and the language is
    translated with the rest (``plan.fixed``); without changes allowed it is
    skipped with Allow Changes. None: such a file is skipped like any
    unreadable one, as before.
    """
    wanted_locales = set(locales)
    wanted_levels = set(levels)
    skip = set(skip_locales)
    plan = RunPlan(project, limit=limit, per_language=per_language)
    entries = _english_entries(project)
    refs = _refs(project)
    known_bad = KnownBadStore.for_project(project.root)
    project_modes = (project.config.extra or {}).get("placeholder_modes")
    model_plans: dict[str, ModelPlan] = {}
    flt = audit_levels.Filter(keys=tuple(keys), resources=frozenset(resources))
    if rows is not None:
        # Redo hands its own rows over: nothing is read here, so nothing can be unreadable.
        all_rows = list(rows)
    else:
        unreadable: list[audit_levels.Unreadable] = []
        all_rows = audit_levels.collect(project.root, project.config, hub=hub, unreadable=unreadable)
        if duplicates is not None:
            plan.fixes_duplicates = bool(duplicates.allowed and duplicates.write)
            from hub.write import duplicate_keys  # noqa: PLC0415 - the write layer, loaded only when asked
            # Only files this run would translate are fixed: its languages, its files (--resource), and not a language or
            # file the run leaves to another step (skip_locales). Fix (review): a run narrowed to one file or a skipped
            # language rewrote other files of the project.
            def ours(u) -> bool:
                return (u.locale in wanted_locales and u.locale not in skip and (u.resource, u.locale) not in skip
                        and (not flt.resources or u.path in flt.resources or u.resource in flt.resources))
            mine = [u for u in unreadable if ours(u)]
            others = [u for u in unreadable if not ours(u)]
            plan.fixed = duplicate_keys.settle(project, mine, duplicates)
            # Kept outside the plan too, so a refusal raised later still reports them (plan_run).
            if fixed_out is not None:
                fixed_out.extend(plan.fixed)
            # A fixed file reads again: the project is read once more, so that language is planned with the rest.
            if plan.fixed:
                unreadable = []
                all_rows = audit_levels.collect(project.root, project.config, hub=hub, unreadable=unreadable)
                # A file still unreadable keeps the cause settle gave it (a locked duplicate stays locked).
                settled = {u.path: u for u in mine + others}
                unreadable = [settled.get(u.path, u) for u in unreadable]
            else:
                unreadable = mine + others
        # Only the languages and files this run asked for: a skipped file the run would not touch is not its news.
        plan.unreadable = [u for u in unreadable if u.locale in wanted_locales
                           and (not flt.resources or u.path in flt.resources or u.resource in flt.resources)]
    parks = newest_parks(project.root)
    # Built from the rows already read, so the nearby texts cost no extra read of the project.
    pool = _nearby_pool(project, all_rows, entries, known_bad, parks) if nearby else None
    plan.nearby = pool
    # Key lines per language file, read only for files with a held text (one parse each).
    lines: dict[str, dict[str, int]] = {}
    for row in audit_levels.select(all_rows, flt):
        if row.locale not in wanted_locales:
            continue
        # Redo names its own rows and levels; every other run takes a broken text whatever level it has on record.
        if rows is None:
            row = replace(row, level=audit_levels.work_level(row.level, row.findings))
        reason = skip_reason(row, wanted_levels, skip, project.config)
        if reason:
            plan.skipped[reason] = plan.skipped.get(reason, 0) + 1
            continue
        # Asked before the limit, so a text that will not be sent never takes a place under it.
        model = plan.models.get(row.locale) or model_for(row.locale)
        park = parks.get((row.resource, row.key, row.locale))
        # Fix (review): a run for named keys is the owner asking for exactly those texts again, so the
        # hold does not apply there; it is the way to try a held text once more on purpose.
        # The plan contacts nothing, so the model's digest is unknown here: the hold is judged by tag
        # (held_reason degrades that way); release_held checks the digest once a run has loaded the model.
        action = (next_action(park, row.english, model, has_brand=brand_probe(project.config, row.english))
                  if hold and model and not keys else second_tries.MAIN)
        if action == second_tries.HELD:
            plan.skipped[HELD_SHARED] = plan.skipped.get(HELD_SHARED, 0) + 1
            mplan = model_plans.setdefault(model, settings.plan_for(model, project_modes))
            work = _item(project, row, refs, entries, known_bad, settings, mplan, model, glossary, pool)
            plan.held.append({"resource": row.resource, "key": row.key, "locale": row.locale, "model": model,
                              "english": row.english, "file": work.ref.path,
                              "line": _line_of(project, row.resource_name, work.ref, row.key, lines),
                              "why": hold_in(park or {}) or TRIES_USED,
                              # Feature (owner-approved): the rejected answer with the fixed number taken out,
                              # the start of Write by Hand on Problems; null without a stored answer.
                              "draft": _held_draft(park or {}, row.locale, work.request.parsed.profile)})
            # Marked for the other-model try, which a run makes only once it knows one is installed.
            work = replace(work, second_try=second_tries.SecondTry(second_tries.OTHER_MODEL, park or {}))
            plan.held_work.append((work, (park or {}).get("model_digest") or None))
            continue
        if limit is not None and len(plan.items) + len(plan.unassigned) >= limit:
            plan.skipped["limit"] = plan.skipped.get("limit", 0) + 1
            continue
        if per_language is not None and plan.taken.get(row.locale, 0) >= per_language:
            plan.skipped["limit"] = plan.skipped.get("limit", 0) + 1
            continue
        plan.taken[row.locale] = plan.taken.get(row.locale, 0) + 1
        # D7 is configuration: with no model chosen, the run refuses instead of guessing one.
        if not model:
            # The dry run counts the string instead (same fields as request_list, model None).
            if count_unassigned:
                plan.unassigned.append({"resource": row.resource, "key": row.key, "locale": row.locale,
                                        "level": row.level, "left": is_left(row), "model": None})
                continue
            raise RunRefused(f"no model chosen for {row.locale}; choose one with '{CHOOSE_MODEL_COMMAND}' "
                             "or the engine.model setting")
        plan.models[row.locale] = model
        mplan = model_plans.setdefault(model, settings.plan_for(model, project_modes))
        item = _item(project, row, refs, entries, known_bad, settings, mplan, model, glossary, pool)
        # A held text with its first second try left is part of the plan like any other, so every count, the
        # limit and the progress total take it; the run sends it after the model's main pass.
        if action == second_tries.CONTEXT:
            item = replace(item, second_try=second_tries.SecondTry(second_tries.CONTEXT, park or {}))
        plan.items.append(item)
    return plan


def _line_of(project: ProjectRef, resource_name: str, ref: adapter_base.ResourceRef, key: str,
             cache: dict[str, dict[str, int]]) -> int | None:
    """The 1-based line of *key* in *ref*'s language file, or None when the file lacks it or cannot be placed.

    Read with the adapter's own parser (``key_lines``, as project-check.v1
    places its rows), once per file. A missing text has no line; a file that
    does not exist yet or does not parse has none either. Never a failure:
    the line only helps a person find the place.
    """
    if ref.path not in cache:
        resource = next((r for r in project.config.resources if r.name == resource_name), None)
        try:
            # An adapter without key_lines, or a file it cannot read, gives no lines rather than stopping the plan.
            cache[ref.path] = dict(adapters.get(resource.adapter).ADAPTER.key_lines(project.root, ref)) if resource else {}
        except (adapter_base.AdapterError, OSError, AttributeError, KeyError):
            cache[ref.path] = {}
    return cache[ref.path].get(key)


def _held_draft(park: Mapping, locale: str, profile: str) -> str | None:
    """The start of Write by Hand for a held text, by its hold code; None for the plain Edit.

    The number-outside case offers the answer without its fixed number. A
    text held because its answer dropped a plural form's own words
    (``HOLD_SINGULAR_KEPT``) offers that answer as it is: in a language
    whose words for 1 rightly match "other" a person saves it, else edits
    the one form. A text held for repeated words offers the answer with each
    said once (the park's ``suggestion``), or the answer itself when no clean
    one exists.
    """
    answer = park.get("answer")
    if hold_in(park) == HOLD_REPEAT:
        return park.get("suggestion") or answer or None
    # The guard's case: the refused answer passed every check, so it is a fair start for a person.
    if hold_in(park) == HOLD_SINGULAR_KEPT:
        return answer or None
    return without_fixed_number(answer, locale, profile)


def _singular_refused(project: ProjectRef, item: WorkItem, value: str) -> bool:
    """True when the write path would refuse *value* for dropping a plural form's own words (preview runs)."""
    try:
        return bool(singular_refusal(project, item.ref, item.key, item.locale, value))
    except RefusedWrite:
        # A file or key the write path cannot read: blocking_findings already said so, or the write will.
        return False


def brand_probe(config, english: str) -> Callable[[], bool]:
    """A lazy test: does *english* hold a term of the project's effective brand list (or its own dnt terms).

    A plain substring test, wider than the parser's whole-word match, so a doubtful text counts as holding a brand
    and is sent again (the safe side). Lazy because only a park of an older prompt version needs the answer.
    """
    def probe() -> bool:
        terms = (*brand_list.effective(brand_list.SCOPE_PARSER, project=config.name), *config.dnt_terms)
        return any(term and term in english for term in terms)
    return probe


def held_reason(park: Mapping | None, english: str, model: str, digest: str | None = None, *,
                has_brand: Callable[[], bool] | None = None) -> bool:
    """True when *park* says the same request already parked on ``icu.exact_form_shared`` alone.

    Fix (owner-approved hardening): a model that writes a fixed number into
    a plural form Flutter shows for other counts too ("(1 файл)") failed the
    whole-string check, parked, and the same request went out again on every
    run. The ladder already retries that branch once with the defect named
    (``ladder._redo_shared``), and the request uses a fixed seed, so asking
    again with the same English, model and prompt version gives the same
    answer. Such a text is held (``HELD_SHARED``) and listed with what to do
    (``engine.run.held_line``). A new English, model or prompt version asks
    again; so does any other park reason, as before, and a run for named
    keys (``plan_run``), which is how the owner asks for it once more.

    Fix (owner-approved hardening): the case was recognized by the end of the
    finding's English sentence, so rewording it would have sent every held
    text again. The park's stable ``hold`` code decides now
    (``parking.hold_in``, which still reads records from before the code).

    *digest* is the model's digest when the caller knows it. Fix (owner-approved
    hardening): only the tag was compared, so a model updated under the same
    tag never got a held text again. When both the park and the caller know a
    digest and they differ, the model is a different one and the text is sent.
    When either is unknown (an older park, a plan that contacts nothing) the
    tag alone decides, as before: holding is the safe side, since a person
    can always ask for the text again by its key.

    *has_brand* answers whether the English holds a masked brand term (called only when it matters). Fix: the bump
    to prompt version 13 changed only the prompts of texts with a brand term, but the version equality released
    EVERY parked text of every language (model calls on the next run for nothing). A park made under a version of
    ``PLAIN_TEXT_SAME_AS`` now stays held while the English holds no brand term; with no *has_brand* the answer is
    unknown and the equality applies as before (the safe side: ask again).
    """
    # No park, or a park about an older English, model or prompt: the request differs now.
    if not park or park.get("source_hash") != value_hash(english) or park.get("model") != model:
        return False
    # A profiled model's park carries "13+profile.rev"; only the global version decides what is the same prompt, so
    # the profile stamp (added without a PROMPT_VERSION bump) never releases a held text for a resend.
    version = model_profiles.base_of(park.get("prompt_version"))
    # Same prompt for this text: the current version, or an older one whose prompt is unchanged for a brand-free text.
    same_prompt = version == PROMPT_VERSION or (
        version in PLAIN_TEXT_SAME_AS and has_brand is not None and not has_brand())
    # Hold codes belong to a park on findings; a park of any other reason is held only by its used second tries.
    if not same_prompt or (park.get("reason") != eb.REASON_FINDINGS and not tries_of(park)):
        return False
    # The same tag now names another build of the model: a new request in all but name.
    if digest and park.get("model_digest") and park.get("model_digest") != digest:
        return False
    # Only the hold codes: the number-outside case, the one the ladder retries once with the defect named, and an
    # answer the write path refused for dropping a plural form's own words (HOLD_SINGULAR_KEPT, review fix: it was
    # refused and sent again on every run).
    # Also a text whose second tries were made and failed, whatever its first answer failed on: asking the same
    # again would only start the same tries over on every run.
    return hold_in(park) in HOLD_CODES or bool(tries_of(park))


def next_action(park: Mapping | None, english: str, model: str, *,
                has_brand: Callable[[], bool] | None = None) -> str:
    """What a run does with a text: ``second_tries.MAIN``, ``CONTEXT`` or ``HELD``.

    The one rule of the plan, the count of missing texts and the project check's split
    (``health.next_step.Router``), so "to translate" is the same number everywhere.

    Only the same-model try is counted here: planning contacts nothing, so it cannot know whether another model
    is installed. A text with only that try left therefore counts as held; a run that finds such a model still
    tries it (``hub.cli.run``), and the text leaves the count once its answer is written.
    """
    if not held_reason(park, english, model, has_brand=has_brand):
        return second_tries.MAIN
    return second_tries.HELD if second_tries.context_used(park) else second_tries.CONTEXT


def release_held(plan: RunPlan, asked: str, loaded: str, digest: str | None, room: int | None = None) -> list[WorkItem]:
    """The held texts of model *asked* to send after all, now that a run has loaded *loaded*; removed from the hold.

    Called by a real run right after a model loaded, with the digest the
    backend reports for it (``model_digest``, from the same local model list
    the load read). A text is released when the model that loaded is not the
    one its park recorded: another tag (a step-down to a smaller model) or
    the same tag with another digest (the model was updated). An unknown
    digest on either side releases nothing (``held_reason``). Released texts
    leave ``plan.held`` and ``plan.held_work`` and the ``plural_number_held``
    count, so what the run reports as held at its end is only what stayed held.

    *room* caps how many are released (None: no cap). Fix (review): released
    texts came on top of the planned ones, so a run asked for ``--limit N``
    could send more than N; the caller passes what is left of the limit, and
    the rest stay held for a later run.

    ``plan.per_language`` caps each language the same way. Fix (review): a preview of "the first N texts of
    each language" sent the released held texts on top of the N.
    """
    released: list[WorkItem] = []
    kept_rows: list[dict] = []
    kept_work: list[tuple[WorkItem, str | None]] = []
    for row, (work, park_digest) in zip(plan.held, plan.held_work):
        # Another model's text, or one whose model is still the same as far as is known: stays held.
        other = work.request.model == asked and (loaded != asked or bool(digest and park_digest and digest != park_digest))
        # A language that already has its --per-language texts takes no more.
        full = plan.per_language is not None and plan.taken.get(work.locale, 0) >= plan.per_language
        # Past the limit's room the text stays held, as any text the limit leaves out waits for a later run.
        if other and not full and (room is None or len(released) < room):
            # Sent as the normal request: this model has not answered it yet.
            released.append(replace(work, second_try=None) if work.second_try else work)
            plan.taken[work.locale] = plan.taken.get(work.locale, 0) + 1
        else:
            kept_rows.append(row)
            kept_work.append((work, park_digest))
    plan.held, plan.held_work = kept_rows, kept_work
    # The skip count follows the list, and goes when nothing stays held.
    if plan.held:
        plan.skipped[HELD_SHARED] = len(plan.held)
    else:
        plan.skipped.pop(HELD_SHARED, None)
    return released


def count_missing(project: ProjectRef, *, locales: Iterable[str],
                  skip_locales: Iterable[str | tuple[str, str]] = (),
                  model_for: Callable[[str], str | None] | None = None) -> dict[str, int]:
    """Texts per language a run at level ``missing`` takes: ``plan_run``'s rule, without building requests.

    With *model_for*, a held text (``held_reason``) is left out as the run
    leaves it out. Fix (review): the Translate buttons showed held texts in
    their count, so a run that sent nothing left the count as it was forever.
    """
    wanted, skip = set(locales), set(skip_locales)
    out: dict[str, int] = {}
    parks = newest_parks(project.root) if model_for is not None else {}
    # The model per language, asked once each. Fix (review): it was asked for every text, and the model
    # choice can read the models table from disk each time.
    models: dict[str, str] = {}
    # Present values are not validated: no validation result can make a text "missing".
    for row in audit_levels.collect(project.root, project.config, check=False):
        if row.locale not in wanted or skip_reason(row, {"missing"}, skip, project.config) is not None:
            continue
        park = parks.get((row.resource, row.key, row.locale))
        # Held texts are not sent by the run, so they are not counted for it either; only a parked text can be held.
        if park is not None and model_for is not None:
            if row.locale not in models:
                models[row.locale] = model_for(row.locale) or ""
            if models[row.locale] and next_action(park, row.english, models[row.locale],
                                                  has_brand=brand_probe(project.config, row.english)) == second_tries.HELD:
                continue
        out[row.locale] = out.get(row.locale, 0) + 1
    return out


def is_left(row) -> bool:
    """True when the project check counts *row* as left: no translation, or one that fails a must-pass check."""
    return row.value is None or row.level == "missing" or bool(row.findings)


def skip_reason(row, wanted_levels: set[str], skip_locales: set[str], config) -> str | None:
    """Why a row is not translated in this run, or None.

    *skip_locales* holds plain tags (WS24 English rule tags, every resource)
    and ``(resource name, tag)`` pairs (WS27 base-covered tags, one resource:
    a resource that lists ``pt-PT`` without ``pt`` keeps translating it).
    """
    # C12: blocked strings never enter a run, whatever was asked.
    if row.level == BLOCKED:
        return "blocked"
    if row.locale in skip_locales:
        return "rule_locale"
    # WS27: made from the base by ``variants``; a run here would refill what it pruned.
    if (row.resource_name, row.locale) in skip_locales:
        return "base_covered"
    if row.level not in wanted_levels:
        return f"level:{row.level}"
    # Fix: a text the settings keep in English was translated anyway when it had no value, although
    # the project check never counts it as missing. Absent on purpose stays absent.
    # Fix (error type A18): a kept-in-English text that has a value (a stray translation) was still
    # queued when its level was asked for (outdated, failed); the setting says it stays English, so
    # it is never sent. The project check's settings note points at the stray value instead.
    if config.english_only_ok(row.resource_name, row.key, row.locale):
        return "english_only"
    # A bare grammar fragment (article key "an", date joiner "at") is never sent: alone it is not a sentence, so
    # the model echoes or invents text. Japanese, Chinese and Korean take an empty value as done (the check
    # accepts it); every other language keeps the row on Problems, where Edit writes it by hand.
    if is_grammar_fragment(row.key, row.english):
        return "grammar_fragment"
    return None


def _nearby_pool(project: ProjectRef, rows: Sequence, entries, known_bad: KnownBadStore,
                 parks: Mapping) -> nearby_texts.Pool:
    """The trusted translations a run may show as nearby texts (``hub.translate.nearby.from_rows``).

    A value the checks warn about (any finding, a warning included) is
    doubtful and never shown. That check runs only for the few neighbors
    actually chosen, with the same context a run validates with.
    """
    profiles = {r.name: r.profile for r in project.config.resources}

    def doubtful(resource_name: str, locale: str, key: str, value: str) -> bool:
        """True when the checks report anything for this value."""
        entry = entries.get((resource_name, key))
        # The same profile rule as _item, so the check reads the value as a run would.
        profile = profiles.get(resource_name) or (entry.profile if entry else "generic")
        english = entry.english if entry else ""
        ctx = ValidateContext(locale=locale, profile=profile, dnt_terms=project.config.dnt_terms,
                              project=project.config.name)
        return bool(validate(english, value, ctx))

    return nearby_texts.from_rows(rows, known_bad=known_bad.values_for, parked=parks.keys(), doubtful=doubtful)


def echo_identical_ok(config, resource_name: str, key: str, locale: str, english: str, existing: str | None) -> bool:
    """May this request's answer equal the English (``TranslateRequest.identical_ok``)?

    Yes for a listed ``identical_allowed`` key, and for an echoed capital or landmark name in a Latin-script
    language (a class rule). The class rule never replaces a translation the file already has: an upgrade
    pass that got the English name back must keep the better text, so there the echo is refused as an English
    copy and the old value stays. A listed key is the owner's decision and always holds.
    """
    ok = config.identical_ok(resource_name, key, locale, english)
    if (ok and existing and existing.strip() != english.strip()
            and not config.identical_listed(resource_name, key, locale, english)):
        return False
    return ok


def _item(project: ProjectRef, row, refs, entries, known_bad, settings: EngineSettings, mplan: ModelPlan,
          model: str, glossary, pool: nearby_texts.Pool | None = None) -> WorkItem:
    """One work item: its ref, context, validate context and C7 request.

    *pool* gives the nearby texts the request carries as reference only
    (None: the string goes alone and no whole message is shown).
    """
    ref = refs[(row.resource, row.locale)]
    entry = entries.get((row.resource_name, row.key))
    resource = next(r for r in project.config.resources if r.name == row.resource_name)
    profile = resource.profile or (entry.profile if entry else "generic")
    try:
        parsed = parse(row.english, profile, project.config.dnt_terms, project=project.config.name)
    except SpanParseError as exc:
        raise RunRefused(f"{row.resource} {row.key}: the English does not parse ({exc})") from exc
    context = {# Where it appears, and what its placeholders hold, from the English entry's own metadata.
               **element_notes.meta_context(entry.meta if entry else {}),
               # Register and language name are per string and locale: the project may scope them.
               "register": project.config.register_for(row.resource_name, row.key, row.locale) or "",
               # WS27: a bare tag of an active language is asked for its base variety by name.
               "language": varieties.prompt_name(project.config, row.locale) or "",
               "glossary": glossary_for(row.english, row.locale, glossary),
               # The project's own description and audience (``context``); empty ones are dropped below, so a
               # project without them keeps the generic "for a software product" wording.
               "about": project.config.app_description,
               "audience": project.config.app_audience}
    sid = StringId(row.resource, row.key, row.locale)
    vctx = ValidateContext(locale=row.locale, profile=profile, dnt_terms=project.config.dnt_terms,
                           project=project.config.name,
                           parity_exception=project.config.parity_exception(row.resource_name, row.key, row.locale),
                           known_bad_values=known_bad.values_for(sid))
    options = {"num_ctx": settings.num_ctx, "temperature": settings.temperature, "seed": settings.seed}
    identical_ok = echo_identical_ok(project.config, row.resource_name, row.key, row.locale, row.english, row.value)
    # An identical answer the ladder already accepted for this exact English (two separate asks) is accepted at
    # once on a later run, so the string is not asked twice again.
    if not identical_ok and EchoStore.for_project(project.root).accepted(sid, row.english):
        identical_ok = True
    # The nearby texts known when the run is planned; execute adds the ones the run writes before it sends.
    nearby = pool.references(row.resource_name, row.key, row.locale) if pool is not None else ()
    req = ladder.request_for(row.english, parsed, row.locale, model=model, plan=mplan, options=options,
                             context={k: v for k, v in context.items() if v}, validate_ctx=vctx,
                             identical_ok=identical_ok,
                             # Only where the file has no real translation: an upgrade pass must never swap a
                             # better existing text for the English the model echoed twice.
                             echo_twice=not (row.value or "").strip() or row.value.strip() == row.english.strip(),
                             references=nearby, show_whole=pool is not None)
    est_out = 4 * builder.estimate_tokens(row.english) + 64
    est_prompt = builder.estimate_tokens(row.english) * 3 + 150
    # Placeholder notes lengthen the prompt, so the dry run's token estimate counts them. (num_ctx itself is
    # sized from the built messages, ladder._options.)
    for key in (element_notes.META_KEY, element_notes.COMMENT_KEY):
        if req.context.get(key):
            est_prompt += builder.estimate_tokens(req.context[key])
    # The project's description and audience lines (builder.PRODUCT_KEYS) are read by the model too.
    for key in builder.PRODUCT_KEYS:
        if req.context.get(key):
            est_prompt += builder.estimate_tokens(req.context[key]) + 4
    # The reference block's own size, so the preview's token count includes what the model will read.
    if nearby:
        est_prompt += 40 + sum(builder.estimate_tokens(en) + builder.estimate_tokens(tr) for en, tr in nearby)
    return WorkItem(ref, row.key, row.locale, row.level, req, est_prompt, est_out, row.resource_name, row.value,
                    left=is_left(row))


def engine_provenance(model: str, model_digest: str | None, prompt_version: str = PROMPT_VERSION) -> Provenance:
    """C6 provenance of an engine value (tier local_model, actor engine)."""
    return Provenance(tier="local_model", engine=ENGINE_NAME, model=model, model_digest=model_digest or None,
                      prompt_version=prompt_version, validator_version=VALIDATOR_VERSION, actor="engine")


# The engine name of a value code wrote without asking a model (an acronym, a code, a measurement).
PASSTHROUGH_ENGINE = "passthrough"


def passthrough_provenance() -> Provenance:
    """C6 provenance of a value code kept as written: tier ``rule`` (fixed rules, no model), actor engine.

    A string whose every unit needs no model (``Unit.needs_model`` False: "UAE", "A2", "111 m") is answered
    by code with zero attempts. Stamping it ``local_model`` would claim a model translated it; the rule tier
    says what happened and ranks it where a rule value belongs (a reviewer may replace it).
    """
    return Provenance(tier="rule", engine=PASSTHROUGH_ENGINE, model=None, model_digest=None, prompt_version=None,
                      validator_version=VALIDATOR_VERSION, actor="engine")


def provenance_of(result, model: str, model_digest: str | None, prompt_version: str = PROMPT_VERSION) -> Provenance:
    """The provenance of one engine *result*'s value: code passthrough when no model call was made, else the model's.

    A translation-memory hit also has zero attempts but names the model that first made the value
    (``tm_model`` in the result meta), so it keeps the model's provenance.
    """
    if result.status == eb.OK and result.attempts == 0 and not result.meta.get("tm_model"):
        return passthrough_provenance()
    return engine_provenance(model, model_digest, prompt_version)


def chunk(items: Sequence[WorkItem], start: int, size: int) -> list[WorkItem]:
    """Consecutive items from *start* with the first one's locale and model, at most *size*."""
    first = items[start]
    out = [first]
    for item in items[start + 1:]:
        if len(out) >= size or item.locale != first.locale or item.request.model != first.request.model:
            break
        out.append(item)
    return out


def _with_nearby(plan: RunPlan, group: list[WorkItem]) -> list[WorkItem]:
    """*group* with each request's nearby texts read again from the pool, just before it is sent.

    So a translation the run wrote earlier can already show as a neighbor
    (owner: "include translations written earlier in the current run where
    cheap"). The next request is sent while the last answer is still being
    saved, so the text just before is not yet in; anything older is.
    Unchanged items are returned as they are.
    """
    pool = plan.nearby
    # Nearby texts off for this project: the requests go exactly as planned.
    if pool is None:
        return group
    out = []
    for item in group:
        refs = pool.references(item.resource_name, item.key, item.locale, wide=item.request.prior is not None)
        # Only a changed list makes a new request; most items keep their planned one.
        out.append(item if refs == item.request.references
                   else dataclasses.replace(item, request=dataclasses.replace(item.request, references=refs)))
    return out


class _Request:
    """One engine request (a string or a batch) running on its own thread.

    Only the engine runs there; nothing is written from this thread. The
    thread is a daemon, so an interrupted run never hangs on exit for an
    answer nobody will use.
    """

    def __init__(self, engine: eb.Engine, group: list[WorkItem]) -> None:
        """Send *group* now."""
        self.group = group
        self._engine = engine
        self._results: list[eb.TranslateResult] = []
        self._error: BaseException | None = None
        self._done = threading.Event()
        threading.Thread(target=self._send, name="hub-model-request", daemon=True).start()

    def _send(self) -> None:
        """The thread's body: ask the engine and keep the answer or the failure."""
        try:
            # A group above one is only built when the engine has translate_many (execute).
            if len(self.group) > 1:
                self._results = self._engine.translate_many([i.request for i in self.group])
            else:
                self._results = [self._engine.translate(self.group[0].request)]
        except BaseException as exc:  # noqa: BLE001 - raised again by results() on the calling thread
            self._error = exc
        finally:
            self._done.set()

    def wait(self) -> None:
        """Block until the engine has returned."""
        # Waited in short steps: one untimed wait cannot be interrupted on Windows.
        while not self._done.wait(_WAIT_SECONDS):
            pass

    def results(self) -> list[eb.TranslateResult]:
        """The results in group order; the engine's own exception when it raised."""
        self.wait()
        if self._error is not None:
            raise self._error
        return self._results


def execute(plan: RunPlan, engine: eb.Engine, *, run_id: str,
            on_item: Callable[[WorkItem, str, str | None], None] | None = None,
            batch_size: int = 1, create_missing: bool = False,
            should_pause: Callable[[], bool] | None = None,
            pause_at_language: Callable[[], bool] | None = None,
            keep: list[dict] | None = None,
            holding: holding_store.HoldingStore | None = None, memory: bool = True) -> RunReport:
    """Translate, stage, audit and write (or park), in plan order; stops at the first transient failure.

    *holding* is the project's holding database (None: the one in the tool's
    default data folder). A real run cannot go without it: it is opened before
    the first request, so a damaged file refuses the run (``HoldingError``)
    before any model time is spent. A preview stores nothing there.

    *keep* makes the run a preview (UI plan 4.8, owner ruling: "Try on This
    Project's Texts" writes nothing to the project until the person accepts).
    Each answer is appended to *keep* as one row (``preview_row``) instead of
    being written or parked: no catalog file, level, provenance or park record
    changes. Passing answers are reported ``KEPT``, failed ones ``PARKED``.
    ``hub.translate.preview.accept`` writes the kept answers later, through
    ``commit_value`` with a backup, so Undo works as for any run.

    *memory* False sends every text to the model, the translation memory not asked (``translate.py try``:
    a remembered answer would say nothing about whether the model works).

    *create_missing* lets a passing value create its locale file when the
    file does not exist yet (``commit_value``); the ``run`` command sets it.

    *should_pause* is asked once per answered request, before the next one is
    sent. True ends the run cleanly: the answers already in are written, the
    rest are reported ``not_sent`` and ``report.stopped`` is ``PAUSED``. A later
    run with the same choices plans only what is still left, so nothing done
    is lost and nothing is sent twice.

    *pause_at_language* ("pause after this language") is asked only where the
    next text is of another language than the answered one, and pauses the
    same way there. The caller keeps each language's texts together
    (``cli.run.language_order``), so the language under way is finished whole.
    """
    # Imported on use: holding builds on this module.
    from . import holding as flow  # noqa: PLC0415

    report = RunReport(run_id)
    # WS12 wiring (tm_hub_wiring plan, step 2): exact translation-memory hits answer without the model,
    # and answers the memory marked bad are held back. Without the memory (or its service) this is the
    # engine itself, so a run behaves exactly as before.
    # The settings are read only when the memory is in use, so a PC without it pays nothing.
    if memory and tm_reuse.tm_sync.in_use():
        engine = tm_reuse.wrap(engine, plan.project.name,
                               project_settings(hub_paths.hub_root(), plan.project.name))
    parking = ParkingLot.for_project(plan.project.root)
    if keep is None and holding is None:
        holding = holding_store.HoldingStore.open(hub_paths.hub_root(), plan.project.name)
    # Without translate_many every group is one string.
    size = batch_size if getattr(engine, "translate_many", None) is not None else 1
    index = 0
    pending = _Request(engine, _with_nearby(plan, chunk(plan.items, 0, size))) if plan.items else None
    try:
        while pending is not None:
            # Taken before the wait: a request that raised has nothing left running.
            current, pending = pending, None
            group, results = current.group, current.results()
            after = index + len(group)
            # Asked after the answer arrived and before the next request goes out, so a pause never
            # throws away an answer the model already gave and never leaves a request running.
            pausing = should_pause is not None and after < len(plan.items) and should_pause()
            # A language ends here (the next text is another language's): a pause after it stops now.
            # Fix: the condition had lost its line break and ran past the line limit on one line.
            if (not pausing and pause_at_language is not None and after < len(plan.items)
                    and plan.items[after].locale != group[-1].locale):
                pausing = pause_at_language()
            # Fix: the model sat idle while each answer was checked and saved. The next request starts
            # now; never after a transient answer, because the run stops there and sends nothing more.
            # Never after a pause request either: nothing more is sent once the owner asked to pause.
            if after < len(plan.items) and not pausing and not any(r.status == eb.TRANSIENT for r in results):
                pending = _Request(engine, _with_nearby(plan, chunk(plan.items, after, size)))
            # Every answer of the request is stored before any is judged or written, so none is lost to a
            # failure on an earlier one. A transient one (and what follows it) was not answered.
            staged: list = []
            if keep is None:
                answered = []
                for item, result in zip(group, results):
                    if result.status == eb.TRANSIENT:
                        break
                    answered.append((item, result))
                staged = flow.stage(holding, plan.project, answered, run_id, create_missing=create_missing)
            for offset, (item, result) in enumerate(zip(group, results)):
                if result.status == eb.TRANSIENT:
                    # Plan 3.9: not an attempt; the rest of the run waits for a later resume.
                    report.stopped = result.reason or "transient"
                    for rest in plan.items[index + offset:]:
                        report.outcomes.append((rest, NOT_SENT, report.stopped))
                    report.restored = end_run(run_id).restored
                    return report
                # A preview keeps the answer for the person to see; a real run audits it, then writes or holds it.
                if keep is not None:
                    outcome, detail = _keep(plan.project, item, result, keep)
                else:
                    outcome, detail = _settle(plan.project, item, result, parking, run_id, create_missing,
                                              pool=plan.nearby, store=holding, staged=staged[offset])
                report.outcomes.append((item, outcome, detail))
                if on_item is not None:
                    on_item(item, outcome, detail)
            index = after
            # The answers of this request are written; the rest wait for the resumed run.
            if pausing:
                report.stopped = PAUSED
                for rest in plan.items[index:]:
                    report.outcomes.append((rest, NOT_SENT, PAUSED))
                break
    except Exception:
        # A failed save ends the run, and the caller unloads the model next: let the request already
        # sent finish first. Its answer is not stored, so that string is simply still to do; the answers
        # already stored stay in the holding database and the next run writes them.
        # Ctrl+C is not an Exception, so it is not held here.
        if pending is not None:
            pending.wait()
        raise
    report.restored = end_run(run_id).restored
    return report


def _settle(project: ProjectRef, item: WorkItem, result: eb.TranslateResult, parking: ParkingLot,
            run_id: str, create_missing: bool = False, pool: nearby_texts.Pool | None = None,
            store: holding_store.HoldingStore | None = None, staged=None) -> tuple[str, str | None]:
    """One answer through the holding database into the file or the held list (``holding.settle``).

    *store* None is the project's database in the tool's default data folder.
    """
    # Imported on use: holding builds on this module.
    from . import holding as flow  # noqa: PLC0415

    store = store or holding_store.HoldingStore.open(hub_paths.hub_root(), project.name)
    return flow.settle(project, store, parking, item, result, run_id, create_missing, pool=pool, staged=staged)


def park_singular_kept(parking: ParkingLot, sid: StringId, english: str, value: str, *, attempts: int,
                       model: str | None, prompt_version: str, run_id: str, model_digest: str | None,
                       previous: str | None = None) -> str:
    """Park an engine *value* the write path refused for ``SINGULAR_LOST``; returns the plain sentence to show.

    One place for every writer that meets this refusal (``holding.hold``), so
    a run, a job and an accepted preview park it the same way:
    hold code ``HOLD_SINGULAR_KEPT`` (held from later runs until the English,
    model or prompt changes) and the refused answer kept as the start of
    Write by Hand. The park carries no finding (``hub.validate`` has no check
    for it: the old text, not the value, is the evidence), so every reader
    words it from the hold code.

    *previous* is the text on disk the refusal kept (``RefusedWrite.previous``);
    its hash goes in the park so Accept as Is (``set --accept-held``) refuses
    once that text changed. None (a caller without it) leaves that check out.
    """
    parking.park(sid, english, eb.REASON_FINDINGS, (), attempts=attempts, model=model,
                 prompt_version=prompt_version, run_id=run_id, model_digest=model_digest, answer=value,
                 hold=HOLD_SINGULAR_KEPT,
                 # No kept text known: no pin, and Accept as Is judges by the English alone.
                 previous_hash=value_hash(previous) if previous is not None else None)
    return t("engine.run.singular_kept")


def preview_row(item: WorkItem, result: eb.TranslateResult, value: str | None, status: str,
                reason: str | None, extra: Mapping | None = None) -> dict:
    """One kept answer of a preview run: what the screen shows and what accepting it needs.

    ``english_hash`` and ``previous`` pin what the answer was made against:
    accepting writes it only while the English and the text on disk are still
    the same (``hub.translate.preview.accept``). The model, digest and prompt
    version become the provenance of the write, exactly as a real run records
    them. *extra* is the WS27 post-edit stamps (``post_edited``), kept as JSON.
    """
    extra = dict(extra or {})
    # Tuples (rule rows) become lists so the row is plain JSON; accept turns them back.
    if "rule_rows" in extra:
        extra["rule_rows"] = list(extra["rule_rows"])
    return {"resource": item.ref.path, "resource_name": item.resource_name, "key": item.key, "locale": item.locale,
            "level": item.level, "english": item.request.english, "english_hash": value_hash(item.request.english),
            "previous": item.previous, "value": value, "status": status, "reason": reason,
            "model": item.request.model, "model_digest": result.meta.get("model_digest"),
            "prompt_version": result.meta.get("prompt_version", PROMPT_VERSION), "extra": extra}


# preview_row status: the answer passed every check and can be accepted; or it was held back.
PREVIEW_OK, PREVIEW_HELD = "ok", "held"


def _keep(project: ProjectRef, item: WorkItem, result: eb.TranslateResult, kept: list[dict]) -> tuple[str, str | None]:
    """A preview's answer: judged as the write path would, kept in *kept*, never written or parked.

    Fix (owner ruling, UI plan 4.8): the small batch wrote the first texts
    into the project at once. A preview only shows them; the person accepts
    them, or not. A failed answer is not parked either (a park record lives
    in the project folder), so a preview leaves the project exactly as it was.
    """
    if result.status == eb.PARKED:
        kept.append(preview_row(item, result, None, PREVIEW_HELD, result.reason or "parked"))
        return PARKED, result.reason
    try:
        value, extra = post_edited(project, item, result.value)
    except script_edit.RulesError as exc:
        # The same refusal a real run gives for a broken rule table; nothing can be accepted for this text.
        kept.append(preview_row(item, result, None, PREVIEW_HELD, f"rules: {exc}"))
        return REFUSED, f"rules: {exc}"
    try:
        blocking, _hard = blocking_findings(project, item.ref, item.key, item.locale, value)
    except RefusedWrite as exc:
        # A language file that does not exist yet cannot be judged by key here, but accepting creates it
        # (as a real run does); the ladder already checked the answer. Any other refusal holds it back.
        blocking = [] if MISSING_FILE in exc.reasons else (list(exc.reasons) or [str(exc)])
    # The write path's singular guard judges old text against new, which blocking_findings (one value) cannot:
    # without this a preview showed the row as ready and Accept was then refused. Same decision as the write
    # (commit.singular_refusal), shown as a plain sentence that says what to do (review: it showed the raw code).
    if not blocking and _singular_refused(project, item, value):
        # Fix (review): this reused the run's sentence, which sends the person to Accept as Is on Problems. A
        # preview writes no park, so Problems has no such row; the preview's own sentence names a fix that exists
        # (a real run of the text, whose held answer is then listed there).
        reason = t("engine.run.preview.singular_kept")
        kept.append(preview_row(item, result, value, PREVIEW_HELD, reason, extra))
        return REFUSED, reason
    if blocking:
        # The write path would refuse it: shown as held, with the check that holds it, so accept never tries it.
        kept.append(preview_row(item, result, value, PREVIEW_HELD, ", ".join(blocking), extra))
        return REFUSED, ", ".join(blocking)
    kept.append(preview_row(item, result, value, PREVIEW_OK, None, extra))
    return KEPT, None


def post_edited(project: ProjectRef, item: WorkItem, value: str) -> tuple[str, dict]:
    """``(value to write, extra commit_value keywords)`` for one engine answer (WS27 Design 3a).

    For a script variety of an active language (``zh-TW``, ``zh-HK``) the
    vocabulary rows run over the answer, and the write carries
    ``rule_rows`` and ``rule_set_hash`` plus ``revalidate=True``: a Translate
    Again that returns the stored text then records the new stamps (and
    moves an outdated or failed level back), which clears ``rules_changed``.
    Every other string is written exactly as before (no extra keywords).
    The daemon (``jobs.JobRunner.commit``) calls this too, so every engine
    path post-edits the same way.
    """
    resource = script_edit.resource_named(project.config, item.resource_name)
    profile = item.request.validate.profile if item.request.validate is not None else "generic"
    edit = script_edit.post_edit(project.config, resource, item.locale, value, profile=profile)
    # No rows for this tag (or a value the parser cannot read): unchanged, no stamps.
    if edit is None:
        return value, {}
    return edit.value, {"rule_rows": edit.rule_rows, "rule_set_hash": edit.rule_set_hash, "revalidate": True}
