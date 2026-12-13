"""Gate lines carry ``path:line``; critical settings notes fail the gate (findings surfacing item 5).

Why these tests: terminals and logs link ``path:line:`` only in that exact form, and the old text must stay
after the severity word so a reader that searched it still finds it. A critical settings note must stop a
publish, and a commit only when the commit stages the note's file; a high note never stops either.

The git index is a fake (hub tests cannot start git); the settings rules are stubs, so no real rule's
behavior is relied on.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

from hub.cli import catalog_check as check_cli  # noqa: E402
from hub.configcheck.runner import Rule, finding  # noqa: E402
from hub.write import baseline as bl  # noqa: E402
from hub.validate import Finding  # noqa: E402

ENGLISH = {"a": "Open {0}", "b": "Save"}
# The file a stub rule names, staged or not per test.
ENGINE = "scripts/engine.py"


def _rule(rule_id: str, severity: str, evidence: str) -> Rule:
    """A stub settings rule that reports one note at *evidence*."""
    holder: dict = {}

    def check(_root):
        """The stub's one finding."""
        return [finding(holder["rule"], evidence, f"{rule_id} seen")]

    holder["rule"] = Rule(rule_id=rule_id, severity=severity, summary="stub", applies=lambda _r: True, check=check)
    return holder["rule"]


class FakeIndex:
    """Staged paths and their bytes; an unstaged file reads from the working tree."""

    def __init__(self, root: Path, staged: dict[str, bytes]) -> None:
        """*staged* maps project-relative paths to staged bytes."""
        self.root = Path(root)
        self.files = staged

    def staged(self) -> set[str]:
        """The staged paths."""
        return set(self.files)

    def read(self, rel: str) -> bytes | None:
        """Staged bytes, else the working tree's."""
        if rel in self.files:
            return self.files[rel]
        path = self.root / rel
        return path.read_bytes() if path.is_file() else None


class ItemLineTests(unittest.TestCase):
    """Each item kind prints ``path:line: error:`` and keeps its old text after it."""

    def test_each_kind(self):
        """Finding, orphan and repeated key with a line; a missing key without one."""
        found = Finding(check_id="parity.count", severity="hard", detail="{0} dropped")
        item = bl.Item("l10n/de.json", "a", "de", "Öffnen", found, at_line=3)
        self.assertEqual(item.line(), "l10n/de.json:3: error: l10n/de.json:3 a [de] parity.count: {0} dropped")
        self.assertEqual(bl.Orphan("l10n/de.json", "x", "de", at_line=9).line(),
                         "l10n/de.json:9: error: l10n/de.json x [de] orphan")
        self.assertEqual(bl.Duplicate("k", ("a.ts", "b.ts"), True, at_line=5).line(),
                         "b.ts:5: error: b.ts k repeated: defined in a.ts, b.ts with the same text")
        self.assertEqual(bl.Missing("l10n/de.json", "b", "de").line(), "l10n/de.json: error: l10n/de.json b [de] missing")

    def test_unknown_line(self):
        """A null line prints ``path: error:`` (nothing invented)."""
        found = Finding(check_id="parity.count", severity="hard", detail="d")
        self.assertTrue(bl.Item("f.json", "a", "de", "v", found).line().startswith("f.json: error: f.json a [de]"))
        self.assertTrue(bl.Orphan("f.json", "x", "de").line().startswith("f.json: error: "))


class SettingsGateTests(unittest.TestCase):
    """Critical settings notes in the gate, text and JSON."""

    def setUp(self):
        """A clean project (no catalog finding) and the engine file a stub rule names."""
        self._tmp = tempfile.TemporaryDirectory()
        self.project = wp.make_project(Path(self._tmp.name), ENGLISH, {"de": {"a": "{0} öffnen", "b": "Speichern"}})
        self.root = self.project.root
        (self.root / "scripts").mkdir(exist_ok=True)
        (self.root / ENGINE).write_text("a\nURL = 'http://x'\n", encoding="utf-8")

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def run_check(self, rules, *args, git=None) -> tuple[int, str]:
        """Run the gate with *rules* as the whole registry; returns (exit code, stdout and stderr)."""
        hub = Path(self._tmp.name) / "hub"
        with mock.patch("hub.configcheck.runner.all_rules", return_value=rules), \
                mock.patch.object(check_cli, "GIT_FACTORY", lambda root: git):
            code, out, err = wp.run_cli(check_cli, ["--settings-dir", str(hub), str(self.root), *args])
        return code, out + err

    def test_publish_check_fails_on_a_critical_note(self):
        """Without --staged every critical note fails: exit 1, a linked line, the count line."""
        code, out = self.run_check([_rule("t.crit", "critical", f"{ENGINE}:2")])
        self.assertEqual(code, check_cli.EXIT_FINDINGS, out)
        self.assertIn(f"{ENGINE}:2: error: {ENGINE}:2 t.crit: t.crit seen", out)
        self.assertIn("1 critical project settings notes", out)

    def test_json_lists_the_note(self):
        """JSON: the settings list, its count, ok false."""
        code, out = self.run_check([_rule("t.crit", "critical", f"{ENGINE}:2")], "--format", "json")
        doc = json.loads(out)
        self.assertEqual(code, check_cli.EXIT_FINDINGS)
        self.assertFalse(doc["ok"])
        self.assertEqual(doc["counts"]["settings"], 1)
        self.assertEqual(doc["settings"], [{"rule_id": "t.crit", "severity": "critical", "detail": "t.crit seen",
                                            "file": ENGINE, "line": 2}])

    def test_staged_only_when_its_file_is_staged(self):
        """--staged: the note fails only when the commit stages its file, even with no catalog staged."""
        rules = [_rule("t.crit", "critical", f"{ENGINE}:2")]
        code, out = self.run_check(rules, "--staged", git=FakeIndex(self.root, {"README.md": b"x"}))
        self.assertEqual(code, check_cli.EXIT_OK, out)
        code, out = self.run_check(rules, "--staged", git=FakeIndex(self.root, {ENGINE: b"x"}))
        self.assertEqual(code, check_cli.EXIT_FINDINGS, out)
        self.assertIn(f"{ENGINE}:2: error:", out)

    def test_bare_path_note(self):
        """A note on a whole file prints ``path: error:``."""
        code, out = self.run_check([_rule("t.crit", "critical", ENGINE)])
        self.assertEqual(code, check_cli.EXIT_FINDINGS)
        self.assertIn(f"{ENGINE}: error: {ENGINE} t.crit", out)

    def test_high_note_never_fails(self):
        """Only critical rules run in the gate; a high note neither prints nor fails."""
        code, out = self.run_check([_rule("t.high", "high", f"{ENGINE}:2")])
        self.assertEqual(code, check_cli.EXIT_OK, out)
        self.assertNotIn("t.high", out)

    def test_crashing_critical_rule_cannot_judge(self):
        """A critical rule that raises leaves the verdict unknown: exit 2, never a pass."""
        def crash(_root):
            """A broken rule."""
            raise ValueError("bad rule")
        rule = Rule(rule_id="t.crash", severity="critical", summary="stub", applies=lambda _r: True, check=crash)
        code, out = self.run_check([rule])
        self.assertEqual(code, check_cli.EXIT_ERROR, out)
        self.assertIn("t.crash", out)

    def test_hub_repository_is_skipped(self):
        """The tool's own repository: no settings notes, as the project check skips it."""
        with mock.patch("hub.health.check.is_hub_repo", return_value=True):
            code, out = self.run_check([_rule("t.crit", "critical", f"{ENGINE}:2")])
        self.assertEqual(code, check_cli.EXIT_OK, out)


if __name__ == "__main__":
    unittest.main()
