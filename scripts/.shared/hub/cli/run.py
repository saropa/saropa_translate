"""``run`` subcommand: translate a project's strings, estimate first, write only through C6 (WS10 task 6).

The disabled legacy port that used to hold ``translate.py run``
(``cmd_translate.py``) is retired, so this is the plan's ``run``.
``translate.py translate`` stays as an alias of it (``scripts/translate.py``
row aliases), because the first WS10 runs and docs used that name.

Command (``scripts/translate.py run ...``)::

    run <project> [--locale TAG ...] [--level missing|failed|outdated ...] [--key PATTERN ...]
                  [--limit N] [--model TAG] [--dry-run] [--json] [--backup-root DIR]
                  [--pause-file PATH]

Pause and resume: with ``--pause-file PATH``, the run checks after each
answered request whether PATH exists. When it does, the answers already in
are written, nothing more is sent, each model is unloaded and the run ends
with the ``run_paused`` cause (exit 1). Running the same command again is the
resume: the plan only holds what is still missing, failed or outdated, so the
finished texts are kept and never sent twice. The editor screens create the
file from their Pause button; on a console, create the file by hand.

Order of work:

1. Plan (``hub.translate.runner.plan_run``): the strings at the asked levels
   (default ``missing``, ``failed``, ``outdated``) and locales (default the
   project's), with blocked strings and rule-made English variants left out.
2. Print the estimate: strings and estimated tokens per locale and the model
   each uses. Seconds per string are not measured yet (E1b), so no time is
   printed as if it were known.
3. ``--dry-run``: print every request (resource, key, locale, model,
   adapter, modes, ``num_ctx``) and stop. Nothing is contacted or written.
4. Otherwise the project must be named by its registered name and approved
   for changes (``hub.write.approval``), then the go-ahead is checked (``hub.engines.gate``: the owner's
   ``SAROPA_TRANSLATE_OWNER_GO`` for this run, no agent session), each model
   is loaded and checked for full GPU residency (a refused load tries the
   smaller models the owner listed in ``step_down``, ``hub.translate.loading``),
   the ladder translates, every ``ok`` value goes through ``commit_value`` and
   every failure is parked. Each model is unloaded when its strings are done.

Exit codes: 0 the run finished (parked strings are not an error: they are
in the review queue); 1 the run stopped early (transient failure, a model
that did not load) or a write was restored at run end; 2 usage, config,
approval or go-ahead refusal.
"""
from __future__ import annotations

import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from hub import causes, progress
from hub import settings as hub_settings
from hub.engines import EngineNotAllowed, require_allowed
from hub.engines import settings as engine_settings
from hub.engines.gate import GoAhead, NoGoAhead
from hub.l10n import t
from hub.project_config import ConfigError
from hub.settings import registry
from hub.translate import loading, runner
from hub.translate.ladder import LadderEngine
from hub.write.backup import BackupError
from hub.write.commit import ProjectRef

from . import _common

NAME = "run"
HELP = "engine.run.help"
EXIT_OK, EXIT_STOPPED, EXIT_USAGE = _common.OK, _common.FAILED, _common.USAGE
LEVEL_CHOICES = ("missing", "failed", "outdated")


def configure(parser) -> None:
    """Arguments of ``translate``."""
    parser.add_argument("project", help=t("engine.run.opt.project"))
    parser.add_argument("--locale", action="append", default=[], metavar="TAG", help=t("engine.run.opt.locale"))
    parser.add_argument("--level", action="append", default=[], choices=LEVEL_CHOICES,
                        help=t("engine.run.opt.level"))
    parser.add_argument("--key", action="append", default=[], metavar="PATTERN", help=t("engine.run.opt.key"))
    # One language file (its path, or the resource name): with --key it names exactly one text (Translate Again).
    parser.add_argument("--resource", action="append", default=[], metavar="PATH", help=t("engine.run.opt.resource"))
    parser.add_argument("--limit", type=int, default=None, metavar="N", help=t("engine.run.opt.limit"))
    parser.add_argument("--model", default=None, metavar="TAG", help=t("engine.run.opt.model"))
    parser.add_argument("--dry-run", dest="dry_run", action="store_true", help=t("engine.run.opt.dry_run"))
    parser.add_argument("--json", action="store_true", help=t("engine.run.opt.json"))
    parser.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                        help=t("engine.run.opt.backup_root"))
    # The pause request travels as a file, not a signal: Windows has no signal a child can catch
    # cleanly, and a file also works from a console (create it to pause).
    parser.add_argument("--pause-file", dest="pause_file", metavar="PATH", type=Path, default=None,
                        help=t("engine.run.opt.pause_file"))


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
                           levels=args.level or runner.DEFAULT_LEVELS, keys=args.key,
                           resources=getattr(args, "resource", None) or [],
                           glossary=runner.merged_glossary(_shared(root).get("glossary") or [],
                                                           own.get("glossary") or []),
                           skip_locales=_rule_locales(project),
                           limit=args.limit,
                           # Fix: the screens' read-only count (--dry-run --json) failed outright on a
                           # fresh setup ("no model chosen"), so Run > Translate said the texts could not
                           # be counted. That count now lists the strings with model null and names the
                           # locales in "no_model"; a real run and the text dry run still refuse.
                           count_unassigned=bool(args.dry_run and args.json))
    return project, settings, plan


def _print_estimate(plan: runner.RunPlan) -> None:
    """The estimate lines: totals, then one line per locale."""
    est = plan.estimate()
    _say(t("engine.run.estimate", strings=est["strings"], locales=len(est["locales"])))
    for locale, row in est["locales"].items():
        _say(t("engine.run.estimate_locale", locale=locale, strings=row["strings"], model=row["model"],
               prompt_tokens=row["prompt_tokens"], output_tokens=row["output_tokens"]))
    for reason, count in sorted(est["skipped"].items()):
        _say(t("engine.run.skipped", reason=reason, count=count))
    # Each held text by name with what to do (runner.held_reason): a count alone would not say which.
    for row in plan.held:
        _say(t("engine.run.held_line", resource=row["resource"], string=row["key"], locale=row["locale"],
               model=row["model"]))
    created = plan.would_create()
    # Said before any go-ahead, so a run that adds files to the project never does it unannounced.
    if created:
        _say(t("engine.run.create_count", count=len(created)))
    _say(t("engine.run.time_unmeasured"))


def run(args) -> int:
    """Run ``translate``; returns the exit code."""
    root = _common.hub_root(args)
    plan_progress()
    try:
        project, settings, plan = build_plan(args, root)
    except (LookupError, registry.RegistryError, ConfigError, runner.RunRefused, EngineNotAllowed,
            OSError, ValueError) as exc:
        _common.err(t("engine.run.error", error=str(exc)))
        return EXIT_USAGE
    if args.json and args.dry_run:
        # would_create: the locale files a real run creates (additive to run-dry.v1).
        # no_model (additive): locales whose strings are listed with model null because no model is
        # chosen for them yet; a reader asks the user to choose one before a real run.
        _common.print_json({"schema": "run-dry.v1", "project": project.name, "estimate": plan.estimate(),
                            "requests": plan.request_list() + plan.unassigned, "would_create": plan.would_create(),
                            # held (additive): texts not sent again (runner.held_reason), one row each.
                            "held": plan.held,
                            "no_model": plan.no_model_locales()})
        return EXIT_OK
    _print_estimate(plan)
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
            _report_held(plan)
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
    # Nothing held: nothing to say.
    if plan.held:
        causes.report(runner.HELD_SHARED, count=len(plan.held))


def record_run(root: Path, project: ProjectRef) -> None:
    """Record the project's state after a run (read-only audit, no model); a failure is said."""
    problem = progress.record_audit(root, project.root, project.name, progress.RUN)
    if problem:
        _common.err(t("cli.progress.not_recorded", project=project.name, detail=problem))


def _dispatch(plan: runner.RunPlan, settings: engine_settings.EngineSettings, go: GoAhead,
              root: Path | None = None, pause_file: Path | None = None) -> int:
    """Real run, one model at a time (plan 5.6: one model loaded at once). Owner's PC only."""
    from hub.engines.loaded_sizes import LoadedSizes  # noqa: PLC0415
    from hub.engines.ollama import (  # noqa: PLC0415
        OllamaBackend,
        OllamaClient,
    )
    from hub.pc_profile.live import real_resources  # noqa: PLC0415 - WS18 live readers; builds the required context
    client = OllamaClient(go, port=settings.port, timeout=float(settings.timeout_seconds))
    backend = OllamaBackend(client, resources=real_resources(), think_off=settings.think_off,
                            offload_ok=tuple(settings.offload_models), stream=settings.stream,
                            stall_seconds=float(settings.stall_seconds),
                            sizes=LoadedSizes(hub_settings.paths.hub_root(root)))
    return run_models(plan, settings, backend, new_run_id(), pause_requested(pause_file))


def plan_progress() -> None:
    """The ``plan`` progress step (contract C-A), shared by ``run`` and ``redo run``; indeterminate."""
    _common.progress(t("engine.run.progress.plan"), step="plan")


def pause_requested(pause_file: Path | None):
    """The pause check of one run: true once *pause_file* exists; None when no file was named.

    A file that cannot be checked (a vanished drive) counts as no pause, so a
    broken path never stops a run the owner did not ask to stop.
    """
    if pause_file is None:
        return None

    def check() -> bool:
        """True when the pause file exists now."""
        try:
            return pause_file.exists()
        except OSError:
            return False

    return check


def word_count(text: str) -> int:
    """Words in an English source text, for the words-per-minute figure (whitespace-separated runs)."""
    return len(str(text or "").split())


def _item_reporter(total: int):
    """The per-string callback of one run: prints the line and reports done of *total*.

    One reporter covers every model of the run, so the count does not restart
    when the next model loads. It also sends the English words finished so far
    (progress field ``words``), so a screen can show words per minute.
    """
    done = 0
    words = 0

    def grow(count: int) -> None:
        """Add *count* texts to the total: held texts a run sends after all (runner.release_held)."""
        nonlocal total
        total += count

    def report(item: runner.WorkItem | None, outcome: str = "", detail: str | None = None) -> None:
        """With an item: print it and count it. Without: just show the starting count."""
        nonlocal done, words
        locale = None
        if item is not None:
            _print_item(item, outcome, detail)
            done += 1
            # Every finished text counts, parked or refused too: the model read and answered it.
            words += word_count(item.request.english)
            locale = item.locale
        _common.progress(t("engine.run.progress.translate"), done=done, total=total, item=locale, step="translate",
                         words=words)

    # Reached as reporter.grow, so the one callback object carries both.
    report.grow = grow  # type: ignore[attr-defined]
    return report


def run_models(plan: runner.RunPlan, settings: engine_settings.EngineSettings, backend, run_id: str,
               should_pause=None) -> int:
    """Each model's strings in turn: load (with step-down), translate, unload. Tests pass a fake backend.

    *should_pause* (``pause_requested``) ends the run cleanly between requests;
    the next model is then not loaded at all, and the run reports ``run_paused``.
    """
    project_modes = (plan.project.config.extra or {}).get("placeholder_modes")
    code = EXIT_OK
    reporter = _item_reporter(len(plan.items))
    # Outcome counts over every model, for the cause of a run that wrote nothing.
    totals: dict[str, int] = {}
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
    # Fix (review): a model whose every text was held was never in plan.models, so it was never visited and
    # an updated build under the same tag never got its held texts back. Such a model is visited too, but
    # loaded only when its digest shows it changed (read from the model list, without loading it).
    planned = set(plan.models.values())
    for model in sorted(planned | {work.request.model for work, _digest in plan.held_work}):
        # Paused (now or during an earlier model): no further model is loaded; its texts stay to do.
        if paused or (should_pause is not None and should_pause()):
            paused = True
            never_reached += sum(1 for i in plan.items if i.request.model == model)
            continue
        early: list[runner.WorkItem] = []
        if model not in planned:
            early = runner.release_held(plan, model, model, _loaded_digest(backend, model),
                                        _room(plan, released_total))
            # Same build as the one that parked them, or unknown: nothing to send, so the model is not loaded.
            if not early:
                continue
            released_total += len(early)
        try:
            loaded = loading.prepare(backend, model, settings)
        except loading.NoModelLoaded as exc:
            # The screens get each refused model's cause as data, ahead of the console's sentence.
            for (tag, _reason), error in zip(exc.tried, exc.errors):
                _common.refusal(getattr(error, "code", "load_failed"), tag,
                                error.facts() if hasattr(error, "facts") else {})
            # Only the reasons: each already names its model.
            _common.err(t("engine.run.load_refused", error=str(exc)))
            code = EXIT_STOPPED
            failed_stop = True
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
        # Held texts of this model whose park was made by another model than the one now loaded (another tag
        # after a step-down, or the same tag with another digest) are sent after all, after the planned ones.
        released = early + runner.release_held(plan, model, loaded.model, _loaded_digest(backend, loaded.model),
                                               _room(plan, released_total))
        released_total += len(released) - len(early)
        for item in released:
            _say(t("engine.run.held_released", resource=item.ref.path, string=item.key, locale=item.locale,
                   model=loaded.model))
        # The progress total grows by them, so done never passes total.
        if released:
            reporter.grow(len(released))
        items = [loading.retarget(i, loaded, settings, project_modes)
                 for i in [*(i for i in plan.items if i.request.model == model), *released]]
        sub = runner.RunPlan(plan.project, items, {}, {i.locale: loaded.model for i in items})
        engine = LadderEngine(backend, retry_temperature=settings.retry_temperature,
                              split_chars=settings.split_chars, keep_alive=settings.keep_alive)
        try:
            # Fix: a locale file that did not exist yet (an extension with only package.nls.json) had
            # every value refused as missing_file, so the run could never fix a failing build. The
            # first passing value of such a file now creates it; the approval and go-ahead gates
            # above were already passed, and protected projects are refused inside commit_value.
            report = runner.execute(sub, engine, run_id=run_id, on_item=reporter,
                                    batch_size=int(settings.batch_size), create_missing=True,
                                    should_pause=should_pause)
        except BackupError as exc:
            _common.err(t("engine.run.backup_error", error=str(exc)))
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
        for name, count in report.counts().items():
            totals[name] = totals.get(name, 0) + count
        refused_why = refused_why or next((str(detail or "") for _item, outcome, detail in report.outcomes
                                           if outcome == runner.REFUSED), "")
    # Only a run that met no failure of its own ends as paused (see failed_stop above).
    if paused and not failed_stop:
        # A pause is the owner's own stop, not a failure, but the run did not finish: exit 1 and say
        # how far it got, so the screen shows Resume and a console reader knows to run it again.
        left = totals.get(runner.NOT_SENT, 0) + never_reached
        _say(t("engine.run.paused", written=totals.get(runner.WRITTEN, 0), left=left))
        causes.report("run_paused", written=totals.get(runner.WRITTEN, 0), left=left)
        return EXIT_STOPPED
    # The held notice only on a run that finished well (see _report_held), before a nothing-written cause,
    # which explains a run that wrote nothing more directly and so is the last word.
    if code == EXIT_OK:
        _report_held(plan)
    _report_nothing_written(totals, refused_why)
    return code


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
    except Exception:  # noqa: BLE001 - any failure reads as "unknown", the safe side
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
