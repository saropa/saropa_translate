"""Tests for the release package gate of ``scripts/publish.py``: no .vsix, no release.

The entry's full and dry runs with every command faked; the rerun after a
blocked run is judged on a throwaway git repository in a temporary folder.
Nothing here runs node, vsce, ovsx or gh, touches the network or this checkout.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), though the release flow touches no cache.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import publish_flow as flow  # noqa: E402
from test_publish_flow import _load_entry  # noqa: E402 - one loader for the entry script

# The flow functions that would leave the machine; each must stay uncalled when blocked.
PUBLIC = ("publish_marketplace", "publish_open_vsx", "commit_and_push", "tag_and_push", "github_release")


class GateTests(unittest.TestCase):
    """``release_package_problem``: only this run's passed package step, with its file, counts."""

    def setUp(self):
        """A temporary repo root, so the plan's .vsix path is never this checkout's."""
        folder = tempfile.TemporaryDirectory(prefix="publish_gate_")
        self.addCleanup(folder.cleanup)
        for patch in (mock.patch.object(flow, "REPO", Path(folder.name)),
                      mock.patch.object(flow, "manifest_version", return_value="0.2.1")):
            patch.start()
            self.addCleanup(patch.stop)
        self.plan = flow.Plan(dry_run=False, skip_open_vsx=False, version="0.2.1", name="x")

    def test_stale_file_does_not_count(self):
        """A .vsix on disk without a passed package step is not the release."""
        self.plan.vsix.write_bytes(b"old")
        self.assertIn("did not pass in this run", flow.release_package_problem(self.plan))

    def test_passed_step_with_file(self):
        """Passed step and file present: nothing blocks."""
        self.plan.packaged = True
        self.plan.vsix.write_bytes(b"new")
        self.assertEqual(flow.release_package_problem(self.plan), "")

    def test_file_gone_after_the_step(self):
        """A file removed after the step passed blocks again."""
        self.plan.packaged = True
        self.assertIn("did not write", flow.release_package_problem(self.plan))


class EntryGateTests(unittest.TestCase):
    """full and dry run through the entry script, every build and command faked."""

    def setUp(self):
        """A fresh entry module, a temporary repo root and fakes for everything that acts."""
        self.entry = _load_entry()
        folder = tempfile.TemporaryDirectory(prefix="publish_gate_")
        self.addCleanup(folder.cleanup)
        self.package_passes = False
        self.public = {name: mock.Mock(return_value=True) for name in PUBLIC}

        def preflight(_run, plan, _version):
            """Fill the plan as a clean preflight would, with Open VSX left to the workflow."""
            plan.version, plan.name, plan.publisher = "0.2.1", "x", "p"
            plan.open_vsx_by_actions = True

        def build(mode, _tests=None, _suites=None):
            """The tests pass; the package passes (and writes the .vsix) only when asked to."""
            if mode != "package":
                return True
            if self.package_passes:
                (Path(folder.name) / "x-0.2.1.vsix").write_bytes(b"new")
            return self.package_passes

        fakes = [mock.patch.object(self.entry.flow, "REPO", Path(folder.name)),
                 mock.patch.object(self.entry, "preflight", side_effect=preflight),
                 mock.patch.object(self.entry.flow, "run_build", side_effect=build),
                 mock.patch.object(self.entry.flow, "apply_version", return_value=["CHANGELOG.md"]),
                 mock.patch.object(self.entry.flow, "manifest_version", return_value="0.2.1"),
                 mock.patch.object(self.entry.flow, "release_head_problem", return_value=""),
                 mock.patch.object(self.entry.flow, "step_commands", return_value={"tag": "git tag"}),
                 mock.patch.object(self.entry.flow, "github_release_assets", return_value=None),
                 mock.patch.object(self.entry.console, "stdin_is_console", return_value=True),
                 # Retry on an upload would otherwise wait at the hidden token paste.
                 mock.patch.object(self.entry, "_token_retry"),
                 *(mock.patch.object(self.entry.flow, name, fake) for name, fake in self.public.items())]
        for patch in fakes:
            patch.start()
            self.addCleanup(patch.stop)

    def _run(self, mode, answers=()):
        """Run *mode* answering the prompts with *answers*; returns (exit code, output)."""
        out = io.StringIO()
        # One answer per expected prompt: an unexpected extra prompt raises and fails the test.
        with mock.patch("builtins.input", side_effect=list(answers)), contextlib.redirect_stdout(out):
            code = mode(None, False)
        return code, out.getvalue()

    def test_ignored_package_blocks_every_release_step(self):
        """Ignore on the package step asks nothing more and runs nothing that leaves the machine."""
        code, out = self._run(self.entry.full, ["i"])
        self.assertEqual(code, 1)
        for name, fake in self.public.items():
            self.assertFalse(fake.called, name)
        self.assertEqual(out.count("BLOCKED (no release package"), 10, out)  # step line and summary line, 5 steps
        self.assertIn("NOT RELEASED v0.2.1", out)
        self.assertIn("are BLOCKED", out)
        self.assertIn("fix the package step, then run full again", out)
        self.assertIn("the rerun keeps 0.2.1", out)
        self.assertNotIn("gh workflow run", out)
        self.assertNotIn("handled by GitHub Actions after", out)

    def test_passed_package_releases(self):
        """With the package passed the steps run as before (Open VSX stays with the workflow)."""
        self.package_passes = True
        code, out = self._run(self.entry.full)
        self.assertEqual(code, 0, out)
        for name, fake in self.public.items():
            self.assertEqual(fake.called, name != "publish_open_vsx", name)
        self.assertNotIn("BLOCKED", out)

    def test_release_commit_takes_the_string_bundle(self):
        """The generated bundle the package step may refresh is named to the commit with the version files."""
        self.package_passes = True
        bundle = self.entry.flow.REPO / self.entry.flow.l10n_bundle.BUNDLE_REL
        bundle.parent.mkdir(parents=True)
        bundle.write_text("{}", encoding="utf-8")
        code, out = self._run(self.entry.full)
        self.assertEqual(code, 0, out)
        self.assertIn(self.entry.flow.l10n_bundle.BUNDLE_REL, self.public["commit_and_push"].call_args.args[1])

    def test_retry_never_sends_a_missing_file(self):
        """The .vsix vanishing during an upload: Retry and Ignore never run an upload or commit without it."""
        self.package_passes = True

        def lose_file(plan):
            """A failed upload during which the file disappears."""
            plan.vsix.unlink()
            return False
        self.public["publish_marketplace"].side_effect = lose_file
        code, _out = self._run(self.entry.full, ["r", "i"])
        self.assertEqual(code, 1)
        self.assertEqual(self.public["publish_marketplace"].call_count, 1)
        self.assertFalse(self.public["commit_and_push"].called)

    def test_dry_run_still_lists_commands(self):
        """A dry run with an ignored package still lists the commands and says what a full run does."""
        code, out = self._run(self.entry.dry_run, ["i"])
        self.assertEqual(code, 1)
        self.assertIn("would run: git tag", out)
        self.assertIn("a full run with this failure blocks", out)


class FollowUpTests(unittest.TestCase):
    """The workflow dispatch command is offered only for a release that exists."""

    def test_dispatch_only_with_a_release(self):
        """No release: no command. A release made earlier: the command."""
        plan = flow.Plan(dry_run=False, skip_open_vsx=False, version="0.2.5", name="x", open_vsx_by_actions=True)
        with mock.patch.object(flow, "github_release_assets", return_value=None):
            self.assertNotIn("gh workflow run", flow.open_vsx_follow_up(plan))
        with mock.patch.object(flow, "github_release_assets", return_value=[]):
            self.assertIn("gh workflow run release.yml -f tag=v0.2.5", flow.open_vsx_follow_up(plan))


class RerunTests(unittest.TestCase):
    """Preflight after a blocked run left the version bump uncommitted, on a throwaway repository."""

    OPEN = "# Changelog\n\n## Unreleased\n\n- a\n\n## [0.2.0] - 2026-11-30\n\n- b\n"
    APPLIED = "# Changelog\n\n## [0.2.1] - 2026-12-01\n\n- a\n\n## [0.2.0] - 2026-11-30\n\n- b\n"

    def setUp(self):
        """A repository committed at 0.2.0, then edited to 0.2.1 as the version step leaves it."""
        folder = tempfile.TemporaryDirectory(prefix="publish_rerun_")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "extension").mkdir()
        files = (self.root / "extension" / "package.json", self.root / "extension" / "package-lock.json",
                 self.root / "CHANGELOG.md")
        for name, value in (("REPO", self.root), ("PACKAGE_JSON", files[0]), ("PACKAGE_LOCK", files[1]),
                            ("ROOT_CHANGELOG", files[2]), ("RELEASE_FILES", files)):
            patch = mock.patch.object(flow, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self._write("0.2.0", self.OPEN)
        for args in (("init", "-q"), ("add", "-A"),
                     ("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.hooksPath=none",
                      "-c", "commit.gpgsign=false", "commit", "-qm", "start")):
            subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True)
        self._write("0.2.1", self.APPLIED)
        self.plan = flow.Plan(dry_run=False, skip_open_vsx=False)

    def _write(self, version, changelog):
        """The three release files at *version*."""
        manifest = json.dumps({"name": "x", "publisher": "p", "version": version})
        flow.PACKAGE_JSON.write_text(manifest, encoding="utf-8")
        flow.PACKAGE_LOCK.write_text(manifest, encoding="utf-8")
        flow.ROOT_CHANGELOG.write_text(changelog, encoding="utf-8")

    def test_rerun_keeps_the_version_and_accepts_the_dirty_files(self):
        """The rerun resumes 0.2.1: no version or clean-tree problem, no second bump."""
        self.assertEqual(flow.check_version(self.plan), [])
        self.assertTrue(self.plan.resume)
        self.assertEqual(self.plan.version, "0.2.1")
        self.assertEqual(flow.check_clean(self.plan), [])

    def test_new_open_section_is_reported_before_a_second_bump(self):
        """A changelog line for the fix put in a new section is named as a problem."""
        flow.ROOT_CHANGELOG.write_text(self.APPLIED.replace("## [0.2.1]", "## Unreleased\n\n- fix\n\n## [0.2.1]"),
                                       encoding="utf-8")
        problems = flow.check_version(self.plan)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("0.2.1 was applied by an earlier run and is not committed", problems[0])


if __name__ == "__main__":
    unittest.main()
