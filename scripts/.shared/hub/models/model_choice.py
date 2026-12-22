"""The one automatic-pick rule: used by the pick AND the upgrade check, so they cannot disagree.

Owner ruling: the default model is just a default. For the card's memory, take the LATEST family
generation that has a version that fits, and within that generation the LARGEST version that fits.
No quality ranking and no special cases: the registry (versions with a tag, a cache stamp and a known
``vram_need_gb``, on Ollama) is the only input.

Pure: nothing here reads a file or a card; the caller passes the registry models and the card size.
"""
from __future__ import annotations

from dataclasses import dataclass

# Imported both ways, like model_pick: as ``hub.models.model_choice`` and flat next to ``models_cli``.
try:
    from hub.models import model_registry
except ImportError:  # pragma: no cover - flat import path
    import model_registry  # type: ignore[no-redef]

# The engine whose tags the old pipeline can run.
OLLAMA = "ollama"

# What the card cannot give a model on a PC in use, in GiB. The load gate (``engines.ollama.vram_refusal``)
# compares a model's need plus ``VRAM_HEADROOM`` (0.5 GiB) with the card's FREE memory, and the desktop
# alone holds about 1 GiB of it (``fit.DESKTOP_RESERVE_GB``, the llama.cpp planner's figure). A pick made
# against the card's TOTAL memory recommended models (a 6.7 GB need on an 8 GB card) that the load then
# refused as too big. Tests pin both literals to their owners so there is one truth.
DESKTOP_RESERVE_GB = 1.0
LOAD_HEADROOM_GB = 0.5


def usable_gb(total_gb: float | None) -> float | None:
    """The card memory a model can really be given: total minus the desktop's share and the load headroom.

    None stays None (no card read claims nothing); a tiny card gives 0, which fits nothing, so the caller
    falls back to the smallest model.
    """
    if total_gb is None:
        return None
    return max(0.0, total_gb - DESKTOP_RESERVE_GB - LOAD_HEADROOM_GB)


@dataclass(frozen=True)
class Candidate:
    """One runnable registry version.

    Fields:
        tag: the Ollama tag.
        family: the model line (``qwen3``), or None.
        need_gb: the card memory it needs.
    """

    tag: str
    family: str | None
    need_gb: float


def family_generations(models: list[dict]) -> dict[str, set[str]]:
    """For each family, every family it replaces directly or through others (the older lines).

    Moved here from ``hub.engines.upgrade`` (which re-exports it) so the ranking and the upgrade
    check share one definition of "newer line".
    """
    direct: dict[str, set[str]] = {}
    for model in models:
        fam = model.get("family")
        # Models without a family (local-only entries) take no part in upgrades.
        if fam:
            direct.setdefault(fam, set()).update(model.get("replaces") or [])
    older: dict[str, set[str]] = {}
    for fam in direct:
        seen: set[str] = set()
        todo = list(direct[fam])
        # Walk the replaces chain; the seen set stops a loop a hand edit could add.
        while todo:
            nxt = todo.pop()
            if nxt in seen or nxt == fam:
                continue
            seen.add(nxt)
            todo.extend(direct.get(nxt, ()))
        older[fam] = seen
    return older


def generation(models: list[dict], family: str | None) -> int:
    """How many older lines a family has; the newest family has the most."""
    return len(family_generations(models).get(family or "", set()))


def candidates(models: list[dict]) -> list[Candidate]:
    """Every runnable version in registry order: a tag, a cache stamp and a known need, on Ollama."""
    out: list[Candidate] = []
    for model in models:
        # The old pipeline talks to Ollama only; other engines' files are never picked here.
        if model.get("engine") != OLLAMA:
            continue
        for version in model.get("versions", []):
            need, _source = model_registry.vram_need(version)
            # Without a stamp the old pipeline cannot run it; without a need it cannot be fitted to a card.
            if version.get("tag") and version.get("stamp") and need is not None:
                out.append(Candidate(version["tag"], model.get("family"), need))
    return out


def best(models: list[dict], vram_gb: float | None) -> Candidate | None:
    """The automatic pick for *vram_gb*: newest generation with a fit, then its largest fitting version.

    None when no card size is given or nothing fits (the caller then takes ``smallest``). Ties on
    generation and need fall to registry order, so the answer never depends on set ordering.
    """
    if vram_gb is None:
        return None
    fitting = [c for c in candidates(models) if c.need_gb <= vram_gb]
    if not fitting:
        return None
    gens = family_generations(models)
    # max keeps the first of equal keys, which is registry order.
    return max(fitting, key=lambda c: (len(gens.get(c.family or "", set())), c.need_gb))


def smallest(models: list[dict]) -> Candidate | None:
    """The candidate with the least need (the choice when nothing fits), or None without candidates."""
    cands = candidates(models)
    return min(cands, key=lambda c: c.need_gb) if cands else None
