"""Stage, audit, then write: the path of every engine answer into a project.

An answer is stored in the holding database (``holding_store``) as soon as it
arrives, judged by the write path's own checks with no model
(``commit.judge``), and only a passing one is written, through
``commit_value`` (C6, the only catalog writer) pinned to the text on disk. A
failing one stays in the database with its findings and one way out
(``retry``, ``repair`` or ``review``) and is also parked (``parking``), so
Problems, held texts and run planning read it as before.

So an answer is never lost to a crash or a failed save: ``recover`` writes
what a stopped process left behind, and judges held answers again after the
checks changed.

Callers: a run (``runner.execute``), a background job (``jobs``), accepting a
preview (``preview.accept``) and the variety adapt pass (``variants.adapt``).
"""
from __future__ import annotations

import dataclasses

from hub.engines import base as eb
from hub.l10n import t
from hub.memory._common import StringId, value_hash
from hub.memory.echoes import EchoStore
from hub.memory.provenance import Provenance
from hub.prompts import PROMPT_VERSION, builder
from hub.repair.fixes import collapse_repeat
from hub.validate import HARD, VALIDATOR_VERSION
from hub.variants import script_edit
from hub.write.commit import (BASE_CHANGED, CHANGED_SINCE_PLAN, SINGULAR_LOST, ProjectRef, RefusedWrite,
                              commit_value, judge)

from . import runner, second_tries
from .holding_store import HELD, PASSED, PENDING, REPAIR, RETRY, REVIEW, HoldingStore, Row, StagedAnswer
from .parking import (HOLD_NUMBER_OUTSIDE, HOLD_REPEAT, HOLD_SINGULAR_KEPT, NO_TEXT, ParkingLot, hold_of)

# Who staged a row.
WRITER_RUN, WRITER_JOB, WRITER_PREVIEW, WRITER_ADAPT = "run", "job", "preview", "adapt"
# Audit verdicts that are not row states of their own.
STALE, REFUSED = "stale", "refused"
# Key in a row's ``commit_extra``: the ladder accepted this identical answer, not yet written. It is stored with
# the row so a stop before the write does not lose it; it is not a ``commit_value`` keyword.
ECHO_ACCEPTED = "echo_accepted"
# Why a row is stale (stable codes).
ENGLISH_CHANGED, TEXT_CHANGED = "english_changed", "text_changed"


@dataclasses.dataclass(frozen=True)
class Verdict:
    """What the audit decided about one row.

    ``state`` is ``passed``, ``held``, ``stale`` or ``refused``. ``current`` is
    the text on disk, which a passing row's write is pinned to.
    """

    state: str
    findings: tuple = ()
    blocking: tuple[str, ...] = ()
    singular: bool = False
    current: str | None = None
    reasons: tuple[str, ...] = ()

    def hard(self) -> list:
        """The hard findings."""
        return [f for f in self.findings if f.severity == HARD]

    def soft(self) -> list:
        """The soft findings, recorded with the row but never holding it (owner decision D1)."""
        return [f for f in self.findings if f.severity != HARD]


def _dicts(findings) -> list[dict]:
    """Findings as stored JSON."""
    return [f.as_dict() for f in findings]


def _pin(previous: str | None) -> str:
    """The park's pin of the text it leaves in place (``NO_TEXT`` when the file holds none)."""
    return NO_TEXT if previous is None else value_hash(previous)


def _ref(project: ProjectRef, row: Row, refs=None):
    """The language file of *row*, or None when the settings no longer list it."""
    refs = refs if refs is not None else runner._refs(project)  # noqa: SLF001 - one rule for which files are written
    return refs.get((row.resource, row.locale))


def stage(store: HoldingStore, project: ProjectRef, pairs, run_id: str, writer: str = WRITER_RUN,
          create_missing: bool = False) -> list[tuple[int | None, str | None]]:
    """Store the answers of one request in one transaction.

    *pairs* are ``(work item, engine result)``. Returns, in order,
    ``(row id, None)``, or ``(None, why)`` for an answer a broken rule table
    stops (it stays to do, as before).
    """
    rows: list[StagedAnswer] = []
    slots: list[tuple[int | None, str | None]] = []
    for item, result in pairs:
        parked = result.status == eb.PARKED
        answer = result.meta.get("answer") if parked else result.value
        value, extra = None, {}
        if answer is not None:
            try:
                value, extra = runner.post_edited(project, item, answer)
            except script_edit.RulesError as exc:
                # An answer to be written must be post-edited; a parked one is only kept, so it goes without its text.
                if not parked:
                    slots.append((None, f"rules: {exc}"))
                    continue
        if create_missing:
            extra = {**extra, "create_missing": True}
        # An identical answer the ladder accepted (two asks, Latin script) travels with the row. It becomes a
        # remembered echo only once written (see process and _settle_echo). Fix: held in memory only, a stop
        # before the write parked it as english_copy on the next run.
        if not parked and result.meta.get("echo_accepted"):
            extra = {**extra, ECHO_ACCEPTED: True}
        # Which second try this answer is travels with the row too, so a stop before it is judged still counts it.
        if item.second_try is not None:
            extra = {**extra, second_tries.EXTRA_KEY: item.second_try.as_extra()}
        digest = result.meta.get("model_digest")
        version = result.meta.get("prompt_version") or PROMPT_VERSION
        # A translation-memory hit (hub.translate.tm_reuse) names the model that first made the value,
        # not the one loaded for this run, which never saw the string.
        model = result.meta.get("tm_model") or item.request.model
        # A value code kept as written (no model call, zero attempts) is a rule value, not a model's translation.
        provenance = runner.provenance_of(result, model, digest, version)
        rows.append(StagedAnswer(
            run_id=run_id, writer=writer, resource=item.ref.path, resource_name=item.resource_name, key=item.key,
            locale=item.locale, english=item.request.english, previous=item.previous, value=value,
            provenance=dataclasses.asdict(provenance), model=model, model_digest=digest,
            prompt_version=version, attempts=result.attempts, commit_extra=_plain(extra),
            state=HELD if parked else PENDING))
        slots.append((-1, None))
    ids = iter(store.stage(rows) if rows else [])
    return [(next(ids), why) if slot == -1 else (slot, why) for slot, why in slots]


def _plain(extra: dict) -> dict:
    """The extra write keywords as plain JSON (rule rows are a tuple)."""
    out = dict(extra)
    if "rule_rows" in out:
        out["rule_rows"] = list(out["rule_rows"])
    return out


def audit(project: ProjectRef, row: Row, ref=None, run_id: str | None = None) -> Verdict:
    """Judge *row* against the files as they are now. No model, nothing written.

    Stale when the English or the text on disk is no longer what the answer was
    made for; held when the write path's checks (accepted findings aside) or the
    plural-wording guard refuse it; refused when the file or text is gone.
    """
    ref = ref or _ref(project, row)
    if ref is None:
        return Verdict(REFUSED, reasons=("unknown_key",))
    try:
        found = judge(project, ref, row.key, row.locale, row.value, row.english_hash,
                      create_missing=bool(row.commit_extra.get("create_missing")),
                      resource_name=row.resource_name or None, run_id=run_id)
    except RefusedWrite as exc:
        return Verdict(REFUSED, reasons=tuple(exc.reasons) or (str(exc),))
    if not found.english_same:
        return Verdict(STALE, found.findings, current=found.current, reasons=(ENGLISH_CHANGED,))
    # A run or job may find its own answer already in the file (two IDs reading one entry, or a stop just after
    # the write). A preview accept or an adapt pass was shown one exact text, so any other text there is stale.
    already = row.writer in (WRITER_RUN, WRITER_JOB) and found.current == row.value
    if found.current != row.previous and not already:
        return Verdict(STALE, found.findings, current=found.current, reasons=(TEXT_CHANGED,))
    if found.blocking:
        return Verdict(HELD, found.findings, found.blocking, current=found.current)
    if found.singular:
        return Verdict(HELD, found.findings, singular=True, current=found.current)
    return Verdict(PASSED, found.findings, current=found.current)


def way_out_for(project: ProjectRef, row: Row, findings, ref=None) -> tuple[str, str | None]:
    """``(way out, repaired text)`` of an answer held on *findings*.

    ``repair`` only for repeated words whose collapsed text passes every check;
    ``review`` (a person decides) for repeated words without one and for a fixed
    number in a plural form; ``retry`` (the next run asks again) for the rest.
    """
    hold = hold_of(findings)
    if hold == HOLD_NUMBER_OUTSIDE:
        return REVIEW, None
    if hold != HOLD_REPEAT:
        return RETRY, None
    if row.value is None:
        return REVIEW, None
    ref = ref or _ref(project, row)
    resource = next((r for r in project.config.resources if r.name == row.resource_name), None)
    suggestion = collapse_repeat(row.value, row.locale, english=row.english,
                                 profile=(resource.profile if resource else None) or "generic",
                                 dnt_terms=project.config.dnt_terms, project=project.config.name)
    if suggestion is None or ref is None:
        return REVIEW, None
    try:
        check = judge(project, ref, row.key, row.locale, suggestion, row.english_hash,
                      create_missing=bool(row.commit_extra.get("create_missing")),
                      resource_name=row.resource_name or None)
    except RefusedWrite:
        return REVIEW, None
    # A repaired text that still fails anything is no suggestion.
    return (REVIEW, None) if check.blocking else (REPAIR, suggestion)


def _record_try(parking: ParkingLot, row: Row, reason: str | None, run_id: str) -> bool:
    """Record a failed second try with its text; False when *row* is a normal answer, which the caller parks.

    The first refusal stays the text's park (its answer, hold code and pinned text), so Problems and Accept as Is
    read it as before; only the try is added.
    """
    chance = row.commit_extra.get(second_tries.EXTRA_KEY)
    if not chance:
        return False
    parking.record_try(chance["park"], second_tries.entry(
        chance["id"], model=row.model, model_digest=row.model_digest, prompt_version=row.prompt_version,
        run_id=run_id, reason=reason))
    return True


def hold(project: ProjectRef, store: HoldingStore, parking: ParkingLot, row: Row, verdict: Verdict,
         run_id: str, ref=None) -> tuple[str, str]:
    """Keep a failed answer: record it as held and park it, so Problems and the next run see it."""
    sid = StringId(row.resource, row.key, row.locale)
    if verdict.singular:
        if _record_try(parking, row, HOLD_SINGULAR_KEPT, run_id):
            detail = t("engine.run.singular_kept")
        else:
            detail = runner.park_singular_kept(parking, sid, row.english, row.value, attempts=row.attempts,
                                               model=row.model, prompt_version=row.prompt_version, run_id=run_id,
                                               model_digest=row.model_digest, previous=verdict.current)
        store.set_verdict(row.id, HELD, VALIDATOR_VERSION, [], _dicts(verdict.soft()), HOLD_SINGULAR_KEPT, REVIEW)
        return runner.PARKED, detail
    hard = verdict.hard()
    way_out, suggestion = way_out_for(project, row, hard, ref)
    code = hold_of(hard)
    # A copy of the English fails no C2 check, so it is parked under its own reason.
    reason = eb.REASON_FINDINGS if hard else builder.ENGLISH_COPY
    # The pin only matters where Accept as Is exists.
    pin = _pin(verdict.current) if code == HOLD_REPEAT else None
    if not _record_try(parking, row, reason, run_id):
        parking.park(sid, row.english, reason, verdict.findings, attempts=row.attempts, model=row.model,
                     prompt_version=row.prompt_version, run_id=run_id, model_digest=row.model_digest,
                     answer=row.value, suggestion=suggestion, previous_hash=pin)
    why = ", ".join(verdict.blocking)
    store.set_verdict(row.id, HELD, VALIDATOR_VERSION, _dicts(hard), _dicts(verdict.soft()), code or why,
                      way_out, suggestion)
    return runner.PARKED, why


def hold_engine_park(project: ProjectRef, store: HoldingStore, parking: ParkingLot, row: Row,
                     result: eb.TranslateResult, run_id: str, ref=None) -> tuple[str, str | None]:
    """An answer the ladder itself gave up on: its held row gets its findings, and it is parked as before."""
    hard = [f for f in result.findings if f.severity == HARD]
    soft = [f for f in result.findings if f.severity != HARD]
    code = hold_of(result.findings)
    way_out, suggestion = way_out_for(project, row, result.findings, ref)
    reason = result.reason or "parked"
    if not _record_try(parking, row, reason, run_id):
        parking.park(StringId(row.resource, row.key, row.locale), row.english, reason, result.findings,
                     attempts=result.attempts, model=row.model, prompt_version=row.prompt_version, run_id=run_id,
                     # Recorded so a later run can tell an updated model under the same tag (release_held).
                     model_digest=row.model_digest,
                     # The rejected answer, kept for a held text only (the start of Write by Hand on Problems).
                     answer=result.meta.get("answer"), suggestion=suggestion,
                     previous_hash=_pin(row.previous) if code == HOLD_REPEAT else None,
                     # The format problems behind a 'format' park, so the park row says what failed.
                     problems=result.meta.get("problems"))
    store.set_verdict(row.id, HELD, VALIDATOR_VERSION, _dicts(hard), _dicts(soft), code or reason, way_out,
                      suggestion)
    return runner.PARKED, result.reason


def migrate(project: ProjectRef, store: HoldingStore, parking: ParkingLot, row: Row, verdict: Verdict,
            run_id: str, ref) -> tuple[str, str | None]:
    """Write a passed row through ``commit_value``, pinned to the text the audit saw; ``(outcome, detail)``."""
    extra = dict(row.commit_extra)
    # The row's echo mark is for this module; commit_value does not take it.
    extra.pop(ECHO_ACCEPTED, None)
    extra.pop(second_tries.EXTRA_KEY, None)
    if "rule_rows" in extra:
        extra["rule_rows"] = tuple(extra["rule_rows"])
    try:
        done = commit_value(project, ref, row.key, row.locale, row.value, Provenance(**row.provenance),
                            run_id=run_id, expect_previous=verdict.current, check_previous=True,
                            resource_name=row.resource_name or None, **extra)
    except RefusedWrite as exc:
        reasons = list(exc.reasons)
        # Saved between the audit and the write: the string is simply to do again.
        if CHANGED_SINCE_PLAN in reasons or BASE_CHANGED in reasons:
            store.set_stale(row.id, ", ".join(reasons))
            return runner.REFUSED, ", ".join(reasons)
        # The audit judges this too; the write path stays the last judge.
        if SINGULAR_LOST in reasons:
            return hold(project, store, parking, row,
                        Verdict(HELD, verdict.findings, singular=True, current=exc.previous), run_id, ref)
        store.set_refused(row.id, reasons or [str(exc)])
        return runner.REFUSED, ", ".join(reasons) or str(exc)
    # Remembered before the row is closed: a stop between the two leaves a waiting row that settles it again,
    # never a written text whose acceptance is lost.
    _settle_echo(project, row, True)
    store.set_migrated(row.id)
    return (runner.WRITTEN if done.changed else runner.UNCHANGED), None


def _settle_echo(project: ProjectRef, row: Row, written: bool) -> None:
    """Save the row's provisional echo acceptance when its text was written; drop it otherwise (gate held it)."""
    echoes = EchoStore.for_project(project.root)
    sid = StringId(row.resource, row.key, row.locale)
    if written:
        echoes.promote(sid, row.english)
    else:
        echoes.discard(sid, row.english)


def process(project: ProjectRef, store: HoldingStore, parking: ParkingLot, row: Row, run_id: str,
            ref=None) -> tuple[str, str | None]:
    """Audit one waiting row, then write it or keep it; ``(outcome, detail)`` in a run's own words.

    A second try the write refused (not because the text changed meanwhile) is used up like a failed one, so it
    is not sent again on every run.
    """
    outcome, detail = _process(project, store, parking, row, run_id, ref)
    if outcome == runner.REFUSED and not {CHANGED_SINCE_PLAN, BASE_CHANGED} & set((detail or "").split(", ")):
        _record_try(parking, row, detail, run_id)
    return outcome, detail


def _process(project: ProjectRef, store: HoldingStore, parking: ParkingLot, row: Row, run_id: str,
             ref) -> tuple[str, str | None]:
    """``process`` without the second-try record."""
    ref = ref or _ref(project, row)
    # The write gate must see the row's acceptance, whether this process or a stopped one staged it.
    if row.commit_extra.get(ECHO_ACCEPTED):
        EchoStore.for_project(project.root).provisional(StringId(row.resource, row.key, row.locale), row.english)
    verdict = audit(project, row, ref, run_id)
    if verdict.state == STALE:
        _settle_echo(project, row, False)
        store.set_stale(row.id, ", ".join(verdict.reasons))
        # The write path's own code, so every caller words it as before.
        return runner.REFUSED, CHANGED_SINCE_PLAN
    if verdict.state == REFUSED:
        _settle_echo(project, row, False)
        store.set_refused(row.id, verdict.reasons)
        return runner.REFUSED, ", ".join(verdict.reasons)
    if verdict.state == HELD:
        # Held by the gate: the ladder's acceptance must not outlive the hold.
        _settle_echo(project, row, False)
        return hold(project, store, parking, row, verdict, run_id, ref)
    store.set_verdict(row.id, PASSED, VALIDATOR_VERSION, [], _dicts(verdict.soft()))
    outcome, detail = migrate(project, store, parking, row, verdict, run_id, ref)
    # Migrate's own gate still saw the provisional acceptance; it is kept only when the text reached the file.
    _settle_echo(project, row, outcome in (runner.WRITTEN, runner.UNCHANGED))
    return outcome, detail


def settle(project: ProjectRef, store: HoldingStore, parking: ParkingLot, item, result: eb.TranslateResult,
           run_id: str, create_missing: bool = False, pool=None,
           staged: tuple[int | None, str | None] | None = None) -> tuple[str, str | None]:
    """One answer of a run, from arrival to the file or the held list; ``(outcome, detail)``.

    *staged* is the answer's entry from ``stage`` when the run stored its whole
    request at once; None stores it here. *pool* (the run's nearby texts) gets
    each value written, so later requests of the run can show it.
    """
    row_id, why = staged or stage(store, project, [(item, result)], run_id, create_missing=create_missing)[0]
    if row_id is None:
        # A broken rule table stops this string (never "no rules"); it stays to do for a later run. A second try
        # is not recorded either: the rule table, not the answer, was at fault.
        return runner.REFUSED, why
    row = store.get(row_id)
    if result.status == eb.PARKED:
        return hold_engine_park(project, store, parking, row, result, run_id, item.ref)
    outcome, detail = process(project, store, parking, row, run_id, item.ref)
    # The value on disk now passed the ladder and the audit: a trusted neighbor for the rest of the run.
    if pool is not None and outcome in (runner.WRITTEN, runner.UNCHANGED):
        pool.offer(item.resource_name, item.locale, item.key, row.value, fresh=True)
    return outcome, detail


def recover(project: ProjectRef, store: HoldingStore, run_id: str) -> list[tuple[Row, str, str | None]]:
    """Write what stopped processes left waiting, and judge held answers again after the checks changed.

    No model is involved. A waiting row is audited under today's checks and
    written or held. A held row judged by an older validator is audited again:
    one that passes now is written (still pinned to its English and the text on
    disk); one that still fails keeps its new findings. Returns
    ``(row, outcome, detail)`` for every row written, refused or newly held.
    """
    rows = store.pending(mine_only=False)
    old = store.held(validator_older_than=VALIDATOR_VERSION)
    # Nothing waiting: no file of the project is read.
    if not rows and not old:
        return []
    parking = ParkingLot.for_project(project.root)
    refs = runner._refs(project)  # noqa: SLF001 - one rule for which files are written
    out: list[tuple[Row, str, str | None]] = []
    for row in rows:
        # A waiting row always has a text; one without it cannot be written and is closed.
        if row.value is None:
            store.set_refused(row.id, ["no_answer"])
            continue
        outcome, detail = process(project, store, parking, row, run_id, _ref(project, row, refs))
        out.append((row, outcome, detail))
    for row in old:
        # A park without an answer has nothing to judge again.
        if row.value is None:
            continue
        ref = _ref(project, row, refs)
        verdict = audit(project, row, ref, run_id)
        if verdict.state == PASSED:
            outcome, detail = migrate(project, store, parking, row, verdict, run_id, ref)
            out.append((row, outcome, detail))
        elif verdict.state == HELD:
            hard = verdict.hard()
            way_out, suggestion = ((REVIEW, None) if verdict.singular else way_out_for(project, row, hard, ref))
            # No new park: the one made when it was first held still lists it.
            store.set_verdict(row.id, HELD, VALIDATOR_VERSION, _dicts(hard), _dicts(verdict.soft()),
                              HOLD_SINGULAR_KEPT if verdict.singular else hold_of(hard) or ", ".join(verdict.blocking),
                              way_out, suggestion)
        elif verdict.state == STALE:
            store.set_stale(row.id, ", ".join(verdict.reasons))
        else:
            store.set_refused(row.id, verdict.reasons)
    return out


__all__ = ["ENGLISH_CHANGED", "TEXT_CHANGED", "Verdict", "WRITER_ADAPT", "WRITER_JOB",
           "WRITER_PREVIEW", "WRITER_RUN", "audit", "hold", "migrate", "process", "recover", "settle", "stage",
           "way_out_for"]
