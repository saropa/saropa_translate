"""Revert wrong-script texts to English in one run (``repair --revert-script``), no model.

Why: a model that wrote Korean or Japanese letters into a Hebrew or Arabic
text leaves hundreds of translations that no repair can mend and that only a
model run could replace. Until that run, the site is better served by the
English text than by a mix of scripts. Removing such a translation (``value
None``, decision D14) makes the app show English, so this is a bulk removal:

* only rows of the ``script_wrong`` kind with the hard check
  ``script.foreign_letters`` and no other script check besides
  ``script.wrong`` (a ``script.variant`` row is a variety problem, not a
  wrong script, and keeps its own handling);
* every removal goes through ``commit_value``, so a person's or an approved
  text is refused (never removed here), a backup is kept before the first
  write, and the run is one backup folder: ``restore --run`` is the Undo.

The write is one run and the document is the ``repair-apply.v1`` shape
(``written``, ``refused``, ``backup``) so the screen reads it like a Fix.
A second pick, ``revertable_repeats``, takes back repeated or runaway texts (``repair --revert-repeats``) that no
rule can collapse to a whole translation (``fixes.repeat_fix``): removing the value marks the text missing, so the
next translation run, which the owner starts with an explicit go-ahead, translates it again. No model runs here.

Ids are the project check's ``p-`` problem ids; nothing is guessed from an id
that no longer matches (stale ids are refused, as in ``engine.apply``).
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from hub.adapters import base as adapter_base
from hub.adapters import get as get_adapter
from hub.memory._common import StringId
from hub.memory.provenance import Provenance
from hub.memory.provenance import latest as prov_latest
from hub.validate import VALIDATOR_VERSION
from hub.write.backup import BackupError, RunBackup
from hub.write.commit import ProjectRef, RefusedWrite, commit_value, end_run

from . import engine, fixes, kinds

SCHEMA = "repair-revert.v1"
# Checks whose rows may be reverted: the hard foreign-letters check, with the soft wrong-script one beside it.
_HARD_CHECK = "script.foreign_letters"
_REVERT_CHECKS = frozenset({_HARD_CHECK, "script.wrong"})
# The level-history reason of a reverted text (stored text in English, like the other history reasons).
REASON = "revert to English (wrong script)"
# The level-history reason of a text reverted because it repeated words or ran on.
REPEAT_REASON = "revert to English (repeated or runaway text)"


def provenance() -> Provenance:
    """Provenance of a revert: fixed rules, no model, and the ``agent`` actor.

    Why not ``engine.provenance()`` (actor ``engine``): the level table lets only the owner or an agent acting at
    the user's direction clear a value (C12 ``clear``). The click is that direction, and the ``agent`` actor keeps
    the machine guards, so an approved or protected (person-written) text is refused, never removed here.
    """
    return Provenance(tier="rule", engine=engine.ENGINE_NAME, model=None, model_digest=None, prompt_version=None,
                      validator_version=VALIDATOR_VERSION, actor="agent")


def revertable(rows: Sequence[engine.Row]) -> list[engine.Row]:
    """The rows that hold letters of a wrong script and nothing else a script check says, in contract order."""
    out = [r for r in rows
           if r.kind == kinds.SCRIPT and _HARD_CHECK in r.checks and r.checks <= _REVERT_CHECKS]
    return sorted(out, key=lambda r: r.order)


def revertable_repeats(rows: Sequence[engine.Row]) -> list[engine.Row]:
    """The repeated or runaway texts no rule can collapse to a whole translation, in contract order.

    Why only these: a text whose repeat can be said once is mended by ``repair`` (a Fix, which keeps the
    translation); reverting it would throw good words away. Both lists read the same ``engine.candidate``, so a text
    is in exactly one of them.
    """
    out = []
    for r in rows:
        # Only repeated-word and length findings on the row: anything else wrong needs a person or another fix.
        if r.kind != kinds.GARBAGE or not r.checks <= engine.LOOP_CHECKS or r.entry.value is None:
            continue
        try:
            engine.candidate(r)
        except fixes.NoFix:
            out.append(r)
    return sorted(out, key=lambda r: r.order)


def preview(rows: Sequence[engine.Row], pick: Callable[[Sequence[engine.Row]], list[engine.Row]] = revertable) -> dict:
    """The ``repair-revert.v1`` document: the texts a revert would take back to English (reads only)."""
    return {"schema": SCHEMA, "reverts": [
        {"id": r.problem_id, "resource": r.ref.path, "key": r.entry.key, "locale": r.ref.locale,
         "english": r.entry.english, "before": r.entry.value or ""} for r in pick(rows)]}


def _gone(project: ProjectRef, row: engine.Row) -> bool:
    """True when the text's translation is no longer in its language file (the run-end re-read kept the removal)."""
    adapter = get_adapter(row.ref.adapter)
    try:
        # engine._source_of reads only .row of its argument: the English file whose keys include this text.
        source = engine._source_of(project, engine.Repair("", row, None))  # type: ignore[arg-type]  # noqa: SLF001
        entries = adapter.read(project.root, row.ref, source)
    except adapter_base.AdapterError:
        # An unreadable file cannot confirm the removal: it is not claimed.
        return False
    return next((e.value for e in entries if e.key == row.entry.key), None) is None


def apply(project: ProjectRef, rows: Sequence[engine.Row], select: Sequence[str], backup_root: Path, *,
          pick: Callable[[Sequence[engine.Row]], list[engine.Row]] = revertable, reason: str = REASON) -> dict:
    """Remove the selected translations through ``commit_value``; return the repair-apply.v1 document.

    *rows* must come from a fresh ``engine.scan``: an id whose text changed or
    stopped being a wrong-script text matches nothing and is refused as stale.
    *pick* chooses which rows a revert may take (wrong script, or repeated text) and *reason* is the history
    reason it records.
    Raises ``BackupError`` before the first write when no backup is possible.
    """
    by_id = {r.problem_id: r for r in pick(rows)}
    run_id = engine.new_run_id().replace("repair-", "revert-", 1)
    written: list[engine.Row] = []
    refused: list[dict] = []
    touched: set[tuple[str, str]] = set()
    for sel in dict.fromkeys(select):
        row = by_id.get(sel)
        # Not a wrong-script row now: the text changed, or the id was never one.
        if row is None:
            refused.append(engine.refusal(sel, engine.REFUSED_STALE))
            continue
        where = (row.ref.path, row.entry.key)
        # One language file serves several English files: the text is removed once.
        if where in touched:
            continue
        sid = StringId(row.ref.path, row.entry.key, row.ref.locale)
        try:
            # expect_previous: the text on disk must still be the one the person saw; a hand edit in between wins.
            commit_value(project, row.ref, row.entry.key, row.ref.locale, None, provenance(),
                         run_id=run_id, reason=reason, carry=prov_latest(project.root, sid) or {},
                         expect_previous=row.entry.value, check_previous=True)
        except RefusedWrite as exc:
            protected = any(r in engine._PROTECTED_REASONS for r in exc.reasons)  # noqa: SLF001
            refused.append(engine.refusal(sel, engine.REFUSED_PROTECTED if protected else engine.REFUSED_WRITE))
            continue
        except BackupError:
            # No backup, no write: before the first write the whole command stops; after it the earlier ones stand.
            if not written:
                end_run(run_id)
                raise
            refused.append(engine.refusal(sel, engine.REFUSED_WRITE))
            continue
        touched.add(where)
        written.append(row)
    report = end_run(run_id)
    # The run-end re-read put a text back: only removals still visible in the file are claimed.
    if not report.ok:
        kept = [r for r in written if _gone(project, r)]
        refused += [engine.refusal(r.problem_id, engine.REFUSED_WRITE) for r in written if r not in kept]
        written = kept
    backup = str(RunBackup(backup_root, project.name, run_id).folder.resolve()) if written else None
    return {"schema": engine.APPLY_SCHEMA, "written": [r.problem_id for r in written], "refused": refused,
            "backup": backup}

