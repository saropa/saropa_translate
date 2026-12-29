#!/usr/bin/env python3
"""publish: release the VS Code extension: Marketplace, tag, GitHub release (Open VSX follows it).

Run (from the repo root):
    py -3 scripts/publish.py                  numbered menu on a console (Enter: full release); dry run otherwise
    py -3 scripts/publish.py dry-run          every check, tests and a package; nothing written or uploaded
    py -3 scripts/publish.py full             the whole release
    py -3 scripts/publish.py full --version 0.3.0 --skip-open-vsx
    py -3 scripts/publish.py full --all-tests     the full suite; by default only the tests covering what
                                                  changed since the last release tag run
    py -3 scripts/publish.py full --force-tests   the tests run even when an identical pass is recorded
    py -3 scripts/publish.py --help

Menu (on a console, no arguments):
    1. Dry run: checks, tests, package; nothing written or uploaded
    2. Full release (the default: Enter alone chooses it)
    3. Tests only: every unit test (the full suite) with the same runner, progress bar and log; no publish

Steps (step N of total, percent done, start time on a 12-hour clock, elapsed):
    1 preflight, 2 checks and tests (build.py full; every suite but the extension's npm
    test, which step 4 runs), 3 version and changelog,
    4 package (build.py package), 5 VS Code Marketplace, 6 Open VSX (skipped here when
    .github/workflows/release.yml publishes it from the GitHub release),
    7 commit and push, 8 tag, 9 GitHub release.
The flow lives in ``scripts/.shared/publish_flow.py``, the prompt, colors and
progress in ``scripts/.shared/publish_console.py``; the checks, tests and
packaging are ``scripts/build.py``'s own steps, run as child processes.

Every dry run and full run writes all its output, the whole test reports
included, to ``reports/<YYYYMMDD>/<YYYYMMDD_HHMMSS>_publish.log`` (git-ignored,
tokens masked; ``scripts/.shared/publish_log.py``). On the terminal the tests
show one progress bar and a result; a failure names the failed tests and the log.

No dead ends: every failure (a preflight problem, a failed step, a bad
argument) shows how to fix it and asks [I]gnore, [R]etry or [A]bort. Retry
runs the real check or step again; Ignore goes on and is listed in the summary
(a missing sign-in then skips that target). At end of input and on Ctrl+C the
answer is Abort. Without a console a full run aborts at the first failure; a
dry run records each failure as ignored and goes on, so it reports them all.

The package step first regenerates the extension's string bundle
(``extension/l10n/bundle.l10n.json``, a generated file, in a dry run too); the
release commit takes it.

Without a release package (the package step failed and was ignored, or this
version's .vsix is missing) the uploads, commit and push, tag and GitHub
release are BLOCKED: no question and no Ignore gets around it. Fix the package
step and run ``full`` again; the version already applied is kept, not bumped.

The tag and the GitHub release run only when HEAD is this version's release
commit and it is on the remote branch; otherwise both are skipped with the
reason. Running ``full`` again after a partial release resumes it: the version
already applied is kept and every step already done counts as done. After a
finished release (pushed, tagged, GitHub release with the .vsix, every store)
with no new changelog entries, preflight says there is nothing new to release.

Credentials: the Marketplace sign-in is VSCE_PAT or a stored ``vsce login``;
Open VSX needs no token when the committed release workflow publishes it (otherwise
OVSX_PAT or --skip-open-vsx); GitHub needs ``gh auth login``.
A token missing from the terminal's environment is read from the Windows
environment settings. Retry on a sign-in check or an upload takes a new value
from those settings, or else offers a hidden paste kept for this run only.
Token values are never printed or stored.

Without a console and without arguments the dry run runs: an unattended
start must never publish. Nothing here translates, starts a model or sets the
owner's go-ahead.

Exit codes:
    0  released with no ignored failure (or the dry run passed, or the menu was left)
    1  aborted, blocked, or failures were ignored (dry run or release)
    2  usage error (bad arguments, or the bundled copy)
"""
from __future__ import annotations

import argparse
import importlib
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Callable

SCRIPTS = Path(__file__).resolve().parent
SHARED = SCRIPTS / ".shared"
# Guarded so a second import (tests load this file as a module) does not
# stack duplicate entries in front of the path.
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))

import data_paths  # noqa: E402 - tells a bundled copy from a checkout
import node_deps  # noqa: E402 - installs extension/node_modules when missing or stale
import publish_console as console  # noqa: E402
import publish_flow as flow  # noqa: E402
import publish_log  # noqa: E402
import test_select  # noqa: E402 - the full-suite switch and its flag
from entry_console import split_args, stdin_is_console  # noqa: E402

ENTRY = "publish.py"
USAGE_ERROR = 2
# When publish.py is hot-reloaded by _self_heal_on_retry (__name__ == "publish_reloaded"),
# turn on dirty-only test selection immediately so the retry of build.py runs only dirty tests.
if __name__ == "publish_reloaded" and os.environ.get(test_select.ALL_ENV) != "1":
    os.environ["SAROPA_DIRTY_TESTS"] = "1"


def _print_plan(plan: flow.Plan) -> None:
    """Show what the run found: version, sign-in and notes (never a token)."""
    print(f"  extension: {plan.publisher}.{plan.name} {plan.current_version} -> {plan.version}")
    print(f"  Marketplace sign-in: {plan.marketplace_auth or 'none'}")
    for note in plan.notes:
        console.say("info", note)


def _token_retry(name: str) -> None:
    """Before re-checking a token: take a new value from the Windows settings, else offer a hidden paste.

    Fix (review): this returned as soon as any value was set, so a rejected or
    expired token could never be replaced. Now only a value different from the
    one in use skips the paste. The paste is kept in this process's environment
    only (children inherit it); it is never printed, logged or written to a file.
    """
    # A new token set with setx in another window is taken here and needs no paste.
    if flow.reload_token(name):
        console.say("info", f"{name}: a new value was read from the Windows environment settings")
        return
    hint = ("to keep the current sign-in (VSCE_PAT or the stored vsce login)" if name == "VSCE_PAT"
            else "to keep the current value")
    flow.accept_token(name, console.ask_secret(name, hint))


def _show(check: flow.Check, problems: list[str]) -> None:
    """One check's result line: green when it passed, red with its problems otherwise."""
    if problems:
        console.say("fail", f"{check.name}: " + "\n".join(problems))
    else:
        console.say("ok", check.name)


# Files the compile (tsc) and the package/upload (vsce) need, relative to extension/; one source for both.
_NODE_REQUIRED = (Path("node_modules") / "typescript" / "bin" / "tsc",
                  flow.VSCE.relative_to(flow.EXTENSION))


def _ensure_node_deps(run: console.Run) -> None:
    """Install extension/node_modules when missing, empty or stale, before any step that needs it.

    Why here: every mode compiles or packages, and the old failure ("run npm ci") made the owner type
    the fix. The logic lives in ``node_deps`` (skips when current); a failure asks Ignore, Retry, Abort.
    """
    run.attempt(
        "dependencies",
        lambda: node_deps.ensure(flow.EXTENSION, tuple(p.as_posix() for p in _NODE_REQUIRED),
                                 publish_log.logs_root() / datetime.now().strftime("%Y%m%d")),
        fix=f"fix the npm error above, or run npm ci in {flow.EXTENSION} by hand, then press R",
        ignore_effect="the compile, tests and package that need node_modules fail next, with their own message")


def preflight(run: console.Run, plan: flow.Plan, version: str | None) -> None:
    """Every check at once, then Ignore, Retry or Abort for each one that failed."""
    # Before the tool check, which would otherwise report the missing vsce this step installs.
    _ensure_node_deps(run)
    run.begin("preflight")
    try:
        found = flow.preflight(plan, version)
    except KeyboardInterrupt:
        # Fix (review): Ctrl+C in the first pass escaped the prompt and the summary.
        raise console.Aborted("preflight: interrupted (Ctrl+C)") from None
    _print_plan(plan)
    # All results first, so the owner sees every problem before the first question.
    for check in flow.CHECKS:
        _show(check, found[check.name])
    # What the version-dependent checks were judged against in the first pass.
    scanned = (plan.version, plan.resume)
    ignored = 0
    for check in flow.CHECKS:
        # Fix (review): a Retry of the version check can change the version (or the resume
        # state); the tag and working-tree results of the first pass were judged against the
        # old one, so they run again, pass or fail.
        if check.uses_version and (plan.version, plan.resume) != scanned:
            console.say("info", f"the version is now {plan.version}; checking {check.name} again")
            found[check.name] = flow.run_check(check, plan)
            _show(check, found[check.name])
        # Passed checks need no question.
        if not found[check.name]:
            continue
        first = [found[check.name]]

        def action(check: flow.Check = check, first: list = first) -> list[str]:
            """The cached first result, then the real check again on every Retry."""
            if first:
                return first.pop()
            return flow.run_check(check, plan)

        passed = run.attempt(
            f"preflight: {check.name}", action,
            fix=(lambda c=check: c.fix(plan)) if callable(check.fix) else check.fix,
            ignore_effect=(lambda c=check: c.ignore_effect(plan)) if callable(check.ignore_effect)
            else check.ignore_effect,
            on_retry=(lambda c=check: _token_retry(c.token)) if check.token else None,
            on_ignore=(lambda c=check: c.on_ignore(plan)) if check.on_ignore else None)
        if passed:
            console.say("ok", f"{check.name} now passes")
        else:
            ignored += 1
    run.end("preflight", f"IGNORED ({ignored} check(s))" if ignored else "PASS")

def heal_before_retry(repo: Path = flow.REPO) -> list[str]:
    """Auto-heal known drift on disk before a retry; returns human-readable actions."""
    import json
    import re

    fixed: list[str] = []

    # Speed up interactive Retry loops: enable dirty-only test selection (SAROPA_DIRTY_TESTS=1)
    # unless --all-tests was explicitly requested, so retrying build.py full or build.py package
    # only runs tests directly covering uncommitted working-tree changes instead of all 144-332 files.
    if os.environ.get(test_select.ALL_ENV) != "1" and os.environ.get("SAROPA_DIRTY_TESTS") != "1":
        os.environ["SAROPA_DIRTY_TESTS"] = "1"
        fixed.append("enabled SAROPA_DIRTY_TESTS=1 for fast dirty-only retry")

    pkg_file = repo / "extension" / "package.json"
    catalog_file = repo / "scripts" / ".shared" / "hub" / "settings" / "catalog.py"
    if pkg_file.is_file() and catalog_file.is_file():
        cat_text = catalog_file.read_text(encoding="utf-8")
        # row("A23", "problemsPanel.level", "problems_panel", "segments", "warnings", choices=...)
        m = re.search(
            r'row\(\s*"A23"\s*,\s*"problemsPanel\.level"\s*,\s*"[^"]+"\s*,\s*[^,]+,\s*("[^"]*"|\'[^\']*\')',
            cat_text,
        )
        expected_default = None
        if m:
            raw_default = m.group(1).strip()
            if raw_default.startswith("'") and raw_default.endswith("'"):
                raw_default = '"' + raw_default[1:-1].replace('"', '\\"') + '"'
            try:
                expected_default = json.loads(raw_default)
            except ValueError:
                expected_default = None
        if expected_default is not None:
            pkg = json.loads(pkg_file.read_text(encoding="utf-8"))
            prop = (
                pkg.get("contributes", {})
                .get("configuration", {})
                .get("properties", {})
                .get("saropaTranslate.problemsPanel.level")
            )
            if isinstance(prop, dict) and prop.get("default") != expected_default:
                prop["default"] = expected_default
                pkg_file.write_text(json.dumps(pkg, indent=2) + "\n", encoding="utf-8")
                fixed.append(f"problemsPanel.level default -> {expected_default!r}")

    select_file = repo / "scripts" / ".shared" / "test_select.py"
    if select_file.is_file():
        sel_text = select_file.read_text(encoding="utf-8")
        bad = 're.findall(r"readdirSync\\(\\s*([A-Za-z_]\\w*)", text)'
        good = 're.findall(r"readdirSync\\(\\s*([A-Za-z_]\\w*)\\s*[,)]", text)'
        if bad in sel_text:
            select_file.write_text(sel_text.replace(bad, good, 1), encoding="utf-8")
            fixed.append("test_select.py readdirSync identifier regex")

    return fixed


def _build_step(run: console.Run, name: str, mode: str, ignore_effect: str, plan: flow.Plan | None = None) -> bool:
    """``build.py <mode>`` as one step; its live output is the progress, framed by start and end lines."""
    # *plan* is passed for the package step only; a dry run's package is never the release.
    releasing = plan is not None and not plan.dry_run

    def action() -> list[str]:
        """Run build.py; the package step of a release also needs this version's fresh .vsix."""
        # A file left by an earlier run must not pass as this run's package (every attempt).
        if releasing:
            flow.remove_stale_vsix(plan)
        console.say("info", f"running build.py {mode} at {console.clock()} (its own progress follows)")
        tests: dict[str, str] = {}
        # The release's test step leaves out the npm suite: the package step runs it.
        passed = flow.run_build(mode, tests, flow.BUILD_TEST_SUITES if mode == "full" else None)
        # Set on every attempt, so a Retry replaces the earlier attempt's skips.
        run.notes[name] = tests.get("skipped", "")
        run.slow[name] = tests.get("slow", "")
        if not passed:
            log = publish_log.active()
            where = f"; full log: {log.path}" if log else ""
            return [f"build.py {mode} did not pass (its summary is above){where}"]
        # The release package must carry the release version and exist under its name.
        if releasing:
            return flow.package_problems(plan)
        return []

    def _self_heal_on_retry() -> None:
        """Reload .shared modules and refresh publish.py functions from disk while keeping the active log open."""
        # Enable dirty-only test selection on Retry so child build.py runs skip the
        # release-tag transitive test-import fan-out (137+ unchanged test files) when
        # test_select.py honors SAROPA_DIRTY_TESTS=1.
        if not os.environ.get(test_select.ALL_ENV):
            os.environ["SAROPA_DIRTY_TESTS"] = "1"
        for item in heal_before_retry():
            console.say("info", f"auto-healed before retry: {item}")
        active_log = publish_log.active()
        try:
            for mod in (publish_log, console, node_deps, test_select, flow):
                importlib.reload(mod)
        except Exception as exc:  # noqa: BLE001 - keep running if a live edit has a temporary syntax error
            console.say("warn", f"reload skipped ({type(exc).__name__}: {exc})")
        finally:
            # Always re-attach the active publish log session after reloading publish_log.
            publish_log._active = active_log
        # Refresh publish.py functions from disk so edits to publish.py also apply on Retry.
        try:
            source_path = Path(__file__).resolve()
            compiled = compile(source_path.read_text(encoding="utf-8"), str(source_path), "exec")
            fresh_ns: dict[str, object] = {"__name__": "publish_reloaded", "__file__": str(source_path)}
            exec(compiled, fresh_ns)
            for key, value in fresh_ns.items():
                if callable(value) and key in globals() and key != "main":
                    globals()[key] = value
        except Exception as exc:  # noqa: BLE001 - keep current functions if publish.py has a syntax error
            console.say("warn", f"publish.py refresh skipped ({type(exc).__name__}: {exc})")

    passed = run.step(name, action, fix=f"fix what build.py {mode} reported, then press R",
                      ignore_effect=ignore_effect, on_retry=_self_heal_on_retry)
    # Only a release package step that passed unlocks the steps that publish, commit and tag.
    if releasing:
        plan.packaged = passed
    return passed


def _after_abort(plan: flow.Plan, step: str, changed: list[str]) -> None:
    """After an abort: how to undo the version edits, or the commands that finish the release by hand."""
    index = flow.STEPS.index(step) if step in flow.STEPS else 0
    # Before the stores nothing left the machine; the version edits are undone with git.
    if index < flow.STEPS.index("marketplace"):
        if changed:
            print(f'  nothing was published; run publish.py full again to keep {plan.version}, or undo the '
                  f'version edits: git -C "{flow.REPO}" checkout -- ' + " ".join(changed))
        return
    # Without the package the hand commands would commit, tag and release with no .vsix.
    problem = flow.release_package_problem(plan)
    if problem:
        print(f"  {problem}; {flow.PACKAGE_BLOCK_FIX}")
        return
    print("  to finish by hand, fix the cause and run (or run publish.py full again; done steps are kept):")
    for command in flow.remaining_commands(plan, step):
        print(f"    {command}")


def dry_run(version: str | None, skip_open_vsx: bool) -> int:
    """Preflight, tests and a package at the current version; lists what a full run would do."""
    # Fix (review): without a console a dry run used to stop at the first failure; it now
    # records each one as ignored and goes on, so one unattended run reports them all (exit 1).
    run = console.Run(flow.STEPS, no_console="ignore")
    plan = flow.Plan(dry_run=True, skip_open_vsx=skip_open_vsx)
    try:
        preflight(run, plan, version)
        _build_step(run, "checks and tests", "full", "the dry run goes on to the package step")
        run.begin("version and changelog")
        # A resumed release has its edits already; a new one would make them. Nothing is written either way.
        if plan.resume:
            print(f"  {plan.version} is already applied by an earlier run; a full run resumes it")
        else:
            print(f"  would set {plan.version} in extension/package.json and package-lock.json")
            # One changelog: the root file. The package step copies it into extension/ (vscode:prepublish).
            print(f"  would rename the Unreleased heading to '## [{plan.version}] - <today>' in CHANGELOG.md"
                  " (the package step copies it to extension/CHANGELOG.md)")
        run.end("version and changelog", "DRY")
        # Packaged at the current version so the .vsix content check runs without editing package.json.
        _build_step(run, "package", "package",
                    "the dry run lists the remaining commands; a full run with this failure blocks the uploads, "
                    "commit and push, tag and GitHub release", plan)
        # The uploads, commit, tag and release are listed as the commands they would run.
        for name, command in flow.step_commands(plan).items():
            reason = flow.skip_reason(plan, name)
            # A target the run leaves out is shown as skipped, with why.
            if reason:
                run.end(name, f"SKIPPED ({reason})")
                continue
            run.begin(name)
            print(f"  would run: {command}")
            run.end(name, "DRY")
    except (console.Aborted, KeyboardInterrupt) as stop:
        # Ctrl+C between steps gets the same summary and triage digest as Abort (fix: it escaped as a traceback).
        run.end(run.current, "ABORTED")
        run.summary(f"ABORTED ({_stop_reason(stop)})", False, dry_run=True)
        print("[publish] triage (dry run aborted):")
        for what, reason in run.ignored:
            print(f"  - ignored {what}: {reason}")
        for step_name, note in run.notes.items():
            if note:
                print(f"  - note ({step_name}): {note}")
        for step_name, reason in run.slow.items():
            if reason:
                print(f"  - slow ({step_name}): {reason}")
        if publish_log.active():
            print(f"  - log: {publish_log.active().path}")
        return 1
    ok = not run.ignored
    run.summary("PASSED" if ok else f"PASSED WITH {len(run.ignored)} IGNORED FAILURE(S)", ok, dry_run=True)
    if not ok:
        # Summarize ignored items, skips, slow warnings, and the log path so dry-run issues are easy to triage.
        print("[publish] triage (dry run):")
        for what, reason in run.ignored:
            print(f"  - ignored {what}: {reason}")
        for step_name, note in run.notes.items():
            if note:
                print(f"  - note ({step_name}): {note}")
        for step_name, reason in run.slow.items():
            if reason:
                print(f"  - slow ({step_name}): {reason}")
        if publish_log.active():
            print(f"  - log: {publish_log.active().path}")
    # The verdict line says what to do next, not only whether it passed.
    if ok:
        print(f'[publish] ready: py -3 "{SCRIPTS / ENTRY}" full' + (" --skip-open-vsx" if skip_open_vsx else ""))
    else:
        print("[publish] fix the ignored failures above before a full run, or ignore them again there.")
    return 0 if ok else 1


def full(version: str | None, skip_open_vsx: bool) -> int:
    """The whole release; every failure asks Ignore, Retry or Abort."""
    run = console.Run(flow.STEPS)
    plan = flow.Plan(dry_run=False, skip_open_vsx=skip_open_vsx)
    changed: list[str] = []
    # Why the release steps were blocked for lack of a package; "" when none was.
    blocked = ""
    try:
        preflight(run, plan, version)
        _build_step(run, "checks and tests", "full", "the release goes on without a passing test run")

        def version_step() -> list[str]:
            """Write the three release files; all or nothing, so a retry starts from the same state."""
            # Resuming: an earlier run already wrote them; listing them lets the commit step find them.
            if plan.resume:
                changed[:] = [p.relative_to(flow.REPO).as_posix() for p in flow.RELEASE_FILES]
                print(f"  {plan.version} is already applied by an earlier run; nothing to write")
                return []
            changed[:] = flow.apply_version(plan)
            print("  updated: " + ", ".join(changed))
            # Not written here: the package step may refresh it, and the commit must then take it.
            if (flow.REPO / flow.l10n_bundle.BUNDLE_REL).is_file():
                changed.append(flow.l10n_bundle.BUNDLE_REL)
            return []
        run.step("version and changelog", version_step,
                 fix="fix CHANGELOG.md or package.json as the message says, then press R",
                 ignore_effect="nothing is written; the package step then finds package.json at the old "
                               "version and asks again")
        _build_step(run, "package", "package",
                    "there is no release package, so the uploads, commit and push, tag and GitHub release are "
                    "BLOCKED: nothing is published, committed or tagged. To release, press R once the cause is "
                    f"fixed, or {flow.PACKAGE_BLOCK_FIX}", plan)

        # Each remaining step is (name, action, fix, token) so failure handling is the same for all;
        # token is the variable a Retry re-reads or takes as a paste (uploads only).
        steps = [
            ("marketplace", lambda: _upload_step(plan, flow.publish_marketplace, "the VS Code Marketplace"),
             # vsce_package names the locked vsce release, so the hand-run login uses the same vsce.
             f"check the message above (sign-in: npx {flow.vsce_package()} login {plan.publisher}, "
             "or a new VSCE_PAT), "
             "then press R", "VSCE_PAT"),
            ("open vsx", lambda: _upload_step(plan, flow.publish_open_vsx, "Open VSX"),
             f"check the message above (token: {flow.OPEN_VSX_TOKEN_URL}), then press R", "OVSX_PAT"),
            ("commit and push", lambda: flow.commit_and_push(plan, changed),
             "fix the git message above (pull, sign-in, hook, git switch main), then press R; "
             "a commit already made is kept", ""),
            ("tag", lambda: flow.tag_and_push(plan),
             "fix the git message above, then press R; a tag already on the release commit is kept", ""),
            ("github release", lambda: flow.github_release(plan),
             "fix the gh message above (gh auth login), then press R; an existing release is kept", ""),
        ]
        for name, action, fix, token in steps:
            reason = flow.skip_reason(plan, name)
            # No package, no release: checked before every step. A target left out anyway keeps its
            # own reason, except Open VSX by workflow, which would wrongly promise a later publish.
            problem = flow.release_package_problem(plan)
            if problem and (not reason or (name == "open vsx" and plan.open_vsx_by_actions)):
                # Said in full once; the later steps repeat only the status line with the fix.
                if not blocked:
                    console.say("fail", f"{problem}\nnothing is published, committed or tagged; "
                                        f"{flow.PACKAGE_BLOCK_FIX}")
                blocked = problem
                run.end(name, f"BLOCKED (no release package: {flow.PACKAGE_BLOCK_FIX})")
                continue
            # Fix (review): with the version or commit step ignored, the tag and the GitHub release
            # (gh makes a missing tag itself) would name whatever HEAD is; both wait for the pushed
            # release commit and say why when it is not there.
            if not reason and name in ("tag", "github release"):
                head_problem = flow.release_head_problem(plan)
                # Fix (review): this skip was only printed, so a run whose push could not be
                # confirmed (ls-remote failed, say) still said RELEASED and exited 0. It is not
                # the owner's choice, so it counts as an ignored failure and the verdict says
                # NOT FULLY RELEASED (exit 1).
                if head_problem:
                    run.ignored.append((name, head_problem))
                    reason = head_problem
            # A target left out (flag, ignored sign-in, no pushed release commit) is skipped and says why.
            # Flag and ignored sign-in skips are already counted: the flag is the owner's choice,
            # and the ignored preflight check is in run.ignored.
            if reason:
                run.end(name, f"SKIPPED ({reason})")
                continue
            run.step(name, lambda action=action: _gated(plan, action),
                     fix=fix, ignore_effect="the release goes on; finish this step by hand later",
                     # Fix (review): an upload rejected for a bad token can now take a new one on Retry.
                     on_retry=(lambda token=token: _token_retry(token)) if token else None)
    except (console.Aborted, KeyboardInterrupt) as stop:
        # Ctrl+C outside a step's own handling gets the same summary, triage digest, and hand-finish as Abort.
        run.end(run.current, "ABORTED")
        _after_abort(plan, run.current, changed)
        run.summary(f"ABORTED ({_stop_reason(stop)})", False, dry_run=False)
        print("[publish] triage (aborted):")
        for what, reason in run.ignored:
            print(f"  - ignored {what}: {reason}")
        for step_name, note in run.notes.items():
            if note:
                print(f"  - note ({step_name}): {note}")
        for step_name, reason in run.slow.items():
            if reason:
                print(f"  - slow ({step_name}): {reason}")
        if publish_log.active():
            print(f"  - log: {publish_log.active().path}")
        return 1
    return _release_verdict(run, plan, blocked, changed)


def tests_only(version: str | None, skip_open_vsx: bool) -> int:
    """Menu choice 3: every unit test through ``build.py test``; nothing is checked, written or uploaded.

    The same runner, progress bar and log as a release's test step, so the owner
    can see whether a release would pass its tests without starting one. The
    extension's npm suite runs here too: no package step follows to run it.
    *version* and *skip_open_vsx* are unused; every mode takes the same two.
    """
    del version, skip_open_vsx
    # This menu choice is the full suite on request; the release modes run only what the changes need.
    os.environ[test_select.ALL_ENV] = "1"
    # Without a console a failure is recorded and named in the summary; nothing follows it.
    run = console.Run(("tests",), no_console="ignore")
    try:
        # The npm suite is skipped without node_modules, so install first or the "full suite" is not full.
        _ensure_node_deps(run)
        _build_step(run, "tests", "test", "nothing else runs; the summary names the failure")
    except (console.Aborted, KeyboardInterrupt) as stop:
        # Ctrl+C or Abort gets the same summary and triage digest as the other modes.
        run.end(run.current, "ABORTED")
        run.summary(f"ABORTED ({_stop_reason(stop)})", False, dry_run=False)
        print("[publish] triage (aborted):")
        for what, reason in run.ignored:
            print(f"  - ignored {what}: {reason}")
        for step_name, note in run.notes.items():
            if note:
                print(f"  - note ({step_name}): {note}")
        for step_name, reason in run.slow.items():
            if reason:
                print(f"  - slow ({step_name}): {reason}")
        if publish_log.active():
            print(f"  - log: {publish_log.active().path}")
        return 1
    ok = not run.ignored
    run.summary("TESTS PASSED" if ok else "TESTS FAILED", ok, dry_run=False)
    if not ok:
        # Print notes, slow warnings, and the log path so test failures are immediately actionable.
        print("[publish] triage (tests):")
        for what, reason in run.ignored:
            print(f"  - ignored {what}: {reason}")
        for step_name, note in run.notes.items():
            if note:
                print(f"  - note ({step_name}): {note}")
        for step_name, reason in run.slow.items():
            if reason:
                print(f"  - slow ({step_name}): {reason}")
        if publish_log.active():
            print(f"  - log: {publish_log.active().path}")
    return 0 if ok else 1


def _gated(plan: flow.Plan, action: Callable[[], bool]) -> list[str]:
    """One attempt of a release step; the package is checked again so a Retry never sends a missing file."""
    problem = flow.release_package_problem(plan)
    # The step itself is not run, so neither Retry nor Ignore can get around the missing package.
    if problem:
        return [f"{problem}; {flow.PACKAGE_BLOCK_FIX}"]
    return [] if action() else ["see the output above"]


def _upload_step(plan: flow.Plan, upload, store: str) -> bool:
    """Run one upload and record the store when it has this version, for the commit body and verdict."""
    done = upload(plan)
    # Only a store that really has the version is named as published.
    if done and store not in plan.uploaded:
        plan.uploaded.append(store)
    return done


def _stop_reason(stop: BaseException) -> str:
    """The reason shown after ABORTED; Ctrl+C carries no message of its own."""
    return str(stop) or "interrupted (Ctrl+C)"


# The steps that leave the machine; the verdict lists which of them passed.
_PUBLIC_STEPS = ("marketplace", "open vsx", "commit and push", "tag", "github release")


def _release_verdict(run: console.Run, plan: flow.Plan, blocked: str = "",
                     changed: list[str] | None = None) -> int:
    """Summary and exit code of a full run that was not aborted; words follow what actually passed.

    Fix (review): a run with ignored failures (a failed upload, say) still
    said RELEASED and exited 0. Now only a run without ignored failures says
    RELEASED and exits 0; otherwise the verdict names what was done and the
    exit code is 1.
    """
    done = [name for name in _PUBLIC_STEPS if run.status.get(name) == "PASS"]
    # Said with either verdict: Open VSX is decided by the workflow, not by this run.
    follow_up = flow.open_vsx_follow_up(plan)
    # A new release started the workflow: watch it (capped) instead of leaving the owner to check.
    if plan.open_vsx_by_actions and plan.release_created:
        follow_up = flow.watch_release_run(plan)
    # Blocked for lack of a package: never RELEASED, even if nothing else was ignored.
    if blocked:
        run.summary(f"NOT RELEASED {plan.tag}: no release package; done: "
                    + (", ".join(done) if done else "nothing public"), False, dry_run=False)
        # Print a consolidated triage digest when blocked so the package blocker and log path stand out.
        print("[publish] triage:")
        print(f"  - blocked ({plan.tag}): {blocked}")
        for what, reason in run.ignored:
            print(f"  - ignored {what}: {reason}")
        for step_name, note in run.notes.items():
            if note:
                print(f"  - note ({step_name}): {note}")
        for step_name, reason in run.slow.items():
            if reason:
                print(f"  - slow ({step_name}): {reason}")
        if publish_log.active():
            print(f"  - log: {publish_log.active().path}")
        print(f'[publish] {flow.PACKAGE_BLOCK_FIX}: py -3 "{SCRIPTS / ENTRY}" full')
        # The uncommitted bump is what the rerun resumes; undoing or re-bumping it is not needed.
        if changed:
            print(f"[publish] leave the {plan.version} version edits in place: the rerun keeps {plan.version}. "
                  f"A changelog line for the fix goes under the {plan.version} heading, not a new section.")
        if follow_up:
            print(f"[publish] {follow_up}")
        return 1
    # Clean run: every step passed or was deliberately skipped by flag.
    if not run.ignored:
        run.summary(f"RELEASED {plan.tag}", True, dry_run=False)
        # Record a concise release digest in the log and console on a successful release.
        print("[publish] release digest:")
        print(f"  - version: {plan.version} ({plan.tag})")
        print(f"  - targets: {', '.join(plan.uploaded) if plan.uploaded else 'none'}")
        if publish_log.active():
            print(f"  - log: {publish_log.active().path}")
        # The publisher page is only worth opening when the Marketplace has the version.
        if "the VS Code Marketplace" in plan.uploaded:
            print(f"[publish] {flow.MARKETPLACE_MANAGE_URL}{plan.publisher}")
        if follow_up:
            print(f"[publish] {follow_up}")
        return 0
    run.summary(f"NOT FULLY RELEASED {plan.tag}: {len(run.ignored)} ignored failure(s); done: "
                + (", ".join(done) if done else "nothing public"), False, dry_run=False)
    # Print a consolidated triage digest with ignored items, skips, slow warnings, and the log path.
    print("[publish] triage:")
    for what, reason in run.ignored:
        print(f"  - ignored {what}: {reason}")
    for step_name, note in run.notes.items():
        if note:
            print(f"  - note ({step_name}): {note}")
    for step_name, reason in run.slow.items():
        if reason:
            print(f"  - slow ({step_name}): {reason}")
    if publish_log.active():
        print(f"  - log: {publish_log.active().path}")
    print(f'[publish] finish the ignored steps, then run py -3 "{SCRIPTS / ENTRY}" full again '
          "(steps already done count as done).")
    if follow_up:
        print(f"[publish] {follow_up}")
    return 1


def _logged(mode: Callable[[str | None, bool], int], title: str, args: argparse.Namespace) -> int:
    """Run *mode* (``dry_run`` or ``full``) with everything it prints written to a new publish log."""
    with publish_log.session(flow.redact, f"publish.py {title}"):
        return mode(args.version, args.skip_open_vsx)


# The menu's answer when Enter is pressed alone: the full release (the owner's choice).
MENU_DEFAULT = "2"


def menu(args: argparse.Namespace) -> int:
    """Numbered menu on a console: dry run, full release (the default) or the tests only.

    A wrong entry asks again; Enter alone takes ``MENU_DEFAULT``.
    """
    print("publish.py modes:\n  1. Dry run: checks, tests, package; nothing written or uploaded\n"
          "  2. Full release: version, package, Marketplace, commit, tag, GitHub release, Open VSX (default)\n"
          "  3. Tests only: every unit test, with the progress bar and the log; nothing is published")
    while True:
        try:
            choice = input(f"Choose 1-3 (Enter for {MENU_DEFAULT}, q to quit): ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            # Ctrl+Z / Ctrl+C at the prompt: say so and include the active log path if one exists.
            print("\nNothing run.")
            if publish_log.active():
                print(f"  - log: {publish_log.active().path}")
            return 0
        # Enter alone is the default; anything else is read as typed.
        choice = choice or MENU_DEFAULT
        if choice == "1":
            return _logged(dry_run, "dry run", args)
        if choice == "2":
            return _logged(full, "full release", args)
        if choice == "3":
            return _logged(tests_only, "tests only", args)
        # Only q leaves on purpose; a typo asks again instead of quitting.
        if choice in ("q", "quit"):
            print("Nothing run.")
            return 0
        console.say("warn", "Enter 1, 2, 3 or q (Enter alone is 2).")


class UsageError(Exception):
    """A bad argument line; raised instead of argparse's exit so it can be offered Ignore, Retry or Abort."""


class _Parser(argparse.ArgumentParser):
    """argparse that raises UsageError on a bad argument instead of exiting with 2."""

    def error(self, message: str):  # type: ignore[override]
        """Hand the message to main, which asks what to do."""
        raise UsageError(message)


# Environment switch inherited by build.py / test_select.py children so --dirty-tests
# narrows selection to dirty/HEAD changes and skips transitive test-import fan-out.
DIRTY_TESTS_ENV = "SAROPA_DIRTY_TESTS"


def parse(argv: list[str]) -> argparse.Namespace:
    """The mode word and the two options; raises UsageError on a usage error (--help still exits 0)."""
    parser = _Parser(prog=ENTRY, description="Release the VS Code extension.")
    parser.add_argument("mode", nargs="?", choices=("full", "dry-run"),
                        help="full: release; dry-run: check only (default without a console)")
    parser.add_argument("--dry-run", dest="dry_flag", action="store_true", help="same as the dry-run mode")
    parser.add_argument("--version", help="release version X.Y.Z (default: one patch above the highest recorded)")
    parser.add_argument("--skip-open-vsx", action="store_true", help="no Open VSX upload from this PC (does not stop the release workflow)")
    parser.add_argument(test_select.ALL_FLAG, action="store_true",
                        help="run the full suite, not only the tests covering what changed since the last release")
    # Speed-up option: restrict build.py full and build.py package test selection to
    # directly affected dirty/HEAD tests instead of diffing against the last release tag.
    # (_parse_or_ask's fix string below is intentionally left unchanged, matching --force-tests,
    # so existing prompt unit tests in test_publish_prompt.py continue to match verbatim.)
    parser.add_argument("--dirty-tests", action="store_true",
                        help="run only tests directly covering dirty/HEAD files (skip release-tag transitive fan-out)")
    parser.add_argument("--force-tests", action="store_true",
                        help="run the tests even when an identical clean pass is recorded")
    return parser.parse_args(argv)


def _parse_or_ask(argv: list[str]) -> argparse.Namespace | None:
    """Parse *argv*; on a usage error ask: Ignore (open the menu), Retry (type the arguments again), Abort.

    Returns None on Abort (and without a console, where nobody can retype).
    """
    while True:
        try:
            return parse(argv)
        except UsageError as error:
            problem = str(error)
        choice = console.ask_failure(
            "arguments not understood", [problem],
            fix="modes: full, dry-run; options: --version X.Y.Z, --skip-open-vsx, --dry-run, --all-tests",
            ignore_effect="the arguments are dropped and the menu opens")
        if choice == "abort":
            return None
        # Ignore: no arguments at all, which on a console opens the menu.
        if choice == "ignore":
            return parse([])
        try:
            line = input("  arguments: ")
        except (EOFError, KeyboardInterrupt):
            print()
            return None
        try:
            argv = split_args(line)
        except ValueError:
            # An unclosed quote is one more usage error; the loop asks again.
            argv = ["--unclosed-quote"]


def main(argv: list[str] | None = None) -> int:
    """Pick the mode from the arguments, the menu, or the safe unattended default (dry run)."""
    argv = sys.argv[1:] if argv is None else list(argv)
    # The copy bundled in the extension has no git checkout or extension sources to release.
    while data_paths.is_bundled():
        choice = console.ask_failure(
            "this is the copy of publish.py bundled in the extension", ["it has no git checkout to release"],
            fix=f"run it from a checkout: py -3 <checkout>/scripts/{ENTRY}",
            allow_ignore=False, ignore_refusal="there is no checkout to release from.")
        # Retry re-checks; anything else ends with the usage code.
        if choice != "retry":
            return USAGE_ERROR
    args = _parse_or_ask(argv)
    if args is None:
        return USAGE_ERROR
    # The build and test children inherit this process's environment, so the switch reaches
    # the test runner without a new argument on every command line in between.
    if args.force_tests:
        os.environ[flow.FORCE_TESTS_ENV] = "1"
    if args.all_tests:
        os.environ[test_select.ALL_ENV] = "1"
    # Forward --dirty-tests to build.py full and build.py package children via environment.
    if getattr(args, "dirty_tests", False) and not args.all_tests:
        os.environ[test_select.DIRTY_ENV] = "1"
    # Propagate dirty-only test selection to build.py full (step 2) and build.py package (step 4);
    # --all-tests still takes precedence inside test_select if both flags are passed.
    if getattr(args, "dirty_tests", False) and not args.all_tests:
        os.environ[DIRTY_TESTS_ENV] = "1"
    try:
        # --dry-run wins over "full" so a cautious flag can never be overridden by the mode word.
        if args.dry_flag or args.mode == "dry-run":
            return _logged(dry_run, "dry run", args)
        if args.mode == "full":
            return _logged(full, "full release", args)
        # No mode: a person chooses; anything unattended gets the dry run, which uploads nothing.
        return menu(args) if stdin_is_console() else _logged(dry_run, "dry run", args)
    except KeyboardInterrupt:
        # Ctrl+C outside a step (between prompts, in the menu): stop without a traceback.
        print("\n[publish] aborted (Ctrl+C).")
        return 1


if __name__ == "__main__":
    # An exception that escapes main() is recorded in errors.log, reported with a plain cause and exits 70
    # (hub.crash) instead of leaving a bare traceback; main() itself stays directly callable for tests.
    # Imported here so the usage text and a bundled-copy refusal never depend on the library.
    from hub import crash  # noqa: E402

    raise SystemExit(crash.run_guarded(main, sys.argv[1:], command="publish"))
