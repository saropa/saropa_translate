"""Always remove broken translations: the user's setting, carried out (contract C12 points 1-2, 2026-12-13).

With the shared setting ``always_remove_broken`` on (``hub.memory.removals``, default off), a stored
value that fails a hard check is removed from the project's language file as soon as a check finds it,
so the app shows US English there. With it off nothing here writes: only the owner's click removes.

Which values: a present value with a hard finding whose level is ``translated`` or ``failed``. Never an
approved value (``blind_approved``, ``native_approved``), an ``outdated`` or ``blocked`` one, and never a
protected value (the owner's own or a reviewed text): plan 8.2 says those get a finding for the owner and
are never invalidated automatically. A finding the owner accepted ("It's Fine") is no finding here
(``levels.collect`` already drops it).

How (C12 transitions table, nothing new): a value not yet recorded as failed first gets its ``fail``
record (actor ``validator``, the check ids as finding id); then ``commit_value`` removes it, which writes
``remove_failed`` with the bad text kept in history, a backup and an end-of-run check. Every record of one
pass shares one action id starting with ``always-remove-``, so the ledger (``removals.ledger``) counts it
as the setting's, not a click's.

Writes only into a project whose changes the owner allowed; the caller checks the gate
(``hub.write.approval``) before :func:`remove`, as every ``levels`` action does.
"""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from pathlib import Path

from hub.memory import levels as lv
from hub.memory import removals
from hub.memory.protected import ProtectedStore

from .levels import Outcome, Row, _refs

# Levels a broken value is removed from; approved, outdated and blocked values are left for the owner.
SOURCES = ("translated", "failed")
# The C12 actor of the fail record (detection) and the reason both records carry.
VALIDATOR = "validator"
ACTOR_NAME = "always-remove-broken"
REASON = "always remove broken translations (setting on)"


def candidates(rows: Iterable[Row], protected: ProtectedStore) -> tuple[list[Row], list[tuple[Row, str]]]:
    """``(rows to remove, rows with a hard finding left alone and why)``.

    The left-alone list lets a screen say why a broken text is still in the file (approved, protected...).
    """
    take: list[Row] = []
    left: list[tuple[Row, str]] = []
    for row in rows:
        # Only a present value with a hard finding is broken.
        if row.value is None or not row.findings:
            continue
        if row.level not in SOURCES:
            left.append((row, f"level {row.level}: left for the owner"))
        elif protected.protection(row.sid) is not None:
            left.append((row, "protected (the owner's own or a reviewed text): left for the owner"))
        else:
            take.append(row)
    return take, left


def new_action_id() -> str:
    """An action id the removal ledger reads as the setting's."""
    return removals.SETTING_ACTION_PREFIX + uuid.uuid4().hex


def remove(rows: Iterable[Row], project, *, store: lv.LevelStore | None = None,
           action_id: str | None = None) -> Outcome:
    """Remove each row's value through WS09; one action id for the pass.

    *project* is a ``hub.write.commit.ProjectRef``. A refusal (a concurrent change, a level the rules do
    not allow) is reported per row, never forced. A ``fail`` record already written stays when the
    removal after it is refused: the value is failed either way.
    """
    from hub.memory.provenance import Provenance  # noqa: PLC0415 - write path only
    from hub.validate import VALIDATOR_VERSION  # noqa: PLC0415
    from hub.write.commit import ProjectRef, RefusedWrite, commit_value, end_run, is_read_only  # noqa: PLC0415

    if not isinstance(project, ProjectRef):
        raise TypeError("remove needs a hub.write.commit.ProjectRef")
    out = Outcome(action_id=action_id or new_action_id())
    rows = list(rows)
    # Same rule as levels apply: a read-only project is never written, whoever asks.
    if is_read_only(project.root):
        out.refused += [(row, f"{project.name} is read only (protected); nothing is written into it") for row in rows]
        return out
    store = store or lv.LevelStore.for_project(Path(project.root))
    # The setting is the owner's standing choice, so the removal is the owner's (as levels clear writes it).
    owner = Provenance(tier="manual", engine=None, model=None, model_digest=None, prompt_version=None,
                       validator_version=VALIDATOR_VERSION, actor="owner")
    ref_of = _refs(project)
    run_id = f"always-remove-{out.action_id[-12:]}"
    try:
        for row in rows:
            try:
                # Detection first: a value not recorded as failed gets its fail record, so the removal
                # after it is C12's remove_failed (finding id required, bad text kept in history).
                if store.level(row.sid, initial="translated") != "failed":
                    store.transition(row.sid, lv.FAIL, VALIDATOR, ACTOR_NAME, reason=REASON,
                                     finding_id=",".join(row.findings), action_id=out.action_id,
                                     value_before=row.value, value_after=row.value, initial="translated")
                commit_value(project, ref_of[(row.resource, row.locale)], row.key, row.locale, None, owner,
                             run_id=run_id, reason=REASON, action_id=out.action_id)
                out.done.append(row)
            except (lv.TransitionRefused, RefusedWrite) as exc:
                out.refused.append((row, str(exc)))
            except KeyError:
                # The language file is not in the settings any more: nothing to write.
                out.refused.append((row, f"{row.resource} is not a language file of the project settings"))
    finally:
        # Verify every removal and restore on a mismatch (WS09 task 4).
        end_run(run_id)
    return out
