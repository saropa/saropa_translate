"""Parked strings: what the ladder could not translate safely (hub plan 3.9 step 5).

A parked string is not written. The app keeps showing its English fallback
through its normal runtime path, and the string waits in the review queue.
Each park appends one record to ``<project>/.saropa/translate/parked.jsonl``
through the stores' append-only JSON-lines helper (WS09 ``memory._jsonl``:
sorted keys, union-merge friendly, a bad line stops the read loudly).

A later run that translates the string appends nothing here; ``open_parks``
reports only the newest record per string whose English is unchanged, so a
changed source drops its old park from the queue without deleting history.

Additive record fields (schema stays ``parked.v1``; older records lack them and
are read as before):

* ``hold``: a stable code naming why a run may hold the text back instead of
  sending the same request again (``HOLD_NUMBER_OUTSIDE``). Fix (owner-approved
  hardening): the hold used to be recognized by the end of the finding's
  English detail, so rewording that sentence would have sent every held text
  again. Only the code is read now; ``LEGACY_OUTSIDE_FIX`` keeps records
  written before the code readable.
* ``model_digest``: the digest of the model that answered, when the backend
  reported one, so an updated model under the same tag is told apart
  (``runner.release_held``).
* ``answer``: the model's whole rejected answer, kept only on a held park
  (``hold`` set; null otherwise), so Audit > Problems can start a hand edit
  from it with the fixed number taken out (``icu.without_fixed_number``,
  run-dry.v1 ``held[].draft``). A run never writes it as a translation; only a
  person's Accept as Is (``set --accept-held``) does, for ``HOLD_SINGULAR_KEPT``
  and ``HOLD_REPEAT``.
* ``previous_hash``: on a ``HOLD_SINGULAR_KEPT`` or ``HOLD_REPEAT`` park, the
  hash of the text on disk the refusal kept (null otherwise, and absent from
  older records), so Accept as Is refuses once that text changed since the
  park. ``NO_TEXT`` when the file held no text.
* ``suggestion``: on a ``HOLD_REPEAT`` park, the answer with the repeated words
  said once, already re-checked (null when no clean one exists). It is the
  start of Write by Hand; a run never writes it.
* ``tries``: the second tries already made for this park (``second_tries``), one
  ``{id, time, model, model_digest, prompt_version, run_id, reason}`` each.
  Absent: not tried yet. Each failed try appends the park again with the try
  added (``record_try``), so the newest record holds them all.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from hub.project_folder import project_folder
from hub.memory import _jsonl, provenance
from hub.memory._common import StringId, new_id, ordered, utc_now, value_hash
from hub.validate import HARD, Finding
from hub.validate.icu import outside_case

FILE = "parked.jsonl"
SCHEMA = "parked.v1"
# The hold code of a text whose only hard findings are icu.exact_form_shared in the number-outside case: the
# model wrote a fixed number into a plural form that is also shown for other counts, again after the one retry.
# Stable: stored in park records and compared as is; never reworded.
HOLD_NUMBER_OUTSIDE = "plural_number_outside"
# The hold code of a text whose engine answer the write path refused because it worded a plural "one" (or
# "zero", "two") form exactly like "other" over an old text with words of its own (commit.SINGULAR_LOST). The
# same request gives the same answer, so it is not sent again until the English, model or prompt changes.
# Stable: stored in park records and compared as is; never reworded.
HOLD_SINGULAR_KEPT = "plural_singular_kept"
# The hold code of a text whose only hard findings are repeated words (loop.echo, loop.run, loop.adjacent), again after the retry
# that named the defect: the same request repeats the same loop. A person repairs it, keeps it as it is (a correct
# text the check misreads) or asks again. Stable: stored in park records and compared as is; never reworded.
HOLD_REPEAT = "repeated_words"
# Every hold code a run honors (runner.held_reason); a park with another code, or none, is asked again.
HOLD_CODES: frozenset[str] = frozenset({HOLD_NUMBER_OUTSIDE, HOLD_SINGULAR_KEPT, HOLD_REPEAT})
# The holds whose kept answer a person may write as it is (Accept as Is).
ACCEPTABLE_HOLDS: frozenset[str] = frozenset({HOLD_SINGULAR_KEPT, HOLD_REPEAT})
# The checks of a repeated-words hold.
LOOP_IDS: frozenset[str] = frozenset({"loop.echo", "loop.run", "loop.adjacent"})
# ``previous_hash`` of a park over a text the file did not hold, so Accept as Is can tell it is still absent.
NO_TEXT = "none"
# The check whose number-outside case is held.
_SHARED_CHECK = "icu.exact_form_shared"
# Frozen copy of the detail ending that marked the number-outside case before park records carried ``hold``
# (validate.icu.OUTSIDE_FIX as it was then). Read only for those older records; it must never follow a later
# rewording of OUTSIDE_FIX, or the older records would stop matching and their texts would be sent again.
LEGACY_OUTSIDE_FIX = "the number is written outside it, so write only the words, with no number"


def hold_of(findings: Sequence[Finding]) -> str | None:
    """The hold code for a park with these *findings*, or None when a run should simply ask again.

    Only when there is at least one hard finding and every hard finding is
    a repeated word (``HOLD_REPEAT``), or every one is the number-outside case
    of ``icu.exact_form_shared`` (``icu.outside_case``, decided in the same
    process that made the findings, so its wording and the check's always
    agree).
    """
    hard = [f for f in findings if f.severity == HARD]
    # Nothing hard: no hold applies.
    if not hard:
        return None
    if all(f.check_id in LOOP_IDS for f in hard):
        return HOLD_REPEAT
    # Any other hard defect is not this case: the run asks again as for any park.
    return HOLD_NUMBER_OUTSIDE if all(outside_case(f) for f in hard) else None


def tries_of(record: Mapping | None) -> list[dict]:
    """The second tries a park record names; empty for a record from before the field (not tried yet)."""
    tries = (record or {}).get("tries")
    return [one for one in tries if isinstance(one, Mapping)] if isinstance(tries, list) else []


def loop_ids_of(record: Mapping) -> list[str]:
    """The repeated-word checks a stored park record names, each once, sorted."""
    return sorted({f.get("check_id") for f in record.get("findings") or []
                   if isinstance(f, Mapping) and f.get("check_id") in LOOP_IDS})


def hold_in(record: Mapping) -> str | None:
    """The hold code a stored park record stands for, older records included.

    A record with a ``hold`` field is read by that field alone (null means no
    hold). A record from before the field is read by its findings: only
    hard ``icu.exact_form_shared`` findings, each ending in the frozen
    ``LEGACY_OUTSIDE_FIX``.
    """
    # New records: the stable code decides, whatever the finding's sentence says.
    if "hold" in record:
        return record.get("hold") or None
    hard = [f for f in record.get("findings") or [] if isinstance(f, Mapping) and f.get("severity") == HARD]
    legacy = bool(hard) and all(f.get("check_id") == _SHARED_CHECK
                                and str(f.get("detail") or "").endswith(LEGACY_OUTSIDE_FIX) for f in hard)
    return HOLD_NUMBER_OUTSIDE if legacy else None


@dataclass(frozen=True)
class ParkingLot:
    """The parked-strings store of one project."""

    path: Path

    @classmethod
    def for_project(cls, project_root: Path) -> ParkingLot:
        """``<project>/.saropa/translate/parked.jsonl``."""
        return cls(project_folder(project_root) / FILE)

    def park(self, sid: StringId, english: str, reason: str, findings: Sequence[Finding], *, attempts: int,
             model: str | None, prompt_version: str, run_id: str, model_digest: str | None = None,
             answer: str | None = None, hold: str | None = None, previous_hash: str | None = None,
             suggestion: str | None = None, problems: str | None = None) -> dict:
        """Append one park record and return it.

        *problems* is the comma-joined format problem codes that failed the answer (``ladder`` meta
        ``problems``). A 'format' park has no finding to explain it, so without this the reason could not be
        debugged; the field is written only when given, so other records keep their old shape.

        ``hold`` is always written (null when no hold applies), so a reader
        never falls back to the legacy sentence match for a new record.
        *answer* is stored only when a hold applies: that is the one case a
        screen offers it back for a hand edit, so other parks do not grow.
        *hold* names the hold code when the caller decided it (the write
        path's refusal, ``HOLD_SINGULAR_KEPT``); else it follows *findings*.
        *previous_hash* is the hash of the text on disk the park leaves in
        place, kept on a held park only (Accept as Is compares it).
        """
        # A code the caller decided wins; the findings decide otherwise (the number-outside case).
        hold = hold or hold_of(findings)
        record = {
            "schema": SCHEMA, "id": new_id(), "time": utc_now(), **sid.fields(),
            "source_hash": value_hash(english), "reason": reason,
            "findings": [f.as_dict() for f in findings], "attempts": attempts,
            "model": model, "model_digest": model_digest or None, "prompt_version": prompt_version,
            "run_id": run_id, "hold": hold, "answer": answer if hold and answer else None,
            # Only a held park is offered back for writing, so only it pins the text it would replace.
            "previous_hash": previous_hash if hold else None,
        }
        # Only the repeated-words hold has a repaired text to start from; other records keep their old shape.
        if hold == HOLD_REPEAT:
            record["suggestion"] = suggestion
        # Additive: only a park that carries problem codes gets the field.
        if problems:
            record["problems"] = problems
        _jsonl.append_record(self.path, record)
        return record

    def record_try(self, park: Mapping, tried: Mapping) -> dict:
        """Append *park* again with the failed second try *tried* (``second_tries.entry``) added; returns the record.

        Everything else stays as it was, the time included: the answer a person
        may accept and the text it is pinned to are still the first refusal's, and
        ``kept_text_refusal`` places that time in the text's history. ``ordered``
        puts records of one time in file order, so this one is the newest.
        """
        record = {**park, "id": new_id(), "tries": [*tries_of(park), dict(tried)]}
        _jsonl.append_record(self.path, record)
        return record

    def records(self) -> list[dict]:
        """Every park record in file order (StoreReadError on a damaged line)."""
        return _jsonl.read_records(self.path)

    def open_parks(self, current_hashes: dict[tuple[str, str, str], str] | None = None) -> list[dict]:
        """Newest park per string; with *current_hashes*, only those whose English is unchanged."""
        newest: dict[tuple[str, str, str], dict] = {}
        # Fix (third review round, self-review): file order was taken as time order here too, so after a union merge
        # an older park could stand for the text. ordered() sorts by time, then file order, as newest_parks does.
        for rec in ordered(self.records()):
            newest[(rec["resource"], rec["key"], rec["locale"])] = rec
        out = []
        for ident, rec in sorted(newest.items()):
            # A changed English means the park is about an old source.
            if current_hashes is not None and current_hashes.get(ident) != rec.get("source_hash"):
                continue
            out.append(rec)
        return out


def newest_parks(root, strict: bool = False) -> dict[tuple[str, str, str], dict]:
    """The newest park record per (resource, key, locale).

    Fix (third review round, item 4): the runner and ``set --accept-held``
    each took the last park in file order as the newest, but after a union
    merge file order is not time order, so an older answer could be judged
    or written. ``ordered`` sorts by time, then file order (the same rule
    the provenance history uses). Public so the dry run's held rows, the
    run and ``set`` share one reading instead of a private runner helper.

    A damaged store must not stop a run (*strict* False: read as no parks,
    the only cost is that a held text is asked once more). ``set`` passes
    *strict* True so an unreadable store is reported, not taken as "no
    held answer".
    """
    newest: dict[tuple[str, str, str], dict] = {}
    try:
        records = ParkingLot.for_project(root).records()
    except Exception:  # noqa: BLE001 - StoreReadError or OSError
        # Strict callers report the failure themselves; a run reads it as no parks (see above).
        if strict:
            raise
        return newest
    for rec in ordered(records):
        # Ordered by time, so a later record replaces an earlier one.
        newest[(rec.get("resource"), rec.get("key"), rec.get("locale"))] = rec
    return newest


# Why Accept as Is (``set --accept-held``) cannot write a held answer, as stable codes. One function decides
# (accept_held_refusal) for both ``set`` and the dry run's held rows (run-dry.v1 ``held[].acceptable_reason``), so
# Audit > Problems never offers a click the write would refuse. Stable: the extension words each code; never reworded.
ACCEPT_NO_ANSWER = "no_answer"
ACCEPT_TEXT_CHANGED = "text_changed"
ACCEPT_TEXT_UNKNOWN = "text_unknown"
ACCEPT_ENGLISH_CHANGED = "english_changed"
# The held answer fails both repeated-word checks; one acceptance can only waive one, so a person writes it.
ACCEPT_TWO_REPEATS = "two_repeats"
# Every code accept_held_refusal can return. Rule 7.11: each needs a hub held_why line and a dashboard held_blocked
# sentence naming its fix; test_held_reasons (AcceptRefusalStringTests) walks this tuple, so a new code without both fails a test.
ACCEPT_REFUSAL_CODES: tuple[str, ...] = (ACCEPT_NO_ANSWER, ACCEPT_TEXT_CHANGED, ACCEPT_TEXT_UNKNOWN,
                                         ACCEPT_ENGLISH_CHANGED, ACCEPT_TWO_REPEATS)
# Second harden pass, weak spot (b): how far before a park a provenance record must be stamped to count as the text
# the park kept. The two stores stamp utc_now separately, so a record written just after the park on a machine whose
# clock runs a little behind (or a merge from another machine) can carry a time slightly before the park. A record
# inside this window cannot be placed before or after the park, so nothing is written and Write by Hand is named.
# No real run writes a text and parks the same text within two seconds (a run sends each text once).
PARK_CLOCK_MARGIN = timedelta(seconds=2)


def _stamp(value: object) -> datetime | None:
    """The UTC time of a stored ``time`` field (utc_now's ISO form), or None when it is missing or unreadable."""
    # A missing or non-text time cannot be placed in the history at all.
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    # utc_now always writes Z; a time without a zone is read as UTC rather than as the machine's local time.
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _unpinned_text_refusal(project_root: Path, sid: StringId, park: Mapping, current: str | None) -> str | None:
    """For a park without ``previous_hash``: None when the text on disk is the one it kept, else a refusal code.

    The park predates the pin, so its provenance history stands in: the
    text the park kept is the newest record (``_common.ordered``: by time,
    then file order) stamped at least ``PARK_CLOCK_MARGIN`` before the park.
    A record stamped at or after the park is a newer write over that text
    (``ACCEPT_TEXT_CHANGED``); one stamped inside the margin cannot be placed
    (``ACCEPT_TEXT_UNKNOWN``). With no record before the park a later save
    cannot be ruled out (``ACCEPT_TEXT_UNKNOWN``). A save outside the tool
    leaves no record but changes the hash, so the text on disk must still be
    that record's text.
    """
    parked_at = _stamp(park.get("time"))
    # A park without a readable time cannot be placed in the history: no record can be said to be from before it.
    if parked_at is None:
        return ACCEPT_TEXT_UNKNOWN
    before = None
    # A record at or after the park (definite: a newer write) and one that cannot be placed (unknown) are both
    # looked for over the whole history, so a definite later write is named even when an unclear one comes first.
    after = unclear = False
    # Fix (second harden pass, item 4): file order was taken as time order, but after a union merge it is not, so
    # the "newest record before the park" could be an older one. ordered() sorts by time, then file order.
    for rec in ordered(provenance.history(project_root, sid)):
        stamped = _stamp(rec.get("time"))
        # A record that cannot be placed in time could be after the park: nothing is written on a guess.
        if stamped is None:
            unclear = True
        # Same instant or later: the two stores cannot say which came first, so it counts as a newer word on the text.
        elif stamped >= parked_at:
            after = True
        # Inside the clock margin: possibly written after the park on a clock running behind (weak spot b).
        elif parked_at - stamped < PARK_CLOCK_MARGIN:
            unclear = True
        else:
            # Ordered by time, so the last record kept here is the newest one safely before the park.
            before = rec
    # A newer write over the text the park kept: the answer was not judged against it.
    if after:
        return ACCEPT_TEXT_CHANGED
    # A record that may be from after the park: what the park kept cannot be told, so nothing is written.
    if unclear:
        return ACCEPT_TEXT_UNKNOWN
    # No record from before the park: what the park kept is unknown, so a later save cannot be ruled out.
    if before is None:
        return ACCEPT_TEXT_UNKNOWN
    # The text on disk is not the one the tool last wrote: it was saved outside the tool since.
    if current is None or value_hash(current) != before.get("value_hash"):
        return ACCEPT_TEXT_CHANGED
    return None


def kept_text_refusal(project_root: Path, sid: StringId, park: Mapping, current: str | None) -> str | None:
    """None when *current* (the text on disk now) is the text *park* left in place, else ``ACCEPT_TEXT_CHANGED`` or
    ``ACCEPT_TEXT_UNKNOWN``.

    Fix (third review round, item 3): only the one-item plural hold was
    judged, so a fixed-number hold over an unchanged text was labeled "Text
    in the file" rather than "Kept text". Split out of accept_held_refusal so
    the dry run's held rows judge every hold the same way: by the park's pin
    (``previous_hash``, written on held parks of the write path), else by the
    provenance history (parks from before the pin, and parks of the
    fixed-number hold, which are written without one).
    """
    pinned = park.get("previous_hash")
    # The file held no text when the answer was held: it must still hold none.
    if pinned == NO_TEXT:
        return None if current is None else ACCEPT_TEXT_CHANGED
    # A park with its pin: the text on disk must still be the one the park kept.
    if pinned:
        return None if current is not None and value_hash(current) == pinned else ACCEPT_TEXT_CHANGED
    # Fix (review): a park without the pin was judged by the English alone, so a hand edit saved after the park was
    # overwritten. Its provenance history stands in for the missing pin.
    return _unpinned_text_refusal(project_root, sid, park, current)


def accept_held_refusal(project_root: Path, sid: StringId, park: Mapping | None, english: str | None,
                        current: str | None) -> str | None:
    """Why Accept as Is cannot write the answer of *park* now (an ``ACCEPT_*`` code), or None when it can.

    *park* is the newest park of the text, *english* the English the file's
    source holds now (None when it has none) and *current* the text the
    language file holds now (None when it holds none). Second harden pass,
    item 2: ``set`` ran this check only at the click, so the screen offered
    Accept as Is where it would always refuse. ``set --accept-held`` and the
    dry run's held rows both call this one function.

    Order: an answer to accept, then the text on disk (its pin, or the
    history standing in for an older park), then the English. The text
    comes before the English so the card can say whether the text it shows
    is the one the park kept, whichever else changed.
    """
    # No park, another hold or none, or an older park without its answer: nothing to accept.
    if park is None or hold_in(park) not in ACCEPTABLE_HOLDS or not park.get("answer"):
        return ACCEPT_NO_ANSWER
    # A repeated-words answer is written by accepting its one finding, so there must be exactly one.
    if hold_in(park) == HOLD_REPEAT and len(loop_ids_of(park)) != 1:
        return ACCEPT_TWO_REPEATS if loop_ids_of(park) else ACCEPT_NO_ANSWER
    refusal = kept_text_refusal(project_root, sid, park, current)
    # The text on disk is not (or cannot be shown to be) the one the park kept: the answer was not judged against it.
    if refusal:
        return refusal
    # The answer was made for another English (or the English is gone): it may no longer say what the English says.
    if english is None or park.get("source_hash") != value_hash(english):
        return ACCEPT_ENGLISH_CHANGED
    return None
