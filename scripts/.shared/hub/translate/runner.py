"""One translation run over a project's strings (WS10 task 6; hub plan 3.9, 4.2, 5.6).

Two phases, so nothing runs before the owner has seen what will:

1. ``plan_run``: read the project (adapters C4, levels C12), pick the strings
   at the asked levels and locales, and build one C7 request per string with
   its context (description, register, the project's language name for
   the locale, glossary terms present in the string) and the model's adapter and modes from the engine settings. No
   model, no socket; the dry run prints this and stops.
2. ``execute``: send each request through an ``Engine`` (the ladder; with
   ``batch_size`` above 1, consecutive strings of one locale and model go
   through ``translate_many`` together), commit
   every ``ok`` value through ``hub.write.commit_value`` (C6, the only
   catalog writer), park what fails (``parking``), and stop at the first
   transient failure (plan 3.9: not an attempt; the run is resumed later).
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

import threading
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from hub import adapters
from hub.adapters import base as adapter_base
from hub.audit import levels as audit_levels
from hub.engines import base as eb
from hub.engines.settings import EngineSettings, ModelPlan
from hub.memory._common import StringId
from hub.memory.known_bad import KnownBadStore
from hub.memory.provenance import Provenance
from hub.prompts import PROMPT_VERSION, builder
from hub.spans import SpanParseError, parse
from hub.validate import VALIDATOR_VERSION, ValidateContext
from hub.variants import script_edit, varieties
from hub.write.commit import ProjectRef, RefusedWrite, commit_value, end_run

from . import ladder
from .parking import ParkingLot

ENGINE_NAME = "ollama"
# C12 levels a run translates by default (the queueable ones, WS11 schema).
DEFAULT_LEVELS: tuple[str, ...] = ("missing", "failed", "outdated")
BLOCKED = "blocked"
# How often a wait for the model wakes up, so Ctrl+C is answered on Windows too.
_WAIT_SECONDS = 0.1
# Item outcomes in a run report.
WRITTEN, UNCHANGED, REFUSED, PARKED, NOT_SENT = "written", "unchanged", "refused", "parked", "not_sent"
# RunReport.stopped when the owner paused the run (execute's should_pause): not a failure, the
# rest of the run waits for a resume.
PAUSED = "paused"


class RunRefused(RuntimeError):
    """The run cannot be planned (no model chosen, a source that does not parse)."""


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
                        "model": req.model, "adapter": req.adapter, "mode": req.mode,
                        "kind_modes": dict(sorted(req.kind_modes.items())), "structured": req.structured,
                        "num_ctx": req.options["num_ctx"], "est_prompt_tokens": item.est_prompt_tokens})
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


def plan_run(project: ProjectRef, *, locales: Iterable[str], settings: EngineSettings,
             model_for: Callable[[str], str | None], levels: Iterable[str] = DEFAULT_LEVELS,
             keys: Sequence[str] = (), glossary: Sequence[Mapping] = (),
             skip_locales: Iterable[str | tuple[str, str]] = (),
             limit: int | None = None, rows: Iterable | None = None, count_unassigned: bool = False) -> RunPlan:
    """The run's work items (see the module doc). Raises ``RunRefused`` with the reason.

    *count_unassigned* is for the dry run only: a string whose locale has no model is
    counted in ``plan.unassigned`` instead of refusing, so a screen can show what waits
    and ask for a model, rather than failing to count anything.
    """
    wanted_locales = set(locales)
    wanted_levels = set(levels)
    skip = set(skip_locales)
    plan = RunPlan(project)
    entries = _english_entries(project)
    refs = _refs(project)
    known_bad = KnownBadStore.for_project(project.root)
    project_modes = (project.config.extra or {}).get("placeholder_modes")
    model_plans: dict[str, ModelPlan] = {}
    all_rows = list(rows) if rows is not None else audit_levels.collect(project.root, project.config)
    flt = audit_levels.Filter(keys=tuple(keys))
    for row in audit_levels.select(all_rows, flt):
        if row.locale not in wanted_locales:
            continue
        reason = _skip_reason(row, wanted_levels, skip, project.config)
        if reason:
            plan.skipped[reason] = plan.skipped.get(reason, 0) + 1
            continue
        if limit is not None and len(plan.items) + len(plan.unassigned) >= limit:
            plan.skipped["limit"] = plan.skipped.get("limit", 0) + 1
            continue
        model = plan.models.get(row.locale) or model_for(row.locale)
        # D7 is configuration: with no model chosen, the run refuses instead of guessing one.
        if not model:
            # The dry run counts the string instead (same fields as request_list, model None).
            if count_unassigned:
                plan.unassigned.append({"resource": row.resource, "key": row.key, "locale": row.locale,
                                        "level": row.level, "model": None})
                continue
            raise RunRefused(f"no model chosen for {row.locale}; choose one with '{CHOOSE_MODEL_COMMAND}' "
                             "or the engine.model setting")
        plan.models[row.locale] = model
        mplan = model_plans.setdefault(model, settings.plan_for(model, project_modes))
        plan.items.append(_item(project, row, refs, entries, known_bad, settings, mplan, model, glossary))
    return plan


def count_missing(project: ProjectRef, *, locales: Iterable[str],
                  skip_locales: Iterable[str | tuple[str, str]] = ()) -> dict[str, int]:
    """Texts per language a run at level ``missing`` takes: ``plan_run``'s rule, without building requests."""
    wanted, skip = set(locales), set(skip_locales)
    out: dict[str, int] = {}
    # Present values are not validated: no validation result can make a text "missing".
    for row in audit_levels.collect(project.root, project.config, check=False):
        if row.locale in wanted and _skip_reason(row, {"missing"}, skip, project.config) is None:
            out[row.locale] = out.get(row.locale, 0) + 1
    return out


def _skip_reason(row, wanted_levels: set[str], skip_locales: set[str], config) -> str | None:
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
    if row.value is None and config.english_only_ok(row.resource_name, row.key, row.locale):
        return "english_only"
    return None


def _item(project: ProjectRef, row, refs, entries, known_bad, settings: EngineSettings, mplan: ModelPlan,
          model: str, glossary) -> WorkItem:
    """One work item: its ref, context, validate context and C7 request."""
    ref = refs[(row.resource, row.locale)]
    entry = entries.get((row.resource_name, row.key))
    resource = next(r for r in project.config.resources if r.name == row.resource_name)
    profile = resource.profile or (entry.profile if entry else "generic")
    try:
        parsed = parse(row.english, profile, project.config.dnt_terms)
    except SpanParseError as exc:
        raise RunRefused(f"{row.resource} {row.key}: the English does not parse ({exc})") from exc
    context = {"where": (entry.meta.get("description") if entry else "") or "",
               # Register and language name are per string and locale: the project may scope them.
               "register": project.config.register_for(row.resource_name, row.key, row.locale) or "",
               # WS27: a bare tag of an active language is asked for its base variety by name.
               "language": varieties.prompt_name(project.config, row.locale) or "",
               "glossary": glossary_for(row.english, row.locale, glossary)}
    sid = StringId(row.resource, row.key, row.locale)
    vctx = ValidateContext(locale=row.locale, profile=profile, dnt_terms=project.config.dnt_terms,
                           parity_exception=project.config.parity_exception(row.resource_name, row.key, row.locale),
                           known_bad_values=known_bad.values_for(sid))
    options = {"num_ctx": settings.num_ctx, "temperature": settings.temperature, "seed": settings.seed}
    req = ladder.request_for(row.english, parsed, row.locale, model=model, plan=mplan, options=options,
                             context={k: v for k, v in context.items() if v}, validate_ctx=vctx,
                             identical_ok=project.config.identical_ok(row.resource_name, row.key, row.locale))
    est_out = 4 * builder.estimate_tokens(row.english) + 64
    est_prompt = builder.estimate_tokens(row.english) * 3 + 150
    return WorkItem(ref, row.key, row.locale, row.level, req, est_prompt, est_out, row.resource_name)


def engine_provenance(model: str, model_digest: str | None, prompt_version: str = PROMPT_VERSION) -> Provenance:
    """C6 provenance of an engine value (tier local_model, actor engine)."""
    return Provenance(tier="local_model", engine=ENGINE_NAME, model=model, model_digest=model_digest or None,
                      prompt_version=prompt_version, validator_version=VALIDATOR_VERSION, actor="engine")


def chunk(items: Sequence[WorkItem], start: int, size: int) -> list[WorkItem]:
    """Consecutive items from *start* with the first one's locale and model, at most *size*."""
    first = items[start]
    out = [first]
    for item in items[start + 1:]:
        if len(out) >= size or item.locale != first.locale or item.request.model != first.request.model:
            break
        out.append(item)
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
            should_pause: Callable[[], bool] | None = None) -> RunReport:
    """Translate, commit through C6 and park, in plan order; stops at the first transient failure.

    *create_missing* lets a passing value create its locale file when the
    file does not exist yet (``commit_value``); the ``run`` command sets it.

    *should_pause* is asked once per answered request, before the next one is
    sent. True ends the run cleanly: the answers already in are written, the
    rest are reported ``not_sent`` and ``report.stopped`` is ``PAUSED``. A later
    run with the same choices plans only what is still left, so nothing done
    is lost and nothing is sent twice.
    """
    report = RunReport(run_id)
    parking = ParkingLot.for_project(plan.project.root)
    # Without translate_many every group is one string.
    size = batch_size if getattr(engine, "translate_many", None) is not None else 1
    index = 0
    pending = _Request(engine, chunk(plan.items, 0, size)) if plan.items else None
    try:
        while pending is not None:
            # Taken before the wait: a request that raised has nothing left running.
            current, pending = pending, None
            group, results = current.group, current.results()
            after = index + len(group)
            # Asked after the answer arrived and before the next request goes out, so a pause never
            # throws away an answer the model already gave and never leaves a request running.
            pausing = should_pause is not None and after < len(plan.items) and should_pause()
            # Fix: the model sat idle while each answer was checked and saved. The next request starts
            # now; never after a transient answer, because the run stops there and sends nothing more.
            # Never after a pause request either: nothing more is sent once the owner asked to pause.
            if after < len(plan.items) and not pausing and not any(r.status == eb.TRANSIENT for r in results):
                pending = _Request(engine, chunk(plan.items, after, size))
            for offset, (item, result) in enumerate(zip(group, results)):
                if result.status == eb.TRANSIENT:
                    # Plan 3.9: not an attempt; the rest of the run waits for a later resume.
                    report.stopped = result.reason or "transient"
                    for rest in plan.items[index + offset:]:
                        report.outcomes.append((rest, NOT_SENT, report.stopped))
                    report.restored = end_run(run_id).restored
                    return report
                outcome, detail = _settle(plan.project, item, result, parking, run_id, create_missing)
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
        # sent finish first. Its answer is dropped unsaved, so that string is simply still to do.
        # Ctrl+C is not an Exception, so it is not held here.
        if pending is not None:
            pending.wait()
        raise
    report.restored = end_run(run_id).restored
    return report


def _settle(project: ProjectRef, item: WorkItem, result: eb.TranslateResult, parking: ParkingLot,
            run_id: str, create_missing: bool = False) -> tuple[str, str | None]:
    """Commit an ok value or park a failed one; returns (outcome, detail)."""
    sid = StringId(item.ref.path, item.key, item.locale)
    if result.status == eb.PARKED:
        parking.park(sid, item.request.english, result.reason or "parked", result.findings,
                     attempts=result.attempts, model=item.request.model,
                     prompt_version=result.meta.get("prompt_version", PROMPT_VERSION), run_id=run_id)
        return PARKED, result.reason
    try:
        value, extra = post_edited(project, item, result.value)
    except script_edit.RulesError as exc:
        # A broken rule table stops this string (never "no rules"); it stays to do for a later run.
        return REFUSED, f"rules: {exc}"
    try:
        done = commit_value(project, item.ref, item.key, item.locale, value,
                            engine_provenance(item.request.model, result.meta.get("model_digest"),
                                              result.meta.get("prompt_version", PROMPT_VERSION)),
                            run_id=run_id, create_missing=create_missing, **extra)
    except RefusedWrite as exc:
        # The write path is the last judge (protected, approved, blocked, a finding the ladder could not see).
        return REFUSED, ", ".join(exc.reasons) or str(exc)
    return (WRITTEN if done.changed else UNCHANGED), None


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
