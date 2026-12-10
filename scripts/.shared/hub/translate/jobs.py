"""The daemon's run parts (WS11 ``service.RunParts``) built on the WS10 runner.

``make_run_parts(hub_root)`` returns the callables the daemon worker needs:

* ``items(job)``: the job's strings from fresh level rows
  (``daemon.levels_jobs.items_for``: blocked strings never enter);
* ``translate(job, item)``: one string through the ladder, mapped to the
  worker's outcome kinds. ``ok`` carries the validated value; ``parked``
  (the ladder already climbed every step, or the answer stalled or ran
  away) becomes the worker's "park and continue" kind with the reason, and
  the park is recorded for review; ``transient`` stays transient (not an
  attempt, C7). With ``batch_size`` above 1 the call also translates the
  next strings of the job's order that share the locale and model, in one
  request (``LadderEngine.translate_many``), and keeps their results for
  the worker's next calls;
* ``commit(job, locale, values)``: every value through ``commit_value``
  (C6), with engine provenance naming the model that really answered;
  returns the refused keys and reasons;
* ``end(job_id)``: unload the job's model and forget its state. The daemon
  calls it whenever a job stops running (done, yielded, failed), so the GPU
  is free for whatever made the job yield; the next run of the job plans
  again from fresh rows.

The go-ahead of a daemon job is its owner record (ruling D1,
``GoAhead.owner_job``); a job without a valid one, or a daemon running in
an agent session, raises ``NoGoAhead`` before any request, and the daemon
marks the job failed. The model is loaded once per job and model (with the
owner's ``step_down`` list, ``hub.translate.loading``), checked for full GPU
residency, and unloaded by ``end``.

The prompt's glossary is the shared one with the project's block over it
(plan 4.2); the project's own settings also feed the cloud opt-in check.

Tests pass ``backend_factory`` so no client is built; the default factory
builds the Ollama backend with the WS18 live readers.
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from hub import causes
from hub.write import duplicate_keys
from hub.engines import base as eb
from hub.engines import require_allowed
from hub.engines import settings as engine_settings
from hub.engines.gate import GoAhead
from hub.memory._common import StringId
from hub.settings import registry
from hub.write.commit import SINGULAR_LOST, ProjectRef, RefusedWrite, commit_value, end_run

from hub.variants import script_edit

from . import loading, nearby, runner
from .ladder import LadderEngine
from .parking import ParkingLot

# What a job's backend factory gets: (job, engine settings) -> backend with prepare/complete/finish.
BackendFactory = Callable[[Mapping, engine_settings.EngineSettings], object]
NOT_PLANNED = "not_planned"
_log = logging.getLogger(__name__)


def ollama_backend(job: Mapping, settings: engine_settings.EngineSettings, *, agent_level: str | None = None):
    """The real backend for a daemon job: the owner record is the go-ahead (D1).

    *agent_level* is the agents.access level for an agent job (D36, WS25).
    """
    from hub.engines.loaded_sizes import LoadedSizes  # noqa: PLC0415 - owner's PC only
    from hub.engines.ollama import (  # noqa: PLC0415 - owner's PC only
        OllamaBackend,
        OllamaClient,
    )
    from hub.pc_profile.live import real_resources  # noqa: PLC0415 - WS18 live readers; builds the required context
    from hub.settings import paths  # noqa: PLC0415 - the hub folder rule
    from hub.engines import route  # noqa: PLC0415 - @llama.cpp models go to the hub's own llama-server
    go = GoAhead.owner_job(job, agent_level=agent_level)
    client = OllamaClient(go, port=settings.port, timeout=float(settings.timeout_seconds))
    resources = real_resources()
    backend = OllamaBackend(client, resources=resources, think_off=settings.think_off,
                            offload_ok=tuple(settings.offload_models), stream=settings.stream,
                            stall_seconds=float(settings.stall_seconds), sizes=LoadedSizes(paths.hub_root()))
    return route.wrap(backend, settings, go, resources, paths.hub_root())


@dataclass
class _JobState:
    """What one job keeps between strings: project, plan, backend, loaded models and batch results."""

    project: ProjectRef
    settings: engine_settings.EngineSettings
    plan: dict[tuple[str, str], runner.WorkItem]
    backend: object
    engine: LadderEngine
    loaded: dict[str, loading.Loaded] = field(default_factory=dict)
    sent: dict[tuple[str, str], runner.WorkItem] = field(default_factory=dict)
    ready: dict[tuple[str, str], eb.TranslateResult] = field(default_factory=dict)
    batches: int = 0


class JobRunner:
    """Run parts for the daemon; one instance serves every job of a daemon process."""

    def __init__(self, hub_root: Path, *, backend_factory: BackendFactory = ollama_backend,
                 backup_root: Path | None = None) -> None:
        """Bind the hub folder; nothing is read until a job runs."""
        self.hub_root = Path(hub_root)
        self.backend_factory = backend_factory
        self.backup_root = backup_root
        self._jobs: dict[str, _JobState] = {}
        self._order: dict[str, list[tuple[str, str]]] = {}
        # Per job: the languages its last items() count left out because their file cannot be read
        # (hub.causes.skipped_rows rows). The daemon journals them and shows them in the job's status row.
        self._skipped: dict[str, list[dict]] = {}
        # Per job: the language files its last items() count fixed before translating (duplicate texts;
        # hub.write.duplicate_keys.fixed_rows rows). The daemon journals them for the job's status row and Undo.
        self._fixed: dict[str, list[dict]] = {}

    def _gate_options(self, job: Mapping) -> dict:
        """Extra go-ahead options for the backend factory: the access level of an agent job (D36).

        Empty for an owner job, so factories that take only (job, settings) keep working.
        """
        from daemon import schema  # noqa: PLC0415 - the daemon's record rules, loaded on use
        if not schema.is_agent(job.get("owner")):
            return {}
        from hub.mcp import access  # noqa: PLC0415
        return {"agent_level": access.for_project(self.hub_root, job["scope"]["project"]).effective}

    def _project(self, job: Mapping) -> ProjectRef:
        """The job's project from the registry (C5 name)."""
        name = job["scope"]["project"]
        entry = registry.find(registry.load(self.hub_root), name)
        if entry is None:
            raise LookupError(f"project {name!r} is not registered")
        return ProjectRef.load(entry.path, entry.name, self.backup_root)

    def _state(self, job: Mapping) -> _JobState:
        """The job's state, built at its first string."""
        job_id = job["job_id"]
        if job_id in self._jobs:
            return self._jobs[job_id]
        project = self._project(job)
        settings = engine_settings.load(self.hub_root)
        own = runner.project_settings(self.hub_root, project.name)
        require_allowed(runner.ENGINE_NAME, project.name, project.config.extra, own)
        scope = job["scope"]
        models_dir = self.hub_root / "models"
        from hub.variants.generate import (
            engine_skip,  # noqa: PLC0415 - WS24 and WS27, loaded on use
        )
        plan = runner.plan_run(project, locales=scope["locales"], settings=settings,
                               model_for=lambda loc: engine_settings.model_for(settings, loc, models_dir),
                               levels=scope["levels"], keys=list(scope.get("keys") or []),
                               glossary=runner.merged_glossary(_glossary(self.hub_root), own.get("glossary") or []),
                               # Fix (WS27 task 9): the daemon skipped only WS24's English tags, so a
                               # queued job refilled region texts that variants makes from the base.
                               skip_locales=engine_skip(project),
                               # Acceptances are read from this helper's own settings folder (review fix).
                               hub=self.hub_root,
                               # The project's nearby texts choice, as a run reads it (default on).
                               nearby=nearby.enabled(own))
        backend = self.backend_factory(job, settings, **self._gate_options(job))
        engine = LadderEngine(backend, retry_temperature=settings.retry_temperature,
                              split_chars=settings.split_chars, keep_alive=settings.keep_alive)
        work = {(i.locale, i.key): i for i in plan.items}
        # Fix (owner-approved hardening): the daemon recorded each park's model digest but never released a held
        # text, so a job reported it "not planned" even after the model was updated under the same tag.
        work.update({(i.locale, i.key): i for i in _released(plan, backend)})
        state = _JobState(project, settings, work, backend, engine)
        self._jobs[job_id] = state
        return state

    def items(self, job: Mapping) -> list:
        """The strings the job translates now (fresh level rows; blocked never enter)."""
        from daemon import levels_jobs  # noqa: PLC0415 - the daemon's C12 rules

        from hub.audit import levels as audit_levels  # noqa: PLC0415
        project = self._project(job)
        from hub.variants import varieties  # noqa: PLC0415 - WS27, loaded on use
        covered = set(varieties.engine_skip_pairs(project.config))
        # WS27 (task 9): base-covered region texts are made by variants and never planned (``_state``
        # skips them), so their rows are left out here instead of stalling one by one as "not planned".
        # The job's own hub folder, so a text accepted there is not queued as failed.
        # Owner rule: a language without issues is never blocked. An unreadable language file is left out (its
        # language gets no rows) and kept for the status with its cause, instead of failing the whole job.
        unreadable: list = []
        rows = audit_levels.collect(project.root, project.config, hub=self.hub_root, unreadable=unreadable)
        wanted = set(job["scope"].get("locales") or [])
        # Owner decision: a language file with duplicate texts is fixed before translating, never skipped. Only the
        # job's own languages are fixed, and only where the project's changes are allowed; otherwise that language is
        # skipped with Allow Changes as its fix (duplicate_keys_not_allowed).
        mine = [u for u in unreadable if not wanted or u.locale in wanted]
        # The project's own backup folder (the runner's, or the default one), as every write of this job uses.
        fixed = duplicate_keys.settle(project, mine, duplicate_keys.Policy(self._allowed(job), True, project.backup_root))
        self._fixed[job["job_id"]] = duplicate_keys.fixed_rows(fixed)
        unreadable = mine
        if fixed:
            # A fixed file reads again, so its language's texts (the removed ones included) join this job.
            again: list = []
            rows = audit_levels.collect(project.root, project.config, hub=self.hub_root, unreadable=again)
            settled = {u.path: u for u in mine}
            unreadable = [settled.get(u.path, u) for u in again if not wanted or u.locale in wanted]
        rows = [r for r in rows if (r.resource_name, r.locale) not in covered]
        # Only the job's own languages are its news (a job for German says nothing about Arabic).
        self._skipped[job["job_id"]] = causes.skipped_rows(unreadable)
        found = levels_jobs.items_for(job, rows)
        # Kept so a batch can look ahead in the order the worker will ask.
        self._order[job["job_id"]] = [(i.locale, i.key) for i in found]
        return found

    def _allowed(self, job: Mapping) -> bool:
        """True when the job's project may be written (registered, changes allowed, not a protected folder)."""
        from hub.write.approval import is_read_only  # noqa: PLC0415 - the write layer, loaded on use
        entry = registry.find(registry.load(self.hub_root), job["scope"]["project"])
        return bool(entry is not None and entry.migration_approved and not is_read_only(entry.path))

    def fixed(self, job_id: str) -> list[dict]:
        """The language files the last ``items`` count of *job_id* fixed before translating (empty when none)."""
        return list(self._fixed.get(job_id) or [])

    def skipped(self, job_id: str) -> list[dict]:
        """The languages the last ``items`` count of *job_id* left out, with their cause (empty when none)."""
        return list(self._skipped.get(job_id) or [])

    def _ready(self, state: _JobState, work: runner.WorkItem) -> runner.WorkItem:
        """*work* on the model that loaded for it (loaded once per job and model, with step-down)."""
        asked = work.request.model
        if asked not in state.loaded:
            # NoModelLoaded propagates: the daemon marks the job failed with the reason.
            state.loaded[asked] = loading.prepare(state.backend, asked, state.settings)
        project_modes = (state.project.config.extra or {}).get("placeholder_modes")
        return loading.retarget(work, state.loaded[asked], state.settings, project_modes)

    def _companions(self, job: Mapping, state: _JobState, work: runner.WorkItem) -> list[runner.WorkItem]:
        """The next strings of the job's order that can share *work*'s request (same locale and model)."""
        size = int(state.settings.batch_size)
        if size <= 1 or not state.engine.batchable(work.request):
            return []
        order = self._order.get(job["job_id"]) or []
        here = (work.locale, work.key)
        start = order.index(here) + 1 if here in order else len(order)
        out: list[runner.WorkItem] = []
        for pos in order[start:]:
            if len(out) >= size - 1:
                break
            other = state.plan.get(pos)
            if other is None or pos in state.ready or pos in state.sent or other.locale != work.locale \
                    or other.request.model != work.request.model:
                continue
            if state.engine.batchable(other.request):
                out.append(other)
        return out

    def translate(self, job: Mapping, item) -> object:
        """One string through the ladder, as a worker ``Outcome``."""
        from daemon import worker  # noqa: PLC0415 - outcome kinds live with the worker
        state = self._state(job)
        pos = (item.locale, item.key)
        work = state.plan.get(pos)
        # The string left the plan (level changed, blocked since): park it with the reason, never guess.
        if work is None:
            return worker.Outcome(worker.OUT_STALLED, None, NOT_PLANNED)
        result = state.ready.pop(pos, None)
        if result is None:
            sent = self._ready(state, work)
            companions = [self._ready(state, c) for c in self._companions(job, state, work)]
            if companions:
                results = state.engine.translate_many([sent.request] + [c.request for c in companions])
                for comp, res in zip(companions, results[1:]):
                    state.ready[(comp.locale, comp.key)] = res
                    state.sent[(comp.locale, comp.key)] = comp
                result = results[0]
            else:
                result = state.engine.translate(sent.request)
            state.sent[pos] = sent
        sent = state.sent.get(pos, work)
        if result.status == eb.OK:
            return worker.Outcome(worker.OUT_OK, result.value)
        if result.status == eb.TRANSIENT:
            # A transient result is not kept: the string is asked again later.
            state.sent.pop(pos, None)
            # The plain cause (what was asked, what failed, what to do) when the engine gave one; the bare code
            # ("timeout") otherwise. The worker keeps it on the job, so the status and the job's log show it.
            return worker.Outcome(worker.OUT_TRANSIENT, None, (result.meta or {}).get("detail") or result.reason)
        ParkingLot.for_project(state.project.root).park(
            StringId(work.ref.path, work.key, work.locale), work.request.english, result.reason or "parked",
            result.findings, attempts=result.attempts, model=sent.request.model,
            prompt_version=result.meta.get("prompt_version", ""), run_id=job["job_id"],
            # The digest the ladder already read for provenance, so a held text knows which build parked it.
            model_digest=result.meta.get("model_digest"),
            # The rejected answer, kept for a held text only (the start of Write by Hand on Problems).
            answer=result.meta.get("answer"))
        return worker.Outcome(worker.OUT_STALLED, None, f"parked:{result.reason}")

    def commit(self, job: Mapping, locale: str, values: Mapping[str, str]) -> dict[str, str]:
        """Write one batch through C6; returns {key: refusal reason}."""
        state = self._state(job)
        state.batches += 1
        run_id = f"{job['job_id']}-b{state.batches}"
        refused: dict[str, str] = {}
        for key, value in sorted(values.items()):
            work = state.plan.get((locale, key))
            if work is None:
                refused[key] = NOT_PLANNED
                continue
            # Provenance names the model that answered (a step-down model when one was used).
            model = state.sent.get((locale, key), work).request.model
            # Read once: provenance and, for a refused answer, its park both name this build of the model.
            digest = _digest(state.backend, model)
            provenance = runner.engine_provenance(model, digest, _prompt_version())
            try:
                # WS27 Design 3a: the same vocabulary post-edit as a ``run`` (zh-TW, zh-HK of an active zh).
                value, extra = runner.post_edited(state.project, work, value)
            except script_edit.RulesError as exc:
                # A broken rule table refuses the string rather than writing it unedited.
                refused[key] = f"rules: {exc}"
                continue
            try:
                commit_value(state.project, work.ref, key, locale, value, provenance, run_id=run_id, **extra)
            except RefusedWrite as exc:
                # Fix (review): an answer refused for dropping a plural form's own words was journaled with the raw
                # code "singular_wording_lost" and sent again by every later job (same request, same answer). It is
                # parked with its hold code as a run parks it (runner.park_singular_kept), and the refusal reads as
                # the plain sentence that says what to do.
                if SINGULAR_LOST in exc.reasons:
                    # The ladder's attempt count is not kept past translate(); 1 records the one answer refused here.
                    refused[key] = runner.park_singular_kept(
                        ParkingLot.for_project(state.project.root), StringId(work.ref.path, key, locale),
                        work.request.english, value, attempts=1, model=model, prompt_version=_prompt_version(),
                        run_id=run_id, model_digest=digest,
                        # The kept text, pinned in the park so Accept as Is never writes over a later change.
                        previous=exc.previous)
                    continue
                refused[key] = ", ".join(exc.reasons) or str(exc)
        report = end_run(run_id)
        for line in report.restored:
            # A value the run-end check put back counts as refused (it is not on disk).
            refused.setdefault(line.split(" ", 1)[0], "restored")
        return refused

    def end(self, job_id: str) -> None:
        """Unload the job's models and forget its state (the daemon calls this when a job stops running)."""
        state = self._jobs.pop(job_id, None)
        self._order.pop(job_id, None)
        self._skipped.pop(job_id, None)
        self._fixed.pop(job_id, None)
        finish = getattr(state.backend, "finish", None) if state else None
        if finish is not None:
            finish()
        # A job that stopped running (done, yielded or failed) leaves one progress point.
        if state is not None:
            self._record_progress(job_id, state.project)

    def _record_progress(self, job_id: str, project: ProjectRef) -> None:
        """Record the project's state after a job (read only); a failure is logged, never raised."""
        from hub import progress  # noqa: PLC0415 - loaded only when a job stops
        problem = progress.record_audit(self.hub_root, project.root, project.name, progress.RUN)
        if problem:
            _log.warning("progress history not recorded for job %s: %s", job_id, problem)


def _released(plan: runner.RunPlan, backend) -> list[runner.WorkItem]:
    """The held texts of *plan* whose model now has another digest than the one that parked them.

    The job was queued by the owner (or an allowed agent) and its backend
    already carries that go-ahead; reading a digest only reads the local
    model list, loads nothing and starts no run. No room cap is needed: the
    worker walks the job's own item list (held texts are already in it, from
    the level rows) and applies ``limits.max_strings`` to it. An unknown
    digest on either side keeps the hold (``runner.held_reason``).
    """
    out: list[runner.WorkItem] = []
    for model in sorted({work.request.model for work, _digest in plan.held_work}):
        out += runner.release_held(plan, model, model, _known_digest(backend, model))
    return out


def _known_digest(backend, model: str) -> str | None:
    """The backend's digest for *model*, or None when it has none or cannot say (never raises)."""
    try:
        return _digest(backend, model) or None
    except Exception:  # noqa: BLE001 - a server that does not answer reads as unknown: the text stays held
        return None


def _digest(backend, model: str) -> str | None:
    """The backend's model digest, when it has one."""
    getter = getattr(backend, "model_digest", None)
    return getter(model) if getter else None


def _prompt_version() -> str:
    """The prompt version the values were made with."""
    from hub.prompts import PROMPT_VERSION  # noqa: PLC0415
    return PROMPT_VERSION


def _glossary(hub_root: Path) -> list:
    """The shared glossary (C15); empty when the settings file is damaged."""
    from hub import settings as hub_settings  # noqa: PLC0415
    try:
        return list((hub_settings.view(hub_root).get("shared") or {}).get("glossary") or [])
    except hub_settings.SettingsError:
        return []


def make_run_parts(hub_root: Path, **kwargs):
    """The daemon's ``RunParts`` for *hub_root* (see the module doc)."""
    from daemon.service import RunParts  # noqa: PLC0415 - the daemon's own type
    jobs = JobRunner(hub_root, **kwargs)
    # skipped: the languages each count left out (unreadable file), journaled into the job's status row.
    parts = RunParts(translate=jobs.translate, commit=jobs.commit, items=jobs.items, end=jobs.end, skipped=jobs.skipped,
                     fixed=jobs.fixed)
    return parts, jobs
