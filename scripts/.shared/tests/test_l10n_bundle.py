"""Tests for the string bundle refresh before the extension tests (``l10n_bundle``).

The real generator runs on a small copy of the extension in a temporary folder; the package
and publish runs around it are faked. Nothing touches this checkout, the network or git.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), though nothing here touches a cache.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401

import contextlib  # noqa: E402
import io  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "commands"))
import cmd_package  # noqa: E402
import cmd_test  # noqa: E402
import l10n_bundle  # noqa: E402
import publish_flow as flow  # noqa: E402

REPO = Path(__file__).resolve().parents[3]
NODE = shutil.which("node")
MODULES = REPO / "extension" / "node_modules"


@unittest.skipUnless(NODE and (MODULES / "typescript").is_dir(), "needs node and extension/node_modules")
class RefreshTests(unittest.TestCase):
    """The real generator on a temporary extension folder."""

    def setUp(self):
        """One source file with one text, the real generator, typescript taken from the checkout."""
        folder = tempfile.TemporaryDirectory(prefix="l10n_bundle_")
        self.addCleanup(folder.cleanup)
        self.extension = Path(folder.name)
        for name in ("src", "tools", "l10n"):
            (self.extension / name).mkdir()
        shutil.copyfile(REPO / "extension" / l10n_bundle.GENERATOR_REL, self.extension / l10n_bundle.GENERATOR_REL)
        (self.extension / "src" / "a.ts").write_text('t("Hello");\n', encoding="utf-8")
        self.bundle = self.extension / "l10n" / "bundle.l10n.json"
        self.env = {**os.environ, "NODE_PATH": str(MODULES)}

    def refresh(self):
        """One refresh of the temporary extension."""
        return l10n_bundle.refresh(self.extension, NODE, self.env)

    def test_stale_then_current(self):
        """A stale bundle is rewritten and said so; the second run changes nothing."""
        self.bundle.write_text("{}\n", encoding="utf-8")
        line, problem = self.refresh()
        self.assertEqual(problem, "")
        self.assertIn("has been refreshed", line)
        written = self.bundle.read_bytes()
        self.assertIn(b'"Hello": "Hello"', written)
        line, problem = self.refresh()
        self.assertEqual(problem, "")
        self.assertIn("already current", line)
        self.assertEqual(self.bundle.read_bytes(), written)

    def test_generator_failure(self):
        """A generator that cannot run reports what failed, why and the fix, and writes nothing."""
        shutil.rmtree(self.extension / "src")
        line, problem = self.refresh()
        self.assertEqual(line, "")
        for part in ("could not regenerate", "Why:", "ENOENT", "Fix:"):
            self.assertIn(part, problem)
        self.assertFalse(self.bundle.exists())


class PackageStepTests(unittest.TestCase):
    """``cmd_package.main``: the refresh comes before the tests and a failure stops it."""

    def run_main(self, refreshed):
        """main() with every path in a temporary folder and the tests faked as failing."""
        folder = tempfile.TemporaryDirectory(prefix="l10n_package_")
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "extension").mkdir()
        (root / "extension" / "package.json").write_text('{"version": "1.0.0"}', encoding="utf-8")
        (root / "vsce").write_text("", encoding="utf-8")
        calls = []
        # The order of the two calls is what is tested, so both record into one list.
        refresh = mock.Mock(side_effect=lambda *_a: calls.append("refresh") or refreshed)
        tests = mock.Mock(side_effect=lambda *_a: calls.append("tests") or 1)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(cmd_package, "REPO", root), \
                mock.patch.object(cmd_package, "EXTENSION", root / "extension"), \
                mock.patch.object(cmd_package, "TOOL", root / "extension" / "tool"), \
                mock.patch.object(cmd_package, "VSCE", root / "vsce"), \
                mock.patch.object(cmd_package.shutil, "which", return_value="x"), \
                mock.patch.object(cmd_package.l10n_bundle, "refresh", refresh), \
                mock.patch.object(cmd_package, "_npm_test", tests), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cmd_package.main()
        return code, calls, out.getvalue() + err.getvalue()

    def test_refreshed_and_continues(self):
        """After a refresh the tests run."""
        _code, calls, text = self.run_main(("bundle refreshed", ""))
        self.assertEqual(calls, ["refresh", "tests"])
        self.assertIn("package: bundle refreshed", text)

    def test_failure_stops(self):
        """A failed refresh ends the step before any test."""
        code, calls, text = self.run_main(("", "could not regenerate"))
        self.assertEqual(code, 1)
        self.assertEqual(calls, ["refresh"])
        self.assertIn("could not regenerate", text)


class TestStepTests(unittest.TestCase):
    """``cmd_test.main`` (``build.py test``, publish's "Tests only"): refresh first, then the tests."""

    def run_main(self, names, refreshed):
        """main() on a temporary extension folder with the suites themselves faked."""
        folder = tempfile.TemporaryDirectory(prefix="l10n_test_step_")
        self.addCleanup(folder.cleanup)
        extension = Path(folder.name)
        (extension / "node_modules").mkdir()
        calls = []
        # Both fakes record into one list: the order is what is tested.
        refresh = mock.Mock(side_effect=lambda *_a: calls.append("refresh") or refreshed)
        suites = mock.Mock(side_effect=lambda *_a, **_k: calls.append("tests") or 0)
        out = io.StringIO()
        with mock.patch.dict(cmd_test.SUITES, {"extension": extension}), \
                mock.patch.object(cmd_test.shutil, "which", return_value="node"), \
                mock.patch.object(cmd_test.l10n_bundle, "refresh", refresh), \
                mock.patch.object(cmd_test, "_run_suites", suites), \
                mock.patch.object(cmd_test.test_select, "for_repo"), \
                mock.patch.object(cmd_test.publish_log, "quiet", return_value=False), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = cmd_test.main(names)
        return code, calls, out.getvalue()

    def test_refreshes_once_before_testing(self):
        """Every suite ("Tests only") or the extension alone: one refresh, then the tests."""
        for names in ([], ["extension"]):
            code, calls, text = self.run_main(names, ("bundle refreshed", ""))
            self.assertEqual((code, calls), (0, ["refresh", "tests"]), names)
            self.assertIn("test: bundle refreshed", text)

    def test_failure_stops_before_any_test(self):
        """A failed refresh runs no suite and says why."""
        code, calls, text = self.run_main([], ("", "could not regenerate"))
        self.assertEqual((code, calls), (1, ["refresh"]))
        self.assertIn("test: could not regenerate", text)

    def test_no_refresh_without_the_extension_suite(self):
        """Publish's checks step leaves the extension out, so only its package step refreshes."""
        _code, calls, _text = self.run_main(["hub"], ("x", ""))
        self.assertEqual(calls, ["tests"])


class ReleaseFileTests(unittest.TestCase):
    """Publish commits the bundle and does not stop on it."""

    def test_bundle_is_a_release_file(self):
        """It is among the files the release commit names, in the printed command too."""
        self.assertIn(flow.REPO / l10n_bundle.BUNDLE_REL, flow.RELEASE_FILES)
        plan = flow.Plan(dry_run=True, skip_open_vsx=True, version="1.0.0", name="x")
        self.assertIn(l10n_bundle.BUNDLE_REL, flow.step_commands(plan)["commit and push"])

    def test_left_over_refresh_does_not_stop_the_next_run(self):
        """A bundle changed by a dry run passes the working tree check; a changed source does not."""
        self.assertTrue(flow.harmless_dirty_path(l10n_bundle.BUNDLE_REL))
        self.assertFalse(flow.harmless_dirty_path("extension/src/extension.ts"))


if __name__ == "__main__":
    unittest.main()
