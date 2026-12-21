"""Loading a run's model, with the owner's step-down list (WS10 open item 4; hub plan 6.7).

``prepare(backend, model, settings)`` asks the backend to load *model*
(the Ollama backend checks free VRAM, retries once at half ``num_ctx`` and
requires full GPU residency). When the load is refused, the smaller models
the owner listed for it in the ``step_down`` engine setting are tried in
order. Nothing else is ever tried: the hub does not choose a model on its
own (plan 3.9), so with no ``step_down`` entry a refused load stops that
model's strings, as before.

The result names the model that loaded and the ``num_ctx`` it loaded with;
``retarget`` moves the run's requests onto them, with that model's own
adapter, placeholder modes and output form (``EngineSettings.plan_for``),
so provenance records the model that really answered.
"""
from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass

from hub.engines import settings as engine_settings
from hub.prompts import profiles


class NoModelLoaded(RuntimeError):
    """Neither the model nor any model on its step-down list loaded; ``tried`` holds each reason."""

    def __init__(self, model: str, tried: tuple[tuple[str, str], ...],
                 errors: tuple[Exception, ...] = ()) -> None:
        """Keep every refusal for the run's output; ``errors`` holds the exceptions for their facts."""
        # Fix: the tag was put in front of reasons that already start with it, so a refused run
        # named the same model twice here and a third time in the run's own line.
        lines = [reason if reason.startswith(tag) else f"{tag}: {reason}" for tag, reason in tried]
        super().__init__("; ".join(lines) or f"{model} did not load")
        self.model = model
        self.tried = tried
        self.errors = errors


@dataclass(frozen=True)
class Loaded:
    """The model that loaded, its ``num_ctx``, and the refusals before it (empty when the first loaded)."""

    asked: str
    model: str
    num_ctx: int
    tried: tuple[tuple[str, str], ...] = ()

    @property
    def stepped_down(self) -> bool:
        """True when a smaller model from the step-down list answered instead."""
        return self.model != self.asked


def _refusals():
    """The exception types a refused load raises (the Ollama backend's; fakes raise the same)."""
    from hub.engines.ollama import LoadRefused  # noqa: PLC0415 - no socket at import
    return (LoadRefused,)


def prepare(backend, model: str, settings: engine_settings.EngineSettings) -> Loaded:
    """Load *model*, else each model of its step-down list; raises ``NoModelLoaded`` when none loads."""
    load = getattr(backend, "prepare", None)
    # A backend without a load step (the fake) answers with the asked model.
    if load is None:
        return Loaded(model, model, settings.num_ctx_for(model))
    tried: list[tuple[str, str]] = []
    errors: list[Exception] = []
    for tag in engine_settings.step_down_chain(settings, model):
        try:
            # The model's own floor (Hy-MT3: 8192) applies to the window it loads with.
            num_ctx = load(tag, settings.num_ctx_for(tag), settings.keep_alive)
        except _refusals() as exc:
            tried.append((tag, str(exc)))
            errors.append(exc)
            continue
        # Older fakes return nothing; the asked num_ctx loaded then.
        ctx = num_ctx if isinstance(num_ctx, int) and not isinstance(num_ctx, bool) else settings.num_ctx_for(tag)
        return Loaded(model, tag, ctx, tuple(tried))
    raise NoModelLoaded(model, tuple(tried), tuple(errors))


def retarget(item, loaded: Loaded, settings: engine_settings.EngineSettings, project_modes: Mapping | None):
    """*item* (a ``runner.WorkItem``) moved onto the loaded model and ``num_ctx``; unchanged when they match."""
    req = item.request
    if req.model == loaded.model and req.options.get("num_ctx") == loaded.num_ctx:
        return item
    options = {**dict(req.options), "num_ctx": loaded.num_ctx}
    if req.model == loaded.model:
        return dataclasses.replace(item, request=dataclasses.replace(req, options=options))
    plan = settings.plan_for(loaded.model, project_modes)
    # Stepping down to another model: the sampling of the model it left (its profile) does not carry over, and
    # the new model's own comes in; the hub's temperature returns where the old profile had set it.
    left = profiles.profile_for(req.model)
    for key in (left.options if left else {}):
        options.pop(key, None)
    if left and "temperature" in left.options:
        options["temperature"] = settings.temperature
    options.update(plan.options)
    new = dataclasses.replace(req, model=loaded.model, options=options, mode=plan.modes.base,
                              kind_modes=dict(plan.modes.per_kind), structured=plan.structured, adapter=plan.adapter,
                              send_think=plan.send_think)
    return dataclasses.replace(item, request=new)
