"""The one ranking of runnable models for a card: used by the automatic pick AND the upgrade check.

Why this module: the automatic pick (``model_pick.pick``) read a hand-kept ``default_ladder`` in the
registry, and the upgrade check (``hub.engines.upgrade``) ranked newer models by its own key
(family generation, installed, largest need). Two rules meant the Engines page could offer a model
the pick would never choose, or the pick could ignore a model measured as clearly better. Both now
call ``rank`` here (owner decision, D7: derive the choice from the registry, not a literal list).

A candidate is a registry version with a tag, a cache stamp and a known ``vram_need_gb``: exactly the
versions the old pipeline can run. Only candidates whose need fits the card are ranked.

The rule, in order:

1. Measured quality, when recorded. Figures come from one reference test (the measured test that
   covers the most candidates, newest on a tie), because different tests are never merged
   (``model_quality``). Better means a higher good rate, then a lower wrong rate, then a larger need.
2. A model with no figure of its own but a measured LARGER sibling in its own family (qwen3:4b under
   qwen3:8b) is bounded above by that sibling's figure (a smaller line member is not presumed better
   than the bigger one that was measured). It is ranked after every model that has its own figure,
   so a borrowed ceiling never lifts it above a model that was actually measured, yet it is not
   "unmeasured" (rule 3), so it does not jump ahead of measured models either.
3. A model with no figure and no measured larger sibling (qwen3:14b: no Q1 run) has no evidence
   against it. It stays ahead of every measured model that needs LESS memory than it does, which is
   today's rule (a larger model of the same era beats a smaller one) and keeps today's result on
   cards where no measurement beats it. Among such models: newer family generation, then larger need.
4. Without any measurement the whole list falls back to rule 3: inside one line (qwen3) that is the
   old ladder order (14b, 8b, 4b); across lines the newer generation leads.

Pure: nothing here reads a file or a card. The caller passes the registry models and the measured
records (``model_quality.load_store()``), and ``model_pick.load`` carries the records in the registry
meta under ``MEASURED_KEY`` so every caller gets the same ones.
"""
from __future__ import annotations

from dataclasses import dataclass

# Imported both ways, like model_pick: as ``hub.models.model_choice`` and flat next to ``models_cli``.
try:
    from hub.models import model_registry
except ImportError:  # pragma: no cover - flat import path
    import model_registry  # type: ignore[no-redef]

# The registry-meta key under which ``model_pick.load`` carries the measured quality records.
MEASURED_KEY = "measured_quality"
# A figure needs both rates from one test; the headline pair of ``model_quality.HEADLINE_METRICS``.
GOOD, WRONG = "good_rate", "wrong_rate"
ALL_LOCALES = "*"
MEASURED_SOURCE = "measured"
# The engine whose tags the old pipeline can run.
OLLAMA = "ollama"


@dataclass(frozen=True)
class Figure:
    """One measured result: the test it came from and the all-locales good and wrong rates (0..1)."""

    test_id: str
    test_date: str
    good: float
    wrong: float


@dataclass(frozen=True)
class Candidate:
    """One runnable registry version.

    Fields:
        tag: the Ollama tag.
        model_id: the registry model id (quality records name models by it).
        family: the model line (``qwen3``), or None.
        need_gb: the card memory it needs.
        figure: the measured figure used for ranking (own, or the larger sibling's bound), else None.
        bounded: True when ``figure`` is a sibling's upper bound, not this model's own measurement.
    """

    tag: str
    model_id: str
    family: str | None
    need_gb: float
    figure: Figure | None = None
    bounded: bool = False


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
                out.append(Candidate(version["tag"], model["id"], model.get("family"), need))
    return out


def _rate(record: dict) -> float | None:
    """The record's rate: its stored value, else numerator over denominator, else None."""
    value = record.get("value")
    if isinstance(value, (int, float)):
        return float(value)
    num, den = record.get("numerator"), record.get("denominator")
    if isinstance(num, (int, float)) and isinstance(den, (int, float)) and den:
        return num / den
    return None


def figures_by_test(cands: list[Candidate], records: list[dict]) -> dict[str, dict[str, Figure]]:
    """``{test_id: {tag: Figure}}``: every candidate's measured figure in EACH test that has both rates.

    Exact tag match (not the model-wide records ``model_quality`` also matches) so a record for another
    size or an unnamed build is never borrowed. Vendor scores, per-locale records and wrong-only tests
    (no good rate) give no figure: owner ruling, only measured numbers count. A model measured in
    several tests appears under each, so choosing the reference test (below) never drops it for having
    a newer test elsewhere.
    """
    out: dict[str, dict[str, Figure]] = {}
    for cand in cands:
        tests: dict[tuple[str, str], dict[str, float]] = {}
        for rec in records or []:
            # A malformed entry in a hand-edited store is skipped, not fatal.
            if not isinstance(rec, dict):
                continue
            if (rec.get("source") != MEASURED_SOURCE or rec.get("locale") != ALL_LOCALES
                    or str(rec.get("model_id", "")).lower() != cand.model_id.lower()
                    or str(rec.get("model_tag") or "").lower() != cand.tag.lower()
                    or rec.get("metric") not in (GOOD, WRONG)):
                continue
            rate = _rate(rec)
            if rate is not None:
                tests.setdefault((str(rec.get("test_date", "")), str(rec.get("test_id", ""))), {})[rec["metric"]] = rate
        for (date, test_id), rates in tests.items():
            if GOOD in rates and WRONG in rates:
                out.setdefault(test_id, {})[cand.tag] = Figure(test_id, date, rates[GOOD], rates[WRONG])
    return out


def _reference_test(by_test: dict[str, dict[str, Figure]]) -> str | None:
    """The test whose figures are compared: the one covering the most candidates, newest on a tie.

    Chosen over ALL candidates, never the fitting ones, so the order of two models does not flip
    with the card size.
    """
    def key(test_id: str) -> tuple[int, str, str]:
        """Coverage, then the test's newest date, then its id (a stable last tie-break)."""
        figs = by_test[test_id].values()
        return len(by_test[test_id]), max(f.test_date for f in figs), test_id
    return max(by_test, key=key) if by_test else None


def with_evidence(models: list[dict], records: list[dict]) -> list[Candidate]:
    """Every candidate with its own measured figure, or its larger sibling's bound, when there is one."""
    cands = candidates(models)
    by_test = figures_by_test(cands, records)
    ref = _reference_test(by_test)
    own = by_test.get(ref, {}) if ref else {}
    out: list[Candidate] = []
    for cand in cands:
        if cand.tag in own:
            out.append(Candidate(cand.tag, cand.model_id, cand.family, cand.need_gb, own[cand.tag]))
            continue
        # The nearest measured model of the same line that needs more memory bounds this one from above.
        larger = [c for c in cands if c.tag in own and c.family and c.family == cand.family
                  and c.need_gb > cand.need_gb]
        if larger:
            nearest = min(larger, key=lambda c: c.need_gb)
            out.append(Candidate(cand.tag, cand.model_id, cand.family, cand.need_gb, own[nearest.tag], True))
        else:
            out.append(cand)
    return out


def rank(models: list[dict], meta: dict | None, vram_gb: float | None) -> list[Candidate]:
    """The candidates that fit *vram_gb*, best first (see the module doc); ``[]`` when none fits or no card.

    *meta* carries the measured records under ``MEASURED_KEY`` (absent means nothing is measured).
    """
    if vram_gb is None:
        return []
    fitting = [c for c in with_evidence(models, (meta or {}).get(MEASURED_KEY) or []) if c.need_gb <= vram_gb]
    gens = family_generations(models)
    # Rule 1: models with their own measurement, best figure first; at equal figures the larger need leads.
    measured = sorted((c for c in fitting if c.figure and not c.bounded),
                      key=lambda c: (-c.figure.good, c.figure.wrong, -c.need_gb))
    # Rule 2: bounded models are unproven (the figure is only a ceiling), so they rank after every measured
    # model: a borrowed figure never puts a model above one that was actually measured.
    bounded = sorted((c for c in fitting if c.bounded),
                     key=lambda c: (-c.figure.good, c.figure.wrong, -c.need_gb))
    evidence = measured + bounded
    # Rule 3: no figure at all, newer line first, then the larger need (the old ladder order).
    free = sorted((c for c in fitting if not c.figure),
                  key=lambda c: (-len(gens.get(c.family or "", set())), -c.need_gb))
    if not evidence:
        return free
    top_need = evidence[0].need_gb
    # An unmeasured model that needs more than the best measured one is not presumed worse (today's rule).
    # Deliberate trade-off: only a measurement of that larger model can displace it, so a better small
    # model's figure alone never overrides it (owner rule: keep today's result where no evidence beats it).
    ahead = [c for c in free if c.need_gb > top_need]
    behind = [c for c in free if c.need_gb <= top_need]
    return ahead + evidence + behind


def smallest(models: list[dict]) -> Candidate | None:
    """The candidate with the least need (the choice when nothing fits), or None without candidates."""
    cands = candidates(models)
    return min(cands, key=lambda c: c.need_gb) if cands else None


def middle(models: list[dict]) -> Candidate | None:
    """The second largest by need: the stand-in for "no card read" when the registry names no default.

    The old ladder's middle entry (qwen3:8b); kept as the second largest so the result is unchanged.
    """
    cands = sorted(candidates(models), key=lambda c: -c.need_gb)
    return cands[min(1, len(cands) - 1)] if cands else None


def outranks(ranking: list[Candidate], tag: str, default_tag: str) -> bool:
    """True when *tag* ranks above *default_tag* in *ranking* (the upgrade check's "is it really better").

    A tag the ranking does not hold cannot be compared and is not outranked here: a default that
    is not in it (too big for the card, a pin the registry lacks) loses to every ranked tag.
    """
    order = [c.tag.lower() for c in ranking]
    if tag.lower() not in order:
        return False
    # A default outside the ranking has nothing to defend.
    if default_tag.lower() not in order:
        return True
    return order.index(tag.lower()) < order.index(default_tag.lower())
