"""Per-project configuration: ``.saropa-translate/config.yaml`` loader and schema (WS07 task 3).

``load(project_root)`` reads the project's config and returns a validated
:class:`ProjectConfig`; ``parse(data)`` validates an already-parsed object.
Every problem found is collected and raised together in one
:class:`ConfigError`, so the owner fixes a config in one pass instead of one
error per run. See ``schema`` for the fields.
"""
from __future__ import annotations

from .schema import (
    AfterRunStep,
    CONFIG_DIR,
    CONFIG_NAMES,
    RESERVED_KEYS,
    SCHEMA,
    ConfigError,
    EnglishVariants,
    IdenticalAllowed,
    ParityException,
    ProjectConfig,
    Resource,
    VarietySettings,
    config_path,
    load,
    parse,
)

# VarietySettings (WS27) is exported beside EnglishVariants: callers read one language's block.
# AfterRunStep (UI plan 9.6) is exported for the after-run runner (hub.after_run).
__all__ = [
    "AfterRunStep", "CONFIG_DIR", "CONFIG_NAMES", "RESERVED_KEYS", "SCHEMA", "ConfigError", "EnglishVariants", "IdenticalAllowed", "ParityException",
    "ProjectConfig", "Resource", "VarietySettings", "config_path", "load", "parse",
]
