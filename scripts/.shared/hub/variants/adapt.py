"""The model "adapt to variety" pass of WS27 (task 10; Design 3, 4, 5, 6).

The rule layer (``generate.plan_varieties`` / ``apply_varieties``) makes a
region value from its base by safe word rules and the glossary. Grammar the
rules cannot reach (vosotros/ustedes, the pt-PT gerund) needs a model. This
module sends each :class:`~hub.variants.generate.AdaptCandidate` to a model
with the adapt prompt (``hub.prompts.adapt``), judges the answer with the
two adapt checks (``hub.validate.adapt``) and writes it through
``commit_value`` with provenance tier ``adapted`` (the full validator runs
there, as for every write).

Gates, every one checked here so no caller can skip it:

* A ``GoAhead`` (``hub.engines.gate``) is required and checked before the
  first request and again before every request: no owner go-ahead
  (``SAROPA_TRANSLATE_OWNER_GO`` for that run, or an owner-queued job), or
  an agent session, and nothing is sent.
* Only languages whose project config has an active ``varieties.<lang>``
  block (explicit base, enabled) with ``adapt: true``: a candidate of any
  other language is refused without a model call, whatever the caller
  passed in.
* The adapt pass never runs a new engine: the caller hands it the backend
  the translation run uses (loaded and unloaded by the caller), and the
  engine name and digest are recorded as for any model value.

What each answer does (Design 4, 6):

* refused by an adapt check, unreadable, or stalled: nothing is written, the
  rule-made value stays, the refusal is reported per text;
* equal to the base in an "only differences" file: a stored value is
  pruned (``variety_prune``), so the app falls back to the base;
* equal to the value on disk: rechecked (``revalidate``), so the record says
  the model judged it for today's base and the next adapt run skips it;
* anything else: stored in the holding database, audited and written as the
  new value (``hub.translate.holding``).

Human, protected, approved and formerly approved values never reach this
module (the planner leaves them out) and ``commit_value`` refuses them all
the same (tier ``adapted`` is a variety writer). Every write passes the
planned text as ``expect_previous``, so a text changed since the plan is
never overwritten.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field

from hub.engines import base as eb
from hub.engines.gate import GoAhead
from hub.memory.provenance import Provenance
from hub.prompts import adapt as adapt_prompt
from hub.prompts import languages
from hub.settings import paths as hub_paths
from hub.validate import VALIDATOR_VERSION
from hub.validate import adapt as adapt_checks
from hub.write.commit import REMOVAL_PRUNE, TIER_ADAPTED, ProjectRef, RefusedWrite, commit_value

from . import varieties
from .generate import AdaptCandidate

# The engine name recorded with an adapted value: the translation runs' engine (no new engine).
ENGINE_NAME = "ollama"
# Outcomes of one candidate, in the report and the per-item callback.
WRITTEN, REMOVED, REVALIDATED, UNCHANGED, REFUSED, NOT_SENT = (
    "written", "removed", "revalidated", "unchanged", "refused", "not_sent")
# Refusal reasons of this module (the write path adds its own: approved, protected, changed_since_plan...).
REASON_ADAPT_OFF = "adapt_off"          # the language's config does not turn adapt on (or is not active)
REASON_FORMAT = "answer.format"         # the answer was not the asked JSON
REASON_STALLED = "stalled"              # a streamed answer stopped mid-answer
# Extra characters over the longest input before an answer counts as a runaway (plan 6.7 style limit).
_RUNAWAY_SLACK = 64


class AdaptRefused(PermissionError):
    """The adapt pass cannot start: no ``GoAhead`` was given."""


@dataclass
class AdaptReport:
    """What one adapt pass did.

    Fields:
        written / removed / revalidated: counts of each kind of change.
        unchanged: answers equal to the base where no value is stored ("only differences").
        refused: ``(path, key, locale, reason)`` per text that kept its value.
        stopped: the transient reason that ended the pass early (None when it finished).
        sent: model requests made.
    """

    written: int = 0
    removed: int = 0
    revalidated: int = 0
    unchanged: int = 0
    refused: list[tuple[str, str, str, str]] = field(default_factory=list)
    stopped: str | None = None
    sent: int = 0


def adapt_on(config, code: str) -> bool:
    """True when language *code* may be adapted: active varieties (explicit base, enabled) and ``adapt: true``."""
    settings = getattr(config, "varieties", {}).get(code)
    # The activation gate first: no explicit base means WS27 is off for the language altogether.
    return varieties.active(config, code) and settings is not None and bool(settings.adapt)


def adapt_languages(config) -> tuple[str, ...]:
    """Every language of *config* the adapt pass may touch, in config order."""
    return tuple(code for code in getattr(config, "varieties", {}) if adapt_on(config, code))


def adapt_provenance(model: str, model_digest: str | None) -> Provenance:
    """Provenance of an adapted value: tier ``adapted``, actor ``engine``, engine and model as for model values."""
    return Provenance(tier=TIER_ADAPTED, engine=ENGINE_NAME, model=model, model_digest=model_digest or None,
                      prompt_version=adapt_prompt.ADAPT_PROMPT_VERSION, validator_version=VALIDATOR_VERSION,
                      actor="engine")


def _name(tag: str) -> str:
    """The English name of variety *tag* for the prompt ("European Portuguese"); the tag when unknown."""
    try:
        return languages.name(tag)
    except languages.UnknownLanguage:
        # A tag without a name row still means something to a model; never invent a name.
        return tag


def model_call(cand: AdaptCandidate, model: str, options: Mapping[str, object], keep_alive: str) -> eb.ModelCall:
    """The one request of *cand*: the adapt prompt, structured output, the runaway limit."""
    msgs = adapt_prompt.messages(english=cand.english, base_text=cand.base_text, draft=cand.draft,
                                 base_name=_name(cand.base), target_name=_name(cand.locale),
                                 required_terms=cand.required_terms)
    longest = max(len(cand.english), len(cand.base_text), len(cand.draft))
    return eb.ModelCall(model, msgs, dict(options), True, keep_alive, unit_text=cand.draft,
                        max_chars=eb.RUNAWAY_FACTOR * longest + _RUNAWAY_SLACK)


def run_adapt(project: ProjectRef, candidates: Sequence[AdaptCandidate], backend, *, go: GoAhead, model: str,
              run_id: str, options: Mapping[str, object], keep_alive: str = "10m",
              on_item: Callable[[AdaptCandidate, str, str | None], None] | None = None,
              holding=None) -> AdaptReport:
    """Ask the model about every candidate and write each accepted answer (see the module doc).

    *candidates* must come from a plan made after the rule layer was
    applied (their ``previous`` is the text on disk now). *backend* has
    ``complete`` and ``model_digest`` (``hub.engines.base.Backend``); the
    caller loads the model before and unloads it after. Stops at the first
    transient failure; the rest are reported ``not_sent`` and wait for a
    later run. The caller ends the run with ``end_run(run_id)``. *holding* is
    the project's holding database (None: the one in the tool's default data
    folder), opened before any request.
    """
    # A missing or wrong go-ahead object is a programming error, refused before any model call.
    if not isinstance(go, GoAhead):
        raise AdaptRefused("the adapt pass needs a hub.engines.gate.GoAhead")
    # NoGoAhead propagates: no owner go-ahead, or an agent session, and nothing is sent.
    go.check()
    # Imported on use: the holding flow builds on the translation runner, which builds on this package.
    from hub.translate.holding_store import HoldingStore  # noqa: PLC0415

    holding = holding or HoldingStore.open(hub_paths.hub_root(), project.name)
    report = AdaptReport()
    digest = backend.model_digest(model)
    provenance = adapt_provenance(model, digest)
    for index, cand in enumerate(candidates):
        # The config can change between plan and run; the switch is read again for every text.
        if not adapt_on(project.config, cand.code):
            _settle(report, cand, REFUSED, REASON_ADAPT_OFF, on_item)
            continue
        # Checked again per request, as the Ollama client does: a go-ahead withdrawn mid-run stops it.
        go.check()
        try:
            reply = backend.complete(model_call(cand, model, options, keep_alive))
        except eb.Transient as exc:
            # Plan 3.9: not an attempt; this text and the rest wait for a later run.
            report.stopped = exc.reason or "transient"
            for rest in candidates[index:]:
                _settle(report, rest, NOT_SENT, report.stopped, on_item, count=False)
            return report
        except eb.Stalled:
            report.sent += 1
            _settle(report, cand, REFUSED, REASON_STALLED, on_item)
            continue
        report.sent += 1
        answer = adapt_prompt.parse_answer(reply.content)
        # A cut answer (length or runaway) is not a whole text, whatever JSON it holds.
        if answer is None or reply.done_reason in ("length", eb.RUNAWAY_DONE):
            _settle(report, cand, REFUSED, REASON_FORMAT, on_item)
            continue
        problems = adapt_checks.check(cand.base_text, answer, cand.required_terms, draft=cand.draft)
        if problems:
            # The rule-made value stays; the refusal names every failed check.
            _settle(report, cand, REFUSED, "; ".join(f"{p.check_id}: {p.detail}" for p in problems), on_item)
            continue
        outcome, detail = _write(project, cand, answer, provenance, run_id, holding)
        _settle(report, cand, outcome, detail, on_item)
    return report


def _write(project: ProjectRef, cand: AdaptCandidate, answer: str, provenance: Provenance,
           run_id: str, holding) -> tuple[str, str | None]:
    """Write one accepted answer through ``commit_value``; returns ``(outcome, detail)``.

    A new model text goes through the holding database; a prune or a recheck
    writes no new model text, so it goes to ``commit_value`` directly.
    """
    try:
        if answer == cand.base_text and cand.fallback == varieties.FALLBACK_BASE:
            # "Only differences": the app shows the base for a missing text, so nothing is stored.
            if cand.previous is None:
                return UNCHANGED, None
            done = commit_value(project, cand.ref, cand.key, cand.locale, None, provenance, run_id=run_id,
                                removal=REMOVAL_PRUNE, base_text=cand.base_text, expect_previous=cand.previous,
                                check_previous=True)
            return (REMOVED if done.changed else UNCHANGED), None
        if answer == cand.previous:
            # Same text: the record now says the model judged it against today's base (Design 5).
            commit_value(project, cand.ref, cand.key, cand.locale, answer, provenance, run_id=run_id,
                         base_text=cand.base_text, revalidate=True, expect_previous=cand.previous,
                         check_previous=True)
            return REVALIDATED, None
        return _write_new(project, cand, answer, provenance, run_id, holding)
    except RefusedWrite as exc:
        # Protected, approved, formerly approved, changed since the plan, base moved, or a hard finding.
        return REFUSED, ", ".join(exc.reasons) or str(exc)


def _write_new(project: ProjectRef, cand: AdaptCandidate, answer: str, provenance: Provenance, run_id: str,
               holding) -> tuple[str, str | None]:
    """Store a new adapted text, audit it and write it if it passes; else it is held and parked."""
    from hub.translate import holding as flow  # noqa: PLC0415 - see run_adapt
    from hub.translate import runner  # noqa: PLC0415
    from hub.translate.holding_store import StagedAnswer  # noqa: PLC0415
    from hub.translate.parking import ParkingLot  # noqa: PLC0415

    row_id = holding.stage([StagedAnswer(
        run_id=run_id, writer=flow.WRITER_ADAPT, resource=cand.ref.path, resource_name="", key=cand.key,
        locale=cand.locale, english=cand.english, previous=cand.previous, value=answer,
        provenance=asdict(provenance), model=provenance.model or "", model_digest=provenance.model_digest,
        prompt_version=provenance.prompt_version or "", commit_extra={"base_text": cand.base_text})])[0]
    outcome, detail = flow.process(project, holding, ParkingLot.for_project(project.root), holding.get(row_id),
                                   run_id, cand.ref)
    if outcome == runner.WRITTEN:
        return WRITTEN, None
    if outcome == runner.UNCHANGED:
        return UNCHANGED, None
    return REFUSED, detail


def _settle(report: AdaptReport, cand: AdaptCandidate, outcome: str, detail: str | None,
            on_item: Callable[[AdaptCandidate, str, str | None], None] | None, *, count: bool = True) -> None:
    """Count one candidate's outcome in *report* and tell the caller (*count* False for texts never sent)."""
    if outcome == WRITTEN:
        report.written += 1
    elif outcome == REMOVED:
        report.removed += 1
    elif outcome == REVALIDATED:
        report.revalidated += 1
    elif outcome == UNCHANGED:
        report.unchanged += 1
    elif outcome == REFUSED and count:
        report.refused.append((cand.ref.path, cand.key, cand.locale, detail or ""))
    if on_item is not None:
        on_item(cand, outcome, detail)
