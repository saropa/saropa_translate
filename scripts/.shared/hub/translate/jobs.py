"""The daemon's run parts (WS11 ``service.RunParts``) built on the WS10 runner.

``make_run_parts(hub_root)`` returns the three callables the daemon worker
needs:

* ``items(job)``: the job's strings from fresh level rows
  (``daemon.levels_jobs.items_for``: blocked strings never enter);
* ``translate(job, item)``: one string through the ladder, mapped to the
  worker's outcome kinds. ``ok`` carries the validated value; ``parked``
  (the ladder already climbed every step) becomes the worker's "park and
  continue" kind with the reason, and the park is recorded for review;
  ``transient`` stays transient (not an attempt, C7);
* ``commit(job, locale, values)``: every value through ``commit_value``
  (C6), with engine provenance; returns the refused keys and reasons.

The go-ahead of a daemon job is its owner record (ruling D1,
``GoAhead.owner_job``); a job without a valid one, or a daemon running in
an agent session, raises ``NoGoAhead`` before any request, and the daemon
marks the job failed. The model is loaded once per job and model, checked
for full GPU residency, and left to ``keep_alive`` between strings.

Tests pass ``backend_factory`` so no client is built; the default factory
builds the Ollama backend with the WS18 live readers.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from hub.engines import base as eb
from hub.engines import require_allowed
from hub.engines import settings as engine_settings
from hub.engines.gate import GoAhead
from hub.memory._common import StringId
from hub.settings import registry
from hub.write.commit import ProjectRef, RefusedWrite, commit_value, end_run

from . import runner
from .ladder import LadderEngine
from .parking import ParkingLot

# What a job's backend factory gets: (job, engine settings) -> backend with prepare/complete/finish.
BackendFactory = Callable[[Mapping, engine_settings.EngineSettings], object]
NOT_PLANNED = "not_planned"


def ollama_backend(job: Mapping, settings: engine_settings.EngineSettings):
    """The real backend for a daemon job: the owner record is the go-ahead (D1)."""
    from hub.engines.ollama import (  # noqa: PLC0415 - owner's PC only
        OllamaBackend,
        OllamaClient,
    )
    from hub.pc_profile.live import SystemResources  # noqa: PLC0415 - WS18 live readers
    client = OllamaClient(GoAhead.owner_job(job), port=settings.port, timeout=float(settings.timeout_seconds))
    return OllamaBackend(client, resources=SystemResources(), think_off=settings.think_off,
                         offload_ok=tuple(settings.offload_models))


@dataclass
class _JobState:
    """What one job keeps between strings: its project, plan, backend and loaded models."""

    project: ProjectRef
    plan: dict[tuple[str, str], runner.WorkItem]
    backend: object
    engine: LadderEngine
    prepared: set[str] = field(default_factory=set)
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
        require_allowed(runner.ENGINE_NAME, project.name, project.config.extra, None)
        scope = job["scope"]
        models_dir = self.hub_root / "models"
        from hub.variants.generate import (
            variant_locales,  # noqa: PLC0415 - WS24, loaded on use
        )
        plan = runner.plan_run(project, locales=scope["locales"], settings=settings,
                               model_for=lambda loc: engine_settings.model_for(settings, loc, models_dir),
                               levels=scope["levels"], keys=list(scope.get("keys") or []),
                               glossary=_glossary(self.hub_root), skip_locales=variant_locales(project))
        backend = self.backend_factory(job, settings)
        engine = LadderEngine(backend, retry_temperature=settings.retry_temperature,
                              split_chars=settings.split_chars, keep_alive=settings.keep_alive)
        state = _JobState(project, {(i.locale, i.key): i for i in plan.items}, backend, engine)
        self._jobs[job_id] = state
        self._settings = settings
        return state

    def items(self, job: Mapping) -> list:
        """The strings the job translates now (fresh level rows; blocked never enter)."""
        from daemon import levels_jobs  # noqa: PLC0415 - the daemon's C12 rules

        from hub.audit import levels as audit_levels  # noqa: PLC0415
        project = self._project(job)
        return levels_jobs.items_for(job, audit_levels.collect(project.root, project.config))

    def translate(self, job: Mapping, item) -> object:
        """One string through the ladder, as a worker ``Outcome``."""
        from daemon import worker  # noqa: PLC0415 - outcome kinds live with the worker
        state = self._state(job)
        work = state.plan.get((item.locale, item.key))
        # The string left the plan (level changed, blocked since): park it with the reason, never guess.
        if work is None:
            return worker.Outcome(worker.OUT_STALLED, None, NOT_PLANNED)
        model = work.request.model
        prepare = getattr(state.backend, "prepare", None)
        # Load and residency check once per model and job (plan 5.6).
        if model not in state.prepared and prepare is not None:
            prepare(model, work.request.options["num_ctx"], self._settings.keep_alive)
            state.prepared.add(model)
        result = state.engine.translate(work.request)
        if result.status == eb.OK:
            return worker.Outcome(worker.OUT_OK, result.value)
        if result.status == eb.TRANSIENT:
            return worker.Outcome(worker.OUT_TRANSIENT, None, result.reason)
        ParkingLot.for_project(state.project.root).park(
            StringId(work.ref.path, work.key, work.locale), work.request.english, result.reason or "parked",
            result.findings, attempts=result.attempts, model=model,
            prompt_version=result.meta.get("prompt_version", ""), run_id=job["job_id"])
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
            provenance = runner.engine_provenance(work.request.model, _digest(state.backend, work.request.model),
                                                  _prompt_version())
            try:
                commit_value(state.project, work.ref, key, locale, value, provenance, run_id=run_id)
            except RefusedWrite as exc:
                refused[key] = ", ".join(exc.reasons) or str(exc)
        report = end_run(run_id)
        for line in report.restored:
            # A value the run-end check put back counts as refused (it is not on disk).
            refused.setdefault(line.split(" ", 1)[0], "restored")
        return refused

    def end(self, job_id: str) -> None:
        """Unload the job's models and forget its state (for a daemon hook; see the WS10 open items)."""
        state = self._jobs.pop(job_id, None)
        finish = getattr(state.backend, "finish", None) if state else None
        if finish is not None:
            finish()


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
    parts = RunParts(translate=jobs.translate, commit=jobs.commit, items=jobs.items)
    return parts, jobs
