"""Translation engines (WS10, contract C7): the contract, the Ollama client, the fake, the gates.

* ``base``: ``TranslateRequest``, ``TranslateResult``, ``Engine`` (C7) and the
  ``Backend`` a model call goes through.
* ``ollama``: the 127.0.0.1-only client and backend (mocked in every test).
* ``fake``: the scripted backend every ladder test uses.
* ``gate``: the owner go-ahead a real model run needs (rule 1, D1).
* ``settings``: model (D7) and placeholder modes (D8) as configuration.

``require_allowed`` is the one check of which engine a project may use
(plan 3.9 "never fall back to an engine the project did not allow"), and it
applies the WS20 cloud opt-in (``hub.keystore.optin``) to cloud-API engines
before anything is sent.
"""
from __future__ import annotations

from collections.abc import Mapping

from .base import (
    OK,
    PARKED,
    TRANSIENT,
    Backend,
    Engine,
    ModelCall,
    ModelReply,
    Transient,
    TranslateRequest,
    TranslateResult,
)

# Engines by name and where they send strings. Only the local Ollama engine
# exists now; a cloud-API engine (WS20) is added here as "cloud", and then
# the per-project opt-in applies to it automatically.
LOCAL, CLOUD = "local", "cloud"
ENGINE_KINDS: dict[str, str] = {"ollama": LOCAL}
# A project config without an ``engines`` list may use the local engine only.
DEFAULT_ALLOWED: tuple[str, ...] = ("ollama",)


class EngineNotAllowed(PermissionError):
    """The project does not allow this engine (plan 3.9), or it is unknown."""


def allowed_engines(project_extra: Mapping | None) -> tuple[str, ...]:
    """The project's ``engines`` list (project config, reserved key), else the local engine."""
    raw = (project_extra or {}).get("engines")
    # The reserved block may be a list of names or {"allowed": [...]}.
    if isinstance(raw, Mapping):
        raw = raw.get("allowed")
    if isinstance(raw, list) and all(isinstance(x, str) for x in raw):
        return tuple(raw)
    return DEFAULT_ALLOWED


def require_allowed(engine: str, project: str, project_extra: Mapping | None,
                    project_settings: Mapping | None) -> None:
    """Raise unless *project* may use *engine*: listed, known, and opted in when it is a cloud API."""
    kind = ENGINE_KINDS.get(engine)
    if kind is None:
        raise EngineNotAllowed(f"unknown engine {engine!r}; known: {', '.join(sorted(ENGINE_KINDS))}")
    if engine not in allowed_engines(project_extra):
        raise EngineNotAllowed(f"project {project} does not allow engine {engine!r}")
    if kind == CLOUD:
        from hub.keystore.optin import (
            require_cloud_opt_in,  # noqa: PLC0415 - WS20 gate, loaded on use
        )
        require_cloud_opt_in(project, project_settings)


__all__ = [
    "CLOUD", "DEFAULT_ALLOWED", "ENGINE_KINDS", "LOCAL", "OK", "PARKED", "TRANSIENT", "Backend", "Engine",
    "EngineNotAllowed", "ModelCall", "ModelReply", "Transient", "TranslateRequest", "TranslateResult",
    "allowed_engines", "require_allowed",
]
