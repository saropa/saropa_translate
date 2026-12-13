"""``after_run <folder>``: the project's own steps after a translation run (UI plan 9.6, work item 18).

Commands (``scripts/translate.py after_run ...``)::

    after_run <folder> list [--json]
    after_run <folder> presets [--json]
    after_run <folder> enable STEP
    after_run <folder> disable STEP
    after_run <folder> auto STEP on|off [--confirm-irreversible]
    after_run <folder> run STEP [--confirm-irreversible] [--json]
    after_run <folder> run-auto [--when after|before|before_commit|written] [--json]
    after_run <folder> interpreters [--json]
    after_run <folder> python STEP PATH|default [--json]
    after_run <folder> app-files [--json]
    after_run <folder> app-files-link SET PATTERN|none|auto [--json]

``app-files`` compares each set of translation files with the app's own copy
of it (``hub.after_run.app_files``): per language, the texts the copy does not
hold as the translation file has them. It reads the project only; the copy it
finds is kept in the tool's data folder, never in the project.
``app-files-link`` keeps the owner's pick of that copy (Setup > After Translating);
``none`` says the app has no copy, ``auto`` finds it again. Neither runs a
step or needs a click: they change only what the tool compares.

Project scripts (work item 18b) are steps with ``script`` (a Python file in
the project) instead of ``command``. ``interpreters`` lists the Pythons on
this PC with their versions; ``python`` keeps the one a script runs with
(the owner's act, like ``enable``: a Python is what runs). Every step has a
``when``: ``after`` (default; ``run-auto`` runs these, then the ``check``
steps), ``before`` (``run-auto --when before``, before a translation run;
a failure there stops the run), ``before_commit`` (``run-auto --when
before_commit``, right after translations are written and before any commit:
the project's own cleanup that its commit check needs) or ``manual`` (Run Now
only). ``run-auto --when written`` is the whole chain after a write when no
automatic commit sits between: before_commit, then after, then check.

The steps are listed in the project's settings (``after_run``; added with
``projconf <folder> change --op add-after-step``). A settings file is not the
owner's consent, so:

* a step runs only after the owner enables it on this PC (``enable``), and a
  change to its command, folder or irreversible mark needs enabling again;
* ``enable``, ``auto ... on`` and ``run`` need the owner's own act: the
  confirm click (``SAROPA_TRANSLATE_CLICK``) or a typed yes at a console;
* an agent session is refused for every action that can lead to a run, even
  ``run-auto``, whatever it sets;
* a step marked ``irreversible`` (it uploads or cannot be undone) also needs
  ``--confirm-irreversible``: the screen's inline confirm, which shows the
  step's note first. Turning on "run automatically" for such a step needs
  the same flag, because the opt-in is then the only consent each run gets.

``run-auto`` runs, in settings order, every step the owner set to run
automatically after a run; a failed step stops the steps after it. Off by
default: a step never runs by itself until the owner turns it on. With
nothing set for the moment asked it exits 0 at once (no lock, no agent
check), so a caller may run ``run-auto --when before`` before every
translation run without reading ``list`` first.

``list``, ``presets``, ``enable``, ``disable`` and ``auto`` print JSON
(``after-run-steps.v1``; ``--json`` is accepted for the screens' command
lines). ``run`` and ``run-auto`` stream the step's output to the console,
or to stderr with ``--json`` so stdout holds only the result document
(``after-run-result.v1``). Every run writes a log (``hub.after_run.runner``).

Exit codes: 0 done; 1 refused, or a step failed; 2 not a folder, or the
tool's own records are damaged.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from hub.after_run import app_files as _app_files
from hub.after_run import presets as _presets
from hub.after_run import python as _python
from hub.after_run import runner, steps
from hub.engines.gate import _target_paths, agent_variables
from hub.l10n import t
from hub.project_config._io import JsonFileError
from hub.settings import registry

from . import _common

NAME = "after_run"
HELP = "after_run.help"
LIST_SCHEMA = "after-run-steps.v1"
RESULT_SCHEMA = "after-run-result.v1"
PRESETS_SCHEMA = "after-run-presets.v1"
# Refusal ids (stable; their English text is in after_run.json). Each text says what to do.
AGENT = "after_run.refused.agent"
NO_CONSENT = "after_run.refused.no_consent"
NOT_ENABLED = "after_run.refused.not_enabled"
CHANGED = "after_run.refused.changed"
NEEDS_CONFIRM = "after_run.refused.needs_confirm"
UNKNOWN_STEP = "after_run.refused.unknown_step"
PROTECTED = "after_run.refused.protected"
BUSY = "after_run.refused.busy"
UNREADABLE = "after_run.refused.unreadable"
DAMAGED = "after_run.refused.damaged_record"
# Why a step of run-auto did not run.
AFTER_FAILURE = "after_run.skipped.after_failure"
# Work item 18b refusals: a manual-only step set to run by itself; a path that is not a Python that answers.
MANUAL_ONLY = "after_run.refused.manual_only"
NOT_SCRIPT = "after_run.refused.not_script"
NOT_PYTHON = "after_run.refused.not_python"
INTERPRETERS_SCHEMA = "after-run-interpreters.v1"
# app-files-link refusals: a set the settings do not list; a path that is not a folder inside the project.
UNKNOWN_SET = "after_run.refused.unknown_set"
BAD_PATTERN = "after_run.refused.bad_pattern"
OWN_FOLDER = "after_run.refused.own_folder"
ON_OFF = ("on", "off")
# The moments run-auto serves, each as the step moments (``when``) it runs, in that order. "after" a translation run
# (the after steps, then the checks); "before" one; "before_commit" (the cleanup a commit needs, run on its own when
# the tool's automatic commit follows); "written" (everything after a write, when no automatic commit follows).
PHASE_STEPS = {
    "after": ("after", "check"),
    "before": ("before",),
    "before_commit": ("before_commit",),
    "written": ("before_commit", "after", "check"),
}
PHASES = tuple(PHASE_STEPS)
# The word that puts a script back on the default Python (the one running the tool).
DEFAULT_PYTHON = "default"


def configure(parser) -> None:
    """The folder, then one action."""
    parser.add_argument("folder", help=t("after_run.opt.folder"))
    actions = parser.add_subparsers(dest="action", metavar="ACTION", required=True)
    listing = actions.add_parser("list", help=t("after_run.list.help"))
    listing.add_argument("--json", action="store_true", help=t("after_run.opt.json"))
    offered = actions.add_parser("presets", help=t("after_run.presets.help"))
    offered.add_argument("--json", action="store_true", help=t("after_run.opt.json"))
    enable = actions.add_parser("enable", help=t("after_run.enable.help"))
    enable.add_argument("step", help=t("after_run.opt.step"))
    enable.add_argument("--json", action="store_true", help=t("after_run.opt.json"))
    disable = actions.add_parser("disable", help=t("after_run.disable.help"))
    disable.add_argument("step", help=t("after_run.opt.step"))
    disable.add_argument("--json", action="store_true", help=t("after_run.opt.json"))
    auto = actions.add_parser("auto", help=t("after_run.auto.help"))
    auto.add_argument("step", help=t("after_run.opt.step"))
    auto.add_argument("state", choices=ON_OFF, help=t("after_run.opt.state"))
    auto.add_argument("--confirm-irreversible", dest="confirm_irreversible", action="store_true",
                      help=t("after_run.opt.confirm_irreversible"))
    auto.add_argument("--json", action="store_true", help=t("after_run.opt.json"))
    run_one = actions.add_parser("run", help=t("after_run.run.help"))
    run_one.add_argument("step", help=t("after_run.opt.step"))
    run_one.add_argument("--confirm-irreversible", dest="confirm_irreversible", action="store_true",
                         help=t("after_run.opt.confirm_irreversible"))
    run_one.add_argument("--json", action="store_true", help=t("after_run.opt.json"))
    run_auto = actions.add_parser("run-auto", help=t("after_run.run_auto.help"))
    run_auto.add_argument("--when", choices=PHASES, default="after", help=t("after_run.opt.when"))
    run_auto.add_argument("--json", action="store_true", help=t("after_run.opt.json"))
    found = actions.add_parser("interpreters", help=t("after_run.interpreters.help"))
    found.add_argument("--json", action="store_true", help=t("after_run.opt.json"))
    pick = actions.add_parser("python", help=t("after_run.python.help"))
    pick.add_argument("step", help=t("after_run.opt.step"))
    pick.add_argument("path", help=t("after_run.opt.python_path"))
    pick.add_argument("--json", action="store_true", help=t("after_run.opt.json"))
    # The tag placeholder is passed as a value: the catalog substitutes names only, and {file_tag} is literal here.
    tag = _app_files.base.FILE_TAG_FIELD
    compare = actions.add_parser("app-files", help=t("after_run.app_files.help"))
    compare.add_argument("--json", action="store_true", help=t("after_run.opt.json"))
    link = actions.add_parser("app-files-link", help=t("after_run.app_files_link.help", tag=tag))
    link.add_argument("resource", help=t("after_run.opt.resource"))
    link.add_argument("pattern", help=t("after_run.opt.app_pattern", tag=tag))
    link.add_argument("--json", action="store_true", help=t("after_run.opt.json"))


def _reason(key: str, **values) -> dict:
    """One refusal: the stable id and its text (which says what to do)."""
    return {"reason_key": key, "reason": t(key, **values)}


def _step_view(hub: Path, project: steps.Project, step, last: dict) -> dict:
    """One step as the card shows it: what runs, the switches on this PC and the last result."""
    view = {"name": step.name, "command": steps.command_text(step), "irreversible": step.irreversible,
            "note": step.note, "exit_codes": {str(code): words for code, words in step.exit_codes.items()},
            **steps.state(hub, project, step), "last": last.get(step.name.casefold()),
            # 18b: when it runs by itself, what kind it is, and where it runs.
            "when": step.when, "kind": "script" if step.script is not None else "command",
            "script": step.script, "args": list(step.args), "cwd": step.cwd,
            "requires_python": step.requires_python, "python": None}
    info = _python.for_step(hub, project.folder, step)
    # A script's Python, its version and whether it meets the requirement; the problem comes worded with its fix.
    if info is not None:
        view["python"] = {**info, "problem_text": runner.python_problem_words(info) if info["problem"] else None}
    return view


def _view(hub: Path, project: steps.Project) -> dict:
    """The ``after-run-steps.v1`` document; a damaged record on this PC is reported, never guessed around."""
    doc: dict = {"schema": LIST_SCHEMA, "project": project.name, "error": None, "approved": project.approved,
                 "log_folder": str(runner.log_folder(hub, project)), "steps": [], "applied": False, "refused": []}
    # Settings the tool cannot read offer no step; the reason names the problem so it can be fixed.
    if project.error is not None:
        doc["error"] = {**_reason(UNREADABLE), "detail": project.error}
        return doc
    try:
        last = steps.last_results(hub, project.folder)
        doc["steps"] = [_step_view(hub, project, step, last) for step in project.steps]
    except JsonFileError:
        # The enabled record is damaged: nothing is shown as enabled, and the reason says how to reset it.
        doc["error"] = _reason(DAMAGED, path=str(steps.data_folder(hub) / steps.ENABLED_FILE))
    return doc


def _consent(prompt_key: str, step_name: str) -> dict | None:
    """None when the owner confirmed this act (the confirm click or a typed yes); else the refusal.

    An agent session never counts, whatever it sets (``click_confirmed`` and
    the check before it both say so).
    """
    found = agent_variables(dict(os.environ))
    # The owner's act only: an agent may list steps but never enable or run one.
    if found:
        return _reason(AGENT, names=", ".join(found))
    if _common.click_confirmed():
        return None
    # Without the click only a person at a console can confirm; a pipe never does.
    if not sys.stdin.isatty():
        return _reason(NO_CONSENT)
    try:
        answer = input(t(prompt_key, step=step_name))
    except (EOFError, KeyboardInterrupt):
        answer = ""
    return None if answer.strip().lower() == "yes" else _reason(NO_CONSENT)


def _find(project: steps.Project, name: str) -> tuple[object | None, dict | None]:
    """``(step, None)``, or ``(None, refusal)`` when the settings are unreadable or name no such step."""
    if project.error is not None:
        return None, _reason(UNREADABLE)
    step = project.step(name)
    # A name the settings do not list (a typo, or a step removed since the screen drew it).
    if step is None:
        return None, _reason(UNKNOWN_STEP, step=name)
    return step, None


def _protected(project: steps.Project) -> dict | None:
    """The refusal for a protected folder (saropa_lints): the tool never runs anything there."""
    return _reason(PROTECTED) if _target_paths().is_protected(project.folder) else None


def _switch(hub: Path, project: steps.Project, args) -> tuple[dict, int]:
    """``enable``, ``disable`` and ``auto``: change this PC's record, then show the steps."""
    refused: dict | None = None
    applied = False
    if args.action == "disable":
        # Turning a step off needs no consent: it can only stop something from running.
        applied = steps.disable(hub, project, args.step)
    else:
        step, refused = _find(project, args.step)
        refused = refused or _protected(project)
        if refused is None and args.action == "auto" and args.state == "off":
            # Off needs no consent either; a step that is not enabled is already off.
            applied = steps.set_auto(hub, project, step, False)
        elif refused is None and args.action == "auto":
            current = steps.state(hub, project, step)
            # Automatic runs cover the command the owner enabled; a changed or never-enabled step must be enabled first.
            if not current["enabled"]:
                refused = _reason(CHANGED if current["changed"] else NOT_ENABLED, step=step.name)
            elif step.when == "manual":
                # The project says this one runs only when clicked; the switch would never be used.
                refused = _reason(MANUAL_ONLY, step=step.name)
            elif step.irreversible and not args.confirm_irreversible:
                # The opt-in is the only consent an automatic upload gets, so it is confirmed like a manual one.
                refused = _reason(NEEDS_CONFIRM, step=step.name)
            else:
                refused = _consent("after_run.prompt.auto", step.name)
                if refused is None:
                    applied = steps.set_auto(hub, project, step, True)
        elif refused is None:
            refused = _consent("after_run.prompt.enable", step.name)
            if refused is None:
                steps.enable(hub, project, step)
                applied = True
    doc = _view(hub, project)
    doc["applied"] = applied
    doc["refused"] = [refused] if refused else []
    return doc, _common.FAILED if refused else _common.OK


def _choose_python(hub: Path, project: steps.Project, args) -> tuple[dict, int]:
    """``python STEP PATH|default``: keep the Python a project script runs with on this PC, then show the steps.

    The owner's act (the click or a typed yes), like ``enable``: the Python is
    the program that runs. Going back to the default needs none, as the
    default is the tool's own Python. A path must be a Python that answers;
    its version is not refused here, the card shows when it does not meet
    the script's requirement, with the fix.
    """
    step, refused = _find(project, args.step)
    applied = False
    back = args.path.strip().lower() == DEFAULT_PYTHON
    if refused is None and step.script is None:
        # A command step names its own program; there is no Python to choose for it.
        refused = _reason(NOT_SCRIPT, step=step.name)
    elif refused is None and back:
        _python.choose(hub, project.folder, step.name, None)
        applied = True
    elif refused is None:
        path = os.path.abspath(args.path.strip())
        # Fix (review): the path was started (probe) before the consent check, so an agent session, or any
        # caller without the click, could make the tool start any program it named. Now nothing is started
        # unless the path is named like a Python AND the owner confirmed; only then is it asked its version.
        if not _python.looks_like_python(path):
            refused = _reason(NOT_PYTHON, path=args.path)
        else:
            refused = _consent("after_run.prompt.python", step.name)
        if refused is None:
            install = _python.probe(path)
            # Named like a Python but did not answer as one (a damaged install, a renamed program).
            if install.problem is not None:
                refused = _reason(NOT_PYTHON, path=args.path)
            else:
                _python.choose(hub, project.folder, step.name, install.path)
                applied = True
    doc = _view(hub, project)
    doc["applied"] = applied
    doc["refused"] = [refused] if refused else []
    return doc, _common.FAILED if refused else _common.OK


def _interpreters(hub: Path) -> dict:
    """``after-run-interpreters.v1``: every Python on this PC that answers, newest first, and the default."""
    default = _python.probe(_presets._translation_python())
    return {"schema": INTERPRETERS_SCHEMA, "default": default.view(),
            "interpreters": [i.view() for i in _python.detect()]}


def _app_link(hub: Path, folder: Path, args) -> tuple[dict, int]:
    """``app-files-link SET PATTERN|none|auto``: keep the owner's pick, then answer as ``app-files`` does.

    Writes only the tool's own record. No click is asked for: the pick changes what the tool compares, never
    what runs or what the project holds.
    """
    config, _problem = _app_files.load_config(hub, folder)
    refused: dict | None = None
    wanted = args.pattern.strip()
    if args.resource not in _app_files.resource_names(config):
        # A set the settings do not list (renamed since the page was drawn), or settings that cannot be read.
        refused = _reason(UNKNOWN_SET, name=args.resource)
    elif wanted.lower() == _app_files.AUTO_WORD:
        # Find Again: the kept pick goes, and the next read detects as for a new project.
        _app_files.forget_link(hub, folder, args.resource)
    elif wanted.lower() == _app_files.NONE_WORD:
        _app_files.keep_link(hub, folder, args.resource, None, _app_files.CHOSEN)
    else:
        try:
            pattern = _app_files.valid_pattern(folder, wanted, config)
        except _app_files.TranslationFolderError as exc:
            # Its own words: the folder exists and looks right, so "not a folder" would not say what to do.
            refused = _reason(OWN_FOLDER, folder=exc.folder)
        else:
            if pattern is None:
                refused = _reason(BAD_PATTERN, path=wanted, tag=_app_files.base.FILE_TAG_FIELD)
            else:
                _app_files.keep_link(hub, folder, args.resource, pattern, _app_files.CHOSEN)
    doc = _app_files.answer(hub, folder)
    doc["refused"] = [refused] if refused else []
    return doc, _common.FAILED if refused else _common.OK


def _print_app_files(doc: dict) -> None:
    """The console's lines: one per set with texts not in the app's files, or the line that no copy is known."""
    if not doc["links"]:
        print(t("after_run.app_files.none"))
    for link in doc["links"]:
        print(t("after_run.app_files.line", name=link["resource"], count=link["pending"], app=link["app"] or "-"))
        for language in link["languages"]:
            print(f"  {language['locale']}: {language['pending']}")


def _result_doc(project: steps.Project, runs: list[dict], refused: list[dict], skipped: list[dict]) -> dict:
    """The ``after-run-result.v1`` document."""
    return {"schema": RESULT_SCHEMA, "project": project.name, "runs": runs, "refused": refused, "skipped": skipped}


def _run_one(hub: Path, project: steps.Project, args, sink) -> tuple[dict, int]:
    """``run STEP``: the manual "Run Now" of one enabled step."""
    step, refused = _find(project, args.step)
    refused = refused or _protected(project)
    if refused is None:
        current = steps.state(hub, project, step)
        # Only the command the owner enabled on this PC runs; a changed one is shown for enabling again.
        if not current["enabled"]:
            refused = _reason(CHANGED if current["changed"] else NOT_ENABLED, step=step.name)
        elif step.irreversible and not args.confirm_irreversible:
            # The inline confirm comes first: the screen shows the note, then runs again with the flag.
            refused = _reason(NEEDS_CONFIRM, step=step.name)
        else:
            refused = _consent("after_run.prompt.run", step.name)
    if refused is not None:
        return _result_doc(project, [], [refused], []), _common.FAILED
    try:
        with runner.folder_lock(hub, project):
            result = runner.run_step(hub, project, step, sink)
    except runner.Busy:
        return _result_doc(project, [], [_reason(BUSY)], []), _common.FAILED
    return _result_doc(project, [result], [], []), _common.OK if result["status"] == runner.DONE else _common.FAILED


def _chain(project: steps.Project, record: dict, phase: str) -> list:
    """The steps ``run-auto`` runs for *phase*, in order: set to run automatically at some point, of that moment.

    "after" runs the after steps, then the checks (18b): a check looks at
    what the after steps left, so it goes last. Whether each still may run is
    decided when its turn comes.
    """
    chain = []
    for when in PHASE_STEPS[phase]:
        for step in project.steps:
            kept = record.get(step.name.casefold())
            if step.when == when and isinstance(kept, dict) and kept.get("auto") is True:
                chain.append(step)
    return chain


def _run_auto(hub: Path, project: steps.Project, sink, phase: str = "after") -> tuple[dict, int]:
    """``run-auto``: every step set to run automatically, in order; a failure stops the rest.

    The owner's opt-in per step is the consent, so no click is asked for; an
    agent session is still refused. A step that was set to run automatically
    but whose command changed since counts as a failure: the steps after it
    may depend on it (Contacts' publish reads what the regeneration wrote).
    """
    # Settings the tool cannot read leave the chain unknown: refused, so a step before a run is never skipped
    # silently (the translation run reads the same settings and would fail on them too).
    if project.error is not None:
        return _result_doc(project, [], [_reason(UNREADABLE)], []), _common.FAILED
    chain = _chain(project, steps.enabled_record(hub, project.folder), phase)
    # Fix (review): nothing set to run automatically for this moment is a plain "done, nothing ran", decided from
    # the settings and this PC's record alone, before the agent check and the lock. A caller can then run
    # `run-auto --when before` before EVERY translation run without first reading the list (the screen skipped
    # the steps before a run when its list was not read yet), and an empty chain is never refused as busy or as
    # an agent session, which would have stopped a translation run that had nothing to wait for.
    if not chain:
        return _result_doc(project, [], [], []), _common.OK
    found = agent_variables(dict(os.environ))
    # The owner's opt-in is the consent of an automatic run; an agent session never runs one.
    if found:
        return _result_doc(project, [], [_reason(AGENT, names=", ".join(found))], []), _common.FAILED
    refused = _protected(project)
    # A protected folder (saropa_lints) never runs a command, opt-in or not.
    if refused is not None:
        return _result_doc(project, [], [refused], []), _common.FAILED
    runs: list[dict] = []
    # Set by any failed step but a check: a failed check is a finding, so the other checks still run.
    stopped = False
    skipped: list[dict] = []
    code = _common.OK
    try:
        with runner.folder_lock(hub, project):
            for index, step in enumerate(chain):
                # After a failure, every later step is listed as not run, with the reason.
                if stopped:
                    skipped.append({"name": step.name, **_reason(AFTER_FAILURE)})
                    continue
                if not steps.state(hub, project, step)["auto"]:
                    skipped.append({"name": step.name, **_reason(CHANGED, step=step.name)})
                    code = _common.FAILED
                    stopped = step.when != "check"
                    continue
                _common.progress(t("after_run.progress", step=step.name), done=index, total=len(chain),
                                 step="after_run")
                result = runner.run_step(hub, project, step, sink)
                runs.append(result)
                if result["status"] != runner.DONE:
                    code = _common.FAILED
                    stopped = step.when != "check"
    except runner.Busy:
        return _result_doc(project, runs, [_reason(BUSY)], skipped), _common.FAILED
    return _result_doc(project, runs, [], skipped), code


def _print_runs(doc: dict) -> None:
    """The console's closing lines: each run's result, time and log; each refusal or skip with its reason."""
    for item in doc["refused"]:
        _common.err(item["reason"])
    for run in doc["runs"]:
        print(t("after_run.done_line", step=run["name"], result=run["result"], seconds=run["seconds"],
                log=run["log"]))
    for item in doc["skipped"]:
        print(t("after_run.skipped_line", step=item["name"], reason=item["reason"]))
    # run-auto with nothing set to run automatically: say so rather than print nothing.
    if not (doc["refused"] or doc["runs"] or doc["skipped"]):
        print(t("after_run.nothing_auto"))


def run(args) -> int:
    """0 done, 1 refused or a step failed (document printed), 2 not a folder or damaged records."""
    folder = Path(args.folder)
    if not folder.is_dir():
        _common.err(t("after_run.error.not_folder", folder=args.folder))
        return _common.USAGE
    hub = _common.hub_root(args)
    try:
        project = steps.load_project(hub, folder)
        if args.action == "presets":
            _common.print_json({"schema": PRESETS_SCHEMA, "presets": _presets.presets(project.folder)})
            return _common.OK
        if args.action == "list":
            doc = _view(hub, project)
            _common.print_json(doc)
            return _common.FAILED if doc["error"] else _common.OK
        if args.action in ("enable", "disable", "auto"):
            doc, code = _switch(hub, project, args)
            _common.print_json(doc)
            return code
        if args.action == "interpreters":
            # Only reads: each install is asked its version, nothing is kept.
            _common.print_json(_interpreters(hub))
            return _common.OK
        if args.action == "python":
            doc, code = _choose_python(hub, project, args)
            _common.print_json(doc)
            return code
        if args.action in ("app-files", "app-files-link"):
            # Reads the project only; the copy it finds or the owner picks is kept in the tool's data folder.
            if args.action == "app-files":
                doc = _app_files.answer(hub, folder)
                code = _common.FAILED if doc["error"] else _common.OK
            else:
                doc, code = _app_link(hub, folder.resolve(), args)
            if args.json:
                _common.print_json(doc)
            else:
                _print_app_files(doc)
            return code
        # The output goes to stderr with --json, so stdout holds only the result document.
        sink = runner.stderr_sink if args.json else runner.console_sink
        if args.action == "run":
            doc, code = _run_one(hub, project, args, sink)
        else:
            doc, code = _run_auto(hub, project, sink, args.when)
    except registry.RegistryError as exc:
        # The tool's own list of projects is damaged: nothing can be decided safely.
        _common.err(t("projects.damaged", detail=str(exc)))
        return _common.USAGE
    except JsonFileError:
        # The record of enabled steps is damaged: no step may run until it is reset.
        _common.err(t(DAMAGED, path=str(steps.data_folder(hub) / steps.ENABLED_FILE)))
        return _common.USAGE
    except OSError as exc:
        # A locked or read-only record or log file; the atomic write left the old record in place.
        _common.err(t("after_run.error.write", detail=exc.strerror or type(exc).__name__))
        return _common.USAGE
    if args.json:
        _common.print_json(doc)
    else:
        _print_runs(doc)
    return code
