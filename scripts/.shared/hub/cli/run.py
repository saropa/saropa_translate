"""``run`` subcommand: translate a project's strings, estimate first, write only through C6 (WS10 task 6).

The disabled legacy port that used to hold ``translate.py run``
(``cmd_translate.py``) is retired, so this is the plan's ``run``.
``translate.py translate`` stays as an alias of it (``scripts/translate.py``
row aliases), because the first WS10 runs and docs used that name.

Command (``scripts/translate.py run ...``)::

    run <project> [--locale TAG ...] [--level missing|failed|outdated ...] [--key PATTERN ...]
                  [--limit N | --per-language N] [--model TAG] [--dry-run] [--json [--summary [--all-held]]] [--backup-root DIR]
                  [--pause-file PATH] [--preview | --accept-preview ID]

Preview (UI plan 4.8, owner ruling): ``--preview`` runs the model on the
planned texts (usually with ``--limit N``) and keeps the answers in the
tool's data folder; nothing is written into the project, not even a park
record. ``--accept-preview ID`` writes the kept answers of that preview
through the write path with a backup, so ``restore <project> --run ID
--apply`` undoes them. See ``hub.translate.preview``.

Pause and resume: with ``--pause-file PATH``, the run checks after each
answered request whether PATH exists. When it does, the answers already in
are written, nothing more is sent, each model is unloaded and the run ends
with the ``run_paused`` cause (exit 1). Running the same command again is the
resume: the plan only holds what is still missing, failed or outdated, so the
finished texts are kept and never sent twice. The editor screens create the
file from their Pause button; on a console, create the file by hand.

Pause after this language: when the file's first line is ``after-language``
(``PAUSE_AFTER_LANGUAGE``), the run finishes the language it is on and pauses
before the next one starts; the resumed run goes on with the languages left.
Each language's texts run together (``language_order``), so "the language it is
on" is finished in one stretch. Any other content, or an empty file, pauses at
once as above. On a console: ``echo after-language > PATH``.

Order of work:

1. Plan (``hub.translate.runner.plan_run``): the strings at the asked levels
   (default ``missing``, ``failed``, ``outdated``) and locales (default the
   project's), with blocked strings and rule-made English variants left out.
2. Print the estimate: strings and estimated tokens per locale and the model
   each uses. Seconds per string are not measured yet (E1b), so no time is
   printed as if it were known.
3. ``--dry-run``: print every request (resource, key, locale, model,
   adapter, modes, ``num_ctx``) and stop. Nothing is contacted or written.
4. A real run first opens the project's holding database (a damaged one
   refuses the run here) and writes the answers a stopped run left in it, so
   they are not sent again (``hub.translate.holding``; no model).
5. Otherwise the project must be named by its registered name and approved
   for changes (``hub.write.approval``), then the go-ahead is checked (``hub.engines.gate``: the owner's
   ``SAROPA_TRANSLATE_OWNER_GO`` for this run, no agent session), each model
   is loaded and checked for full GPU residency (a refused load tries the
   smaller models the owner listed in ``step_down``, ``hub.translate.loading``),
   the ladder translates, every ``ok`` value goes through ``commit_value`` and
   every failure is held and parked. Each model is unloaded when its strings are done.

Exit codes: 0 the run finished (parked strings are not an error: they are
in the review queue); 1 the run stopped early (transient failure, a model
that did not load) or a write was restored at run end; 2 usage, config,
approval or go-ahead refusal.
"""
from __future__ import annotations

import contextlib
import dataclasses
import functools
import re
import shlex
import sys
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from hub import causes, progress
from hub import settings as hub_settings
from hub.engines import EngineNotAllowed, require_allowed
from hub.engines import settings as engine_settings
from hub.engines.gate import GoAhead, NoGoAhead
from hub.l10n import t
from hub.memory._common import StringId, value_hash
from hub.translate.parking import (
    ACCEPT_ENGLISH_CHANGED,
    ACCEPT_NO_ANSWER,
    ACCEPT_TEXT_CHANGED,
    ACCEPT_TEXT_UNKNOWN,
    ACCEPT_TWO_REPEATS,
    ACCEPTABLE_HOLDS,
    HOLD_NUMBER_OUTSIDE,
    HOLD_REPEAT,
    HOLD_SINGULAR_KEPT,
    accept_held_refusal,
    kept_text_refusal,
    newest_parks,
)
from hub.project_config import ConfigError
from hub.repair import after_run
from hub.write import json_format
from hub.settings import registry
from hub.translate import gpu_lock, holding, holding_store, loading, nearby, preview, runner, second_tries
from hub.translate.ladder import LadderEngine
from hub.translate.second_pass import SecondPass, key_of
from hub.write.backup import BackupError
from hub.write.commit import ProjectRef, end_run, open_runs
from hub.write.placeholder_cleanup import END, START

from . import _common

NAME = "run"
HELP = "engine.run.help"
EXIT_OK, EXIT_STOPPED, EXIT_USAGE = _common.OK, _common.FAILED, _common.USAGE
LEVEL_CHOICES = ("missing", "failed", "outdated")
# The pause file's first line that asks for a pause once the current language is finished (module doc).
PAUSE_AFTER_LANGUAGE = "after-language"
# What a pause file asks for: stop after the request under way, or after the language under way.
PAUSE_NOW, PAUSE_LANGUAGE = "now", "language"
# How many request rows per language, and held rows in all, a --summary dry run keeps (summary_document).
SUMMARY_ROWS = 50
# The tool's levels as the screens name them: English changed, a broken translation, else missing (by_locale).
_LEVEL_COUNT = {"outdated": "changed", "failed": "broken"}


def configure(parser) -> None:
    """Arguments of ``translate``."""
    parser.add_argument("project", help=t("engine.run.opt.project"))
    parser.add_argument("--locale", action="append", default=[], metavar="TAG", help=t("engine.run.opt.locale"))
    parser.add_argument("--level", action="append", default=[], choices=LEVEL_CHOICES,
                        help=t("engine.run.opt.level"))
    parser.add_argument("--key", action="append", default=[], metavar="PATTERN", help=t("engine.run.opt.key"))
    # One language file (its path, or the resource name): with --key it names exactly one text (Translate Again).
    parser.add_argument("--resource", action="append", default=[], metavar="PATH", help=t("engine.run.opt.resource"))
    # One cap over the whole run, or one per language; a preview of every language needs the second.
    cap = parser.add_mutually_exclusive_group()
    cap.add_argument("--limit", type=int, default=None, metavar="N", help=t("engine.run.opt.limit"))
    cap.add_argument("--per-language", dest="per_language", type=int, default=None, metavar="N",
                     help=t("engine.run.opt.per_language"))
    parser.add_argument("--model", default=None, metavar="TAG", help=t("engine.run.opt.model"))
    parser.add_argument("--dry-run", dest="dry_run", action="store_true", help=t("engine.run.opt.dry_run"))
    parser.add_argument("--json", action="store_true", help=t("engine.run.opt.json"))
    # W1 (UX redesign): the screens' count printed every request in full and passed the extension's 50,000,000-
    # character output cap on a large project (contacts), so the Translate tab could not count at all. --summary
    # keeps the same run-dry.v1 document but cuts the long lists and adds per-language counts (summary_document).
    parser.add_argument("--summary", action="store_true", help=t("engine.run.opt.summary"))
    # W10: the summary cut held texts to the first 50, and Audit > Problems lists only the held texts it is given, so on
    # a project with more held texts the rest could not be reached. Held rows are short (no prompt or modes), so the
    # editor's check asks for all of them while the long request list stays cut.
    parser.add_argument("--all-held", dest="all_held", action="store_true", help=t("engine.run.opt.all_held"))
    parser.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                        help=t("engine.run.opt.backup_root"))
    # The pause request travels as a file, not a signal: Windows has no signal a child can catch
    # cleanly, and a file also works from a console (create it to pause).
    parser.add_argument("--pause-file", dest="pause_file", metavar="PATH", type=Path, default=None,
                        help=t("engine.run.opt.pause_file"))
    # UI plan 4.8 (owner ruling): comparing on a project's texts shows translations and writes nothing to the
    # project until the person accepts them. --preview keeps the answers in the tool's data folder; the accept
    # step writes them with a backup, so the screens' shared Undo can take them back (hub.translate.preview).
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--preview", action="store_true", help=t("engine.run.opt.preview"))
    mode.add_argument("--accept-preview", dest="accept_preview", metavar="ID", default=None,
                      help=t("engine.run.opt.accept_preview"))


def new_run_id() -> str:
    """A run id: time plus a short random part (a safe folder name for backups)."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"run-{stamp}-{uuid.uuid4().hex[:8]}"


def _say(text: str) -> None:
    """One output line."""
    sys.stdout.write(text + "\n")


def _shared(root: Path) -> dict:
    """The C15 shared settings (glossary); empty when the settings file is damaged."""
    try:
        return dict(hub_settings.view(root).get("shared") or {})
    except hub_settings.SettingsError:
        return {}


def _rule_locales(project: ProjectRef) -> tuple[str | tuple[str, str], ...]:
    """What a run never sends to a model: WS24's English rule tags and WS27's base-covered pairs.

    WS27 (task 9): region tags made from their base by ``variants`` are
    skipped per ``(resource, tag)`` for languages whose varieties are active,
    so a run never refills a text ``variants`` pruned from an "only
    differences" file. ``redo`` and the Issues count read this same list.
    """
    from hub.variants.generate import (
        engine_skip,  # noqa: PLC0415 - WS24 and WS27, loaded on use
    )
    return engine_skip(project)


def missing_counts(arg: str, root: Path) -> dict[str, int]:
    """Texts per language that ``run <arg> --level missing`` would take now (no model, nothing written).

    The Issues screen's Translate button shows this number, so it loads the project the same way a
    run does and applies the run's own skip rule. Raises what ``build_plan`` raises for a project
    it cannot load.
    """
    target = _common.resolve_project(arg, root)
    project = ProjectRef.load(target.root, target.name, None, fallback=target.hub_config)
    settings = engine_settings.load(root)
    models_dir = Path(root) / "models"
    # The run's own model choice, so texts the run holds back (runner.held_reason) are not counted.
    return runner.count_missing(project, locales=project.config.locales, skip_locales=_rule_locales(project),
                                model_for=lambda loc: engine_settings.model_for(settings, loc, models_dir))


def build_plan(args, root: Path) -> tuple[ProjectRef, engine_settings.EngineSettings, runner.RunPlan]:
    """Resolve the project and settings and plan the run (no model, no socket)."""
    target = _common.resolve_project(args.project, root)
    project = ProjectRef.load(target.root, target.name, args.backup_root, fallback=target.hub_config)
    settings = engine_settings.load(root)
    # --model overrides D7 for this run only; the settings file is not changed.
    if args.model:
        settings = engine_settings.resolve({**settings.data, "model": args.model})
    own = runner.project_settings(root, project.name)
    require_allowed(runner.ENGINE_NAME, project.name, project.config.extra, own)
    models_dir = Path(root) / "models"
    # Fix: a --locale the config does not list was dropped without a word further down
    # (a typo ran nothing and looked like success), so it is refused here with the choices.
    unknown = [tag for tag in args.locale if tag not in project.config.locales]
    if unknown:
        raise ValueError(t("engine.run.unknown_locale", tags=", ".join(unknown),
                           known=", ".join(project.config.locales)))
    locales = args.locale or list(project.config.locales)
    plan = runner.plan_run(project, locales=locales, settings=settings,
                           model_for=lambda loc: engine_settings.model_for(settings, loc, models_dir),
                           levels=args.level or runner.DEFAULT_LEVELS, keys=args.key, hub=Path(root),
                           resources=getattr(args, "resource", None) or [],
                           glossary=runner.merged_glossary(_shared(root).get("glossary") or [],
                                                           own.get("glossary") or []),
                           skip_locales=_rule_locales(project),
                           limit=args.limit,
                           per_language=getattr(args, "per_language", None),
                           # The project's nearby texts choice (extension project settings, default on).
                           nearby=nearby.enabled(own),
                           # Fix: the screens' read-only count (--dry-run --json) failed outright on a
                           # fresh setup ("no model chosen"), so Run > Translate said the texts could not
                           # be counted. That count now lists the strings with model null and names the
                           # locales in "no_model"; a real run and the text dry run still refuse.
                           count_unassigned=bool(args.dry_run and args.json),
                           duplicates=duplicates_policy(args, target, root, project))
    # The second tries' other model comes from the same settings a run picks its models by; nothing is contacted.
    plan.other_models = functools.lru_cache(maxsize=None)(
        lambda locale, model: engine_settings.other_models(settings, locale, models_dir, model))
    return project, settings, plan


def duplicates_policy(args, target, root: Path, project: ProjectRef):
    """What this run may do about a language file with duplicate texts (``hub.write.duplicate_keys.Policy``).

    Owner decision: such a file is fixed before translating, never skipped,
    when the project's changes are allowed. Only a real run writes: a count
    (--dry-run) and a --preview write nothing into the project, and neither
    does a run without the owner's go-ahead (it is refused right after, so
    fixing first would write for a run that never happens).
    """
    from hub.write import approval  # noqa: PLC0415 - the write layer, loaded on use
    from hub.write import duplicate_keys  # noqa: PLC0415

    # The same gate every write asks, without its cause line: the real run's own check reports a refusal.
    allowed = approval.write_refusal(target, root) is None
    write = allowed and not args.dry_run and not getattr(args, "preview", False)
    if write:
        try:
            GoAhead.owner_run()
        except NoGoAhead:
            write = False
    return duplicate_keys.Policy(allowed, write, project.backup_root)


def report_fixed(plan: runner.RunPlan) -> None:
    """Say each file the run fixed before translating: the console line and the ``duplicates_fixed`` notice."""
    report_fixed_results(plan.fixed, plan.project.name)


def report_fixed_results(results, project: str) -> None:
    """Say each fix in *results* (``duplicate_keys.Result``) for *project*; also used when planning was refused."""
    from hub.write import duplicate_keys  # noqa: PLC0415

    rows = duplicate_keys.fixed_rows(results)
    for row in rows:
        _say(t("write.duplicate_keys.fixed_in_run", file=row["file"], collapsed=len(row["collapsed"]),
               removed=len(row["removed"])))
        # The removed texts are translated in this run; named so the console shows which.
        if row["removed"]:
            _say(t("write.duplicate_keys.removed_list", keys=", ".join(row["removed"])))
        if row["backup_run"]:
            _say(t("write.duplicate_keys.undo", run=row["backup_run"], project=project))
    causes.report_fixed(rows)


def summary_document(document: dict, all_held: bool = False) -> dict:
    """The ``--summary`` form of a run-dry.v1 *document*: per-language counts and short lists (W1).

    Why: the full document lists every planned request with its modes, and on a
    project with tens of thousands of texts it passed the extension's output cap,
    so the screens could not count at all. The summary adds ``by_locale``
    (``{tag: {missing, changed, broken, model}}``, every request counted, the
    ``no_model`` ones included), keeps the first ``SUMMARY_ROWS`` requests of each
    language (so a preview of any ticked languages still has rows) with
    ``requests_total``, and the first ``SUMMARY_ROWS`` held rows with
    ``held_total``. Every other field is unchanged.

    *all_held* (``--all-held``, W10) keeps every held row: Audit > Problems
    lists only the held texts it receives, so a cut list left the rest out of
    reach. ``held_total`` is still given.
    """
    by_locale: dict[str, dict] = {}
    kept: list[dict] = []
    for row in document["requests"]:
        slot = by_locale.setdefault(row["locale"], {"missing": 0, "changed": 0, "broken": 0, "model": row.get("model")})
        # Done but translated again (its English changed, or it was queued): never part of what is left.
        slot[_LEVEL_COUNT.get(row.get("level"), "missing") if row.get("left", True) else "changed"] += 1
        # A language's model is named once any of its rows names one (no_model rows carry null).
        if slot["model"] is None and row.get("model"):
            slot["model"] = row["model"]
        # Only each language's first rows are printed; the counts above still take every row.
        if slot["missing"] + slot["changed"] + slot["broken"] <= SUMMARY_ROWS:
            kept.append(row)
    held = document["held"]
    # Held rows are cut only when the reader did not ask for all of them (--all-held).
    shown = held if all_held else held[:SUMMARY_ROWS]
    return {**document, "requests": kept, "requests_total": len(document["requests"]),
            "by_locale": dict(sorted(by_locale.items())), "held": shown, "held_total": len(held)}


# Hold code (parking.HOLD_CODES) -> the held line that names its reason and its fix. One table for every hold code,
# so a new code without its own sentence is caught by a test (test_held_reasons) instead of reading as another hold.
HELD_LINE_KEYS: dict[str, str] = {
    HOLD_NUMBER_OUTSIDE: "engine.run.held_line",
    HOLD_SINGULAR_KEPT: "engine.run.held_line_singular",
    HOLD_REPEAT: "engine.run.held_line_repeat",
}
# The held line for a code without its own sentence: neutral, and still says what to do.
HELD_LINE_OTHER = "engine.run.held_line_other"
# The singular held line when Accept as Is would be refused (parking.accept_held_refusal): no command, the reason.
HELD_LINE_SINGULAR_BLOCKED = "engine.run.held_line_singular_blocked"
# Hold code with an Accept as Is -> its line when that would be refused.
HELD_LINE_BLOCKED_KEYS: dict[str, str] = {
    HOLD_SINGULAR_KEPT: HELD_LINE_SINGULAR_BLOCKED,
    HOLD_REPEAT: "engine.run.held_line_repeat_blocked",
}
# Refusal code -> the reason that line gives, each with what to do instead of the command.
HELD_WHY_KEYS: dict[str, str] = {
    ACCEPT_NO_ANSWER: "engine.run.held_why.no_answer",
    ACCEPT_TEXT_CHANGED: "engine.run.held_why.text_changed",
    ACCEPT_TEXT_UNKNOWN: "engine.run.held_why.text_unknown",
    ACCEPT_ENGLISH_CHANGED: "engine.run.held_why.english_changed",
    ACCEPT_TWO_REPEATS: "engine.run.held_why.two_repeats",
}
# Hold code -> the end-of-run notice (causes.py code, worded with its fix in the extension's causes.ts).
HELD_CAUSES: dict[str, str] = {
    HOLD_NUMBER_OUTSIDE: runner.HELD_SHARED,
    HOLD_SINGULAR_KEPT: runner.HELD_SINGULAR,
    HOLD_REPEAT: runner.HELD_REPEAT,
    # No hold code: a text whose second tries failed too (runner.held_reason).
    runner.TRIES_USED: runner.HELD_TRIES,
}


def held_line_key(why: str | None) -> str:
    """The l10n key of the held line for hold code *why*.

    Fix (review): every code but the singular one read as the fixed-number
    hold, so a new code would have been told with another hold's reason and
    fix. An unknown code now gets the neutral line.
    """
    return HELD_LINE_KEYS.get(why or "", HELD_LINE_OTHER)


# The entry script a person runs (scripts/translate.py; this file is scripts/.shared/hub/cli/run.py).
ENTRY_SCRIPT = Path(__file__).resolve().parents[3] / "translate.py"
# An argument made only of these needs no quoting in PowerShell, cmd or a POSIX shell.
_BARE_ARGUMENT = re.compile(r"[A-Za-z0-9_.:/\\-]+")


def _command_line(argv: list[str], windows: bool = sys.platform == "win32") -> str:
    """*argv* as a line to paste into a terminal: PowerShell on Windows, else a POSIX shell.

    Single quotes keep a ``$``, a space or a double quote in a path or text ID
    literal. PowerShell only starts a quoted program after ``&``.
    """
    # POSIX shells have a standard quoting; PowerShell differs (a quote is doubled inside single quotes).
    if not windows:
        return shlex.join(argv)
    quoted = [a if _BARE_ARGUMENT.fullmatch(a) else "'" + a.replace("'", "''") + "'" for a in argv]
    # A quoted first word is only a string to PowerShell until the call operator starts it.
    if quoted[0].startswith("'"):
        quoted.insert(0, "&")
    return " ".join(quoted)


def held_with_current(plan: runner.RunPlan) -> list[dict]:
    """The plan's held rows, each with the text its file holds now and whether Accept as Is can write its answer.

    Fix (review): Audit > Problems showed a held row as "Not translated yet"
    and Accept as Is wrote an answer next to a text the card never showed.
    ``current`` is the text the file holds now: the planned work item's
    ``previous`` (read when the plan was made, from the same audit rows the
    plan used), matched by file, key and language, so no file is read twice.
    A row without its work item (none is expected) gets null and the screen
    offers no Accept as Is.

    Second harden pass: the screen offered Accept as Is where ``set`` would
    always refuse, and hashed the answer itself. Each row now also carries
    ``acceptable`` and ``acceptable_reason`` (``parking.accept_held_refusal``,
    the one check ``set --accept-held`` runs; null reason when acceptable,
    and both false/null for a hold that has no Accept as Is), ``kept`` (the
    text on disk is the one the park kept, so the card may call it that),
    and ``answer_hash`` / ``current_hash`` (``value_hash`` of the exact
    ``draft`` and ``current``), which the screen sends back unchanged as
    ``--answer-hash`` / ``--current-hash``.

    A repeated-words hold's ``draft`` is the repaired text (the start of Write
    by Hand), while Accept as Is writes the model's answer: that row also
    carries ``answer``, and ``answer_hash`` is its hash.
    """
    kept = {(work.ref.path, work.key, work.locale): work.previous for work, _digest in plan.held_work}
    # Read once for every row: the newest park per text, by time (parking.newest_parks, the reading set also uses;
    # third review round, item 4: no private runner helper). Every hold needs it now (item 3), not only the singular.
    parks = newest_parks(plan.project.root) if plan.held else {}
    rows = []
    for row in plan.held:
        current = kept.get((row.get("file"), row.get("key"), row.get("locale")))
        acceptable, reason, is_kept = False, None, False
        sid = StringId(row["resource"], row["key"], row["locale"])
        park = parks.get((row["resource"], row["key"], row["locale"]))
        # What Accept as Is would write, when it differs from the draft shown for a hand edit.
        answer = (park or {}).get("answer") if row.get("why") == HOLD_REPEAT else None
        try:
            # Only these holds have Accept as Is; any other hold's answer is never written as it is.
            if row.get("why") in ACCEPTABLE_HOLDS:
                reason = accept_held_refusal(plan.project.root, sid, park, row.get("english"), current)
                acceptable = reason is None
                # The text is the one the park kept unless the check found it changed or could not tell.
                is_kept = reason not in (ACCEPT_TEXT_CHANGED, ACCEPT_TEXT_UNKNOWN, ACCEPT_NO_ANSWER)
                # That refusal comes before the text check, so the text is judged here.
                if reason == ACCEPT_TWO_REPEATS:
                    is_kept = kept_text_refusal(plan.project.root, sid, park, current) is None
            # Fix (third review round, item 3): a fixed-number hold over an unchanged text was labeled "Text in the
            # file". Every other hold is judged by the same text check (pin, else history); no park, no claim.
            elif park is not None:
                is_kept = kept_text_refusal(plan.project.root, sid, park, current) is None
        # RuntimeError covers StoreReadError, a damaged history line.
        except (OSError, ValueError, RuntimeError) as exc:
            # An unreadable history cannot vouch for the text: no click is offered, Write by Hand still is.
            _common.err(t("engine.run.error", error=str(exc)))
            # Only a hold with Accept as Is carries a reason; another hold just loses the "Kept text" label.
            reason = ACCEPT_TEXT_UNKNOWN if row.get("why") in ACCEPTABLE_HOLDS else None
            acceptable, is_kept = False, False
        # A copy per row: plan.held is the plan's own list, which later steps of a run still read.
        rows.append({**row, "current": current, "acceptable": acceptable, "acceptable_reason": reason,
                     "kept": is_kept,
                     # Hashes of the exact bytes shown, so neither end normalizes or recomputes them (weak spot a).
                     "answer_hash": value_hash(answer or row.get("draft")) if answer or row.get("draft") else None,
                     "current_hash": value_hash(current),
                     # Additive, only on a repeated-words row.
                     **({"answer": answer} if answer else {})})
    return rows


def accept_held_command(project: str, row: dict, settings_dir: str | None = None) -> str:
    """The full ``set --accept-held`` command of held *row*, with this Python and the entry script.

    Fix (review): the held line printed ``set <project> ...``, which names no
    program, no project and no file, so it could not be run. ``--resource``
    is always given: the same text ID may exist in several files.

    Fix (review follow-up): the command had no ``--answer-hash``, so a command
    pasted after a later run had parked another answer wrote that one, unseen.
    It names the answer of *row* (``draft``, which for this hold is the parked
    answer unchanged) by ``value_hash``, and ``set`` refuses any other.

    Second harden pass (weak spot d): it also names the text the line was
    printed against (``current_hash`` of a held_with_current row), so a text
    saved after the line was printed is refused rather than overwritten.
    """
    argv = [sys.executable, str(ENTRY_SCRIPT)]
    # --settings-dir is the dispatcher's global option (before the command): the park and the project
    # registration were read there, so the command must read the same folder.
    if settings_dir:
        argv += ["--settings-dir", str(Path(settings_dir).resolve())]
    argv += ["set", project, row["key"], row["locale"], "--accept-held"]
    # No kept answer means there is nothing to name: set then refuses the command as having no held answer.
    if row.get("draft"):
        argv += ["--answer-hash", row.get("answer_hash") or value_hash(row["draft"])]
    # The text on disk when the line was printed; a row without one (no text in the file) names none.
    if row.get("current_hash"):
        argv += ["--current-hash", row["current_hash"]]
    argv += ["--resource", row["resource"]]
    return _command_line(argv)


def _print_estimate(plan: runner.RunPlan, settings_dir: str | None = None) -> None:
    """The estimate lines: totals, then one line per locale.

    *settings_dir* is this run's ``--settings-dir``, repeated in the commands the held lines print.
    """
    est = plan.estimate()
    _say(t("engine.run.estimate", strings=est["strings"], locales=len(est["locales"])))
    for locale, row in est["locales"].items():
        _say(t("engine.run.estimate_locale", locale=locale, strings=row["strings"], model=row["model"],
               prompt_tokens=row["prompt_tokens"], output_tokens=row["output_tokens"]))
    for reason, count in sorted(est["skipped"].items()):
        _say(t("engine.run.skipped", reason=reason, count=count))
    # Each language left out because its file cannot be read, with the error and the command that fixes a duplicate.
    # Said before any model step, so the log of every run names them even when the run later fails for another reason.
    for row in unreadable_rows(plan):
        # Owner decision: a duplicate is not skipped. Left in the plan only by a count or preview (the real run fixes
        # it first), so the line says the run fixes it; the command fixes it now, without a run.
        if row["code"] == "duplicate_keys" and not plan.fixes_duplicates:
            _say(t("engine.run.duplicates_line", locale=row["locale"], file=row["file"]))
            _say(t("engine.run.unreadable_fix", command=duplicate_keys_command(plan.project.name, row["file"], settings_dir)))
            continue
        # A duplicate the run may not fix (changes not allowed): skipped until changes are allowed.
        if row["code"] == "duplicate_keys_not_allowed":
            _say(t("engine.run.duplicates_locked_line", locale=row["locale"], file=row["file"]))
            continue
        _say(t("engine.run.unreadable_line", locale=row["locale"], file=row["file"], detail=row["detail"]))
        if row["code"] == "duplicate_keys":
            _say(t("engine.run.unreadable_fix", command=duplicate_keys_command(plan.project.name, row["file"], settings_dir)))
    # Each held text by name with what to do (runner.held_reason): a count alone would not say which. The rows carry
    # the text on disk and the Accept as Is verdict (held_with_current), so the command line names both hashes.
    for row in held_with_current(plan):
        key = held_line_key(row.get("why"))
        # Fix (second harden pass, item 2): a singular line printed a command set would always refuse. When the shared
        # check says no, the line says why and what to do instead, with no command.
        if row.get("why") in HELD_LINE_BLOCKED_KEYS and not row.get("acceptable"):
            key = HELD_LINE_BLOCKED_KEYS[row["why"]]
        # Only the singular hold's sentences have {command} and {why}; the others take the same values, unused.
        _say(t(key, resource=row["resource"], string=row["key"], locale=row["locale"],
               model=row["model"],
               why=t(HELD_WHY_KEYS.get(row.get("acceptable_reason") or "", HELD_WHY_KEYS[ACCEPT_TEXT_UNKNOWN])),
               # Only the singular line has this field: the answer its command writes, so it is read before the
               # command is run (the hash alone would pin an answer the terminal never showed).
               answer=row.get("answer") or row.get("draft") or "",
               # The repeated-words line also shows the repaired text, when there is one.
               draft=row.get("draft") or "",
               command=accept_held_command(plan.project.name, row, settings_dir)))
    created = plan.would_create()
    # Said before any go-ahead, so a run that adds files to the project never does it unannounced.
    if created:
        _say(t("engine.run.create_count", count=len(created)))
    _say(t("engine.run.time_unmeasured"))


def report_holding_error(exc: holding_store.HoldingError, project: str, settings_dir: str | None = None) -> None:
    """Say that the holding database cannot be used: what failed, why, the file, and the fix."""
    # The screens get the cause with the file, so the card can link it and offer Set Aside and Start Fresh.
    causes.report("holding_damaged", project=project, file=str(exc.path), detail=causes.one_line(exc.detail))
    argv = [sys.executable, str(ENTRY_SCRIPT), "holding", project, "--set-aside"]
    # The same tool folder as this run, so the fix acts on the same file.
    if settings_dir:
        argv[2:2] = ["--settings-dir", settings_dir]
    _common.err(t("engine.run.holding_error", error=exc.detail, file=str(exc.path), command=_command_line(argv)))


@dataclass
class Recovery:
    """A writing run's holding database, and what it wrote from it before planning."""

    store: holding_store.HoldingStore
    run_id: str
    written: int = 0


def recover_waiting(args, root: Path) -> Recovery:
    """Open the project's holding database and write what a stopped run left in it (no model).

    Done before planning, so those texts no longer count as to do and nothing
    is sent twice. Raises ``HoldingError`` when the database cannot be used.
    """
    target = _common.resolve_project(args.project, root)
    project = ProjectRef.load(target.root, target.name, args.backup_root, fallback=target.hub_config)
    # A project with no holding file has nothing waiting. The file is made by the run's first stored answer, so a run
    # refused before it sends anything (no go-ahead) leaves nothing behind; an existing one is proven readable here.
    if not holding_store.path_for(root, project.name).exists():
        return Recovery(holding_store.HoldingStore.at(root, project.name), new_run_id())
    store = holding_store.HoldingStore.open(root, project.name)
    store.prune()
    recovery = Recovery(store, new_run_id())
    done = holding.recover(project, store, recovery.run_id)
    # Each recovered text is printed like an outcome of the run.
    for row, outcome, detail in done:
        _print_item(row, outcome, detail)
    recovery.written = sum(1 for _row, outcome, _detail in done if outcome == runner.WRITTEN)
    if recovery.written:
        _say(t("engine.run.recovered", count=recovery.written, project=project.name, run=recovery.run_id))
        record_run(root, project)
    return recovery


def clean_placeholders(args, root: Path, phase: str) -> None:
    """Clean stale placeholders out of the project's ARB language files (``hub.write.placeholder_cleanup``); never raises.

    Owner ruling D5: the fix runs with a backup and one Undo, and the run says what it did. Only a writing run calls
    it (a count and a preview never do, so they change nothing); the policy is the one the duplicate-text fix uses
    (changes allowed, the owner's go-ahead present), so a run that is refused right after is not written for. Nothing
    cleaned says nothing. A project that cannot be loaded here is reported by the run itself, so it is silent here;
    a cleanup that fails is said with what to do, and the run goes on (it never fails a run).
    """
    from hub.write import placeholder_cleanup  # noqa: PLC0415 - the write layer, loaded on use

    try:
        target = _common.resolve_project(args.project, root)
        project = ProjectRef.load(target.root, target.name, args.backup_root, fallback=target.hub_config)
        policy = duplicates_policy(args, target, root, project)
        # Fix: the pass changed every language file of the project; it now covers only the languages of this run.
        cleanup = placeholder_cleanup.settle(project, policy, phase,
                                             list(getattr(args, "locale", None) or project.config.locales))
    except (LookupError, registry.RegistryError, ConfigError, ValueError):
        # The run's own plan names this problem with its own words; saying it twice would be noise.
        return
    except Exception as exc:  # noqa: BLE001 - the end pass runs in a finally: nothing here may replace the run's outcome
        # A backup that cannot be made, a locked file, or anything unforeseen: nothing was written (the backup
        # comes first), and the sentence says what to do.
        _common.err(t("write.placeholder_cleanup.failed", error=str(exc)))
        return
    # Nothing stale: no line, no notice, no backup.
    if cleanup is None:
        return
    report_cleaned(cleanup, args.project)


def register_locales(args, root: Path) -> bool:
    """Add the run's languages to the project's own language lists (``hub.write.locale_register``); False stops the run.

    Why (contacts bug): the run wrote translation files for languages the project's own lists did not name, so the
    project's commit check rejected them. The project's lists are found from its own files (``hub.write.locale_detect``);
    a project with none the tool knows is left alone. The pass runs before any file is written, with a backup and one Undo. A language that cannot be registered (a list in a
    format the tool cannot read, a file missing) is taken out of this run and said in plain words with the file to
    edit; the others go on. False only when every language of the run was refused. Never raises: a registration
    that fails says what to do and stops the run, since translating then would repeat the bug.
    """
    from hub.write import locale_register  # noqa: PLC0415 - the write layer, loaded on use

    try:
        target = _common.resolve_project(args.project, root)
        project = ProjectRef.load(target.root, target.name, args.backup_root, fallback=target.hub_config)
        # A project with no lists to keep has nothing to register: settle() returns None and the run is unchanged.
        wanted = list(getattr(args, "locale", None) or project.config.locales)
        policy = duplicates_policy(args, target, root, project)
        result = locale_register.settle(project, policy, wanted)
    except (LookupError, registry.RegistryError, ConfigError, ValueError):
        # The run's own plan names this problem with its own words; saying it twice would be noise.
        return True
    except Exception as exc:  # noqa: BLE001 - a backup that cannot be made or a locked file: nothing was written
        _common.err(t("write.locale_register.failed", error=str(exc)))
        return False
    if result is None:
        return True
    if result.files:
        _say(t("write.locale_register.done", locales=", ".join(result.added), files=", ".join(f.file for f in result.files)))
        for edit in result.files:
            _say(t("write.locale_register.file", file=edit.file, locales=", ".join(edit.added)))
        if result.backup_run:
            _say(t("write.locale_register.undo", run=result.backup_run, project=args.project))
        for note in result.notes:
            _say(t("write.locale_register.no_undo", error=note))
        causes.report_locales_registered(locale_register.row(result))
    refused = list(result.refused)
    for item in refused:
        # What failed, why, and which file to edit (the file is the path the card links).
        why = t("write.locale_register.why." + item.code, detail=item.detail)
        _say(t("write.locale_register.refused", locale=item.locale, file=item.file, why=why))
    if refused:
        # One notice for the card: the languages left out and the first file to edit (Open File).
        causes.report_skipped([{"locale": r.locale, "file": r.file, "code": "locale_not_registered",
                                "detail": t("write.locale_register.why." + r.code, detail=r.detail)} for r in refused])
        left = [tag for tag in wanted if tag not in {r.locale for r in refused}]
        args.locale = left
        # Every language refused: nothing is left to translate.
        return bool(left)
    return True


def report_cleaned(cleanup, project: str) -> None:
    """Say a cleanup pass: the console lines, the file list, the Undo command and the ``placeholders_cleaned`` notice."""
    from hub.write import placeholder_cleanup  # noqa: PLC0415

    if cleanup.files:
        _say(t("write.placeholder_cleanup.done_" + cleanup.phase, texts=cleanup.texts, files=len(cleanup.files)))
    # Texts left as they are, each with where it is and what to do (UI rule: no note without its fix).
    for fix in cleanup.left:
        if fix.held:
            _say(t("write.placeholder_cleanup.held", file=fix.file, keys=", ".join(fix.held)))
        if fix.by_hand:
            _say(t("write.placeholder_cleanup.by_hand", file=fix.file, keys=", ".join(fix.by_hand)))
    for fix in cleanup.files:
        _say(t("write.placeholder_cleanup.file", file=fix.file, texts=len(fix.keys)))
    if cleanup.backup_run:
        _say(t("write.placeholder_cleanup.undo", run=cleanup.backup_run, project=project))
    # The pass changed files without an Undo record: said, so nobody expects an Undo that cannot work.
    for note in cleanup.notes:
        _say(t("write.placeholder_cleanup.no_undo", error=note))
    # The notice describes written files; a pass that only left texts for a person has none to name.
    if cleanup.files:
        causes.report_placeholders_cleaned(placeholder_cleanup.row(cleanup))


def run(args) -> int:
    """Run ``translate``; returns the exit code."""
    root = _common.hub_root(args)
    # Accepting a preview sends nothing to a model and plans nothing: it writes the kept answers.
    if getattr(args, "accept_preview", None):
        return accept_preview(args, root)
    # Fix: a real run built its plan (on saropa.com a scan of 19k+ texts over 25 locales, about 2 min 50 s,
    # and the plan step can also fix files) and printed the estimate before the approval check at the end,
    # so an unapproved, protected or folder-named project was refused only after the wait. A real run
    # (not --dry-run, not --preview: neither writes into the project) is now refused here, instantly.
    if not args.dry_run and not getattr(args, "preview", False):
        try:
            refusal = _common.write_refusal(_common.resolve_project(args.project, root), root)
        except (LookupError, registry.RegistryError, ConfigError, OSError, ValueError) as exc:
            _common.err(t("engine.run.error", error=str(exc)))
            return EXIT_USAGE
        if refusal:
            _common.err(refusal)
            return EXIT_USAGE
        # Owner ruling D5: placeholders the English text dropped are cleaned out of the ARB language files at the
        # start of the run (so the plan reads clean files) and again at its end, whatever way it ends. A language
        # file that keeps one breaks ``flutter pub get`` (gen-l10n), and a stopped run would otherwise leave it.
        # Owner ruling: the tool keeps the project's own language lists in step itself, so a language is in them
        # before any translation file is written for it. A language it cannot register is left out of the run.
        if not register_locales(args, root):
            return EXIT_USAGE
        clean_placeholders(args, root, START)
        try:
            try:
                recovery = recover_waiting(args, root)
            except holding_store.HoldingError as exc:
                # Before any model step: a run never goes on without its holding database.
                report_holding_error(exc, args.project, getattr(args, "settings_dir", None))
                return EXIT_USAGE
            except (LookupError, registry.RegistryError, ConfigError, BackupError, OSError, ValueError, RuntimeError) as exc:
                _common.err(t("engine.run.error", error=str(exc)))
                return EXIT_USAGE
            try:
                return _planned_run(args, root, recovery)
            finally:
                # A run that sent nothing never ended the backup run its recovered texts were written under.
                if recovery.run_id in open_runs():
                    for line in end_run(recovery.run_id).restored:
                        _say(t("engine.run.restored", line=line))
        finally:
            # The end-of-run pass sits in a finally: a normal end, a pause, a transient stop, an exception and
            # Ctrl+C (KeyboardInterrupt) all reach it. It never raises, so it never hides the run's own outcome.
            clean_placeholders(args, root, END)
    return _planned_run(args, root, None)


def _planned_run(args, root: Path, recovery: Recovery | None) -> int:
    """Plan, then count, preview or translate; *recovery* is set for a writing run."""
    plan_progress()
    try:
        project, settings, plan = build_plan(args, root)
    except (LookupError, registry.RegistryError, ConfigError, runner.RunRefused, EngineNotAllowed,
            OSError, ValueError) as exc:
        # Fix (review): files fixed before the refusal were rewritten with no notice and no Undo; they are said first.
        fixed = getattr(exc, "fixed", None) if isinstance(exc, runner.RunRefused) else None
        if fixed:
            report_fixed_results(fixed, getattr(exc, "project", "") or args.project)
        _common.err(t("engine.run.error", error=str(exc)))
        return EXIT_USAGE
    # Files fixed before translating are said first: the write happened whatever the run does next.
    report_fixed(plan)
    # The translation writes under the same run id as the recovered texts, so one Undo covers both.
    if recovery is not None:
        plan.holding, plan.run_id = recovery.store, recovery.run_id
    if args.json and args.dry_run:
        # would_create: the locale files a real run creates (additive to run-dry.v1).
        # no_model (additive): locales whose strings are listed with model null because no model is
        # chosen for them yet; a reader asks the user to choose one before a real run.
        document = {"schema": "run-dry.v1", "project": project.name, "estimate": plan.estimate(),
                    "requests": plan.request_list() + plan.unassigned, "would_create": plan.would_create(),
                    # held (additive): texts not sent again (runner.held_reason), one row each, with the text
                    # each one's file holds now (held_with_current).
                    "held": held_with_current(plan),
                    "no_model": plan.no_model_locales(),
                    # unreadable (additive): languages left out because their file cannot be read, one row each
                    # with the cause code (duplicate_keys has the duplicate_keys fix) and the error line.
                    "unreadable": unreadable_rows(plan)}
        # Only --summary changes the document; without it the output is exactly as before (W1).
        _common.print_json(summary_document(document, all_held=getattr(args, "all_held", False))
                           if getattr(args, "summary", False) else document)
        return EXIT_OK
    # A preview (UI plan 4.8) runs the model but writes nothing to the project; it has its own path below.
    if getattr(args, "preview", False) and not args.dry_run:
        return run_preview(args, root, plan, settings)
    # Fix (second harden pass, item 1): --settings-dir was not passed, so the held line's command read the default
    # folder, where the project may not be registered and its parks were not judged.
    _print_estimate(plan, getattr(args, "settings_dir", None))
    if args.dry_run:
        for line in plan.request_list():
            _say(t("engine.run.request", resource=line["resource"], string=line["key"], locale=line["locale"],
                   model=line["model"], adapter=line["adapter"], mode=line["mode"], num_ctx=line["num_ctx"]))
        # Each file a real run would create, so the dry run shows every new file before the real one.
        for row in plan.would_create():
            _say(t("engine.run.would_create", path=row["path"], locale=row["locale"]))
        _say(t("engine.run.dry_run_done"))
        return EXIT_OK
    if not plan.items:
        # Fix (owner-approved hardening): a project whose every remaining text is held ended here before any
        # model step, so an updated model (same tag, new digest) never got those texts back. With held texts
        # and both gates passed, the model step runs: it reads each model's digest from the local model list
        # without loading it, and loads a model only to send what it releases (run_models).
        go = _held_go(args, root) if plan.held else None
        # Nothing held, or a gate not passed: nothing is contacted, exactly as before.
        if go is None:
            # An empty translate step: a screen then knows this run wrote nothing, so nothing follows it.
            _common.progress(t("engine.run.progress.translate"), done=0, total=0, step="translate")
            _report_held(plan)
            # Last, so it is the notice a screen shows: the other languages had nothing to do, these could not be read.
            _report_skipped_languages(plan)
            _say(t("engine.run.nothing"))
            return EXIT_OK
        before = len(plan.held)
        code = _dispatch(plan, settings, go, root, getattr(args, "pause_file", None))
        # Every text stayed held: the run did nothing, so it says so and leaves no progress point.
        if len(plan.held) == before:
            _say(t("engine.run.nothing"))
            return code
        record_run(root, plan.project)
        return code
    # Fix: a real run wrote translations into any registered project, approved or not (only redo
    # run asked). It now needs the owner's approval of the project (hub.write.approval), checked
    # before the go-ahead so no model is started for a run that could not write.
    refusal = _common.write_refusal(_common.resolve_project(args.project, root), root)
    if refusal:
        _common.err(refusal)
        return EXIT_USAGE
    try:
        go = GoAhead.owner_run()
    except NoGoAhead as exc:
        _common.err(t("engine.run.no_go", error=str(exc)))
        return EXIT_USAGE
    # The held-texts notice is reported by run_models at the end of a run that finished well (_report_held).
    code = _dispatch(plan, settings, go, root, getattr(args, "pause_file", None))
    # Every translation run leaves a progress point, a stopped one included.
    record_run(root, plan.project)
    return code


def new_preview_id() -> str:
    """A preview id: the run id's form with a ``preview-`` prefix, so the two are never confused."""
    return "preview-" + new_run_id()[len("run-"):]


def run_preview(args, root: Path, plan: runner.RunPlan, settings: engine_settings.EngineSettings) -> int:
    """``run --preview``: translate the planned texts and keep the answers; nothing is written to the project.

    Owner ruling (UI plan 4.8): the small batch is preview only. The model
    still runs, so the owner's go-ahead for this run is checked exactly as for
    a real run; the project's approval is not, because nothing is written
    into it. The answers go to the tool's data folder (hub.translate.preview),
    and ``--accept-preview ID`` writes them later with a backup and Undo.

    With ``--json`` the preview document (run-preview.v1) is the only thing on
    stdout: the per-text lines a run prints go to stderr meanwhile, so the
    screen reads one document.
    """
    out = sys.stderr if args.json else sys.stdout
    with contextlib.redirect_stdout(out):
        # Fix (second harden pass, item 1): the same --settings-dir as the run, repeated in the held line's command.
        _print_estimate(plan, getattr(args, "settings_dir", None))
        try:
            go = GoAhead.owner_run()
        except NoGoAhead as exc:
            _common.err(t("engine.run.no_go", error=str(exc)))
            return EXIT_USAGE
        kept: list[dict] = []
        # Nothing planned and nothing held: no model is loaded for an empty preview.
        code = _dispatch(plan, settings, go, root, None, keep=kept) if (plan.items or plan.held) else EXIT_OK
    preview_id = new_preview_id()
    document = preview.document(plan.project.name, preview_id, kept, "stopped" if code != EXIT_OK else None)
    ok = document["counts"]["ok"]
    # Kept per model, so a second model's preview does not remove the first one's.
    model = getattr(args, "model", None) or ""
    try:
        if ok:
            preview.save(root, document, model)
        else:
            # Nothing to accept: an older preview of this model must not stay acceptable behind a newer empty one.
            preview.discard(root, plan.project.name, model)
            document["preview"] = None
    except OSError as exc:
        # Fix: a data folder that cannot be written ended the preview in a traceback after the model had run.
        # Nothing was written to the project; the person sees why the answers could not be kept.
        _common.err(t("write.preview.not_saved", error=str(exc)))
        return EXIT_USAGE
    summary = t("engine.run.preview.done", ok=ok, held=document["counts"]["held"])
    if args.json:
        _common.print_json({**document, "summary": summary})
        return code
    for row in kept:
        _say(t("engine.run.preview.item", string=row["key"], locale=row["locale"],
               value=row["value"] if row["status"] == runner.PREVIEW_OK else t("engine.run.preview.held",
                                                                                reason=row["reason"] or "")))
    _say(summary)
    if ok:
        _say(t("engine.run.preview.accept_hint", project=plan.project.name, preview=preview_id))
    return code


def accept_preview(args, root: Path) -> int:
    """``run --accept-preview ID``: write the kept answers of that preview, with a backup (hub.translate.preview).

    No model is contacted, so no go-ahead applies; the write does need the
    project's approval, as every write does. The document names
    ``backup_run``, the run ``restore --run ID --apply`` undoes (the screens'
    shared Undo). Exit 0 when the answers were written or skipped for a
    reason the document names; 1 when the run-end check had to put a value
    back; 2 when there is no such preview, no approval or no backup.
    """
    try:
        target = _common.resolve_project(args.project, root)
        project = ProjectRef.load(target.root, target.name, args.backup_root, fallback=target.hub_config)
    except (LookupError, registry.RegistryError, ConfigError, OSError, ValueError) as exc:
        _common.err(t("engine.run.error", error=str(exc)))
        return EXIT_USAGE
    refusal = _common.write_refusal(target, root)
    if refusal:
        _common.err(refusal)
        return EXIT_USAGE
    try:
        data = preview.load(root, project.name, args.accept_preview)
    except preview.PreviewError as exc:
        _common.err(t("engine.run.preview.not_kept", error=str(exc)))
        return EXIT_USAGE
    run_id = new_run_id()
    try:
        store = holding_store.HoldingStore.open(root, project.name)
        result = preview.accept(project, data, run_id, store)
    except holding_store.HoldingError as exc:
        report_holding_error(exc, project.name, getattr(args, "settings_dir", None))
        return EXIT_USAGE
    except preview.AcceptInterrupted as exc:
        # Fix: only a BackupError was caught, and only before any write was assumed. A failure part-way
        # (no backup, a locked or full disk) now says what failed and, when texts were already written,
        # names the run that undoes them. The preview is kept, so it can be accepted again.
        # "No backup, nothing written" is true only when nothing was written yet; otherwise say it stopped part-way.
        if isinstance(exc.cause, holding_store.HoldingError):
            report_holding_error(exc.cause, project.name, getattr(args, "settings_dir", None))
        elif isinstance(exc.cause, BackupError) and not exc.result.written:
            _common.err(t("engine.run.backup_error", error=str(exc)))
        else:
            _common.err(t("write.accept.interrupted", written=len(exc.result.written), error=str(exc)))
        # Texts already written have their backup under this run: Undo takes them back.
        if exc.result.written and not exc.result.restored:
            _common.err(t("engine.run.preview.undo_hint", project=project.name, run=run_id))
        return EXIT_USAGE
    # Accepted once: the same answers are never written a second time over whatever comes next.
    # Fix: it was removed even when nothing was written (another model's answers had been accepted, so every text
    # had changed), which lost answers that apply again after that accept is undone. A run whose writes were all
    # put back by the end check counts as nothing written.
    if result.written and not result.restored:
        preview.discard(root, project.name, str(data.get("slot") or ""))
    # Texts went into the project: its progress point is recorded as after any run.
    if result.written:
        record_run(root, project)
    document = result.as_json(project.name, args.accept_preview)
    counts = document["counts"]
    summary = t("engine.run.preview.accepted", written=counts["written"], refused=counts["refused"],
                stale=counts["stale"])
    if args.json:
        _common.print_json({**document, "summary": summary})
    else:
        _say(summary)
        for line in result.restored:
            _say(t("engine.run.restored", line=line))
        # The run id is what restore needs to undo the accepted texts.
        if document["backup_run"]:
            _say(t("engine.run.preview.undo_hint", project=project.name, run=run_id))
    return EXIT_STOPPED if result.restored else EXIT_OK


def _held_go(args, root: Path) -> GoAhead | None:
    """The owner go-ahead for checking held texts when nothing else is to be sent, or None to contact nothing.

    Both gates of a real run apply: the project's approval and the owner's
    go-ahead for this run. Unlike a run with texts to send, a missing gate is
    not an error here: there was nothing to translate, so the run ends as it
    always did ("Nothing to translate", with the held notice) instead of
    failing a run the owner never meant as a model run.
    """
    # A project the owner has not approved cannot be written, so no model is checked for it.
    if _common.write_refusal(_common.resolve_project(args.project, root), root):
        return None
    try:
        return GoAhead.owner_run()
    except NoGoAhead:
        # No go-ahead for this run (a check, an agent, a scheduled dry look): nothing is contacted.
        return None


def _report_held(plan: runner.RunPlan) -> None:
    """The held-texts cause (runner.held_reason), worded with its fix on the screen (causes.ts).

    A notice of a run that ended well: reported when there is nothing to send,
    or by ``run_models`` at the end of a run that finished, with the texts
    that stayed held (``runner.release_held`` may have sent some after all).
    Fix (owner-approved hardening): it was reported before the run started,
    so a run that then failed with no cause of its own (a crash) showed this
    notice as the reason it failed. A failed or paused run never reports it.
    """
    # One notice per hold code, each worded with its own fix (causes.ts); nothing held: nothing to say.
    counts: dict[str, int] = {}
    for row in plan.held:
        # A code outside the table cannot be held (runner.held_reason honors HOLD_CODES only, and a test requires
        # each of them in HELD_CAUSES); it is counted with the fixed-number notice, as every held text was before.
        cause = HELD_CAUSES.get(row.get("why") or "", runner.HELD_SHARED)
        counts[cause] = counts.get(cause, 0) + 1
    # Table order, so the notices keep the order they had (fixed number first, then the singular one).
    for cause in dict.fromkeys(HELD_CAUSES.values()):
        if counts.get(cause):
            causes.report(cause, count=counts[cause])


def unreadable_rows(plan: runner.RunPlan) -> list[dict]:
    """The languages a plan left out because their file cannot be read (run-dry.v1 ``unreadable``; causes.skipped_rows)."""
    return causes.skipped_rows(plan.unreadable)


def duplicate_keys_command(project: str, file: str, settings_dir: str | None = None) -> str:
    """The console command that removes the duplicates of *file* (``duplicate_keys --apply``), quoted for this system."""
    argv = [sys.executable, str(ENTRY_SCRIPT), "duplicate_keys", project, "--file", file, "--apply"]
    # The same tool folder as this run, so the fix acts on the project this run read.
    if settings_dir:
        argv[2:2] = ["--settings-dir", settings_dir]
    return _command_line(argv)


def _report_skipped_languages(plan: runner.RunPlan) -> None:
    """The ``languages_skipped`` notice of a run: which languages it left out, and the first one's fix (causes.report_skipped)."""
    causes.report_skipped(unreadable_rows(plan))


def record_run(root: Path, project: ProjectRef) -> None:
    """Record the project's state after a run (read-only audit, no model); a failure is said."""
    problem = progress.record_audit(root, project.root, project.name, progress.RUN)
    if problem:
        _common.err(t("cli.progress.not_recorded", project=project.name, detail=problem))


def build_backend(settings: engine_settings.EngineSettings, go: GoAhead, root: Path | None, sizes=None):
    """The real backend of a model run: Ollama with the live memory check, llama.cpp for ``@llama.cpp`` models.

    One place for ``run`` and ``try``, so both load a model the same way. *sizes* replaces the measured-size
    store (``try`` passes a read-only one, since it saves nothing).
    """
    from hub.engines.loaded_sizes import LoadedSizes  # noqa: PLC0415
    from hub.engines.ollama import (  # noqa: PLC0415
        OllamaBackend,
        OllamaClient,
    )
    from hub.pc_profile.live import real_resources  # noqa: PLC0415 - WS18 live readers; builds the required context
    from hub.engines import route  # noqa: PLC0415 - @llama.cpp models go to the hub's own llama-server
    client = OllamaClient(go, port=settings.port, timeout=float(settings.timeout_seconds))
    resources = real_resources()
    hub_root = hub_settings.paths.hub_root(root)
    backend = OllamaBackend(client, resources=resources, think_off=settings.think_off,
                            offload_ok=tuple(settings.offload_models), stream=settings.stream,
                            stall_seconds=float(settings.stall_seconds),
                            sizes=sizes if sizes is not None else LoadedSizes(hub_root))
    return route.wrap(backend, settings, go, resources, hub_root)


def _dispatch(plan: runner.RunPlan, settings: engine_settings.EngineSettings, go: GoAhead,
              root: Path | None = None, pause_file: Path | None = None, keep: list[dict] | None = None) -> int:
    """Real run, one model at a time (plan 5.6: one model loaded at once). Owner's PC only.

    *keep* makes it a preview (run_preview): answers are kept there and nothing is written.
    """
    backend = build_backend(settings, go, root)
    return run_models(plan, settings, backend, plan.run_id or new_run_id(), pause_requested(pause_file),
                      pause_at_language=pause_requested(pause_file, PAUSE_LANGUAGE), keep=keep)


def plan_progress() -> None:
    """The ``plan`` progress step (contract C-A), shared by ``run`` and ``redo run``; indeterminate."""
    _common.progress(t("engine.run.progress.plan"), step="plan")


def pause_text(raw: bytes) -> str:
    """The pause file's bytes as text, whichever encoding the writer used.

    Fix: ``echo after-language > file`` in Windows PowerShell 5.1 writes UTF-16
    LE with a byte-order mark; read as UTF-8 the word never matched, so the
    run paused at once instead of after the language. A UTF-16 mark (either
    byte order) decodes as UTF-16, a UTF-8 mark is dropped (utf-8-sig), and
    stray NUL characters (UTF-16 without a mark) are removed.
    """
    # The two UTF-16 byte-order marks: Python's utf-16 codec reads the mark and picks the order.
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16", errors="replace")
    else:
        # utf-8-sig drops a UTF-8 byte-order mark when present and reads plain UTF-8 otherwise.
        text = raw.decode("utf-8-sig", errors="replace")
    # UTF-16 without a mark reads as letters split by NULs; dropping them leaves the word.
    return text.replace("\x00", "")


def pause_mode(pause_file: Path) -> str | None:
    """What the pause file asks for now: ``PAUSE_NOW``, ``PAUSE_LANGUAGE`` or None (no file).

    A file that cannot be checked (a vanished drive) counts as no pause, so a
    broken path never stops a run the owner did not ask to stop. A file that
    exists but cannot be read counts as a pause at once: its being there is
    the request, and "at once" is what a pause file meant before the
    after-language choice existed.
    """
    try:
        if not pause_file.exists():
            return None
    except OSError:
        return None
    try:
        first = pause_text(pause_file.read_bytes()).strip().splitlines()[:1]
    except FileNotFoundError:
        # Fix (review): Keep Going removes the file; gone between exists() and the read is no request,
        # not an unreadable one, so it must not pause at once.
        return None
    except OSError:
        return PAUSE_NOW
    # Only the exact word asks to wait for the language's end; anything else is the plain pause.
    return PAUSE_LANGUAGE if first and first[0].strip().lower() == PAUSE_AFTER_LANGUAGE else PAUSE_NOW


def pause_requested(pause_file: Path | None, at: str = PAUSE_NOW):
    """The pause check of one run; None when no file was named.

    With *at* ``PAUSE_NOW`` (the check after each answered request) it is true
    only for a plain pause. With ``PAUSE_LANGUAGE`` (the check where one
    language ends and the next begins) it is true for either request: a plain
    pause that arrives right at a language's end stops there too.
    """
    if pause_file is None:
        return None

    def check() -> bool:
        """True when the pause file asks to stop at this point now."""
        mode = pause_mode(pause_file)
        return mode is not None and (at == PAUSE_LANGUAGE or mode == PAUSE_NOW)

    return check


def language_order(items: list) -> list:
    """*items* with each language's texts together, languages in the order they first appear.

    The plan lists texts file by file, so with several translation files a
    language's texts were spread over the run. Pause after this language needs
    each language in one stretch, and batches (one language per request) fill
    better too. Within a language the plan's own order is kept (a stable sort).
    """
    first: dict[str, int] = {}
    for item in items:
        first.setdefault(item.locale, len(first))
    return sorted(items, key=lambda item: first[item.locale])


def word_count(text: str) -> int:
    """Words in an English source text, for the words-per-minute figure (whitespace-separated runs)."""
    return len(str(text or "").split())


def _item_reporter(total: int, per_language: dict[str, int] | None = None, run_id: str | None = None):
    """The per-string callback of one run: prints the line and reports done of *total*.

    One reporter covers every model of the run, so the count does not restart
    when the next model loads. It also sends the English words finished so far
    (progress field ``words``), so a screen can show words per minute, and the
    number of languages not finished yet, the one under way included
    (``languages``, from *per_language*: texts per language), so a screen offers
    "Pause after this language" only while another language follows.

    UX redesign W7: every line also names the text just finished (``key``),
    for the run panel's "Now:" line, and the run's backup id (``run``, from
    *run_id*), so the screen knows which backup run Undo This Run restores,
    for every resumed part. A preview passes no *run_id*: it keeps no backup.
    """
    done = 0
    words = 0
    # Texts still to do per language; a language at 0 is finished and no longer counted.
    left = dict(per_language or {})

    def grow(count: int, locales=()) -> None:
        """Add *count* texts to the total: held texts a run sends after all (runner.release_held).

        *locales* (one entry per released text) also go into the languages
        count, so a language whose only texts to do were held still counts as
        a language under way once they are sent.
        """
        nonlocal total
        total += count
        for locale in locales:
            left[locale] = left.get(locale, 0) + 1
        # Fix (merge with held texts): the new total and languages count went out only with the next
        # finished text, so a run whose every text was held showed 0 languages (no Pause After This
        # Language) until then. Said at once; report(None) repeats the done count unchanged.
        if count:
            report(None)

    def report(item: runner.WorkItem | None, outcome: str = "", detail: str | None = None) -> None:
        """With an item: print it and count it. Without: just show the starting count."""
        nonlocal done, words
        locale = None
        key = None
        # The finished text's outcome under the screen's names (_TALLY_NAMES); None for unchanged and unsent texts.
        counted = None
        if item is not None:
            counted = _TALLY_NAMES.get(outcome)
            # The finished text's ID, for the screen's current-text line (W7).
            key = item.key
            _print_item(item, outcome, detail)
            done += 1
            # Every finished text counts, parked or refused too: the model read and answered it.
            words += word_count(item.request.english)
            locale = item.locale
            if item.locale in left:
                left[item.locale] -= 1
        # Left out when the caller gave no counts (a command that is not a translation run over languages).
        # Fix (merge with held texts): an empty dict is still a count, since a run whose every text was held
        # starts with no planned texts and gains languages only as held texts are released (grow).
        languages = sum(1 for n in left.values() if n > 0) if per_language is not None else None
        _common.progress(t("engine.run.progress.translate"), done=done, total=total, item=locale, step="translate",
                         words=words, languages=languages, key=key, run=run_id,
                         # A preview (no run_id) writes nothing, so it sends no outcome a screen could count as written.
                         outcome=counted if run_id else None)

    def drop(locales) -> None:
        """Take languages that will not be translated in this run out of the count, and say the new count.

        Fix: a model that failed to load left its languages counted as still to
        do, so a screen offered "Pause after this language" with none to follow.
        """
        for locale in locales:
            left.pop(locale, None)
        # Only a changed count is worth a line; report(None) repeats the done count unchanged.
        report(None)

    # Function attributes (reporter.grow, reporter.drop), so callers that only report keep calling report()
    # as before and the one callback object carries all three.
    report.grow = grow  # type: ignore[attr-defined]
    report.drop = drop  # type: ignore[attr-defined]
    return report


def run_models(plan: runner.RunPlan, settings: engine_settings.EngineSettings, backend, run_id: str,
               should_pause=None, pause_at_language=None, keep: list[dict] | None = None) -> int:
    """Take the machine-wide GPU lock, then :func:`_run_models`; another job holding it ends the run with its cause.

    Why here: every model load of this tool (a run, a redo, a preview, a resume) passes through this function, so
    one place keeps two GPU jobs from loading models at once, including a job the Saropa Workspace extension or
    Contacts' old script started (``hub.translate.gpu_lock``). Nothing was loaded or written when it refuses, so
    the exit is the stopped one and the cause line names who holds the GPU and what to do.
    """
    try:
        with gpu_lock.holding():
            return _run_models(plan, settings, backend, run_id, should_pause, pause_at_language, keep)
    except gpu_lock.GpuLockHeld as exc:
        who = exc.holder
        # The English line is for the console; a screen words the cause from the facts.
        _common.err(t("engine.run.gpu_lock_held", name=who.name, holder=who.label or t("engine.run.gpu_lock_other")))
        causes.report("gpu_lock_held", name=who.name, holder=who.label, pid=who.pid or None)
        return EXIT_STOPPED


def _run_models(plan: runner.RunPlan, settings: engine_settings.EngineSettings, backend, run_id: str,
                should_pause=None, pause_at_language=None, keep: list[dict] | None = None) -> int:
    """Each model's strings in turn: load (with step-down), translate, unload. Tests pass a fake backend.

    *keep* (``run --preview``, UI plan 4.8) receives every answer instead of
    the project: ``runner.execute`` writes and parks nothing then, and the
    end-of-run notices about written or held texts are not given, since a
    preview wrote nothing by design.

    *should_pause* (``pause_requested``) ends the run cleanly between requests;
    the next model is then not loaded at all, and the run reports ``run_paused``.
    *pause_at_language* (``pause_requested(..., PAUSE_LANGUAGE)``) is asked only
    where one language ends and another begins: inside a model's texts, and
    before the next model loads (a language always belongs to one model).
    """
    project_modes = (plan.project.config.extra or {}).get("placeholder_modes")
    code = EXIT_OK
    store = plan.holding
    # A preview writes nothing, so it needs no holding database; a real run opens it before any model loads.
    if keep is None and store is None:
        try:
            store = holding_store.HoldingStore.open(hub_settings.paths.hub_root(), plan.project.name)
        except holding_store.HoldingError as exc:
            report_holding_error(exc, plan.project.name)
            return EXIT_USAGE
    # Texts per language of this run (or this resumed part): the screens' Pause choices go by what is left.
    per_language: dict[str, int] = {}
    for item in plan.items:
        per_language[item.locale] = per_language.get(item.locale, 0) + 1
    # W7: the backup run id goes on every progress line, so Undo This Run knows this part; a preview (keep)
    # writes nothing and keeps no backup, so it names none.
    reporter = _item_reporter(len(plan.items), per_language, run_id if keep is None else None)
    # Outcome counts over every model, for the cause of a run that wrote nothing.
    totals: dict[str, int] = {}
    # The same outcomes per language (written, held back, failed), sent as run_tally at a finish or a pause so a
    # screen can say how many texts were really written (_report_tally): the counts line above is localized text.
    by_language: dict[str, dict[str, int]] = {}
    refused_why = ""
    # Shown before the first model loads, which can take a while.
    reporter(None)
    paused = False
    # Fix (review): a model that ended on its own failure (Ollama down, a model that would not load) has
    # already reported that cause and its fix. A pause pressed around the same time used to end the run
    # as run_paused anyway, so the screen showed "Paused" and hid the failure. The failure wins.
    failed_stop = False
    # Texts of models never reached because of a pause, for the paused line's "left" count.
    never_reached = 0
    # Held texts released so far, counted against the run's limit (runner.release_held).
    released_total = 0
    # Started: a language boundary before the first model is no boundary (nothing finished yet).
    started = False
    # Fix (review): a model whose every text was held was never in plan.models, so it was never visited and
    # an updated build under the same tag never got its held texts back. Such a model is visited too, but
    # loaded only when its digest shows it changed (read from the model list, without loading it).
    planned = {i.request.model for i in plan.items}
    # Second tries of refused and held texts (hub.translate.second_pass); it also orders the models, and adds one
    # at the end when another model's texts wait for it.
    again = SecondPass.start(plan, run_id, lambda tag: _loaded_digest(backend, tag),
                             lambda: _room(plan, released_total + again.joined))
    while again.queue:
        model = again.queue.pop(0)
        # Paused (now or during an earlier model): no further model is loaded; its texts stay to do. Each
        # model starts a new language, so a pause after the language under way also stops here.
        if paused or (should_pause is not None and should_pause()) or (
                started and pause_at_language is not None and pause_at_language()):
            paused = True
            never_reached += sum(1 for i in plan.items if i.request.model == model)
            continue
        early: list[runner.WorkItem] = []
        if model not in planned and not again.waiting.get(model):
            early = runner.release_held(plan, model, model, _loaded_digest(backend, model),
                                        _room(plan, released_total + again.joined))
            # Same build as the one that parked them, or unknown: nothing to send, so the model is not loaded.
            # Nothing was tried either, so this model closes no language (started stays as it was).
            if not early:
                # Its held texts may still have a try with another model left.
                if keep is None:
                    again.pass_on(model, [])
                continue
            released_total += len(early)
        # Fix: set only after a load that succeeded, so when the first model failed the check
        # before the second was skipped and "pause after this language" ran on into it. A model
        # that was tried (loaded or failed) closes its languages, so the next model starts a new one.
        started = True
        again.loaded.add(model)
        # Visited only to help with another model's texts: then that model itself or nothing, no step-down.
        helper = model not in planned and not early
        try:
            loaded = loading.prepare(backend, model, dataclasses.replace(
                settings, data={**settings.data, "step_down": {}}) if helper else settings)
        except loading.NoModelLoaded as exc:
            # The run's own texts are done; the ones that waited keep this try for the next run.
            if helper:
                _say(t("engine.run.second_model_refused", error=str(exc)))
                continue
            # The screens get each refused model's cause as data, ahead of the console's sentence.
            for (tag, _reason), error in zip(exc.tried, exc.errors):
                _common.refusal(getattr(error, "code", "load_failed"), tag,
                                error.facts() if hasattr(error, "facts") else {})
            # Only the reasons: each already names its model.
            _common.err(t("engine.run.load_refused", error=str(exc)))
            code = EXIT_STOPPED
            failed_stop = True
            # This model's languages are not translated in this run: out of the languages count.
            reporter.drop({i.locale for i in plan.items if i.request.model == model})
            continue
        except _server_errors() as exc:
            # Fix: a server that was stopped or stuck raised out of the run as a traceback, so the
            # screen said only that the run did not finish. err() here also sends its cause.
            _common.err(t("engine.run.stopped", reason=str(exc)))
            code = EXIT_STOPPED
            # A failure of its own, like a refused load: a pause pressed meanwhile must not hide it.
            failed_stop = True
            # Without a server no other model can load either.
            break
        # A load that succeeded only after dropping a measured size is still said.
        for tag in getattr(backend, "dropped", []):
            _say(t("engine.run.measured_dropped", model=tag))
        getattr(backend, "dropped", []).clear()
        if loaded.stepped_down:
            _say(t("engine.run.step_down", model=model, smaller=loaded.model))
        again.loaded.add(loaded.model)
        digest = _loaded_digest(backend, loaded.model)
        # Held texts of this model whose park was made by another model than the one now loaded (another tag
        # after a step-down, or the same tag with another digest) are sent after all, after the planned ones.
        released = early + runner.release_held(plan, model, loaded.model, digest,
                                               _room(plan, released_total + again.joined))
        released_total += len(released) - len(early)
        for item in released:
            _say(t("engine.run.held_released", resource=item.ref.path, string=item.key, locale=item.locale,
                   model=loaded.model))
        # The progress total and the languages count grow by them, so done never passes total and a released
        # text's language counts as still to do (Pause After This Language waits for it too).
        if released:
            reporter.grow(len(released), [i.locale for i in released])
        # Each language's texts in one stretch, so a pause after the language under way finishes it whole.
        # Released held texts join their own language's stretch (language_order keeps the first appearance).
        own = [second_tries.still_same(i, loaded.model, digest) for i in plan.items if i.request.model == model]
        items = language_order([loading.retarget(i, loaded, settings, project_modes)
                                for i in [*(i for i in own if i.second_try is None), *released]])
        # The second tries of this turn: held texts the plan marked, and texts another model could not close. After
        # a step-down the waiting ones are left: the model that loaded is not the one chosen for them.
        waiting = again.waiting.pop(model, [])
        tries = [i for i in own if i.second_try is not None] + (waiting if loaded.model == model else [])
        engine = LadderEngine(backend, retry_temperature=settings.retry_temperature,
                              split_chars=settings.split_chars, keep_alive=settings.keep_alive)
        try:
            # Fix: a locale file that did not exist yet (an extension with only package.nls.json) had
            # every value refused as missing_file, so the run could never fix a failing build. The
            # first passing value of such a file now creates it; the approval and go-ahead gates
            # above were already passed, and protected projects are refused inside commit_value.
            def send(batch: list, on_item, tag: str = loaded.model, engine=engine) -> runner.RunReport:
                """One pass over *batch* with the loaded model."""
                sub = runner.RunPlan(plan.project, batch, {}, {i.locale: tag for i in batch})
                return runner.execute(sub, engine, run_id=run_id, on_item=on_item,
                                      batch_size=int(settings.batch_size), create_missing=True,
                                      should_pause=should_pause, pause_at_language=pause_at_language, keep=keep,
                                      holding=store)

            # A turn with second tries only has no main pass.
            report = send(items, reporter) if items or not tries else runner.RunReport(run_id)
            again.seen |= {key_of(i) for i, outcome, _detail in report.outcomes if outcome != runner.NOT_SENT}
            # A preview keeps the first answer of a refused text and records nothing, so it makes only planned tries.
            if keep is None and not report.stopped and loaded.model == model:
                tries += again.refused(report, model)
            if tries and report.stopped:
                # Nothing more is sent in this turn: the texts the main pass never counted are still to do.
                _second_tries(again, report, tries, send, reporter, report.stopped, totals, by_language)
            elif tries:
                # The main pass closed its last language, so a pause after the language stops here too.
                pausing = bool((should_pause is not None and should_pause())
                               or (items and pause_at_language is not None and pause_at_language()))
                ready = [second_tries.prepared(loading.retarget(i, loaded, settings, project_modes), settings,
                                               plan.nearby) for i in tries]
                _second_tries(again, report, ready, send, reporter, runner.PAUSED if pausing else None, totals,
                              by_language)
            if keep is None and not report.stopped and loaded.model == model:
                again.pass_on(model, [i for i in tries if i.second_try.id == second_tries.CONTEXT
                                      and key_of(i) not in again.closed])
        except BackupError as exc:
            _common.err(t("engine.run.backup_error", error=str(exc)))
            return EXIT_USAGE
        except holding_store.HoldingError as exc:
            # Broke part-way: what was written is written; stored answers wait in the file.
            report_holding_error(exc, plan.project.name)
            return EXIT_USAGE
        finally:
            finish = getattr(backend, "finish", None)
            if finish is not None:
                finish()
        _print_report(report)
        if report.stopped or report.restored:
            code = EXIT_STOPPED
        # A pause is reported once, after the loop, with the counts of every model.
        if report.stopped == runner.PAUSED:
            paused = True
            # Fix (review): values the run-end check put back are a failure with a fix (values_restored).
            # A paused model skipped _report_stop, so the restore was never reported and the screen said
            # only "Paused". It is reported now, and as a failure of its own it wins over the pause.
            if report.restored:
                causes.report("values_restored", count=len(report.restored),
                              written=report.counts().get(runner.WRITTEN, 0))
                failed_stop = True
        else:
            _report_stop(report, backend)
            # Any other stop (a transient failure) is a failure the screen must show with its fix.
            # Fix (review): so is a model that finished with values restored (values_restored). Only a
            # transient stop set this, so a pause before the next model ended the run as run_paused and
            # the screen showed "Paused" instead of the restored values and their fix.
            if report.stopped or report.restored:
                failed_stop = True
            # Fix (review): a model that stopped early (server down, timeout) left its languages counted as
            # still to do, so a screen offered Pause After This Language with none to follow. Its texts are
            # not translated in this run; the run goes on with the next model.
            if report.stopped:
                reporter.drop({i.locale for i in [*items, *tries]})
        for name, count in report.counts().items():
            totals[name] = totals.get(name, 0) + count
        _tally_outcomes(by_language, report)
        refused_why = refused_why or next((str(detail or "") for _item, outcome, detail in report.outcomes
                                           if outcome == runner.REFUSED), "")
    # Only a run that met no failure of its own ends as paused (see failed_stop above).
    if paused and not failed_stop:
        # A pause is the owner's own stop, not a failure, but the run did not finish: exit 1 and say
        # how far it got, so the screen shows Resume and a console reader knows to run it again.
        # A refused text whose second try was not sent yet is still to do too.
        left = totals.get(runner.NOT_SENT, 0) + never_reached + len(again.unsent)
        _say(t("engine.run.paused", written=totals.get(runner.WRITTEN, 0), left=left))
        # This part's per-language counts before the pause line, so a screen adds them to the parts a Resume runs
        # next and the finished run's total covers every part.
        _report_tally(by_language)
        causes.report("run_paused", written=totals.get(runner.WRITTEN, 0), left=left)
        return EXIT_STOPPED
    # The held notice only on a run that finished well (see _report_held), before a nothing-written cause,
    # which explains a run that wrote nothing more directly and so is the last word.
    # A preview writes nothing on purpose: "nothing written" and the held notice would misstate it.
    if keep is not None:
        return code
    if code == EXIT_OK:
        # The written counts first, so a notice below (held, nothing written, skipped languages) stays the last
        # cause line. Only a run that finished well: a failed run's own cause already says how far it got.
        _report_tally(by_language)
        _report_second_tries(again)
        _report_held(plan)
        # Owner decision: the tool fixes what it can by itself. Every run that finished well ends with the safe
        # rule fixes and writes what is still failing to the hand-over file, whose path the screens show.
        clean_up_after(plan)
        # Region files follow the texts just written, by rules, without a click.
        rules_after(plan)
    _report_nothing_written(totals, refused_why)
    # The skipped languages are the run's last word on a run that finished: the other languages were translated (or
    # said why not), these were not touched and each needs its fix. A failed run keeps its own cause instead; its log
    # still lists them (_print_estimate).
    if code == EXIT_OK:
        _report_skipped_languages(plan)
    return code


def _second_tries(again: SecondPass, report: runner.RunReport, tries: list, send, reporter, stopped: str | None,
                  totals: dict[str, int], by_language: dict[str, dict[str, int]]) -> None:
    """Send one model's second *tries* and put their outcomes into *report*, *totals* and *by_language*.

    *stopped* (a pause, or the main pass's own stop) sends nothing: the tries wait for the next run.
    """
    before = set(again.seen)

    def on_item(item: runner.WorkItem, outcome: str, detail: str | None) -> None:
        """Count a text's first outcome as usual; a text counted before only gets its line and a sign of life."""
        if key_of(item) in again.seen:
            _print_item(item, outcome, detail)
            reporter(None)
            return
        again.seen.add(key_of(item))
        reporter(item, outcome, detail)

    if stopped:
        second = runner.RunReport(report.run_id, [(i, runner.NOT_SENT, stopped) for i in tries], stopped)
    else:
        # A held text that joined for the other model is new to the progress total; every other one is in it already.
        planned = {key_of(i) for i in again.plan.items}
        joined = [i for i in tries if key_of(i) not in before and key_of(i) not in planned]
        if joined:
            reporter.grow(len(joined), [i.locale for i in joined])
        _say(t("engine.run.second_tries_start", count=len(tries)))
        second = send(language_order(tries), on_item)
    # A text an earlier model's turn counted as held back is corrected where it was counted.
    for item, outcome in again.merge(report, second, before):
        totals[runner.PARKED] = totals.get(runner.PARKED, 0) - 1
        totals[outcome] = totals.get(outcome, 0) + 1
        counts = by_language.get(item.locale)
        if counts:
            counts["held"] -= 1
            # An unchanged text is neither written nor a problem (_TALLY_NAMES).
            if outcome == runner.WRITTEN:
                counts["written"] += 1


def _report_second_tries(again: SecondPass) -> None:
    """How many refused texts the run closed by asking in another way: a console line and the ``second_tries`` cause.

    Only when a text was tried again; texts still open after it are in the held counts.
    """
    if not again.tried:
        return
    _say(t("engine.run.second_tries_done", closed=len(again.closed), tried=len(again.tried)))
    causes.report("second_tries", closed=len(again.closed), tried=len(again.tried))


def clean_up_after(plan: runner.RunPlan, hub: Path | None = None) -> after_run.CleanUp:
    """Safe rule fixes in the run's languages, then the hand-over file; said on the console and as a cause line.

    The cause line ``run_cleanup`` (facts ``fixed``, ``left``, ``file``, ``backup``, ``error``) is a notice of a
    run that ended well: the screens word it and show the hand-over file's full path with Copy Path.
    """
    locales = {item.locale for item in plan.items}
    hub_root = hub_settings.paths.hub_root(hub)
    # The project's own "format translation files" choice (extension project settings, default on). The check of
    # the files always runs; only the rewriting follows the switch.
    own = runner.project_settings(hub_root, plan.project.name)
    result = after_run.clean_up(plan.project, locales, hub_root, fmt=json_format.enabled(own))
    if result.fixed:
        _say(t("engine.run.cleanup_fixed", count=result.fixed, backup=result.backup or ""))
    _say(t("engine.run.cleanup_left", count=result.left, file=result.file) if result.file
         else t("engine.run.cleanup_none") if not result.error else t("engine.run.cleanup_error", error=result.error))
    if result.file and result.error:
        _say(t("engine.run.cleanup_error", error=result.error))
    # The check and format pass over the language files: its count line always, a cause only when it has something to say.
    if result.files is not None:
        for line in json_format.console_lines(result.files, plan.project.name):
            _say(line)
        causes.report_files_checked(result.files.row(), "run")
    causes.report("run_cleanup", fixed=result.fixed, left=result.left, file=result.file, backup=result.backup,
                  detail=causes.one_line(result.error) if result.error else None)
    return result


def rules_after(plan: runner.RunPlan, hub: Path | None = None) -> None:
    """Write the rule-made variant files after a run; said as a cause line with the backup run Undo restores.

    A failure here never fails the translation run, which has already written
    its texts: it is logged and said, with the command that does it again.
    """
    from hub.cli import variants  # noqa: PLC0415 - the rules command, loaded only after a finished run

    name = plan.project.name
    try:
        done = variants.make_by_rules(name, hub_settings.paths.hub_root(hub))
    except Exception as exc:  # noqa: BLE001 - see the docstring
        from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

        crash.note(f"run.rules_after for project {name}", exc)
        _say(t("engine.run.rules_error", project=name, error=causes.one_line(str(exc))))
        return
    # Nothing owed (or a project that may not be written) says nothing.
    if not done.get("written") or not done.get("backup_run"):
        return
    _say(t("engine.run.rules_written", count=done["written"], run=done["backup_run"], project=name))
    # Fix (review): the run declared only its own --locale languages, so with commit after review on the region files
    # written here stayed uncommitted. The screen adds these languages to what the run wrote.
    causes.report("rules_written", written=done["written"], run=done["backup_run"],
                  locales=",".join(done.get("locales") or []))


def _room(plan: runner.RunPlan, released: int) -> int | None:
    """How many more held texts a run may release under its --limit (None: no limit).

    The plan already holds up to the limit's worth of texts; released ones
    fill only what is left, so a run never sends more than it was asked for.
    """
    # No limit: every released text may go.
    if plan.limit is None:
        return None
    return max(0, plan.limit - len(plan.items) - released)


def _loaded_digest(backend, model: str) -> str | None:
    """The digest the backend reports for *model*, or None when it has none or cannot say.

    The Ollama backend reads it from the same local model list a load reads
    (``/api/tags``, read only, cached per model for the run); no model is
    loaded for it and nothing outside the machine is contacted.
    Unknown is never an error: held texts then stay held (``runner.held_reason``).
    """
    getter = getattr(backend, "model_digest", None)
    # A backend without digests (or a server that stopped answering just now) leaves the hold by tag.
    if getter is None:
        return None
    try:
        return getter(model) or None
    except Exception as exc:  # noqa: BLE001 - any failure reads as "unknown", the safe side
        # Logged with context (was silent): held texts stay held, and the record says the digest read failed.
        from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

        crash.note(f"run._loaded_digest for model {model}", exc)
        return None


def _server_errors():
    """The exception types of a server that is down or answers with an error (no socket at import)."""
    from hub.engines.ollama import OllamaError, OllamaUnavailable  # noqa: PLC0415

    return (OllamaUnavailable, OllamaError)


# The ladder's transient reasons as cause codes; any other reason is sent as "run_stopped".
_STOP_CAUSES = {"server_down": "ollama_not_running", "timeout": "ollama_timeout",
                "server_error": "ollama_server_error"}


def _report_stop(report: runner.RunReport, backend) -> None:
    """Why one model's strings ended early, with how far it got (a partial run says its cause too)."""
    counts = report.counts()
    written, left = counts.get(runner.WRITTEN, 0), counts.get(runner.NOT_SENT, 0)
    if report.stopped:
        code = _STOP_CAUSES.get(report.stopped, "run_stopped")
        # The server's own words name a full memory; the transient reason alone does not.
        detail = str(getattr(backend, "last_error", "") or "")
        if code == "ollama_server_error" and "memory" in detail.lower():
            code = "out_of_memory"
        causes.report(code, written=written, left=left, detail=causes.one_line(detail or report.stopped))
    elif report.restored:
        causes.report("values_restored", count=len(report.restored), written=written)


# The outcomes run_tally counts, under the names a screen shows: written to the file, held back by a check (parked),
# refused at the write (failed). Unchanged and not-sent texts are neither written nor a problem, so they are left out.
_TALLY_NAMES = {runner.WRITTEN: "written", runner.PARKED: "held", runner.REFUSED: "failed"}


def _tally_outcomes(by_language: dict[str, dict[str, int]], report: runner.RunReport) -> None:
    """Add one model's outcomes to the per-language counts (written, held, failed)."""
    for item, outcome, _detail in report.outcomes:
        name = _TALLY_NAMES.get(outcome)
        # Unchanged and not-sent texts are not counted (see _TALLY_NAMES).
        if name is None:
            continue
        counts = by_language.setdefault(item.locale, {"written": 0, "held": 0, "failed": 0})
        counts[name] += 1


def _report_tally(by_language: dict[str, dict[str, int]]) -> None:
    """One run_tally cause line per language: texts written, held back and failed in this run (or part).

    The finish notification says how many texts were written from these, and Show Details lists them per
    language. A paused part sends its own; the screen adds the parts of a resumed run together. A language
    whose texts were all unchanged sends nothing, so a run that only met unchanged texts reports no writes.
    One line per language keeps every fact a flat count (a cause line's facts are flat and bounded).
    """
    for locale in sorted(by_language):
        counts = by_language[locale]
        causes.report("run_tally", locale=locale, written=counts["written"], held=counts["held"], failed=counts["failed"])


def _report_nothing_written(totals: dict[str, int], refused_why: str) -> None:
    """A run that finished and wrote nothing says why: held back by checks, or refused at the write."""
    # A run that wrote something, or stopped with strings unsent, already has its result or its cause.
    if totals.get(runner.WRITTEN, 0) or totals.get(runner.NOT_SENT, 0):
        return
    parked, refused = totals.get(runner.PARKED, 0), totals.get(runner.REFUSED, 0)
    if parked and parked >= refused:
        causes.report("all_held", count=parked)
    elif refused:
        causes.report("writes_refused", count=refused, detail=causes.one_line(refused_why))


def _print_item(item: runner.WorkItem, outcome: str, detail: str | None) -> None:
    """One line per finished string."""
    _say(t("engine.run.item", string=item.key, locale=item.locale, outcome=outcome, detail=detail or ""))


def _print_report(report: runner.RunReport) -> None:
    """Counts, a stop reason and any value the run-end check restored."""
    counts = report.counts()
    _say(t("engine.run.done", written=counts.get(runner.WRITTEN, 0), parked=counts.get(runner.PARKED, 0),
           refused=counts.get(runner.REFUSED, 0), not_sent=counts.get(runner.NOT_SENT, 0)))
    # A pause gets its own line after every model (run_models), so it is not called a stop here.
    if report.stopped and report.stopped != runner.PAUSED:
        _say(t("engine.run.stopped", reason=report.stopped))
    for line in report.restored:
        _say(t("engine.run.restored", line=line))
