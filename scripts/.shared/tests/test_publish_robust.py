"""Tests for the publish fixes that stop a normal release run from failing on what it can repair itself.

Covers ``scripts/.shared/publish_flow.py`` (the behind-origin pull, the harmless-edit rule of the
clean-tree check, the release commit that survives HEAD moving) and ``publish_log.pump`` (closed
stdin). Every git call is a fake; nothing touches the network, a repository or the registry.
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
import publish_flow as flow  # noqa: E402
import publish_log  # noqa: E402


def _done(stdout: str = "", returncode: int = 0, stderr: str = ""):
    """A finished-process fake."""
    return mock.Mock(returncode=returncode, stdout=stdout, stderr=stderr)


def _fake_git(answers: dict):
    """A git() fake answering by the longest matching argument prefix; records every call."""
    calls = []

    def git(*args, label=""):
        """Look up the answer by prefix; an unknown call succeeds with no output."""
        calls.append(args)
        for size in (4, 3, 2, 1):
            if args[:size] in answers:
                return answers[args[:size]]
        return _done()
    return git, calls


def _quiet():
    """Swallow printed output so test logs stay readable."""
    return contextlib.redirect_stdout(io.StringIO())


# What the status call prints with -z for a tree with one tracked edit.
_EDIT_A = " M scripts/a.py\0"


class BehindOriginTests(unittest.TestCase):
    """A branch behind origin is pulled when that is safe; otherwise the problem says what to do."""

    def _remote(self, extra: dict, counts=("0\t3", "0\t0")):
        """Answers for a fetch, the commit counts (before, after the pull) and the current branch."""
        queue = list(counts)
        answers = {("fetch",): _done(), ("rev-parse", "--abbrev-ref"): _done("main\n"), **extra}
        git, calls = _fake_git(answers)

        def counting(*args, label=""):
            """The commit count answers in turn: behind first, level after the pull."""
            if args[:2] == ("rev-list", "--left-right"):
                calls.append(args)
                return _done(queue.pop(0) if len(queue) > 1 else queue[0])
            return git(*args, label=label)
        return counting, calls

    def test_a_clean_tree_is_pulled_with_rebase_and_passes(self):
        """The owner's repeated failure "main is N commit(s) behind origin" repaired by the run itself."""
        plan = flow.Plan(dry_run=False, skip_open_vsx=False)
        git, calls = self._remote({("status", "--porcelain", "--untracked-files=no"): _done("")})
        with mock.patch.object(flow, "git", side_effect=git):
            self.assertEqual(flow.check_remote(plan), [])
        self.assertIn(("pull", "--rebase", flow.REMOTE, flow.RELEASE_BRANCH), calls)
        self.assertTrue(any("pulled them" in note for note in plan.notes), plan.notes)

    def test_edits_in_other_files_are_set_aside_and_kept(self):
        """Uncommitted edits in files origin did not change ride through the pull with --autostash."""
        plan = flow.Plan(dry_run=False, skip_open_vsx=False)
        git, calls = self._remote({("status", "--porcelain", "--untracked-files=no"): _done(_EDIT_A),
                                   ("diff", "--name-only"): _done("scripts/b.py\n")})
        with mock.patch.object(flow, "git", side_effect=git):
            self.assertEqual(flow.check_remote(plan), [])
        self.assertIn(("pull", "--rebase", "--autostash", flow.REMOTE, flow.RELEASE_BRANCH), calls)

    def test_an_edit_origin_also_changed_is_not_pulled_over(self):
        """A clash could conflict when the edit is put back, so nothing is pulled and the files are named."""
        plan = flow.Plan(dry_run=False, skip_open_vsx=False)
        git, calls = self._remote({("status", "--porcelain", "--untracked-files=no"): _done(_EDIT_A),
                                   ("diff", "--name-only"): _done("scripts/a.py\n")})
        with mock.patch.object(flow, "git", side_effect=git):
            problems = flow.check_remote(plan)
        self.assertEqual(len(problems), 1)
        self.assertIn("scripts/a.py", problems[0])
        self.assertIn("commit or stash", problems[0])
        self.assertFalse(any(c[0] == "pull" for c in calls), calls)

    def test_a_pull_that_stops_is_aborted_and_explained(self):
        """A conflicting rebase is undone (tree as it was) and the message says what to do."""
        plan = flow.Plan(dry_run=False, skip_open_vsx=False)
        git, calls = self._remote({("status", "--porcelain", "--untracked-files=no"): _done(""),
                                   ("pull",): _done(returncode=1, stderr="CONFLICT (content): x.py")})
        with mock.patch.object(flow, "git", side_effect=git):
            problems = flow.check_remote(plan)
        self.assertIn(("rebase", "--abort"), calls)
        self.assertIn("CONFLICT", problems[0])
        self.assertIn("left as it was", problems[0])
        self.assertIn("pull --rebase", problems[0])

    def test_another_branch_is_never_pulled(self):
        """main's commits must not land on a feature branch; the message says to switch."""
        plan = flow.Plan(dry_run=False, skip_open_vsx=False)
        git, calls = self._remote({("rev-parse", "--abbrev-ref"): _done("feature\n")})
        with mock.patch.object(flow, "git", side_effect=git):
            problems = flow.check_remote(plan)
        self.assertIn("switch main", problems[0])
        self.assertFalse(any(c[0] == "pull" for c in calls), calls)

    def test_still_behind_after_a_pull_is_a_problem(self):
        """A pull that reports success but leaves the branch behind never lets the run go on."""
        plan = flow.Plan(dry_run=False, skip_open_vsx=False)
        git, _calls = self._remote({("status", "--porcelain", "--untracked-files=no"): _done("")},
                                   counts=("0\t3", "0\t2"))
        with mock.patch.object(flow, "git", side_effect=git):
            problems = flow.check_remote(plan)
        self.assertIn("still 2 commit(s) behind", problems[0])

    def test_a_level_branch_runs_no_pull(self):
        """Nothing behind: no pull, and local commits are only noted."""
        plan = flow.Plan(dry_run=False, skip_open_vsx=False)
        git, calls = self._remote({}, counts=("2\t0",))
        with mock.patch.object(flow, "git", side_effect=git):
            self.assertEqual(flow.check_remote(plan), [])
        self.assertFalse(any(c[0] == "pull" for c in calls), calls)
        self.assertTrue(any("2 local commit(s)" in n for n in plan.notes))


class HarmlessEditTests(unittest.TestCase):
    """The clean-tree check fails only for edits that can change what is released."""

    def test_changelog_and_notes_do_not_stop_the_run_but_are_named(self):
        """CHANGELOG.md, bugs/ and plans/ edits pass; the note names them so nothing is hidden."""
        plan = flow.Plan(dry_run=False, skip_open_vsx=False)
        output = " M CHANGELOG.md\0?? bugs/note.md\0 M plans/x.md\0"
        with mock.patch.object(flow, "git", return_value=_done(output)):
            self.assertEqual(flow.check_clean(plan), [])
        self.assertEqual(plan.dirty, [])
        note = " ".join(plan.notes)
        for name in ("CHANGELOG.md", "bugs/note.md", "plans/x.md"):
            self.assertIn(name, note)

    def test_a_source_edit_still_fails_and_says_why_and_what_to_do(self):
        """A source edit stays a failure (it would be packaged unrecorded); the text says what to do."""
        plan = flow.Plan(dry_run=False, skip_open_vsx=False)
        output = " M CHANGELOG.md\0 M scripts/a.py\0"
        with mock.patch.object(flow, "git", return_value=_done(output)):
            problems = flow.check_clean(plan)
        self.assertEqual(len(problems), 1)
        self.assertIn("1 uncommitted change(s)", problems[0])
        self.assertIn("scripts/a.py", problems[0])
        self.assertIn("stash", problems[0])
        self.assertNotIn("CHANGELOG.md", problems[0])

    def test_a_rename_out_of_a_notes_folder_into_source_stays_a_failure(self):
        """Only a change whose every path is harmless is skipped; a rename into source is not."""
        plan = flow.Plan(dry_run=False, skip_open_vsx=False)
        output = "R  scripts/new.py\0bugs/old.py\0"
        with mock.patch.object(flow, "git", return_value=_done(output)):
            self.assertEqual(len(flow.check_clean(plan)), 1)


class ReleaseCommitTests(unittest.TestCase):
    """The tag and the GitHub release name the release commit even when HEAD moved on."""

    SHA = "a" * 40

    def _plan(self):
        """A plan for 0.2.4."""
        return flow.Plan(dry_run=False, skip_open_vsx=False, version="0.2.4", name="x")

    def test_found_by_subject_when_head_moved_on(self):
        """Another session committed after the release commit: HEAD is not it, the log still has it."""
        log = f"{'c' * 40}\tfeat: other\n{self.SHA}\trelease: v0.2.4\n{'d' * 40}\told\n"
        git, _calls = _fake_git({("log", "-1"): _done("feat: other\n"), ("log", "-n"): _done(log)})
        plan = self._plan()
        with mock.patch.object(flow, "git", side_effect=git):
            self.assertEqual(flow.release_commit(plan), self.SHA)
        self.assertEqual(plan.release_sha, self.SHA)

    def test_head_is_used_when_it_is_the_release_commit(self):
        """The common case reads no log."""
        git, calls = _fake_git({("log", "-1"): _done("release: v0.2.4\n"), ("rev-parse", "HEAD"): _done(self.SHA)})
        with mock.patch.object(flow, "git", side_effect=git):
            self.assertEqual(flow.release_commit(self._plan()), self.SHA)
        self.assertFalse(any(c[0] == "log" and "-n" in c for c in calls))

    def test_no_release_commit_is_empty(self):
        """Neither HEAD nor the recent log has it: empty, so the tag step is skipped with a reason."""
        git, _calls = _fake_git({("log", "-1"): _done("feat: other\n"), ("log", "-n"): _done("")})
        with mock.patch.object(flow, "git", side_effect=git):
            self.assertEqual(flow.release_commit(self._plan()), "")

    def test_tag_is_made_on_the_release_commit_not_on_head(self):
        """The v0.6.5 race: HEAD moved, the tag must still land on the release commit."""
        plan = self._plan()
        plan.release_sha = self.SHA
        git, calls = _fake_git({("rev-parse", "HEAD"): _done("e" * 40 + "\n"),
                                ("rev-parse", "-q", "--verify"): _done(""),
                                ("ls-remote",): _done(f"{self.SHA}\trefs/tags/v0.2.4^{{}}\n")})
        with _quiet(), mock.patch.object(flow, "git", side_effect=git):
            self.assertTrue(flow.tag_and_push(plan))
        tag = next(c for c in calls if c[0] == "tag")
        self.assertEqual(tag[-1], self.SHA)

    def test_head_problem_passes_for_a_pushed_release_commit_behind_head(self):
        """The release commit is on the remote and HEAD is past it: tag and release go ahead."""
        plan = self._plan()
        plan.release_sha = self.SHA
        git, _calls = _fake_git({("rev-parse", "--abbrev-ref"): _done("main\n"),
                                 ("ls-remote", "--heads"): _done(f"{'f' * 40}\trefs/heads/main\n"),
                                 ("rev-parse", self.SHA): _done(self.SHA + "\n")})
        with mock.patch.object(flow, "git", side_effect=git):
            self.assertEqual(flow.release_head_problem(plan), "")

    def test_commit_step_remembers_the_commit(self):
        """The commit step records HEAD (the release commit) before it pushes."""
        plan = self._plan()
        git, _calls = _fake_git({("status", "--porcelain", "--"): _done(" M CHANGELOG.md"),
                                 ("rev-parse", "--abbrev-ref"): _done("main\n"),
                                 ("rev-parse", "HEAD"): _done(self.SHA + "\n")})
        with _quiet(), mock.patch.object(flow, "git", side_effect=git):
            self.assertTrue(flow.commit_and_push(plan, ["CHANGELOG.md"]))
        self.assertEqual(plan.release_sha, self.SHA)


class PumpStdinTests(unittest.TestCase):
    """A child that reads the keyboard gets end of input at once instead of hanging the release."""

    def test_a_child_reading_stdin_sees_end_of_file(self):
        """The 27-minute hang: a test waiting at the console prompt. With stdin closed it returns."""
        lines: list[str] = []
        code = publish_log.pump([sys.executable, "-c", "import sys; print('read:' + repr(sys.stdin.read()))"],
                                str(Path.cwd()), dict(__import__("os").environ), lines.append)
        self.assertEqual(code, 0)
        self.assertIn("read:''", lines)


if __name__ == "__main__":
    unittest.main()
