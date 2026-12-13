"""Reusing the translation memory in a run (the ``tm_hub_wiring`` plan step 2; hub plan 7.4).

``wrap`` puts a ``TmReuseEngine`` around the run's engine when the memory is
in use and its service answers. For each string it asks ``lookup`` first:

* **An exact hit** (same English, locale and context, status ``validated``,
  ``reviewed`` or ``manual``; another project's only while the project's
  ``tm`` setting shares exact hits for that locale, D21) is answered without
  the model. The hit is not trusted blindly: it goes through the same
  holding, audit and ``commit_value`` checks as a model answer (plan 7.4
  rule 1, re-validation with today's validators).
* **No hit:** the model translates as before. An answer whose hash the
  memory has marked bad for that English and locale (rule 5) is held back
  with the ``known_bad`` finding instead of being written.

Anything wrong with the memory (not running, refused, a broken answer) never
stops a run: the string simply goes to the model, as it did before the memory
existed. ``meta["tm_hit"]`` names the memory row a reused answer came from,
and ``meta["tm_model"]`` the model that first made it, so the value's
provenance names that model rather than the one loaded now.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from hub.engines import base as eb
from hub.memory import tm_client, tm_settings, tm_sync
from hub.memory._common import value_hash
from hub.validate.findings import HARD, Finding

# The provenance model of a reused value that no model made (a person's value in the memory).
MEMORY_MODEL = "translation-memory"
# The check id of an answer the memory has marked bad (the validators' own known-bad check).
KNOWN_BAD = "known_bad"


class TmReuseEngine:
    """An ``Engine`` that answers exact memory hits itself and sends the rest to *inner*."""

    def __init__(self, inner: eb.Engine, client: tm_client.TmClient, project: str,
                 share_for: Callable[[str], str]):
        """Wrap *inner*; *share_for(locale)* is the project's reuse mode (``exact`` or ``off``)."""
        self.inner = inner
        self.client = client
        self.project = project
        self.share_for = share_for
        # How many strings the memory answered, for the run's report.
        self.hits = 0
        # Batching stays available exactly when the inner engine has it (runner.execute checks the attribute).
        if getattr(inner, "translate_many", None) is not None:
            self.translate_many = self._translate_many

    def __getattr__(self, name: str):
        """Everything else (``batchable``, settings the runner reads) is the inner engine's."""
        return getattr(self.inner, name)

    def _lookup(self, req: eb.TranslateRequest) -> tm_client.Lookup | None:
        """The memory's answer for *req*, or None when the memory cannot answer now."""
        try:
            return self.client.lookup(tm_client.source_hash(req.english), tm_sync.CONTEXT_KEY, req.locale,
                                      project=self.project, share=self.share_for(req.locale))
        except (tm_client.TmError, OSError):
            # Not running, refused or broken: the model answers instead, as before the memory existed.
            return None

    def _hit_result(self, hit: tm_client.TmEntry) -> eb.TranslateResult:
        """A reused value as an engine answer (no model attempt was made)."""
        self.hits += 1
        meta = {"tm_hit": hit.id, "tm_model": hit.model or MEMORY_MODEL}
        # The prompt version that made it, when the memory has one.
        if hit.prompt_version:
            meta["prompt_version"] = hit.prompt_version
        return eb.TranslateResult(value=hit.value, findings=[], attempts=0, status=eb.OK, reason=None,
                                  timings={}, step=None, meta=meta)

    @staticmethod
    def _checked(result: eb.TranslateResult, found: tm_client.Lookup | None) -> eb.TranslateResult:
        """*result*, held back when its value is one the memory marked bad (plan 7.4 rule 5)."""
        if found is None or result.status != eb.OK or result.value is None:
            return result
        if value_hash(result.value) not in found.bad_value_hashes:
            return result
        finding = Finding(KNOWN_BAD, HARD, "the translation memory marked this value bad for this English text")
        return eb.TranslateResult(value=None, findings=[*result.findings, finding], attempts=result.attempts,
                                  status=eb.PARKED, reason=eb.REASON_FINDINGS, timings=result.timings,
                                  step=result.step, meta={**result.meta, "answer": result.value})

    def translate(self, req: eb.TranslateRequest) -> eb.TranslateResult:
        """A memory hit, else the inner engine's answer checked against the bad list."""
        found = self._lookup(req)
        if found is not None and found.hit is not None:
            return self._hit_result(found.hit)
        return self._checked(self.inner.translate(req), found)

    def _translate_many(self, reqs: Sequence[eb.TranslateRequest]) -> list[eb.TranslateResult]:
        """Hits answered here; the misses go to the inner engine together, results in *reqs* order."""
        found = [self._lookup(r) for r in reqs]
        misses = [i for i, f in enumerate(found) if f is None or f.hit is None]
        answers = dict(zip(misses, self.inner.translate_many([reqs[i] for i in misses]) if misses else []))
        out = []
        for i, f in enumerate(found):
            out.append(self._checked(answers[i], f) if i in answers else self._hit_result(f.hit))
        return out


def wrap(engine: eb.Engine, project: str, project_settings: Mapping | None, *,
         root: Path | str | None = None, client: tm_client.TmClient | None = None) -> eb.Engine:
    """*engine* with memory reuse when the memory is in use and answers ``health``; else *engine* itself.

    *project_settings* is the project's C15 settings block (its ``tm`` entry
    holds the reuse mode per locale). *client* replaces the connection (tests).
    """
    if client is None:
        if not tm_sync.in_use(root):
            return engine
        try:
            client = tm_client.connect(tm_sync.hub_folder(root), timeout=tm_sync.TIMEOUT)
        except (tm_client.TmError, OSError):
            return engine
    try:
        health = client.health()
    except (tm_client.TmError, OSError):
        return engine
    # A refused database cannot answer lookups; writes stopped still can (reads work).
    if health.database_state == "refused":
        return engine
    project_tm = (project_settings or {}).get(tm_settings.SECTION)
    return TmReuseEngine(engine, client, project, lambda locale: tm_settings.reuse_mode(project_tm, locale))
