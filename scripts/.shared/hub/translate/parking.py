"""Parked strings: what the ladder could not translate safely (hub plan 3.9 step 5).

A parked string is not written. The app keeps showing its English fallback
through its normal runtime path, and the string waits in the review queue.
Each park appends one record to ``<project>/.saropa-translate/parked.jsonl``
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
  person's Accept as Is (``set --accept-held``) does, for ``HOLD_SINGULAR_KEPT``.
* ``previous_hash``: on a ``HOLD_SINGULAR_KEPT`` park, the hash of the text on
  disk the refusal kept (null otherwise, and absent from older records), so
  Accept as Is refuses once that text changed since the park.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from hub.memory import _jsonl
from hub.memory._common import STATE_FOLDER, StringId, new_id, utc_now, value_hash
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
# Every hold code a run honors (runner.held_reason); a park with another code, or none, is asked again.
HOLD_CODES: frozenset[str] = frozenset({HOLD_NUMBER_OUTSIDE, HOLD_SINGULAR_KEPT})
# The check whose number-outside case is held.
_SHARED_CHECK = "icu.exact_form_shared"
# Frozen copy of the detail ending that marked the number-outside case before park records carried ``hold``
# (validate.icu.OUTSIDE_FIX as it was then). Read only for those older records; it must never follow a later
# rewording of OUTSIDE_FIX, or the older records would stop matching and their texts would be sent again.
LEGACY_OUTSIDE_FIX = "the number is written outside it, so write only the words, with no number"


def hold_of(findings: Sequence[Finding]) -> str | None:
    """The hold code for a park with these *findings*, or None when a run should simply ask again.

    Only when there is at least one hard finding and every hard finding is
    the number-outside case of ``icu.exact_form_shared`` (``icu.outside_case``,
    decided in the same process that made the findings, so its wording and
    the check's always agree).
    """
    hard = [f for f in findings if f.severity == HARD]
    # Any other hard defect is not this case: the run asks again as for any park.
    return HOLD_NUMBER_OUTSIDE if hard and all(outside_case(f) for f in hard) else None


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
        """``<project>/.saropa-translate/parked.jsonl``."""
        return cls(Path(project_root) / STATE_FOLDER / FILE)

    def park(self, sid: StringId, english: str, reason: str, findings: Sequence[Finding], *, attempts: int,
             model: str | None, prompt_version: str, run_id: str, model_digest: str | None = None,
             answer: str | None = None, hold: str | None = None, previous_hash: str | None = None) -> dict:
        """Append one park record and return it.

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
        _jsonl.append_record(self.path, record)
        return record

    def records(self) -> list[dict]:
        """Every park record in file order (StoreReadError on a damaged line)."""
        return _jsonl.read_records(self.path)

    def open_parks(self, current_hashes: dict[tuple[str, str, str], str] | None = None) -> list[dict]:
        """Newest park per string; with *current_hashes*, only those whose English is unchanged."""
        newest: dict[tuple[str, str, str], dict] = {}
        for rec in self.records():
            newest[(rec["resource"], rec["key"], rec["locale"])] = rec
        out = []
        for ident, rec in sorted(newest.items()):
            # A changed English means the park is about an old source.
            if current_hashes is not None and current_hashes.get(ident) != rec.get("source_hash"):
                continue
            out.append(rec)
        return out
