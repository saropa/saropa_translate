"""Suspicious short label warnings: their own group, dismissable, and counted the same everywhere.

Why these tests: one project showed thousands of these warnings with no way
to dismiss them. They prove that: the rows form their own kind with a check
id; dismissing one or all removes them from the rows, the groups and the
language and total counts together; a changed translation warns again; the
undo brings them back; the known-problems list covers them; and a protected
(read-only) project gets its dismissals in the tool's data folder with
nothing written into it.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import cli  # noqa: E402

# Short English labels; the German of "ok" and "go" adds punctuation, so both are warned about.
ENGLISH = {"@@locale": "en", "ok": "OK", "go": "Go", "bye": "Goodbye"}
GERMAN = {"@@locale": "de", "ok": "Gut.", "go": "Los!",
          "bye": "Tschüss"}
DART = """String a(dynamic l10n) => l10n.ok + l10n.go + l10n.bye;
"""
FILE = "lib/l10n/app_de.arb"


def write_json(path: Path, data: dict) -> None:
    """One catalog file, UTF-8."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


class LabelDismissTests(unittest.TestCase):
    """A throwaway Flutter project and a throwaway tool data folder."""

    def setUp(self):
        """Write the project."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_label_test_")
        base = Path(self._tmp.name)
        self.hub = base / "hub"
        self.project = base / "my_app"
        (self.project / "pubspec.yaml").parent.mkdir(parents=True)
        (self.project / "pubspec.yaml").write_text("name: my_app\nflutter:\n  generate: true\n", encoding="utf-8")
        (self.project / "l10n.yaml").write_text(
            "arb-dir: lib/l10n\ntemplate-arb-file: app_en.arb\n", encoding="utf-8")
        write_json(self.project / "lib/l10n/app_en.arb", ENGLISH)
        write_json(self.project / FILE, GERMAN)
        (self.project / "lib/main.dart").write_text(DART, encoding="utf-8")
        # What the write commands are given: the folder until approve() swaps in the registered name.
        self.arg = str(self.project)

    def approve(self) -> None:
        """Approve the project the check registered and name it from now on (hub.write.approval)."""
        from hub.settings import register  # noqa: PLC0415

        register.set_approval(self.hub, "my_app", True)
        self.arg = "my_app"

    def tearDown(self):
        """Remove the temp folders."""
        self._tmp.cleanup()

    def run_cli(self, *argv: str) -> dict:
        """Run one command in English and read its JSON document."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), *argv])
        self.assertEqual(code, 0, out.getvalue() + err.getvalue())
        return json.loads(out.getvalue())

    def check(self) -> dict:
        """The project check document."""
        return self.run_cli("health", str(self.project), "--json", "--incremental")

    def labels(self, doc: dict) -> list[dict]:
        """The short-label rows."""
        return [r for r in doc["problems"] if r["kind"] == "short_label"]

    def dismiss(self, action: str, *keys: str) -> dict:
        """``findings accept|unaccept`` for the named keys, or every warning with none named."""
        if keys:
            select = Path(self._tmp.name) / "select.json"
            write_json(select, [{"resource": FILE, "key": k, "locale": "de"} for k in keys])
            which = ["--select", str(select)]
        else:
            which = ["--all"]
        return self.run_cli("findings", action, self.arg, *which, "--reason", "fine", "--format", "json")

    def counts(self, doc: dict) -> tuple[int, int, int]:
        """(totals.warnings, the German row's warnings, the short-label group count): they must agree."""
        group = sum(g["count"] for g in doc["groups"] if g["kind"] == "short_label")
        return doc["totals"]["warnings"], doc["languages"][0]["warnings"], group

    def test_group_single_all_undo_and_changed_text(self):
        """One group; dismiss one, then all; undo; a changed translation warns again."""
        first = self.check()
        self.assertEqual({r["key"] for r in self.labels(first)}, {"ok", "go"})
        self.assertEqual(self.labels(first)[0]["checks"], ["label.suspicious"])
        self.assertEqual(self.counts(first), (2, 2, 2))
        # The records are the project's own file, so only an approved project named by name takes them.
        self.approve()
        one = self.dismiss("accept", "ok")
        self.assertEqual((one["count"], one["stored"]), (1, "project"))
        self.assertTrue((self.project / ".saropa/translate/protected.jsonl").is_file())
        self.assertEqual(self.counts(self.check()), (1, 1, 1))
        # All: only what is still warned is recorded again.
        self.assertEqual(self.dismiss("accept")["count"], 1)
        done = self.check()
        self.assertEqual(self.counts(done), (0, 0, 0))
        self.assertEqual(self.labels(done), [])
        self.assertEqual(self.dismiss("unaccept", "go")["count"], 1)
        self.assertEqual([r["key"] for r in self.labels(self.check())], ["go"])
        self.dismiss("accept")
        write_json(self.project / FILE, dict(GERMAN, ok="Okay!"))
        self.assertEqual([r["key"] for r in self.labels(self.check())], ["ok"])

    def test_outdated_warnings_are_dismissed_the_same_way(self):
        """``findings accept --check text.outdated`` hides an outdated row for that exact translation (A10)."""
        self.check()
        write_json(self.project / "lib/l10n/app_en.arb", dict(ENGLISH, bye="Goodbye for now"))
        rows = [r for r in self.check()["problems"] if r["kind"] == "outdated"]
        self.assertEqual([(r["key"], r["checks"]) for r in rows], [("bye", ["text.outdated"])])
        self.approve()
        done = self.run_cli("findings", "accept", self.arg, "--all", "--check", "text.outdated", "--reason", "fine",
                            "--format", "json")
        self.assertEqual((done["count"], done["check"]), (1, "text.outdated"))
        self.assertEqual([r for r in self.check()["problems"] if r["kind"] == "outdated"], [])
        # The short labels were not touched by that dismissal.
        self.assertEqual({r["key"] for r in self.labels(self.check())}, {"ok", "go"})

    def test_known_problems_list_covers_them(self):
        """The first known list takes them, and a shrink keeps them."""
        self.check()
        self.approve()
        # The first list is backed up for Undo: into the temp folder, never the real LOCALAPPDATA.
        self.run_cli("catalog_check", self.arg, "--init-baseline", "--format", "json",
                     "--backup-root", str(Path(self._tmp.name) / "backups"))
        self.assertEqual([r["known"] for r in self.labels(self.check())], [True, True])
        # A shrink keeps entries still warned about and never fails the gate on them.
        shrunk = self.run_cli("catalog_check", self.arg, "--shrink-baseline", "--format", "json")
        self.assertEqual((shrunk["action"]["count"], shrunk["ok"]), (0, True))
        self.assertEqual([r["known"] for r in self.labels(self.check())], [True, True])

    def test_protected_project_is_never_written(self):
        """A read-only project keeps its dismissals in the tool's data folder."""
        import target_paths  # noqa: PLC0415 - the gate module whose variable marks extra read-only roots

        before = sorted(p.relative_to(self.project).as_posix() for p in self.project.rglob("*"))
        with mock.patch.dict(os.environ, {target_paths.PROTECTED_ENV: str(self.project)}):
            self.check()
            self.assertEqual(self.dismiss("accept")["stored"], "tool")
            self.assertEqual(self.counts(self.check()), (0, 0, 0))
        after = sorted(p.relative_to(self.project).as_posix() for p in self.project.rglob("*"))
        self.assertEqual(after, before)

    def test_unapproved_or_path_named_project_is_never_written(self):
        """Fix: the records went into any registered project; unapproved or named by folder, nothing is written."""
        self.check()
        before = sorted(p.relative_to(self.project).as_posix() for p in self.project.rglob("*"))
        for project in ("my_app", str(self.project)):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "findings", "accept",
                                 project, "--all", "--reason", "fine", "--format", "json"])
            self.assertEqual(code, 2, out.getvalue() + err.getvalue())
            self.assertIn("Nothing written", err.getvalue())
        # Approved, but named by folder: still refused (a path carries no approval).
        self.approve()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "findings", "accept",
                             str(self.project), "--all", "--reason", "fine", "--format", "json"])
        self.assertEqual(code, 2)
        after = sorted(p.relative_to(self.project).as_posix() for p in self.project.rglob("*"))
        self.assertEqual(after, before)


if __name__ == "__main__":
    unittest.main()
