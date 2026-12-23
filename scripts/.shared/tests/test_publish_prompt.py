"""Tests for the Ignore / Retry / Abort behavior of ``scripts/publish.py``.

Covers ``scripts/.shared/publish_console.py`` (prompt, Run, ticker),
the retry-safe steps and token lookup in ``scripts/.shared/publish_flow.py``,
and the entry script's use of both. Every subprocess, git, gh, upload and
keyboard answer is a fake; nothing touches the network, the registry or git.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), though the release flow touches no cache.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401

import contextlib  # noqa: E402
import io  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# This folder too, for the shared entry loader in test_publish_flow (however the test is started).
sys.path.insert(0, str(Path(__file__).resolve().parent))
import publish_console as console  # noqa: E402
import publish_flow as flow  # noqa: E402

from test_publish_flow import _load_entry, _logs_in_temp  # noqa: E402 - same helpers, one place

# A fake token for the paste and registry tests; not a real credential.
TOKEN = "tok-1234567890abcdef"  # secret-guard: allow


def _answers(*values):
    """An input() fake that returns *values* in turn, then raises EOFError (a closed stdin)."""
    queue = list(values)

    def fake(_prompt: str = "") -> str:
        """Next queued answer; end of input once they run out, so a loop can never spin."""
        if not queue:
            raise EOFError
        value = queue.pop(0)
        # An exception class in the queue is raised, to fake Ctrl+C at the prompt.
        if isinstance(value, type) and issubclass(value, BaseException):
            raise value
        return value
    return fake


def _quiet():
    """Swallow printed output so test logs stay readable."""
    return contextlib.redirect_stdout(io.StringIO())


def _done(stdout: str = "", returncode: int = 0, stderr: str = ""):
    """A finished-process fake."""
    return mock.Mock(returncode=returncode, stdout=stdout, stderr=stderr)


class AskFailureTests(unittest.TestCase):
    """The prompt itself: letters, words, no default, and every way input can end."""

    def ask(self, *answers, **options):
        """ask_failure with faked answers on a console."""
        with _quiet():
            return console.ask_failure("x failed", ["why"], interactive=True, input_fn=_answers(*answers),
                                       **options)

    def test_letters_and_words(self):
        """I, R, A in any case, or the whole word."""
        self.assertEqual(self.ask("I"), "ignore")
        self.assertEqual(self.ask("retry"), "retry")
        self.assertEqual(self.ask(" a "), "abort")

    def test_blank_and_typos_ask_again(self):
        """No default: an empty line or a typo asks again instead of choosing."""
        self.assertEqual(self.ask("", "x", "r"), "retry")

    def test_only_the_letter_or_the_whole_word_counts(self):
        """Fix (review): any word starting with i, r or a was taken; now other words ask again."""
        # Each stray word is refused, so the next answer (a different letter) decides.
        for stray, then, expected in (("rm", "i", "ignore"), ("artifact", "r", "retry"),
                                      ("ignored", "a", "abort"), ("re", "i", "ignore"), ("i r", "a", "abort")):
            self.assertEqual(self.ask(stray, then), expected, stray)
        self.assertEqual(self.ask("rm", "IGNORE"), "ignore")
        self.assertEqual(self.ask("Retry"), "retry")
        self.assertEqual(self.ask("ABORT"), "abort")

    def test_end_of_input_and_ctrl_c_abort(self):
        """A closed stdin and Ctrl+C both abort; neither retries (that would loop forever)."""
        self.assertEqual(self.ask(), "abort")
        self.assertEqual(self.ask(KeyboardInterrupt), "abort")

    def test_no_console_aborts_without_reading(self):
        """An unattended run cannot answer, so it aborts at once."""
        read = mock.Mock()
        with _quiet():
            self.assertEqual(console.ask_failure("x", ["y"], interactive=False, input_fn=read), "abort")
        read.assert_not_called()

    def test_no_console_dry_run_answer_is_ignore(self):
        """Fix (review): a dry run without a console records the failure as ignored, unless Ignore is refused."""
        with _quiet():
            self.assertEqual(console.ask_failure("x", ["y"], interactive=False, no_console="ignore"), "ignore")
            self.assertEqual(console.ask_failure("x", ["y"], interactive=False, no_console="ignore",
                                                 allow_ignore=False), "abort")

    def test_ignore_refused_where_impossible(self):
        """Where Ignore cannot work it is refused with the reason, and the question stays open."""
        self.assertEqual(self.ask("i", "a", allow_ignore=False, ignore_refusal="no checkout."), "abort")

    def test_fix_and_ignore_effect_are_shown(self):
        """The prompt says how to fix it and what Ignore would do."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            console.ask_failure("x failed", ["a\nb"], fix="do this", ignore_effect=lambda: "skips that",
                                interactive=True, input_fn=_answers("a"))
        text = out.getvalue()
        for part in ("x failed", "do this", "skips that", "a", "b"):
            self.assertIn(part, text)


class RunAttemptTests(unittest.TestCase):
    """Run.attempt: retry re-runs the real action, ignore is recorded, abort raises."""

    def test_retry_runs_the_action_again(self):
        """A failure, R, then a pass: the action ran twice and on_retry once."""
        action = mock.Mock(side_effect=[["broken"], []])
        on_retry = mock.Mock()
        run = console.Run(flow.STEPS, interactive=True, input_fn=_answers("r"))
        with _quiet():
            self.assertTrue(run.attempt("tag", action, on_retry=on_retry))
        self.assertEqual(action.call_count, 2)
        on_retry.assert_called_once()
        self.assertEqual(run.ignored, [])

    def test_ignore_is_recorded_and_hook_runs(self):
        """I returns False, lists the failure for the summary and runs the ignore hook."""
        on_ignore = mock.Mock()
        run = console.Run(flow.STEPS, interactive=True, input_fn=_answers("i"))
        with _quiet():
            self.assertFalse(run.attempt("open vsx", lambda: ["no token\nmore"], on_ignore=on_ignore))
        self.assertEqual(run.ignored, [("open vsx", "no token")])
        on_ignore.assert_called_once()

    def test_abort_and_end_of_input_raise(self):
        """A and a closed stdin both stop the run; the action is not repeated."""
        for answers in (("a",), ()):
            action = mock.Mock(return_value=["broken"])
            run = console.Run(flow.STEPS, interactive=True, input_fn=_answers(*answers))
            with _quiet(), self.assertRaises(console.Aborted):
                run.attempt("tag", action)
            action.assert_called_once()

    def test_crash_is_a_failure_to_decide(self):
        """An exception in a step is shown and asked about, not a traceback."""
        run = console.Run(flow.STEPS, interactive=True, input_fn=_answers("i"))
        with _quiet():
            self.assertFalse(run.attempt("version", mock.Mock(side_effect=ValueError("bad heading"))))
        self.assertIn("bad heading", run.ignored[0][1])

    def test_ctrl_c_during_a_step_aborts(self):
        """Ctrl+C while a step runs ends the run cleanly, without a prompt."""
        read = mock.Mock()
        run = console.Run(flow.STEPS, interactive=True, input_fn=read)
        with _quiet(), self.assertRaises(console.Aborted):
            run.attempt("package", mock.Mock(side_effect=KeyboardInterrupt))
        read.assert_not_called()

    def test_summary_lists_ignored_and_unreached(self):
        """The summary names every step, NOT RUN ones included, and every ignored failure."""
        run = console.Run(flow.STEPS, interactive=True, input_fn=_answers("i"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            run.step("preflight", lambda: ["tree dirty"])
            run.summary("DONE", True, dry_run=False)
        text = out.getvalue()
        self.assertIn("IGNORED", text)
        self.assertIn("NOT RUN", text)
        self.assertIn("preflight: tree dirty", text)
        self.assertIn("step 1 of 9 (0% done)", text)

    def test_status_colors_match_statuses_with_reasons(self):
        """A status with a reason after it keeps its color."""
        self.assertEqual(console.status_color("SKIPPED (--skip-open-vsx)"), "gray")
        self.assertEqual(console.status_color("NOT RUN"), "gray")
        self.assertEqual(console.status_color("whatever"), "")


class TickerTests(unittest.TestCase):
    """The live timer draws only on a terminal."""

    def test_no_output_off_a_terminal(self):
        """A log file or pipe gets no carriage-return lines."""
        stream = io.StringIO()
        with console.Ticker("uploading", stream=stream, interval=0.01):
            pass
        self.assertEqual(stream.getvalue(), "")

    def test_draws_and_clears_on_a_terminal(self):
        """On a terminal the label and running time appear, and the line is blanked after."""
        stream = io.StringIO()
        stream.isatty = lambda: True  # type: ignore[method-assign]
        ticker = console.Ticker("uploading", stream=stream, interval=0.01)
        with ticker:
            # Wait for at least one draw without a fixed sleep length deciding the result.
            ticker._stop.wait(0.2)
        text = stream.getvalue()
        self.assertIn("uploading: running", text)
        self.assertTrue(text.endswith("\r"))


class TokenTests(unittest.TestCase):
    """Tokens: environment, then the Windows settings, then a hidden paste; never printed."""

    def test_registry_value_set_after_start_is_found(self):
        """A token set with setx after the terminal opened is picked up by refresh_env."""
        with mock.patch.dict("os.environ", {"OVSX_PAT": ""}), \
                mock.patch.object(flow, "registry_env", return_value=TOKEN):
            self.assertEqual(flow.refresh_env("OVSX_PAT"), "Windows registry")
            self.assertEqual(flow.os.environ["OVSX_PAT"], TOKEN)

    def test_environment_wins_and_nothing_found_is_empty(self):
        """A set variable is used as is; nowhere at all gives an empty answer."""
        with mock.patch.dict("os.environ", {"OVSX_PAT": TOKEN}), mock.patch.object(flow, "registry_env") as reg:
            self.assertEqual(flow.refresh_env("OVSX_PAT"), "environment")
        reg.assert_not_called()
        with mock.patch.dict("os.environ", {"OVSX_PAT": ""}), \
                mock.patch.object(flow, "registry_env", return_value=""):
            self.assertEqual(flow.refresh_env("OVSX_PAT"), "")

    def test_registry_is_skipped_off_windows(self):
        """macOS and Linux have no registry; the lookup returns nothing without importing winreg."""
        with mock.patch.object(flow.os, "name", "posix"):
            self.assertEqual(flow.registry_env("OVSX_PAT"), "")

    def test_secret_prompt_end_of_input_and_no_console(self):
        """The hidden paste gives "" on Ctrl+C or end of input, and is never asked without a console."""
        with _quiet():
            self.assertEqual(console.ask_secret("OVSX_PAT", "x", interactive=True,
                                                getpass_fn=mock.Mock(side_effect=EOFError)), "")
        never = mock.Mock()
        self.assertEqual(console.ask_secret("OVSX_PAT", "x", interactive=False, getpass_fn=never), "")
        never.assert_not_called()

    def test_reload_takes_only_a_new_registry_value(self):
        """Fix (review): a set but rejected token is replaced by a newer setx value; the same value is not news."""
        with mock.patch.dict("os.environ", {"OVSX_PAT": "old-token-value"}), \
                mock.patch.object(flow, "registry_env", return_value=TOKEN):
            self.assertEqual(flow.reload_token("OVSX_PAT"), "Windows registry")
            self.assertEqual(flow.os.environ["OVSX_PAT"], TOKEN)
        with mock.patch.dict("os.environ", {"OVSX_PAT": TOKEN}), \
                mock.patch.object(flow, "registry_env", return_value=TOKEN):
            self.assertEqual(flow.reload_token("OVSX_PAT"), "")

    def test_retry_with_a_set_token_offers_the_paste(self):
        """Fix (review): with a token already set and nothing new in the settings, Retry asks for a paste."""
        entry = _load_entry()
        with mock.patch.dict("os.environ", {"OVSX_PAT": "old-token-value"}), \
                mock.patch.object(flow, "registry_env", return_value=""), \
                mock.patch.object(console, "stdin_is_console", return_value=True), \
                mock.patch.object(console.getpass, "getpass", return_value=TOKEN) as paste, _quiet():
            entry._token_retry("OVSX_PAT")
            self.assertEqual(flow.os.environ["OVSX_PAT"], TOKEN)
        paste.assert_called_once()

    def test_empty_paste_keeps_a_set_value(self):
        """Enter at the paste prompt re-checks only; it never blanks a value."""
        with mock.patch.dict("os.environ", {"OVSX_PAT": TOKEN}):
            flow.accept_token("OVSX_PAT", "  ")
            self.assertEqual(flow.os.environ["OVSX_PAT"], TOKEN)


class RetrySafeStepTests(unittest.TestCase):
    """Uploads, commit, tag and GitHub release can run again without failing on their own earlier work."""

    PLAN = flow.Plan(dry_run=False, skip_open_vsx=False, version="0.2.4", publisher="p", name="x")

    def test_store_already_has_the_version(self):
        """vsce's and ovsx's "already there" refusals for this extension and version count as done."""
        self.assertTrue(flow.already_published("Error: p.x@0.2.4 already exists.", "p", "x", "0.2.4"))
        self.assertTrue(flow.already_published("Extension p.x 0.2.4 is already published.", "p", "x", "0.2.4"))
        self.assertTrue(flow.already_published("p.x v0.2.4 already exists.", "p", "x", "0.2.4"))
        self.assertFalse(flow.already_published("401 Unauthorized", "p", "x", "0.2.4"))
        refused = _done(returncode=1, stderr="p.x v0.2.4 already exists.")
        with _quiet(), mock.patch.object(flow, "run", return_value=refused):
            self.assertTrue(flow.publish_marketplace(self.PLAN))
            self.assertTrue(flow.publish_open_vsx(self.PLAN))

    def test_other_already_exists_messages_are_failures(self):
        """Fix (review): npm EEXIST, another version or another extension never count as published."""
        for text in ("npm error code EEXIST\nnpm error EEXIST: file already exists, mkdir 'p.x 0.2.4'",
                     "Error: p.x@0.2.3 already exists.",
                     "Error: p.x@0.2.40 already exists.",
                     "Error: q.x@0.2.4 already exists.",
                     "Error: other.p.x@0.2.4 already exists.",
                     "tag already exists for p.x"):
            self.assertFalse(flow.already_published(text, "p", "x", "0.2.4"), text)
        # Without an ID the phrase alone is never enough.
        self.assertFalse(flow.already_published("p.x@0.2.4 already exists.", "", "x", "0.2.4"))
        refused = _done(returncode=1, stderr="npm error EEXIST: file already exists")
        with _quiet(), mock.patch.object(flow, "run", return_value=refused):
            self.assertFalse(flow.publish_open_vsx(self.PLAN))

    def fake_git(self, answers: dict):
        """A git() fake answering by the first argument(s); records every call."""
        calls = []

        def git(*args, label=""):
            """Look up the answer by the longest matching argument prefix."""
            calls.append(args)
            for size in (3, 2, 1):
                key = args[:size]
                if key in answers:
                    return answers[key]
            return _done()
        return git, calls

    def test_commit_names_its_paths_and_pushes_the_current_branch(self):
        """Fix: the commit is limited to the release files, so anything else staged stays out."""
        git, calls = self.fake_git({("status", "--porcelain", "--"): _done(" M CHANGELOG.md"),
                                    ("rev-parse", "--abbrev-ref", "HEAD"): _done("main\n")})
        with _quiet(), mock.patch.object(flow, "git", side_effect=git):
            self.assertTrue(flow.commit_and_push(self.PLAN, ["CHANGELOG.md"]))
        commit = next(c for c in calls if c[0] == "commit")
        self.assertEqual(commit[-2:], ("--", "CHANGELOG.md"))
        self.assertIn(("push", flow.REMOTE, "HEAD:refs/heads/main"), calls)

    def test_commit_already_made_only_pushes(self):
        """A retry after a failed push finds the release commit at HEAD and does not commit again."""
        git, calls = self.fake_git({("status", "--porcelain", "--"): _done(""),
                                    ("log", "-1"): _done("release: v0.2.4\n"),
                                    ("rev-parse", "--abbrev-ref", "HEAD"): _done("main\n")})
        with _quiet(), mock.patch.object(flow, "git", side_effect=git):
            self.assertTrue(flow.commit_and_push(self.PLAN, ["CHANGELOG.md"]))
        self.assertFalse(any(c[0] == "commit" for c in calls))

    def test_edits_after_the_release_commit_are_refused(self):
        """Fix (review): HEAD already the release commit plus pending release-file edits made a second
        commit with the same subject; now the step fails (so the prompt asks) and nothing is committed."""
        git, calls = self.fake_git({("status", "--porcelain", "--"): _done(" M CHANGELOG.md"),
                                    ("log", "-1"): _done("release: v0.2.4\n"),
                                    ("rev-parse", "--abbrev-ref", "HEAD"): _done("main\n")})
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(flow, "git", side_effect=git):
            self.assertFalse(flow.commit_and_push(self.PLAN, ["CHANGELOG.md"]))
        self.assertFalse(any(c[0] in ("add", "commit", "push") for c in calls))
        self.assertIn("already the release commit", out.getvalue())
        self.assertIn("CHANGELOG.md", out.getvalue())

    def test_no_version_edits_means_no_commit(self):
        """With the version step ignored and no release commit at HEAD there is nothing to commit or push."""
        git, calls = self.fake_git({("rev-parse", "--abbrev-ref", "HEAD"): _done("main\n"),
                                    ("log", "-1"): _done("feat: something else\n")})
        with _quiet(), mock.patch.object(flow, "git", side_effect=git):
            self.assertFalse(flow.commit_and_push(self.PLAN, []))
        # The whole tree is never inspected or committed, and nothing is pushed.
        self.assertFalse(any(c[0] in ("status", "add", "commit", "push") for c in calls))

    def test_no_edits_but_release_commit_at_head_pushes(self):
        """Fix (review): a rerun with no edits listed finds the release commit at HEAD and pushes it."""
        git, calls = self.fake_git({("rev-parse", "--abbrev-ref", "HEAD"): _done("main\n"),
                                    ("log", "-1"): _done("release: v0.2.4\n")})
        with _quiet(), mock.patch.object(flow, "git", side_effect=git):
            self.assertTrue(flow.commit_and_push(self.PLAN, []))
        self.assertIn(("push", flow.REMOTE, "HEAD:refs/heads/main"), calls)

    def test_detached_head_is_never_pushed(self):
        """Fix (review): a detached HEAD would have pushed to a remote branch named HEAD; nothing is done."""
        git, calls = self.fake_git({("rev-parse", "--abbrev-ref", "HEAD"): _done("HEAD\n"),
                                    ("status", "--porcelain", "--"): _done(" M CHANGELOG.md")})
        with _quiet(), mock.patch.object(flow, "git", side_effect=git):
            self.assertFalse(flow.commit_and_push(self.PLAN, ["CHANGELOG.md"]))
        self.assertFalse(any(c[0] in ("add", "commit", "push") for c in calls))

    def test_detached_head_branch_check_and_ignore_effect(self):
        """The branch check names a detached HEAD, and Ignore says the push will be refused."""
        plan = flow.Plan(dry_run=True, skip_open_vsx=False)
        with mock.patch.object(flow, "current_branch", return_value="HEAD"):
            self.assertIn("detached HEAD", flow.check_branch(plan)[0])
            self.assertIn("push is refused", flow.branch_ignore_effect(plan))

    def test_commit_body_names_only_stores_that_have_the_version(self):
        """Fix (review): an ignored failed upload is no longer written as "Published to" it."""
        plan = flow.Plan(dry_run=False, skip_open_vsx=False, version="0.2.4", name="x")
        self.assertIn("Not uploaded to a store.", flow.commit_body(plan))
        plan.uploaded.append("Open VSX")
        body = flow.commit_body(plan)
        self.assertIn("Published to Open VSX.", body)
        self.assertNotIn("Marketplace", body)

    def test_release_head_problem(self):
        """Fix (review): tag and GitHub release wait for the pushed release commit, with a reason otherwise.

        The pushed test asks the remote (ls-remote), never the local remote-tracking ref,
        which can be missing or stale.
        """
        head, other = "a" * 40, "b" * 40
        release = {("log", "-1"): _done("release: v0.2.4\n"),
                   ("rev-parse", "--abbrev-ref", "HEAD"): _done("main\n"),
                   ("rev-parse", "HEAD"): _done(head + "\n")}
        cases = [({("log", "-1"): _done("feat: other\n")}, "not the release commit"),
                 ({**release, ("rev-parse", "--abbrev-ref", "HEAD"): _done("HEAD\n")}, "no branch"),
                 # The remote is elsewhere and HEAD is not its ancestor.
                 ({**release, ("ls-remote", "--heads"): _done(f"{other}\trefs/heads/main\n"),
                   ("merge-base", "--is-ancestor"): _done(returncode=1)}, "not pushed"),
                 # The remote cannot be read, or has no such branch.
                 ({**release, ("ls-remote", "--heads"): _done(returncode=128)}, "could not be read"),
                 ({**release, ("ls-remote", "--heads"): _done("")}, "has no branch main"),
                 # The remote is exactly HEAD, or moved past it (HEAD is its ancestor).
                 ({**release, ("ls-remote", "--heads"): _done(f"{head}\trefs/heads/main\n")}, ""),
                 ({**release, ("ls-remote", "--heads"): _done(f"{other}\trefs/heads/main\n")}, "")]
        for answers, expected in cases:
            git, calls = self.fake_git(answers)
            with mock.patch.object(flow, "git", side_effect=git):
                reason = flow.release_head_problem(self.PLAN)
            if expected:
                self.assertIn(expected, reason)
            else:
                self.assertEqual(reason, "")
            # Fix (review): the local remote-tracking ref is never consulted.
            self.assertFalse(any("refs/remotes" in " ".join(c) for c in calls), calls)

    def test_remote_commit_missing_locally_is_fetched_first(self):
        """A remote head this clone lacks is fetched before the ancestry test, so it cannot fail for that."""
        git, calls = self.fake_git({("ls-remote", "--heads"): _done(f"{'b' * 40}\trefs/heads/main\n"),
                                    ("rev-parse", "HEAD"): _done("a" * 40),
                                    ("cat-file", "-e"): _done(returncode=1)})
        with mock.patch.object(flow, "git", side_effect=git):
            self.assertEqual(flow.pushed_problem("main"), "")
        names = [c[0] for c in calls]
        self.assertLess(names.index("fetch"), names.index("merge-base"))

    def test_github_release_never_creates_a_tag(self):
        """gh release create gets --verify-tag, in the run and in the printed command."""
        calls = []

        def fake_run(args, *a, **k):
            """No existing release, then a successful create."""
            calls.append(args)
            if args[:3] == ["gh", "release", "view"]:
                return _done(returncode=1)
            # A current gh lists the flag in its help.
            if args[-1:] == ["--help"]:
                return _done("      --verify-tag   Abort in case the git tag doesn't already exist\n")
            return _done()
        with _quiet(), mock.patch.object(flow, "run", side_effect=fake_run), \
                mock.patch.object(flow.shutil, "which", return_value="gh"), \
                mock.patch.object(flow, "release_notes", return_value="notes"):
            self.assertTrue(flow.github_release(self.PLAN))
        self.assertIn("--verify-tag", calls[-1])
        self.assertIn("--verify-tag", flow.step_commands(self.PLAN)["github release"])

    def test_older_gh_without_verify_tag(self):
        """Older gh: no --verify-tag; the release is created only when the remote tag is on HEAD."""
        head = "a" * 40

        def fake_run(args, *a, **k):
            """No existing release; a help text without the flag; create succeeds."""
            return _done(returncode=1) if args[:3] == ["gh", "release", "view"] else _done("Usage: gh release\n")
        for remote_tag, created in ((head, True), ("c" * 40, False), ("", False), (None, False)):
            with _quiet(), mock.patch.object(flow, "run", side_effect=fake_run) as run, \
                    mock.patch.object(flow.shutil, "which", return_value="gh"), \
                    mock.patch.object(flow, "git", return_value=_done(head)), \
                    mock.patch.object(flow, "_remote_tag_commit", return_value=remote_tag), \
                    mock.patch.object(flow, "release_notes", return_value="notes"):
                self.assertEqual(flow.github_release(self.PLAN), created, remote_tag)
            creates = [c.args[0] for c in run.call_args_list if c.args[0][:3] == ["gh", "release", "create"]
                       and "--help" not in c.args[0]]
            self.assertEqual(len(creates), 1 if created else 0, remote_tag)
            # The flag the old gh would refuse is never passed.
            self.assertFalse(any("--verify-tag" in c for c in creates))

    def test_release_with_the_file_attached_is_kept(self):
        """Fix (review): a release that already has this .vsix is not uploaded to again."""
        listing = _done('{"assets": [{"name": "x-0.2.4.vsix"}]}')
        with _quiet(), mock.patch.object(flow, "run", return_value=listing) as run, \
                mock.patch.object(flow.shutil, "which", return_value="gh"):
            self.assertTrue(flow.github_release(self.PLAN))
        self.assertFalse(any(c.args[0][:3] in (["gh", "release", "upload"], ["gh", "release", "create"])
                             for c in run.call_args_list))

    def test_printed_commit_uses_release_subject(self):
        """Fix (review): the hand-finish commit subject comes from release_subject, not a second literal."""
        self.assertIn(f'-m "{flow.release_subject(self.PLAN)}"', flow.step_commands(self.PLAN)["commit and push"])

    def test_tag_already_on_head_everywhere_is_kept(self):
        """Local and remote tag on the release commit: no new tag, no push, success."""
        head = "a" * 40
        git, calls = self.fake_git({("rev-parse", "HEAD"): _done(head + "\n"),
                                    ("rev-parse", "-q", "--verify"): _done(head + "\n"),
                                    ("ls-remote", "--tags"): _done(f"{'b' * 40}\trefs/tags/v0.2.4\n"
                                                                    f"{head}\trefs/tags/v0.2.4^{{}}\n")})
        with _quiet(), mock.patch.object(flow, "git", side_effect=git):
            self.assertTrue(flow.tag_and_push(self.PLAN))
        self.assertFalse(any(c[0] in ("tag", "push") for c in calls))

    def test_tag_on_another_commit_is_refused(self):
        """A leftover tag elsewhere would publish the wrong code under this version."""
        git, _calls = self.fake_git({("rev-parse", "HEAD"): _done("a" * 40),
                                     ("rev-parse", "-q", "--verify"): _done("c" * 40)})
        with _quiet(), mock.patch.object(flow, "git", side_effect=git):
            self.assertFalse(flow.tag_and_push(self.PLAN))

    def test_existing_github_release_gets_the_file_again(self):
        """An existing release is kept; the .vsix is uploaded again with --clobber."""
        # which is faked so the result does not depend on gh being installed where the test runs.
        with _quiet(), mock.patch.object(flow, "run", return_value=_done()) as run, \
                mock.patch.object(flow.shutil, "which", return_value="gh"):
            self.assertTrue(flow.github_release(self.PLAN))
        self.assertIn("--clobber", run.call_args.args[0])
        self.assertFalse(any("create" in c.args[0] for c in run.call_args_list))


class ResumeTests(unittest.TestCase):
    """Fix (review): a rerun after a partial release finishes that version instead of planning the next."""

    RELEASED = "# Changelog\n\n## [0.2.4] - 2026-12-01\n\n- a change\n\n---\n\n## [0.2.3] - 2026-11-30\n\n- older\n"

    def test_unfinished_when_head_is_the_release_commit(self):
        """Committed by the earlier run: resume."""
        with mock.patch.object(flow, "head_subject", return_value="release: v0.2.4"):
            self.assertTrue(flow.unfinished_release("0.2.4", self.RELEASED))

    def test_unfinished_when_the_release_commit_is_below_newer_commits(self):
        """Fix: another commit landed on top of the release commit; the partial release is still resumed."""
        listing = _done("b" * 40 + "\tfeat: later\n" + "c" * 40 + "\trelease: v0.2.4\n")
        with mock.patch.object(flow, "head_subject", return_value="feat: later"), \
                mock.patch.object(flow, "git", return_value=listing):
            self.assertEqual(flow.find_release_commit("0.2.4"), "c" * 40)
            self.assertTrue(flow.unfinished_release("0.2.4", self.RELEASED))

    def test_unfinished_when_the_version_edit_is_not_committed(self):
        """Written but not committed (HEAD's package.json still the old version): resume."""
        with mock.patch.object(flow, "head_subject", return_value="feat: x"), \
                mock.patch.object(flow, "head_manifest_version", return_value="0.2.3"):
            self.assertTrue(flow.unfinished_release("0.2.4", self.RELEASED))

    def test_not_unfinished_with_new_entries_or_unrecorded_version(self):
        """A new open section with entries, or a version with no dated section, is a normal release."""
        planned = "## [0.2.5] - Unreleased\n\n- next\n\n" + self.RELEASED
        with mock.patch.object(flow, "head_subject", return_value="release: v0.2.4"):
            self.assertFalse(flow.unfinished_release("0.2.4", planned))
            self.assertFalse(flow.unfinished_release("0.2.6", self.RELEASED))
        with mock.patch.object(flow, "head_subject", return_value="feat: x"), \
                mock.patch.object(flow, "head_manifest_version", return_value="0.2.4"):
            self.assertFalse(flow.unfinished_release("0.2.4", self.RELEASED))

    def test_check_version_resumes_without_problems(self):
        """The version check keeps 0.2.4 and raises none of the "already recorded" problems."""
        plan = flow.Plan(dry_run=False, skip_open_vsx=False)
        with mock.patch.object(flow, "read_manifest", return_value={"publisher": "p", "name": "x",
                                                                   "version": "0.2.4"}), \
                mock.patch.object(flow.ROOT_CHANGELOG.__class__, "read_text", return_value=self.RELEASED), \
                mock.patch.object(flow, "unfinished_release", return_value=True), \
                mock.patch.object(flow, "head_subject", return_value="feat: x"):
            self.assertEqual(flow.check_version(plan), [])
        self.assertTrue(plan.resume)
        self.assertEqual(plan.version, "0.2.4")

    def _check_at_release_commit(self, missing: list[str], skip_open_vsx: bool = False):
        """check_version with HEAD at the release commit and *missing* as the release state."""
        plan = flow.Plan(dry_run=False, skip_open_vsx=skip_open_vsx)
        with mock.patch.object(flow, "read_manifest", return_value={"publisher": "p", "name": "x",
                                                                   "version": "0.2.4"}), \
                mock.patch.object(flow.ROOT_CHANGELOG.__class__, "read_text", return_value=self.RELEASED), \
                mock.patch.object(flow, "unfinished_release", return_value=True), \
                mock.patch.object(flow, "head_subject", return_value="release: v0.2.4"), \
                mock.patch.object(flow, "release_missing", return_value=missing):
            return plan, flow.check_version(plan)

    def test_finished_release_is_not_resumed(self):
        """Fix (review): every part done and no new entries: nothing new to release, through the prompt."""
        plan, problems = self._check_at_release_commit([])
        self.assertFalse(plan.resume)
        self.assertIn("v0.2.4 is already released", problems[0])
        self.assertIn("nothing new to release", problems[0])
        # The normal planning names what a new release needs.
        self.assertTrue(any("no Unreleased section with entries" in p for p in problems))

    def test_partial_release_still_resumes(self):
        """Only Open VSX missing: resume 0.2.4, with what is left in the note."""
        plan, problems = self._check_at_release_commit(["Open VSX"])
        self.assertEqual(problems, [])
        self.assertTrue(plan.resume)
        self.assertEqual(plan.version, "0.2.4")
        self.assertTrue(any("not done yet: Open VSX" in n for n in plan.notes), plan.notes)

    def _missing_with(self, *, pushed="", tag="a" * 40, assets=("x-0.2.4.vsix",), marketplace=True,
                      open_vsx=True, skip_open_vsx=False, token="fake-ovsx-token"):
        """release_missing with each part's answer faked (HEAD is 'a' * 40); *token* is OVSX_PAT ("" = none)."""
        plan = flow.Plan(dry_run=False, skip_open_vsx=skip_open_vsx, version="0.2.4", publisher="p", name="x")
        # The token comes only from the fake environment; the real Windows settings are never read.
        with mock.patch.dict("os.environ", {"OVSX_PAT": token}), \
                mock.patch.object(flow, "registry_env", return_value=""), \
                mock.patch.object(flow, "current_branch", return_value="main"), \
                mock.patch.object(flow, "pushed_problem", return_value=pushed), \
                mock.patch.object(flow, "git", return_value=_done("a" * 40)), \
                mock.patch.object(flow, "_remote_tag_commit", return_value=tag), \
                mock.patch.object(flow, "github_release_assets",
                                  return_value=None if assets is None else list(assets)), \
                mock.patch.object(flow, "marketplace_has_version", return_value=marketplace), \
                mock.patch.object(flow, "open_vsx_has_version", return_value=open_vsx) as ovsx:
            return flow.release_missing(plan), ovsx

    def test_release_missing_names_each_part(self):
        """All done is []; each missing or unreadable part is named; --skip-open-vsx leaves Open VSX out."""
        self.assertEqual(self._missing_with()[0], [])
        self.assertEqual(self._missing_with(open_vsx=False)[0], ["Open VSX"])
        self.assertEqual(self._missing_with(open_vsx=None)[0], ["Open VSX (could not be read)"])
        self.assertEqual(self._missing_with(marketplace=None)[0], ["VS Code Marketplace (could not be read)"])
        self.assertEqual(self._missing_with(assets=())[0], ["x-0.2.4.vsix on GitHub release v0.2.4"])
        self.assertEqual(self._missing_with(assets=None)[0], ["GitHub release v0.2.4"])
        self.assertEqual(self._missing_with(tag="c" * 40)[0], ["tag v0.2.4 on origin"])
        self.assertEqual(self._missing_with(pushed="not pushed")[0], ["not pushed"])
        missing, ovsx = self._missing_with(open_vsx=False, skip_open_vsx=True)
        self.assertEqual(missing, [])
        ovsx.assert_not_called()

    def test_open_vsx_without_a_token_is_not_missing(self):
        """Fix (review): with no OVSX_PAT a release finished without Open VSX was resumed on every run;
        without a token Open VSX is not counted, so the finished release is reported as released."""
        missing, ovsx = self._missing_with(open_vsx=False, token="")
        self.assertEqual(missing, [])
        ovsx.assert_not_called()
        plan = flow.Plan(dry_run=False, skip_open_vsx=False)
        with mock.patch.dict("os.environ", {"OVSX_PAT": ""}), \
                mock.patch.object(flow, "registry_env", return_value=""):
            self.assertFalse(flow.open_vsx_counted(plan))
        # A token in the Windows settings (not yet in this process) still counts.
        with mock.patch.dict("os.environ", {"OVSX_PAT": ""}), \
                mock.patch.object(flow, "registry_env", return_value="fake-ovsx-token"):
            self.assertTrue(flow.open_vsx_counted(plan))


class StoreReadTests(unittest.TestCase):
    """The read-only store listings that decide whether a release is finished (no network: fakes)."""

    def test_marketplace_listing(self):
        """vsce show --json: the version among versions is True, absent False, unreadable None."""
        listing = _done('{"versions": [{"version": "0.2.4"}, {"version": "0.2.3"}]}')
        with mock.patch.object(flow, "run", return_value=listing), \
                mock.patch.object(flow.shutil, "which", return_value="node"), \
                mock.patch.object(flow.VSCE.__class__, "is_file", return_value=True):
            self.assertTrue(flow.marketplace_has_version("p", "x", "0.2.4"))
            self.assertFalse(flow.marketplace_has_version("p", "x", "0.2.5"))
        for answer in (_done("not json"), _done(returncode=1), _done('{"name": "x"}')):
            with mock.patch.object(flow, "run", return_value=answer), \
                    mock.patch.object(flow.shutil, "which", return_value="node"), \
                    mock.patch.object(flow.VSCE.__class__, "is_file", return_value=True):
                self.assertIsNone(flow.marketplace_has_version("p", "x", "0.2.4"))

    def test_open_vsx_listing(self):
        """200 with the version is True; 404 or an error body False; other failures None."""
        import urllib.error  # noqa: PLC0415 - only this test builds HTTP errors

        def answer(body=None, error=None):
            """An opener fake returning *body* as JSON, or raising *error*."""
            def opener(request, timeout=0):
                """Fake urlopen; the URL names the extension and version."""
                self.assertTrue(request.full_url.endswith("/p/x/0.2.4"), request.full_url)
                if error:
                    raise error
                return contextlib.nullcontext(io.BytesIO(body.encode("utf-8")))
            return opener
        http = lambda code: urllib.error.HTTPError("u", code, "m", {}, None)  # noqa: E731
        self.assertTrue(flow.open_vsx_has_version("p", "x", "0.2.4", answer('{"version": "0.2.4"}')))
        self.assertFalse(flow.open_vsx_has_version("p", "x", "0.2.4", answer('{"error": "not found"}')))
        self.assertFalse(flow.open_vsx_has_version("p", "x", "0.2.4", answer(error=http(404))))
        self.assertIsNone(flow.open_vsx_has_version("p", "x", "0.2.4", answer(error=http(500))))
        self.assertIsNone(flow.open_vsx_has_version("p", "x", "0.2.4", answer(error=OSError("offline"))))
        self.assertIsNone(flow.open_vsx_has_version("p", "x", "0.2.4", answer("<html>")))


class PinnedToolTests(unittest.TestCase):
    """Fix (review): npx ran whatever vsce or ovsx release was newest; both are pinned, each in one place."""

    PLAN = flow.Plan(dry_run=True, skip_open_vsx=False, version="0.2.4", publisher="p", name="x")

    def test_vsce_version_comes_from_the_lock_file(self):
        """The printed vsce matches the release extension/package-lock.json installs."""
        import json  # noqa: PLC0415 - only this test reads the lock file
        lock = json.loads(flow.PACKAGE_LOCK.read_text(encoding="utf-8"))
        locked = lock["packages"]["node_modules/@vscode/vsce"]["version"]
        self.assertEqual(flow.vsce_package(), f"@vscode/vsce@{locked}")
        sign_in = next(c for c in flow.CHECKS if c.name == "Marketplace sign-in")
        self.assertIn(flow.vsce_package(), sign_in.fix(self.PLAN))

    def test_ovsx_is_pinned_in_the_run_and_the_printed_command(self):
        """The upload and the hand-finish command both run ovsx@OVSX_VERSION."""
        self.assertRegex(flow.OVSX_VERSION, r"^\d+\.\d+\.\d+$")
        self.assertIn(f"ovsx@{flow.OVSX_VERSION} publish", flow.step_commands(self.PLAN)["open vsx"])
        with _quiet(), mock.patch.object(flow, "run", return_value=_done()) as run:
            flow.publish_open_vsx(self.PLAN)
        self.assertIn(f"ovsx@{flow.OVSX_VERSION}", run.call_args.args[0])
        self.assertNotIn("ovsx", run.call_args.args[0])

    def test_marketplace_upload_skips_a_duplicate(self):
        """vsce publish gets --skip-duplicate, in the run and in the printed command."""
        with _quiet(), mock.patch.object(flow, "run", return_value=_done()) as run:
            flow.publish_marketplace(self.PLAN)
        self.assertIn("--skip-duplicate", run.call_args.args[0])
        self.assertIn("--skip-duplicate", flow.step_commands(self.PLAN)["marketplace"])

    def test_resume_accepts_own_edits_and_existing_tag(self):
        """Resuming: the release files' own edits and an existing tag are not blockers."""
        plan = flow.Plan(dry_run=False, skip_open_vsx=False, version="0.2.4", resume=True)
        with mock.patch.object(flow, "git", return_value=_done(" M CHANGELOG.md\0 M extension/package.json\0")):
            self.assertEqual(flow.check_clean(plan), [])
        with mock.patch.object(flow, "git", return_value=_done("v0.2.4\n")):
            self.assertEqual(flow.check_tag(plan), [])
        self.assertTrue(any("already exists" in n for n in plan.notes))


class DirtyTreeTests(unittest.TestCase):
    """The clean-tree check names the files and says what Ignore does with them."""

    def test_files_are_listed(self):
        """Fix: the owner saw only a count; each changed file is now named."""
        plan = flow.Plan(dry_run=True, skip_open_vsx=False)
        with mock.patch.object(flow, "git", return_value=_done(" M scripts/a.py\0?? b.txt\0")) as git:
            problems = flow.check_clean(plan)
        git.assert_called_once_with("status", "--porcelain", "-z")
        self.assertIn("2 uncommitted change(s)", problems[0])
        self.assertIn("scripts/a.py", problems[0])
        self.assertIn("b.txt", problems[0])

    def test_renames_and_unusual_paths_are_parsed(self):
        """Fix (review): plain porcelain kept "old -> new" as one path and left quotes on odd names.

        With -z a rename lists the new path then the old one as separate
        fields, and a name with spaces or non-ASCII letters arrives raw.
        """
        output = "R  extension/new name.ts\0extension/old.ts\0 M café notes.md\0?? x.txt\0"
        self.assertEqual(flow.porcelain_entries(output),
                         [("R ", ["extension/new name.ts", "extension/old.ts"]),
                          (" M", ["café notes.md"]), ("??", ["x.txt"])])
        plan = flow.Plan(dry_run=True, skip_open_vsx=False)
        with mock.patch.object(flow, "git", return_value=_done(output)):
            problems = flow.check_clean(plan)
        self.assertIn("3 uncommitted change(s)", problems[0])
        self.assertIn("R  extension/new name.ts (from extension/old.ts)", problems[0])
        self.assertEqual(plan.dirty_paths, ["extension/new name.ts", "extension/old.ts", "café notes.md",
                                            "x.txt"])
        # Both sides of the rename are under extension/, so both ship in the .vsix unrecorded.
        self.assertIn("2 changed file(s) under extension/", flow.dirty_effect(plan.dirty_paths, ["CHANGELOG.md"]))

    def test_resume_keeps_a_rename_of_a_release_file(self):
        """Resuming drops only the release files' own edits; a rename involving another path stays."""
        plan = flow.Plan(dry_run=False, skip_open_vsx=False, version="0.2.4", resume=True)
        output = " M CHANGELOG.md\0R  CHANGELOG.md\0OLD.md\0"
        with mock.patch.object(flow, "git", return_value=_done(output)):
            problems = flow.check_clean(plan)
        self.assertIn("1 uncommitted change(s)", problems[0])
        self.assertIn("(from OLD.md)", problems[0])

    def test_ignore_effect_names_release_files_and_extension_files(self):
        """Ignore says which edits join the release commit and which files ship in the .vsix unrecorded."""
        effect = flow.dirty_effect(["CHANGELOG.md", "extension/src/a.ts", "scripts/x.py"],
                                   ["extension/package.json", "CHANGELOG.md"])
        self.assertIn("CHANGELOG.md become part of the release commit", effect)
        self.assertIn("1 changed file(s) under extension/", effect)
        self.assertNotIn("scripts/x.py", effect)


class EntryPromptTests(unittest.TestCase):
    """scripts/publish.py: every failure path asks, and Ignore / Retry do what they say."""

    def setUp(self):
        """A fresh entry module, a console that answers, and a fake vsix that exists."""
        self.entry = _load_entry()
        _logs_in_temp(self)
        vsix = mock.Mock()
        vsix.is_file.return_value = True
        vsix.name = "x-0.2.4.vsix"
        self.patches = [mock.patch.object(console, "stdin_is_console", return_value=True),
                        mock.patch.object(flow.Plan, "vsix", new_callable=mock.PropertyMock, return_value=vsix),
                        mock.patch.object(flow, "run_build", return_value=True),
                        mock.patch.object(flow, "apply_version", return_value=["CHANGELOG.md"]),
                        mock.patch.object(flow, "registry_env", return_value=""),
                        # The package check reads package.json; the fake version step "applied" 0.2.4.
                        mock.patch.object(flow, "manifest_version", return_value="0.2.4"),
                        # HEAD is taken to be the pushed release commit unless a test says otherwise.
                        mock.patch.object(flow, "release_head_problem", return_value=""),
                        # A Retry of an upload offers a hidden paste; Enter (empty) keeps the token.
                        mock.patch.object(console.getpass, "getpass", return_value="")]
        for patch in self.patches:
            patch.start()
        self.addCleanup(mock.patch.stopall)

    @staticmethod
    def preflight_with(problems: dict):
        """A preflight fake: every check passes except those in *problems*."""
        def fake(plan, version):
            """Fill the plan like the real one and return the per-check problems."""
            plan.requested, plan.version, plan.name, plan.publisher = version, "0.2.4", "x", "p"
            return {**{c.name: [] for c in flow.CHECKS}, **problems}
        return fake

    def test_ignored_token_skips_open_vsx_and_the_rest_runs(self):
        """No OVSX_PAT and I: Open VSX is skipped and said so; the other steps run; exit 1 (an ignored failure)."""
        out = io.StringIO()
        with mock.patch.object(flow, "preflight", side_effect=self.preflight_with(
                {"Open VSX token": ["OVSX_PAT is not set"]})), \
                mock.patch("builtins.input", _answers("i")), \
                mock.patch.object(flow, "publish_marketplace", return_value=True) as market, \
                mock.patch.object(flow, "publish_open_vsx") as ovsx, \
                mock.patch.object(flow, "commit_and_push", return_value=True), \
                mock.patch.object(flow, "tag_and_push", return_value=True), \
                mock.patch.object(flow, "github_release", return_value=True), \
                contextlib.redirect_stdout(out):
            self.assertEqual(self.entry.full(None, False), 1)
        market.assert_called_once()
        ovsx.assert_not_called()
        self.assertIn("SKIPPED (Open VSX token ignored)", out.getvalue())
        self.assertIn("ignored failures (1)", out.getvalue())
        self.assertIn("NOT FULLY RELEASED", out.getvalue())

    def test_ignored_upload_is_not_released_and_exits_1(self):
        """Fix (review): a failed upload that is ignored is not "RELEASED", not in the commit body, exit 1."""
        out = io.StringIO()
        seen = {}

        def commit(plan, _changed):
            """Record which stores the commit body would name."""
            seen["uploaded"] = list(plan.uploaded)
            return True
        with mock.patch.object(flow, "preflight", side_effect=self.preflight_with({})), \
                mock.patch("builtins.input", _answers("i")), \
                mock.patch.object(flow, "publish_marketplace", return_value=False), \
                mock.patch.object(flow, "publish_open_vsx", return_value=True), \
                mock.patch.object(flow, "commit_and_push", side_effect=commit), \
                mock.patch.object(flow, "tag_and_push", return_value=True), \
                mock.patch.object(flow, "github_release", return_value=True), contextlib.redirect_stdout(out):
            self.assertEqual(self.entry.full(None, False), 1)
        self.assertEqual(seen["uploaded"], ["Open VSX"])
        text = out.getvalue()
        self.assertNotIn("RELEASED v0.2.4 at", text)
        self.assertIn("NOT FULLY RELEASED v0.2.4", text)
        self.assertIn("done: open vsx, commit and push, tag, github release", text)

    def test_tag_and_release_skipped_without_the_pushed_release_commit(self):
        """Fix (review): an ignored commit failure skips tag and GitHub release with the reason."""
        out = io.StringIO()
        with mock.patch.object(flow, "preflight", side_effect=self.preflight_with({})), \
                mock.patch("builtins.input", _answers("i")), \
                mock.patch.object(flow, "release_head_problem", return_value="HEAD is not the release commit"), \
                mock.patch.object(flow, "publish_marketplace", return_value=True), \
                mock.patch.object(flow, "publish_open_vsx", return_value=True), \
                mock.patch.object(flow, "commit_and_push", return_value=False), \
                mock.patch.object(flow, "tag_and_push") as tag, \
                mock.patch.object(flow, "github_release") as release, contextlib.redirect_stdout(out):
            self.assertEqual(self.entry.full(None, False), 1)
        tag.assert_not_called()
        release.assert_not_called()
        self.assertIn("SKIPPED (HEAD is not the release commit)", out.getvalue())

    def test_unconfirmed_push_skip_is_not_released(self):
        """Fix (review): every step passed but the push could not be confirmed (ls-remote failed), so tag and
        GitHub release were skipped; that skip was only printed and the run said RELEASED with exit 0."""
        out = io.StringIO()
        with mock.patch.object(flow, "preflight", side_effect=self.preflight_with({})), \
                mock.patch.object(flow, "release_head_problem",
                                  return_value="origin could not be read, so it is unknown whether the release "
                                               "commit is pushed"), \
                mock.patch.object(flow, "publish_marketplace", return_value=True), \
                mock.patch.object(flow, "publish_open_vsx", return_value=True), \
                mock.patch.object(flow, "commit_and_push", return_value=True), \
                mock.patch.object(flow, "tag_and_push") as tag, \
                mock.patch.object(flow, "github_release") as release, contextlib.redirect_stdout(out):
            self.assertEqual(self.entry.full(None, False), 1)
        tag.assert_not_called()
        release.assert_not_called()
        text = out.getvalue()
        self.assertNotIn("RELEASED v0.2.4 at", text)
        self.assertIn("NOT FULLY RELEASED v0.2.4: 2 ignored failure(s)", text)
        self.assertIn("ignored failures (2)", text)

    def test_skip_by_flag_is_still_released(self):
        """--skip-open-vsx is the owner's choice: its skip alone keeps RELEASED and exit 0."""
        out = io.StringIO()
        with mock.patch.object(flow, "preflight", side_effect=self.preflight_with({})), \
                mock.patch.object(flow, "publish_marketplace", return_value=True), \
                mock.patch.object(flow, "publish_open_vsx") as ovsx, \
                mock.patch.object(flow, "commit_and_push", return_value=True), \
                mock.patch.object(flow, "tag_and_push", return_value=True), \
                mock.patch.object(flow, "github_release", return_value=True), contextlib.redirect_stdout(out):
            self.assertEqual(self.entry.full(None, True), 0)
        ovsx.assert_not_called()
        self.assertIn("RELEASED v0.2.4", out.getvalue())

    def test_upload_retry_refreshes_the_token(self):
        """Fix (review): Retry on a failed upload re-reads the token (new setx value or paste) before uploading."""
        with mock.patch.object(flow, "preflight", side_effect=self.preflight_with({})), \
                mock.patch("builtins.input", _answers("r")), \
                mock.patch.object(flow, "reload_token", return_value="") as reload, \
                mock.patch.object(console.getpass, "getpass", return_value=TOKEN) as paste, \
                mock.patch.dict("os.environ", {"OVSX_PAT": "old-token-value"}), \
                mock.patch.object(flow, "publish_marketplace", return_value=True), \
                mock.patch.object(flow, "publish_open_vsx", side_effect=[False, True]), \
                mock.patch.object(flow, "commit_and_push", return_value=True), \
                mock.patch.object(flow, "tag_and_push", return_value=True), \
                mock.patch.object(flow, "github_release", return_value=True), _quiet():
            self.assertEqual(self.entry.full(None, False), 0)
            self.assertEqual(flow.os.environ["OVSX_PAT"], TOKEN)
        reload.assert_called_once_with("OVSX_PAT")
        paste.assert_called_once()

    def test_stale_vsix_is_removed_and_unapplied_version_fails_the_package(self):
        """Fix (review): an old file is deleted before packaging; package.json at the old version fails the step."""
        with mock.patch.object(flow, "preflight", side_effect=self.preflight_with({})), \
                mock.patch.object(flow, "manifest_version", return_value="0.2.3"), \
                mock.patch("builtins.input", _answers("a")), \
                mock.patch.object(flow, "publish_marketplace") as market, _quiet():
            self.assertEqual(self.entry.full(None, False), 1)
        flow.Plan.vsix.unlink.assert_called()  # type: ignore[attr-defined]
        market.assert_not_called()

    def test_resume_skips_the_version_edit_and_commits_the_release_files(self):
        """Fix (review): a rerun after a partial release writes nothing new and hands the release files on."""
        def resumed(plan, version):
            """A preflight that found an unfinished release of 0.2.4."""
            plan.version, plan.name, plan.publisher, plan.resume = "0.2.4", "x", "p", True
            return {c.name: [] for c in flow.CHECKS}
        seen = {}

        def commit(_plan, changed):
            """Record the files the commit step was given."""
            seen["changed"] = list(changed)
            return True
        with mock.patch.object(flow, "preflight", side_effect=resumed), \
                mock.patch.object(flow, "publish_marketplace", return_value=True), \
                mock.patch.object(flow, "publish_open_vsx", return_value=True), \
                mock.patch.object(flow, "commit_and_push", side_effect=commit), \
                mock.patch.object(flow, "tag_and_push", return_value=True), \
                mock.patch.object(flow, "github_release", return_value=True), _quiet():
            self.assertEqual(self.entry.full(None, False), 0)
        flow.apply_version.assert_not_called()  # type: ignore[attr-defined]
        # The generated string bundle is a release file too: the package step may have refreshed it.
        self.assertEqual(seen["changed"], ["extension/package.json", "extension/package-lock.json", "CHANGELOG.md",
                                           "extension/l10n/bundle.l10n.json"])

    def test_version_retry_rechecks_the_tag(self):
        """Fix (review): Retry of the version check that changes the version runs the tag check again."""
        def first_pass(plan, version):
            """Version 0.2.4 with a bad changelog; the tag check passed for 0.2.4."""
            plan.version, plan.name, plan.publisher = "0.2.4", "x", "p"
            return {**{c.name: [] for c in flow.CHECKS}, "version and changelog": ["heading plans 0.2.5"]}

        def recheck(check, plan):
            """The version check now settles on 0.2.5, whose tag already exists."""
            if check.name == "version and changelog":
                plan.version = "0.2.5"
                return []
            return [f"tag {plan.tag} already exists locally"] if check.name == "tag" else []
        out = io.StringIO()
        with mock.patch.object(flow, "preflight", side_effect=first_pass), \
                mock.patch.object(flow, "run_check", side_effect=recheck), \
                mock.patch("builtins.input", _answers("r", "a")), contextlib.redirect_stdout(out):
            self.assertEqual(self.entry.full(None, False), 1)
        text = out.getvalue()
        self.assertIn("checking tag again", text)
        self.assertIn("tag v0.2.5 already exists locally", text)

    def test_ctrl_c_in_the_first_preflight_pass_gets_the_summary(self):
        """Fix (review): Ctrl+C while the checks first run ends with ABORTED and the summary, not a traceback."""
        out = io.StringIO()
        with mock.patch.object(flow, "preflight", side_effect=KeyboardInterrupt), contextlib.redirect_stdout(out):
            self.assertEqual(self.entry.full(None, False), 1)
            self.assertEqual(self.entry.dry_run(None, False), 1)
        self.assertIn("ABORTED (preflight: interrupted (Ctrl+C))", out.getvalue())
        self.assertIn("summary", out.getvalue())

    def test_crash_in_a_check_is_a_problem(self):
        """Fix (review): any exception in a check is a problem to decide about, not a traceback."""
        check = flow.Check("boom", mock.Mock(side_effect=RuntimeError("bad")), "", "")
        self.assertEqual(flow.run_check(check, flow.Plan(dry_run=True, skip_open_vsx=False)),
                         ["boom: RuntimeError: bad"])

    def test_unattended_dry_run_reports_every_failure(self):
        """Fix (review): without a console a dry run goes past failures, lists them all and exits 1."""
        out = io.StringIO()
        with mock.patch.object(console, "stdin_is_console", return_value=False), \
                mock.patch.object(flow, "preflight", side_effect=self.preflight_with(
                    {"tools": ["gh is not on PATH"], "tag": ["tag v0.2.4 already exists locally"]})), \
                mock.patch.object(flow, "run_build", return_value=False) as build, contextlib.redirect_stdout(out):
            self.assertEqual(self.entry.dry_run(None, False), 1)
        self.assertEqual(build.call_count, 2)
        self.assertIn("ignored failures (4)", out.getvalue())

    def test_retry_with_pasted_token_passes_and_never_prints_it(self):
        """R, then a hidden paste: the real Open VSX check runs again and passes; the token is not shown."""
        out = io.StringIO()
        with mock.patch.dict("os.environ", {"OVSX_PAT": ""}), \
                mock.patch.object(flow, "preflight", side_effect=self.preflight_with(
                    {"Open VSX token": ["OVSX_PAT is not set"]})), \
                mock.patch("builtins.input", _answers("r", "a")), \
                mock.patch.object(console.getpass, "getpass", return_value=TOKEN), \
                mock.patch.object(flow, "run_build", return_value=False), \
                contextlib.redirect_stdout(out):
            # The tests step then fails and is aborted, which ends the run after the retried check.
            self.assertEqual(self.entry.full(None, False), 1)
            self.assertEqual(flow.os.environ["OVSX_PAT"], TOKEN)
        text = out.getvalue()
        self.assertIn("Open VSX token now passes", text)
        self.assertNotIn(TOKEN, text)
        self.assertIn("ABORTED", text)

    def test_retry_reruns_a_failed_upload(self):
        """A failed Marketplace upload, R, then success: uploaded twice, nothing ignored."""
        with mock.patch.object(flow, "preflight", side_effect=self.preflight_with({})), \
                mock.patch("builtins.input", _answers("r")), \
                mock.patch.dict("os.environ", {"VSCE_PAT": ""}), \
                mock.patch.object(flow, "publish_marketplace", side_effect=[False, True]) as market, \
                mock.patch.object(flow, "publish_open_vsx", return_value=True), \
                mock.patch.object(flow, "commit_and_push", return_value=True), \
                mock.patch.object(flow, "tag_and_push", return_value=True), \
                mock.patch.object(flow, "github_release", return_value=True), _quiet():
            self.assertEqual(self.entry.full(None, False), 0)
        self.assertEqual(market.call_count, 2)

    def test_abort_after_an_upload_prints_the_hand_finish(self):
        """Abort at the tag: the commands left (tag, GitHub release) are printed; exit 1."""
        out = io.StringIO()
        with mock.patch.object(flow, "preflight", side_effect=self.preflight_with({})), \
                mock.patch("builtins.input", _answers("a")), \
                mock.patch.object(flow, "publish_marketplace", return_value=True), \
                mock.patch.object(flow, "publish_open_vsx", return_value=True), \
                mock.patch.object(flow, "commit_and_push", return_value=True), \
                mock.patch.object(flow, "tag_and_push", return_value=False), \
                mock.patch.object(flow, "github_release") as release, contextlib.redirect_stdout(out):
            self.assertEqual(self.entry.full(None, False), 1)
        release.assert_not_called()
        self.assertIn("gh release create", out.getvalue())

    def test_menu_asks_again_and_ends_on_end_of_input(self):
        """A typo asks again; a closed stdin leaves without looping."""
        with mock.patch("builtins.input", _answers("9")), \
                mock.patch.object(self.entry, "full") as full, _quiet():
            self.assertEqual(self.entry.menu(self.entry.parse([])), 0)
        full.assert_not_called()

    def test_menu_enter_alone_is_the_full_release(self):
        """Enter alone chooses option 2, the full release."""
        with mock.patch("builtins.input", _answers("")), mock.patch.object(self.entry, "_logged",
                                                                         return_value=0) as logged, _quiet():
            self.assertEqual(self.entry.menu(self.entry.parse([])), 0)
        self.assertIs(logged.call_args.args[0], self.entry.full)

    def test_menu_three_runs_only_the_tests(self):
        """Option 3 runs build.py test (every suite) as the one step; nothing else is called."""
        with mock.patch("builtins.input", _answers("3")), \
                mock.patch.object(self.entry, "_logged", side_effect=lambda mode, _t, a: mode(None, False)), \
                mock.patch.object(flow, "run_build", return_value=True) as build, \
                mock.patch.object(flow, "preflight") as preflight, _quiet():
            self.assertEqual(self.entry.menu(self.entry.parse([])), 0)
        build.assert_called_once()
        self.assertEqual(build.call_args.args[0], "test")
        self.assertIsNone(build.call_args.args[2])
        preflight.assert_not_called()

    def test_bad_arguments_retry_with_a_new_line(self):
        """A usage error asks; R and a typed argument line start that mode."""
        with mock.patch("builtins.input", _answers("r", "dry-run --skip-open-vsx")), \
                mock.patch.object(self.entry, "dry_run", return_value=0) as dry, _quiet():
            self.assertEqual(self.entry.main(["publish-now"]), 0)
        dry.assert_called_once_with(None, True)

    def test_bundled_copy_cannot_be_ignored(self):
        """The bundled copy refuses I (nothing to release) and ends on A with the usage code."""
        with mock.patch.object(self.entry.data_paths, "is_bundled", return_value=True), \
                mock.patch("builtins.input", _answers("i", "a")), _quiet():
            self.assertEqual(self.entry.main([]), 2)


if __name__ == "__main__":
    unittest.main()
