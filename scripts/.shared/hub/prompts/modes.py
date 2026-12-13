"""Placeholder representation modes as configuration (hub plan 3.6, ruling D8).

D8 (which representation the model sees for each span kind) waits on the
E1b benchmark, so nothing here hard-codes the answer. ``ModeConfig`` holds a
base mode plus per-kind overrides; the engine settings (``hub.engines.settings``)
and a project's ``placeholder_modes`` config block build one, and the E1b
result later changes only the shipped default in ``RECOMMENDED``.

The four modes:

* ``raw``: the model sees the source bytes and the prompt lists them.
* ``tag``: XLIFF-like inline codes, ``<x1/>`` for a single span and
  ``<g2>...</g2>`` for a linked pair.
* ``sentinel``: ``ZZ0ZZ`` stand-ins, for engines without an instruction channel.
* ``native``: the model's own documented constraint format (a prompt
  adapter's choice); at the encoder level it shows spans raw, and the
  adapter words the constraint its own way.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from hub.spans import SPAN_KINDS

RAW, TAG, SENTINEL, NATIVE = "raw", "tag", "sentinel", "native"
MODES: tuple[str, ...] = (RAW, TAG, SENTINEL, NATIVE)
# Modes a single span kind can be shown in. "native" is a whole-prompt
# choice of the adapter, not a per-span stand-in form.
SPAN_MODES: tuple[str, ...] = (RAW, TAG, SENTINEL)

# Kinds the encoders never replace in any mode, and never list as an element:
# edge whitespace is kept by code around the unit (``units.strip_edges``),
# newlines get their own count instruction, and ICU blocks are split into
# their branch texts before any prompt is built (plan 3.7 item 2).
NEVER_ENCODED = frozenset({"lead_ws", "trail_ws", "newline"})
# Kinds always shown raw: ``#`` is the plural number inside a branch and an
# apostrophe quote is ICU syntax; a stand-in would hide what they mean.
ALWAYS_RAW = frozenset({"icu_pound", "icu_quote"})
# Kinds always replaced by a stand-in, whatever the configuration says: an
# ICU block inside a unit stands for a branch structure the code rebuilds.
ALWAYS_STANDIN = frozenset({"icu"})
# The alternate of each span mode for ladder step 3 (plan 3.9: "raw to tag,
# or tag to raw"). Sentinel steps to tag, the mode the plan recommends for
# engines that follow instructions.
ALTERNATE: dict[str, str] = {RAW: TAG, TAG: RAW, SENTINEL: TAG}
# Relaxed masking (ladder step 3): only a unit with MORE stand-ins than this gets it, as in saropa.com
# (``_RELAXED_RETRY_SPAN_THRESHOLD``): few stand-ins are not what makes a model drop them.
RELAXED_SPAN_THRESHOLD = 18

# Plan 3.6 recommendation, to be confirmed or replaced by E1b (D8): brace
# tokens, dollar variables and printf raw (their names carry meaning), every
# other span kind in tag mode. Shipped as the default configuration only.
RECOMMENDED_BASE = TAG
RECOMMENDED_PER_KIND: dict[str, str] = {"brace": RAW, "dollar": RAW, "printf": RAW}


class ModeError(ValueError):
    """A mode configuration names an unknown mode or span kind."""


@dataclass(frozen=True)
class ModeConfig:
    """Which form each span kind takes in the prompt.

    Fields:
        base: the mode for every kind without an override; ``native`` means
            "the adapter's own format" and shows spans raw to the encoder.
        per_kind: span kind -> ``raw``, ``tag`` or ``sentinel``.
    """

    base: str = RECOMMENDED_BASE
    per_kind: Mapping[str, str] = field(default_factory=lambda: dict(RECOMMENDED_PER_KIND))

    def __post_init__(self) -> None:
        """Refuse an unknown mode or kind now, so a typo in settings never reaches a prompt."""
        problems = check(self.base, self.per_kind)
        if problems:
            raise ModeError("; ".join(problems))
        # Frozen copy, so a caller's dict cannot change the configuration later.
        object.__setattr__(self, "per_kind", dict(self.per_kind))

    def mode_for(self, kind: str) -> str:
        """The span-level mode for *kind* (``raw``, ``tag`` or ``sentinel``)."""
        if kind in ALWAYS_STANDIN:
            # A sentinel engine gets a sentinel; everything else gets a tag.
            return SENTINEL if self._kind_mode(kind) == SENTINEL else TAG
        if kind in ALWAYS_RAW or kind in NEVER_ENCODED:
            return RAW
        return self._kind_mode(kind)

    def _kind_mode(self, kind: str) -> str:
        """Override or base, with ``native`` shown raw."""
        mode = self.per_kind.get(kind, self.base)
        return RAW if mode == NATIVE else mode

    def with_kinds(self, kinds, mode: str) -> ModeConfig:
        """A copy with every kind in *kinds* switched to *mode* (ladder step 3)."""
        return ModeConfig(self.base, {**self.per_kind, **{k: mode for k in kinds}})

    def alternate_for(self, kinds) -> ModeConfig | None:
        """Ladder step 3: the alternate mode for each failing kind, or None when nothing changes.

        Kinds whose form is fixed (ICU, ``#``, whitespace) have no alternate.
        """
        changes = {}
        for kind in kinds:
            # Fixed forms stay as they are; switching them would change nothing the model sees.
            if kind in ALWAYS_RAW or kind in NEVER_ENCODED or kind in ALWAYS_STANDIN:
                continue
            changes[kind] = ALTERNATE[self.mode_for(kind)]
        if not changes:
            return None
        return ModeConfig(self.base, {**self.per_kind, **changes})

    def relaxed_for(self, kinds) -> ModeConfig | None:
        """Relaxed masking (saropa.com ``_protect_brands_only``): only product names keep a stand-in.

        Every span kind in *kinds* that is shown as a stand-in switches to raw
        and ``dnt`` (product names) is left as configured, so a unit with many
        stand-ins that the model keeps dropping is sent with fewer of them.
        Kinds whose form is fixed (ICU, ``#``, whitespace) are untouched.
        Returns None when no kind would change: the same prompt again would
        only repeat the failure.
        """
        changes = {}
        for kind in kinds:
            # Product names are the one thing relaxed masking still hides; fixed forms cannot change.
            if kind == "dnt" or kind in ALWAYS_RAW or kind in NEVER_ENCODED or kind in ALWAYS_STANDIN:
                continue
            # Already raw: nothing to relax for this kind.
            if self.mode_for(kind) != RAW:
                changes[kind] = RAW
        if not changes:
            return None
        return ModeConfig(self.base, {**self.per_kind, **changes})

    def as_dict(self) -> dict:
        """Settings form (``engine.modes``)."""
        return {"base": self.base, "per_kind": dict(sorted(self.per_kind.items()))}


def check(base: object, per_kind: object) -> list[str]:
    """Every problem of a mode block (empty when valid); shared by settings and project config."""
    problems: list[str] = []
    if base not in MODES:
        problems.append(f"base: {base!r} is not one of {', '.join(MODES)}")
    if not isinstance(per_kind, Mapping):
        return [*problems, "per_kind: must be an object of span kind to mode"]
    for kind, mode in per_kind.items():
        # A kind the parser does not know would never match a span.
        if kind not in SPAN_KINDS:
            problems.append(f"per_kind.{kind}: not a span kind")
        elif mode not in SPAN_MODES:
            problems.append(f"per_kind.{kind}: {mode!r} is not one of {', '.join(SPAN_MODES)}")
    return problems


def from_mapping(data: Mapping | None, fallback: ModeConfig | None = None) -> ModeConfig:
    """A ``ModeConfig`` from a settings or project block; missing fields come from *fallback*."""
    base_cfg = fallback or ModeConfig()
    # No block: the fallback applies unchanged.
    if not data:
        return base_cfg
    per_kind = {**base_cfg.per_kind, **dict(data.get("per_kind") or {})}
    return ModeConfig(data.get("base", base_cfg.base), per_kind)
