"""Contract C8 types and runner (WS06 task 1), plus the read-only file helpers.

Why these tests: WS07 wires run() as "doctor --config" and joins its output
to the audit JSON, so the contract must hold: findings carry the project and
audit reference, come out in a stable order, a missing root is an error (not
a clean result), rule ids are unique, and the rules never open .env or
credential files or write into the project.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import os  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub.configcheck import files, runner  # noqa: E402
from hub.configcheck.runner import ConfigFinding, Rule, all_rules, finding, run  # noqa: E402

FIXTURES = _hub_env.fixture_dir("configcheck")
PROJECT = FIXTURES / "runner" / "project"


def _rule(rule_id, severity="low", applies=True, evidence=("a.txt:1",)):
    """A stub rule that reports one finding per *evidence* item."""
    holder = {}

    def check(_root):
        """Findings for the stub rule."""
        return [finding(holder["rule"], item, "stub") for item in evidence]

    holder["rule"] = Rule(rule_id=rule_id, severity=severity, summary="stub", applies=lambda _r: applies,
                          check=check, audit_refs={"proj": f"proj {rule_id}"})
    return holder["rule"]


class RunnerContractTests(unittest.TestCase):
    """run() and the registry."""

    def test_project_and_audit_ref_filled(self):
        """run() sets the project name and looks up the audit reference by it."""
        found = run(PROJECT, "saropa_lints")
        self.assertEqual([(f.rule_id, f.evidence) for f in found],
                         [("engine.ollama_url_hardcoded", "scripts/engine.py:2")])
        self.assertEqual(found[0].project, "saropa_lints")
        self.assertEqual(found[0].audit_ref, "saropa_lints #14")
        self.assertIsInstance(found[0], ConfigFinding)

    def test_sorted_by_severity(self):
        """Critical first, then high, medium, low; ties by rule id then evidence."""
        rules = [_rule("z.low"), _rule("a.medium", "medium", evidence=("b:2", "a:1")), _rule("m.crit", "critical")]
        found = run(PROJECT, "proj", rules=rules)
        self.assertEqual([(f.rule_id, f.evidence) for f in found],
                         [("m.crit", "a.txt:1"), ("a.medium", "a:1"), ("a.medium", "b:2"), ("z.low", "a.txt:1")])
        self.assertEqual(found[0].audit_ref, "proj m.crit")

    def test_applies_false_skips(self):
        """A rule whose applies() is False contributes nothing."""
        self.assertEqual(run(PROJECT, "proj", rules=[_rule("x.skip", applies=False)]), [])

    def test_missing_root_raises(self):
        """A path that is not a folder raises instead of reading as clean."""
        with self.assertRaises(FileNotFoundError):
            run(PROJECT / "absent", "proj")

    def test_registry_ids_unique_and_valid(self):
        """Every registered rule has a unique dotted id and a known severity."""
        rules = all_rules()
        ids = [r.rule_id for r in rules]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreaterEqual(len(ids), 18)
        for rule in rules:
            self.assertIn(".", rule.rule_id)
            self.assertIn(rule.severity, runner.SEVERITIES)

    def test_duplicate_id_rejected(self):
        """Two rules sharing an id fail the registry build."""
        fake = mock.Mock(RULES=[_rule("dup.id"), _rule("dup.id")])
        with (mock.patch.object(runner, "RULE_MODULES", ("fake",)),
              mock.patch.object(runner.importlib, "import_module", return_value=fake),
              self.assertRaises(ValueError)):
            all_rules()


def _crashing(rule_id, where="check"):
    """A stub rule whose check (or applies predicate) raises, as a rule with a bug would."""
    def boom(_root):
        """The bug."""
        raise RuntimeError("rule bug")

    return Rule(rule_id=rule_id, severity="low", summary="stub",
                applies=boom if where == "applies" else (lambda _r: True),
                check=boom if where == "check" else (lambda _r: []))


class CrashIsolationTests(unittest.TestCase):
    """With a failures list, one raising rule is recorded and hides no other rule's findings."""

    def test_crash_in_check_is_recorded_and_others_run(self):
        """The crash is listed by rule id; the rule after it still reports."""
        failures = []
        found = run(PROJECT, "proj", rules=[_crashing("a.crash"), _rule("b.ok")], failures=failures)
        self.assertEqual([f.rule_id for f in found], ["b.ok"])
        self.assertEqual(failures, [("a.crash", "RuntimeError: rule bug")])

    def test_crash_in_applies_is_recorded_and_left_out_of_checked(self):
        """A predicate that raises leaves the rule out of the rules that ran."""
        failures = []
        rules = [_crashing("a.crash", "applies"), _rule("b.ok")]
        self.assertEqual(runner.checked_rules(PROJECT, rules, failures=failures), ["b.ok"])
        self.assertEqual(failures, [("a.crash", "RuntimeError: rule bug")])

    def test_without_failures_a_crash_still_raises(self):
        """Callers that do not collect failures keep the old behavior."""
        with self.assertRaises(RuntimeError):
            run(PROJECT, "proj", rules=[_crashing("a.crash")])


class ReadOnlyTests(unittest.TestCase):
    """The rulings: no credential or .env file opened, nothing written."""

    def setUp(self):
        """A temporary copy of the runner project plus protected files that would match rules."""
        tmp = tempfile.TemporaryDirectory(prefix="ws06_runner_")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "project"
        shutil.copytree(PROJECT, self.root)
        for name in (".env", ".env.local", "credentials.json", "key.properties"):
            (self.root / name).write_text('URL = "http://localhost:11434"\n', encoding="utf-8")

    def test_protected_files_never_opened(self):
        """No rule reads .env or credential files, even though they contain a rule's pattern."""
        opened = []
        real = Path.read_bytes

        def spy(path):
            """Record each file read, then read it."""
            opened.append(path.name)
            return real(path)

        with mock.patch.object(Path, "read_bytes", spy):
            found = run(self.root, "proj")
        self.assertTrue(opened)
        for name in (".env", ".env.local", "credentials.json", "key.properties"):
            self.assertNotIn(name, opened)
        self.assertFalse(any(f.evidence.startswith((".env", "credentials", "key.")) for f in found))

    def test_nothing_written(self):
        """The tree's files, sizes and modification times are unchanged after a full run."""
        def snapshot():
            """(path, size, mtime) for every file under the root."""
            return sorted((str(p), p.stat().st_size, p.stat().st_mtime_ns) for p in self.root.rglob("*"))

        before = snapshot()
        run(self.root, "proj")
        self.assertEqual(snapshot(), before)

    def test_symlink_not_followed(self):
        """A link out of the project is not walked."""
        outside = tempfile.TemporaryDirectory(prefix="ws06_outside_")
        self.addCleanup(outside.cleanup)
        Path(outside.name, "leak.py").write_text('U = "localhost:11434"\n', encoding="utf-8")
        try:
            os.symlink(outside.name, self.root / "linked", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not available")
        self.assertNotIn("linked", {p.relative_to(self.root).parts[0] for p in files.walk(self.root)})


class FileHelperTests(unittest.TestCase):
    """Ignore-file matching and git config parsing used by the packaging and hook rules."""

    def test_ignore_patterns(self):
        """Folder, glob, anchored and negated patterns, last match wins."""
        self.assertTrue(files.is_ignored(["out-test/**"], "out-test/a/b.js"))
        self.assertTrue(files.is_ignored([".pytest_cache"], "scripts/.pytest_cache/x"))
        self.assertTrue(files.is_ignored(["**/__pycache__/**"], "a/b/__pycache__/m.pyc"))
        self.assertTrue(files.is_ignored(["/l10n/"], "l10n/probe.txt"))
        self.assertFalse(files.is_ignored(["/l10n/"], "lib/l10n/probe.txt"))
        self.assertFalse(files.is_ignored(["out/**"], "out-test/a.js"))
        self.assertFalse(files.is_ignored(["scripts/**", "!scripts/library/**"], "scripts/library/a.py"))

    def test_middle_double_star_matches_zero_folders(self):
        """"l10n/**/*.tmp" covers l10n/a.tmp (saropa-log-capture's correct pattern) and deeper files."""
        self.assertTrue(files.is_ignored(["l10n/**/*.tmp"], "l10n/bundle.l10n.de.tmp"))
        self.assertTrue(files.is_ignored(["l10n/**/*.tmp"], "l10n/sub/bundle.l10n.de.tmp"))
        # The real miss still shows: another folder or another suffix is not covered.
        self.assertFalse(files.is_ignored(["l10n/**/*.tmp"], "src/bundle.l10n.de.tmp"))
        self.assertFalse(files.is_ignored(["l10n/**/*.tmp"], "l10n/bundle.l10n.de.json"))

    def test_git_config_value(self):
        """Case-insensitive section and key, quotes stripped, last value wins, subsections ignored."""
        text = '[Core]\n\tHooksPath = one\n[remote "origin"]\n\thooksPath = x\n[core]\n\thookspath = ".githooks"\n'
        self.assertEqual(files.git_config_value(text, "core", "hooksPath"), ".githooks")
        self.assertIsNone(files.git_config_value("[core]\n\tbare = false\n", "core", "hooksPath"))

    def test_read_text_crlf_and_bom(self):
        """A BOM is dropped and CRLF lines split like LF (Windows scripts)."""
        tmp = tempfile.TemporaryDirectory(prefix="ws06_text_")
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name, "a.ps1")
        path.write_bytes(b"\xef\xbb\xbfline1\r\nline2\r\n")
        self.assertEqual(files.lines(path), ["line1", "line2"])


class CommentStripTests(unittest.TestCase):
    """Language-aware comment and docstring blanking used by every code-pattern rule."""

    def test_python_trailing_comment_and_docstring_blanked(self):
        """A trailing comment and a docstring are blanked; code and ordinary strings stay, lines keep numbers."""
        text = ('"""Run: ollama pull bge-m3"""\n'
                'x = run(cmd)  # nested adds (`$(git add -A)`)\n'
                'y = ["git", "add", "-A"]\n')
        out = files.strip_comments(text, ".py").split("\n")
        self.assertEqual(len(out), 4)
        self.assertNotIn("ollama", out[0])
        self.assertEqual(out[1].rstrip(), "x = run(cmd)")
        self.assertIn('"-A"', out[2])

    def test_python_string_starting_line_is_not_a_comment(self):
        """A continuation line that starts with a quote is code (the old prefix test took it for VB)."""
        text = 'cmd = [\n    "git", "add", "-A",\n]\n'
        self.assertIn('"-A"', files.strip_comments(text, ".py"))

    def test_c_family_block_and_line_comments(self):
        """/* */ and // are blanked in TS; a // inside a string (a URL) is kept."""
        text = '/* git add -A\n * more */\nconst u = "http://x"; // git add -A\n'
        out = files.strip_comments(text, ".ts")
        self.assertNotIn("git add", out)
        self.assertIn('"http://x"', out)
        self.assertEqual(out.count("\n"), text.count("\n"))

    def test_shell_comment_needs_word_start(self):
        """'#' starts a comment at a word start only; "$#" stays code."""
        out = files.strip_comments('echo $# # git add -A\ngit add -A\n', ".sh")
        self.assertIn("echo $#", out)
        self.assertEqual(out.split("\n")[1], "git add -A")
        self.assertEqual(out.split("\n")[0].count("git"), 0)

    def test_blank_strings_view(self):
        """blank_strings keeps the quotes and blanks what is inside them."""
        out = files.strip_comments('print("git add -A")\n', ".py", blank_strings=True)
        self.assertNotIn("git", out)
        self.assertIn('print("', out)

    def test_generated_files_recognized(self):
        """Designer, minified and marker-headed files are generated; hand-written code is not."""
        self.assertTrue(files.is_generated("Language.designer.cs", "namespace X {}"))
        self.assertTrue(files.is_generated("jquery-1.9.1.min.js", "x"))
        self.assertTrue(files.is_generated("bundle.js", "a" * 2000))
        self.assertTrue(files.is_generated("Gen.cs", "// <auto-generated>\nclass A {}"))
        self.assertFalse(files.is_generated("verify_locales.py", "import glob\nglob.glob('l10n/*.json')\n"))


class SplitEvidenceTests(unittest.TestCase):
    """split_evidence: the one parser of ``path:line`` evidence (findings surfacing item 4).

    Why: Overview, the Problems panel and the commit check open a settings note at its file and
    line from these two fields, so the split must keep paths whole and never invent a line.
    """

    def test_path_and_line(self):
        """``a/b.py:12`` gives the file and line 12."""
        self.assertEqual(runner.split_evidence("a/b.py:12"), ("a/b.py", 12))

    def test_bare_path(self):
        """A bare path gives a null line."""
        self.assertEqual(runner.split_evidence("pubspec.yaml"), ("pubspec.yaml", None))

    def test_colon_in_folder_name(self):
        """A colon inside a folder name stays part of the path."""
        self.assertEqual(runner.split_evidence("we:ird/x.py:3"), ("we:ird/x.py", 3))
        self.assertEqual(runner.split_evidence("we:ird/x.py"), ("we:ird/x.py", None))

    def test_empty_and_zero(self):
        """No evidence opens nothing; line 0 is not a line, so the text stays the path."""
        self.assertEqual(runner.split_evidence(""), (None, None))
        self.assertEqual(runner.split_evidence(None), (None, None))
        self.assertEqual(runner.split_evidence("a.py:0"), ("a.py:0", None))


if __name__ == "__main__":
    unittest.main()
