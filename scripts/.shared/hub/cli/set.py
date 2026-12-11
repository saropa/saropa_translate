"""``set`` subcommand: write one catalog value by hand through ``commit_value`` (WS09 task 7, hub plan 3.11).

Commands (``scripts/translate.py set ...``)::

    set <project> <key> <locale> "<value>" [--resource PATH]
    set <project> <key> <locale> "<value>" --accept-finding <finding-id> --reason "<text>"
    set <project> <key> <locale> --remove --reason "<text>"
    set <project> <key> <locale> --unaccept-finding <finding-id> [--reason "<text>"]
    set <project> <key> <locale> "<current value>" --keep-as-is [--reason "<text>"]
    set <project> <key> <locale> --accept-held [--answer-hash HASH] [--current-hash HASH] [--resource PATH]
        [--reason "<text>"] [--json]

``--accept-held`` (Audit > Problems' Accept as Is): writes the answer a run
held back with hold code ``plural_singular_kept`` (its one form worded like
"other" over an older text with words of its own; in a language whose words
for 1 rightly match "other" that answer is right). The value is the park's
``answer``, written as an owner write through ``commit_value``: the singular
guard is for engine writes only, and every validator still runs. Refused,
with nothing written, when the text has no such held answer, when
``--answer-hash`` is given and the newest held answer is not the one it
names (a newer park since the screen showed its answer), when the English
changed since the park (``source_hash``), or when the text on disk changed
since the park, or, with ``--current-hash``, since the screen showed it.
Parks made since ``previous_hash`` was added pin the text on disk by its
hash; an older park has no pin, so the text's provenance history stands in
(``parking.accept_held_refusal``, the same check the dry run's held rows
carry as ``acceptable``): the newest record stamped safely before the park
must be the text on disk now, and no record may follow the park (else, or
with no record at all, nothing is written and the line points to Write by
Hand on the same card). ``--answer-hash`` and ``--current-hash`` are
``hub.memory._common.value_hash`` of the answer and of the text the screen
showed (``sha256:`` and the hex SHA-256 of their exact UTF-8 bytes); the dry
run's held rows carry both (``answer_hash``, ``current_hash``) and Audit >
Problems sends them back unchanged, so only an answer a person saw is
written, over the text the person saw. The write keeps a backup, and
``--json`` names its ``backup_run`` for Undo.

``--keep-as-is`` (WS27 task 12, Review's Keep As Is, Design 9 and 5): the
owner confirms the text the file holds now, unchanged. ``commit_value``
re-judges it (``revalidate``): an outdated or failed text returns to
translated with the current English and base stamps, no bytes are written,
and the text is protected like any owner value. The value given must equal
the file's text, so a text changed since the screen showed it is refused.

``<project>`` is a registered project name or a folder holding
``.saropa/translate/`` (WS07 ``resolve_project``). A damaged manual value is
refused with the reason, exactly as a machine value is (plan 3.11,
invariant 12). The owner override ``--accept-finding`` needs ``--reason``
and is stored in ``protected.jsonl``; the value is then protected from the
next machine run. ``--unaccept-finding`` undoes that override for the value the
file holds now: it changes no catalog file, the finding is reported again, and
the protection the override had added to a machine value is lifted.

A read-only project (``target_paths.is_protected``, saropa_lints) is never
written: a value or a removal is refused, and "It's fine" on the value the
file holds now (``--accept-finding`` / ``--unaccept-finding``) is kept in the
tool's data folder instead, the same store ``findings accept`` uses
(``hub.health.labels.dismissal_store``), which the project check reads.

Any other project is written only when it is named by its registered name
and the owner approved changes to it (``hub.write.approval``); a folder path
or an unapproved project is refused before anything is read for writing.

Who runs it: a person at a terminal. Values typed here carry provenance
tier ``manual`` and actor ``owner``. Backups go to ``--backup-root`` or the
``%LOCALAPPDATA%`` default (plan 6.6).

``--json`` (plan 6b and 9.8, the screens' shared Undo): a value written,
removed or kept prints one ``set.v1`` document instead of its text lines
(docs/contracts/set.v1.md). It names ``backup_run``, the run whose backup
``restore <project> --run ID --apply`` undoes, so a screen can offer Undo
for exactly that write. A refusal still prints its text lines and exits 1.
"""
from __future__ import annotations

import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from hub.adapters import get as get_adapter
from hub.health import labels
from hub.l10n import t
from hub.memory._common import StringId, value_hash
from hub.memory._jsonl import StoreReadError
from hub.memory.provenance import Provenance
from hub.project_config import ConfigError
from hub.settings import registry
from hub.translate.parking import (
    ACCEPT_ENGLISH_CHANGED,
    ACCEPT_NO_ANSWER,
    ACCEPT_TEXT_CHANGED,
    ACCEPT_TEXT_UNKNOWN,
    ACCEPT_TWO_REPEATS,
    ACCEPTABLE_HOLDS,
    HOLD_REPEAT,
    accept_held_refusal,
    hold_in,
    loop_ids_of,
    newest_parks,
)
from hub.validate import VALIDATOR_VERSION
from hub.write.backup import BackupError
from hub.write.commit import ProjectRef, RefusedWrite, blocking_findings, commit_value, end_run, is_read_only

from . import _common

NAME = "set"
HELP = "write.set.help"
# Exit codes (WS07 _common): 0 written or unchanged, 1 refused, 2 usage or config error.
EXIT_OK, EXIT_REFUSED, EXIT_USAGE = _common.OK, _common.FAILED, _common.USAGE
# History reason of an Accept as Is without its own --reason (C12 asks a reason of owner writes over a failed text).
ACCEPT_HELD_REASON = "held answer accepted as is by the owner"
# The reason stored with the accepted finding of a repeated-words answer.
ACCEPT_REPEAT_REASON = "accepted as written on Problems"


def configure(parser) -> None:
    """Arguments of ``set``."""
    parser.add_argument("project", help=t("write.set.opt.project"))
    parser.add_argument("key", help=t("write.set.opt.key"))
    parser.add_argument("locale", help=t("write.set.opt.locale"))
    parser.add_argument("value", nargs="?", default=None, help=t("write.set.opt.value"))
    parser.add_argument("--resource", metavar="PATH", default=None, help=t("write.set.opt.resource"))
    parser.add_argument("--remove", action="store_true", help=t("write.set.opt.remove"))
    parser.add_argument("--accept-finding", dest="accept_finding", metavar="ID", default=None,
                        help=t("write.set.opt.accept_finding"))
    parser.add_argument("--unaccept-finding", dest="unaccept_finding", metavar="ID", default=None,
                        help=t("write.set.opt.unaccept_finding"))
    parser.add_argument("--reason", default=None, help=t("write.set.opt.reason"))
    parser.add_argument("--keep-as-is", dest="keep_as_is", action="store_true", help=t("write.set.opt.keep_as_is"))
    # Accept as Is on a held row: the value comes from the run's held answer, never from the command line.
    parser.add_argument("--accept-held", dest="accept_held", action="store_true", help=t("write.set.opt.accept_held"))
    # Fix (review): Accept as Is wrote the newest park's answer even when it was not the answer the screen showed
    # (a later run parked another one). The screen passes the hash of the answer it showed; a mismatch is refused.
    parser.add_argument("--answer-hash", dest="answer_hash", metavar="HASH", default=None,
                        help=t("write.set.opt.answer_hash"))
    # Second harden pass (weak spot d): the hash of the text the card showed beside the answer, so a text saved on
    # disk since the screen read it is never overwritten unseen.
    parser.add_argument("--current-hash", dest="current_hash", metavar="HASH", default=None,
                        help=t("write.set.opt.current_hash"))
    parser.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                        help=t("write.set.opt.backup_root"))
    # The screens' Undo needs the run id of the write; a person at a terminal keeps the text lines.
    parser.add_argument("--json", action="store_true", help=t("write.set.opt.json"))


def owner_provenance() -> Provenance:
    """Provenance of a value the owner typed (plan 11 tier ``manual``)."""
    return Provenance(tier="manual", engine=None, model=None, model_digest=None, prompt_version=None,
                      validator_version=VALIDATOR_VERSION, actor="owner")


def new_run_id() -> str:
    """A run id for one ``set`` call: time plus a short random part (a safe folder name)."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"set-{stamp}-{uuid.uuid4().hex[:8]}"


def _targets(project: ProjectRef, key: str, locale: str):
    """Locale refs of *locale* whose English source has *key* (for the resource choice)."""
    found = []
    for res in project.config.resources:
        adapter = get_adapter(res.adapter)
        refs = adapter.discover(project.root, res.cfg)
        sources = [r for r in refs if r.is_source]
        for ref in refs:
            # Only the requested locale's files can take the value.
            if ref.is_source or ref.locale != locale:
                continue
            for source in sources:
                # Read the English only: a missing locale file still names its path.
                if any(e.key == key for e in adapter.read(project.root, source, source)):
                    found.append(ref)
                    break
    return found


def _is_value_hash(text: str) -> bool:
    """True when *text* has the form ``value_hash`` gives: ``sha256:`` and 64 lowercase hex digits."""
    head, _, digest = text.partition(":")
    # Lowercase hex only: value_hash uses hexdigest, so any other spelling could never match.
    return head == "sha256" and len(digest) == 64 and all(c in "0123456789abcdef" for c in digest)


def _say(text: str) -> None:
    """One output line."""
    sys.stdout.write(text + "\n")


def _current_entry(project: ProjectRef, ref, key: str):
    """The adapter entry of *key* in the locale file (its English and value now); None when no English has it."""
    for res in project.config.resources:
        adapter = get_adapter(res.adapter)
        refs = adapter.discover(project.root, res.cfg)
        # Only the resource that owns this file can read it.
        if not any(r.path == ref.path and r.locale == ref.locale for r in refs):
            continue
        for source in (r for r in refs if r.is_source):
            for entry in adapter.read(project.root, ref, source):
                if entry.key == key:
                    return entry
    return None


def _current_value(project: ProjectRef, ref, key: str) -> str | None:
    """The value the locale file holds now for *key*; None when it has none."""
    entry = _current_entry(project, ref, key)
    # No entry and an entry without a translation both mean the file holds no value.
    return entry.value if entry is not None else None


# Refusal code of the shared check (parking.accept_held_refusal) -> the line ``set`` prints, each naming its fix.
_HELD_REFUSAL_LINES: dict[str, str] = {
    ACCEPT_NO_ANSWER: "write.set.held_none",
    ACCEPT_TEXT_CHANGED: "write.set.held_text_changed",
    ACCEPT_TEXT_UNKNOWN: "write.set.held_text_unknown",
    ACCEPT_ENGLISH_CHANGED: "write.set.held_english_changed",
    ACCEPT_TWO_REPEATS: "write.set.held_two_repeats",
}


def _held_answer(project: ProjectRef, ref, key: str, locale: str, answer_hash: str | None = None,
                 current_hash: str | None = None) -> tuple[str | None, str | None, str | None]:
    """Accept as Is: ``(answer, current text, refusal line)``; the refusal line is None when the answer may be written.

    The newest park of the text decides (``parking.newest_parks``: by time,
    then file order, the same reading the dry run's held rows use). *answer_hash*, when given,
    is the hash of the answer the person was shown; a newer park with
    another answer is refused, so an answer nobody saw is never written.
    *current_hash*, when given, is the hash of the text the card showed
    beside it; a text changed on disk since is refused, so an answer is
    never written over a text nobody saw. The rest (an answer to accept,
    the text the park kept, the English) is ``parking.accept_held_refusal``,
    the same check the dry run's held rows carry, so the screen never offers
    a click this refuses.
    """
    # Fix (third review round, item 4): the last match in file order was taken as the newest park, but after a union
    # merge file order is not time order. newest_parks sorts by time; strict, so a damaged store is reported (caller).
    newest = newest_parks(project.root, strict=True).get((ref.path, key, locale))
    entry = _current_entry(project, ref, key)
    current = entry.value if entry is not None else None
    # Without a held answer of this hold the hashes below name nothing: the shared check says "no held answer".
    if newest is not None and hold_in(newest) in ACCEPTABLE_HOLDS and newest.get("answer"):
        # Fix (review): the newest park's answer was written unseen. The screen names the answer it showed by its
        # hash; another answer (a later run parked a new one) is refused, and the screen reads the list again.
        if answer_hash is not None and value_hash(newest["answer"]) != answer_hash:
            return None, current, t("write.set.held_answer_changed", string=key, locale=locale)
        # Fix (second harden pass, weak spot d): the card's text could be stale (saved since the list was read), so
        # the click wrote over a text the card never showed. The card names the text it showed; another is refused.
        if current_hash is not None and value_hash(current) != current_hash:
            return None, current, t("write.set.held_shown_changed", string=key, locale=locale)
    code = accept_held_refusal(project.root, StringId(ref.path, key, locale), newest,
                               entry.english if entry is not None else None, current)
    # Any refusal code is worded with its fix; None means the answer may be written over the text now on disk.
    if code:
        return None, current, t(_HELD_REFUSAL_LINES.get(code, "write.set.held_none"), string=key, locale=locale)
    return newest["answer"], current, None


def _unaccept(args, project: ProjectRef, ref, hub: Path) -> int:
    """``--unaccept-finding``: undo "It's fine" for the current value; no catalog file changes."""
    sid = StringId(ref.path, args.key, args.locale)
    try:
        value = _current_value(project, ref, args.key)
        # The store the acceptance went to: the project's own, or the tool's for a read-only project.
        store = labels.dismissal_store(project.root, hub)
        # Accepted findings belong to one exact value: a changed or missing value has none to undo.
        if value is None or args.unaccept_finding not in store.accepted_findings(sid, value):
            _say(t("write.set.not_accepted", finding=args.unaccept_finding, string=args.key, locale=args.locale))
            return EXIT_REFUSED
        store.unaccept_finding(sid, value, args.unaccept_finding, owner_provenance().actor, args.reason or "")
    except (OSError, ValueError, RuntimeError, StoreReadError) as exc:
        # An unreadable file or history is reported; nothing is guessed or rewritten.
        _common.err(t("write.config.error", error=str(exc)))
        return EXIT_USAGE
    _say(t("write.set.unaccepted", finding=args.unaccept_finding, string=args.key, locale=args.locale))
    return EXIT_OK


def _accept_read_only(args, project: ProjectRef, ref, hub: Path) -> int:
    """"It's fine" on a read-only project: recorded in the tool's data folder, never in the project.

    Only an acceptance of the value the file holds now is possible: writing a
    new value or removing one would change the project's files.
    """
    try:
        value = _current_value(project, ref, args.key)
        # A new value, a removal or a missing value would all need a write into the project.
        if args.remove or value is None or args.value != value:
            _say(t("write.set.read_only", project=project.name))
            return EXIT_REFUSED
        blocking, hard = blocking_findings(project, ref, args.key, args.locale, value)
        # Same rule as commit_value: an id the value does not have would accept a future defect.
        if args.accept_finding not in blocking:
            _say(t("write.set.refused", reason=f"{args.accept_finding!r} is not a finding of this value "
                                               f"(found: {blocking or 'none'})"))
            for f in hard:
                _say(t("write.set.finding", check=f.check_id, detail=f.detail))
            return EXIT_REFUSED
        # The same records commit_value writes for "It's fine" on an unchanged value (accept plus protect).
        labels.dismissal_store(project.root, hub).accept_many(
            [(StringId(ref.path, args.key, args.locale), value)], args.accept_finding, args.reason, "owner")
    except RefusedWrite as exc:
        _say(t("write.set.refused", reason=str(exc)))
        return EXIT_REFUSED
    except (OSError, ValueError, RuntimeError, StoreReadError) as exc:
        # An unreadable file or history is reported; nothing is guessed or rewritten.
        _common.err(t("write.config.error", error=str(exc)))
        return EXIT_USAGE
    _say(t("write.set.accepted", finding=args.accept_finding, string=args.key, locale=args.locale))
    return EXIT_OK


def run(args) -> int:
    """Run ``set``; returns the exit code."""
    # The answer hash names a held answer: without --accept-held there is none, and a malformed one would only
    # read as "a newer answer" later, so both are usage errors said up front.
    if args.answer_hash is not None and (not args.accept_held or not _is_value_hash(args.answer_hash)):
        _common.err(t("write.set.answer_hash_form"))
        return EXIT_USAGE
    # The shown text's hash is checked the same way: it only means something beside --accept-held.
    if args.current_hash is not None and (not args.accept_held or not _is_value_hash(args.current_hash)):
        _common.err(t("write.set.current_hash_form"))
        return EXIT_USAGE
    # Accept as Is writes the held answer: a typed value or any other write option would contradict it.
    if args.accept_held:
        if (args.value is not None or args.remove or args.accept_finding or args.unaccept_finding
                or args.keep_as_is):
            _common.err(t("write.set.held_alone"))
            return EXIT_USAGE
    # The undo writes no value, so it takes none and no other write option.
    elif args.unaccept_finding:
        if args.value is not None or args.remove or args.accept_finding:
            _common.err(t("write.set.unaccept_alone"))
            return EXIT_USAGE
    # Keep As Is confirms the current text: it needs that text and takes no other write option.
    elif args.keep_as_is and (args.value is None or args.remove or args.accept_finding):
        _common.err(t("write.set.keep_alone"))
        return EXIT_USAGE
    # A value and --remove contradict each other; one of them is required.
    elif (args.value is None) == (not args.remove):
        _common.err(t("write.set.value_and_remove"))
        return EXIT_USAGE
    # Plan 3.11: an override without a reason is refused before anything runs.
    if args.accept_finding and not (args.reason and args.reason.strip()):
        _common.err(t("write.set.reason_needed"))
        return EXIT_USAGE
    hub = _common.hub_root(args)
    try:
        target = _common.resolve_project(args.project, hub)
        project = ProjectRef.load(target.root, target.name, args.backup_root, fallback=target.hub_config)
        targets = _targets(project, args.key, args.locale)
    except (LookupError, registry.RegistryError, ConfigError, OSError, ValueError, RuntimeError) as exc:
        _common.err(t("write.config.error", error=str(exc)))
        return EXIT_USAGE
    # --resource picks one file when the key exists in several.
    if args.resource:
        targets = [r for r in targets if r.path == args.resource.replace("\\", "/")]
    if not targets:
        _common.err(t("write.set.no_resource", string=args.key, locale=args.locale))
        return EXIT_USAGE
    if len(targets) > 1:
        _common.err(t("write.set.ambiguous", string=args.key, locale=args.locale,
                      paths=", ".join(r.path for r in targets)))
        return EXIT_USAGE
    ref = targets[0]
    # Fix: only read-only projects were refused, so a registered project whose changes the owner had
    # not approved got values, removals and "It's fine" records written into it. A read-only project
    # keeps its "It's fine" records in the tool's data folder (below), which needs no approval; every
    # other project is written only when named by its registered name and approved (hub.write.approval).
    if not is_read_only(project.root):
        refusal = _common.write_refusal(target, hub)
        if refusal:
            _say(refusal)
            return EXIT_REFUSED
    if args.unaccept_finding:
        return _unaccept(args, project, ref, hub)
    # Fix: a read-only project (saropa_lints) was written like any other. Only "It's fine" on the
    # current value is possible there, and it is kept in the tool's data folder.
    if is_read_only(project.root):
        if args.accept_finding:
            return _accept_read_only(args, project, ref, hub)
        _say(t("write.set.read_only", project=project.name))
        return EXIT_REFUSED
    accept = (args.accept_finding, args.reason) if args.accept_finding else None
    # Keep As Is is about the text the screen showed: a text changed since then was never looked at.
    if args.keep_as_is:
        try:
            current = _current_value(project, ref, args.key)
        except (OSError, ValueError, RuntimeError) as exc:
            _common.err(t("write.config.error", error=str(exc)))
            return EXIT_USAGE
        if current != args.value:
            _say(t("write.set.keep_changed", string=args.key, locale=args.locale))
            return EXIT_REFUSED
    # Pinning the text on disk: only Accept as Is checks it again inside the write (check_previous).
    pin: dict = {}
    if args.accept_held:
        try:
            answer, current, refusal = _held_answer(project, ref, args.key, args.locale, args.answer_hash,
                                                     args.current_hash)
        except (OSError, ValueError, RuntimeError, StoreReadError) as exc:
            # An unreadable park store or file is reported; no answer is guessed.
            _common.err(t("write.config.error", error=str(exc)))
            return EXIT_USAGE
        if refusal:
            _say(refusal)
            return EXIT_REFUSED
        args.value = answer
        # A repeated-words answer still fails its check, so Accept as Is is the owner accepting that one
        # finding (a correct text the check misreads); accept_held_refusal allowed it only with exactly one.
        park = newest_parks(project.root).get((ref.path, args.key, args.locale))
        if park is not None and hold_in(park) == HOLD_REPEAT:
            accept = (loop_ids_of(park)[0], args.reason or ACCEPT_REPEAT_REASON)
        # The text just compared must still be the one on disk at the write, so a save in between is not overwritten.
        pin = {"expect_previous": current, "check_previous": True}
    run_id = new_run_id()
    try:
        result = commit_value(project, ref, args.key, args.locale, None if args.remove else args.value,
                              owner_provenance(), run_id=run_id, accept_finding=accept,
                              # An Accept as Is without its own reason records what the owner did.
                              reason=args.reason or (ACCEPT_HELD_REASON if args.accept_held else None),
                              revalidate=args.keep_as_is, **pin)
    except RefusedWrite as exc:
        _say(t("write.set.refused", reason=str(exc)))
        for f in exc.findings:
            _say(t("write.set.finding", check=f.check_id, detail=f.detail))
        end_run(run_id)
        return EXIT_REFUSED
    except BackupError as exc:
        # No backup, no write (invariant 4): typically LOCALAPPDATA unset off Windows.
        _common.err(t("write.set.backup_error", error=str(exc)))
        end_run(run_id)
        return EXIT_USAGE
    report = end_run(run_id)
    for line in report.restored:
        _say(t("write.set.verify_failed", line=line))
    # The run-end check undid the write: report it as refused.
    if not report.ok:
        return EXIT_REFUSED
    lines: list[str] = []
    # Said only for an acceptance the caller asked for; Accept as Is has its own line below.
    if args.accept_finding:
        lines.append(t("write.set.accepted", finding=args.accept_finding, string=args.key, locale=args.locale))
    if args.keep_as_is:
        # No bytes change by design; the level line says whether the text is current again.
        lines.append(t("write.set.kept", string=args.key, locale=args.locale, level=result.level_to))
    elif not result.changed:
        # An override on the current value changes no bytes; say so only without one.
        if not accept:
            lines.append(t("write.set.unchanged", string=args.key, locale=args.locale))
    elif result.value is None:
        lines.append(t("write.set.removed", string=args.key, locale=args.locale, path=ref.path))
    elif args.accept_held:
        # The screen shows this line on the row's Undo line: it names what was saved, not a typed text.
        lines.append(t("write.set.held_accepted", string=args.key, locale=args.locale, path=ref.path))
    else:
        lines.append(t("write.set.written", string=args.key, locale=args.locale, path=ref.path))
    soft = [t("write.set.soft", check=f.check_id, detail=f.detail) for f in result.soft_findings]
    if args.json:
        _print_document(project.name, ref, args, result, run_id, lines + soft)
        return EXIT_OK
    for line in lines + soft:
        _say(line)
    return EXIT_OK


def _print_document(project: str, ref, args, result, run_id: str, lines: list[str]) -> None:
    """The ``set.v1`` document of a write that went through (docs/contracts/set.v1.md).

    ``backup_run`` names the run only when bytes changed: commit_value backed the file up before that write,
    so ``restore --run`` can put the old text back. A write that changed no bytes (Keep As Is, an override on
    the current value) has nothing for Undo to put back, so it names none and the screen offers no Undo.
    """
    _common.print_json({"schema": "set.v1", "project": project, "resource": ref.path, "key": args.key,
                        "locale": args.locale, "changed": bool(result.changed),
                        "removed": bool(result.changed and result.value is None),
                        "backup_run": run_id if result.changed else None,
                        # The first line is the outcome sentence the screen shows; the rest are soft findings.
                        "summary": lines[0] if lines else "", "lines": lines})
