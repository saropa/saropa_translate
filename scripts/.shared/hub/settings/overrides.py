"""Environment scan for ``settings show``: which PC variables are set and what they replace (plan step 2).

Why this exists: some environment variables silently win over a choice made
on a screen (plan gap G5: ``SAROPA_QWEN_MODEL`` replaces the model chosen on
Engines) and nothing said so. ``scan()`` lists every variable of plan 2.7
that is set, the catalog rows it concerns, whether it is used instead of
them, a status level and, for a yellow row, the plain fix to copy. The tool
never changes the PC environment (ruling O-S4); this module only reads it.

Secrets never leave the process: a service key variable
(``SAROPA_TRANSLATE_KEY_<SERVICE>``), any name that reads like a secret, and
any address carrying a user name or password are listed by name only, with
``value`` null and ``hidden`` true. The owner go-ahead is not a setting
(plan 2.9) and is never listed, whatever its value.
"""
from __future__ import annotations

import os
import re
from collections.abc import Callable, Mapping

from . import catalog

# Name parts that mark a secret: such a value is never printed, even for a variable not expected to hold one.
_SECRET_PARTS = frozenset({"KEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD", "CREDENTIAL", "CREDENTIALS"})
# An address with a user name or password before "@" (http://user:pass@host): the value is hidden whole.
_USERINFO = re.compile(r"://[^/\s]*@")
# Fix sentences of yellow rows (settings string area): one for a variable used instead of a screen choice,
# one for a variable that is risky on its own (G18, G19, G21).
FIX_BEATS_KEY = "settings.override.fix.beats"
FIX_RISKY_KEY = "settings.override.fix.risky"
FIX_KEYS = (FIX_BEATS_KEY, FIX_RISKY_KEY)


def _never_listed() -> frozenset[str]:
    """Names never listed: the owner go-ahead is not a setting and is never printed (plan 2.9)."""
    # The name lives in the gate module (target_paths.OWNER_GO_ENV); imported on use, as hub.engines.gate
    # does, so importing the settings library has no side effect.
    from hub.engines.gate import _target_paths  # noqa: PLC0415
    return frozenset({_target_paths().OWNER_GO_ENV.upper()})


def _secret(name: str, value: str) -> bool:
    """True when the value must not be printed: a secret-like name or an address with credentials."""
    # Split on "_" so OLLAMA_KEEP_ALIVE (KEEP) is not mistaken for a KEY variable.
    if _SECRET_PARTS & set(name.upper().split("_")):
        return True
    return bool(_USERINFO.search(value))


def _entry(var: catalog.EnvVar, name: str, value: str, text: Callable[..., str]) -> dict:
    """One override row: the variable, its value (or hidden), what it concerns and its status."""
    # Per-service variables are keys by definition, so they are hidden whatever their names say.
    hidden = var.prefix is not None or _secret(name, value)
    fix = None
    # Only a yellow row carries a fix; the wording depends on whether a screen choice is being replaced.
    if var.level == catalog.LEVEL_ATTENTION:
        fix = text(FIX_BEATS_KEY if var.beats else FIX_RISKY_KEY, name=name)
    return {"id": var.id, "name": name, "value": None if hidden else value, "hidden": hidden,
            "settings": list(var.settings), "beats": var.beats, "level": var.level, "fix": fix}


def scan(environ: Mapping[str, str] | None = None, text: Callable[..., str] | None = None) -> list[dict]:
    """Every plan 2.7 variable that is set, in catalog order (per-service variables sorted by name).

    *environ* defaults to ``os.environ`` (tests pass a dict); *text* is the
    string lookup (``hub.l10n.t``). A variable set to an empty or blank
    value counts as not set, as every reader in the tool treats it.
    """
    env = os.environ if environ is None else environ
    if text is None:
        # Imported on use so tests that pass their own lookup never load a language.
        from hub.l10n import t as text  # noqa: PLC0415
    never = _never_listed()
    # Upper-cased once: Windows names are case-insensitive, and a dict from a test may use any case.
    by_upper = {k.upper(): (k, v) for k, v in env.items()
                if k.upper() not in never and isinstance(v, str) and v.strip()}
    found: list[dict] = []
    for var in catalog.ENVIRONMENT:
        prefix = var.prefix
        # A fixed name is looked up directly; a per-service family is every name with the prefix.
        if prefix is None:
            hit = by_upper.get(var.name.upper())
            if hit is not None:
                found.append(_entry(var, hit[0], hit[1], text))
            continue
        for upper in sorted(n for n in by_upper if n.startswith(prefix.upper()) and len(n) > len(prefix)):
            name, value = by_upper[upper]
            found.append(_entry(var, name, value, text))
    return found
