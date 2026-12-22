"""The one-click fix of the ``arb.crlf_line_endings`` finding (``hub.issues.setting_fixes``).

Why these tests: the fix rewrites translation catalogs in a consumer project, so they prove it changes the
line endings and nothing else (BOM and lone CR kept), covers every file the finding counts, writes through a
backup that Undo restores, reuses the ARB renderer's own normalization, and says count and next step.

Synthetic data only; the project, the tool data folder and the backups are temp folders.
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
import re  # noqa: E402
import tempfile  # noqa: E402
from argparse import Namespace  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import cli  # noqa: E402
from hub.adapters import arb  # noqa: E402
from hub.cli import issues as cli_issues  # noqa: E402
from hub.configcheck import files, rules_catalogs  # noqa: E402
from hub.issues import setting_fixes, sync, ts_fix_list  # noqa: E402
from hub.l10n import t  # noqa: E402
from hub.settings import register  # noqa: E402
from hub.write import file_undo  # noqa: E402

# The repository root (this file is scripts/.shared/hub/tests/...), for the screens' source files.
_REPO = Path(__file__).resolve().parents[4]

# A CRLF catalog with a byte order mark, one without, and one already on LF.
_BOM_CRLF = b'\xef\xbb\xbf{\r\n  "@@locale": "de",\r\n  "hi": "Hallo"\r\n}\r\n'
_CRLF = b'{\r\n  "@@locale": "fr",\r\n  "hi": "Salut"\r\n}\r\n'
_LF = b'{\n  "@@locale": "es",\n  "hi": "Hola"\n}\n'


class _Base(unittest.TestCase):
    """A temp Flutter project (an l10n.yaml and an ARB folder) and a temp backup folder."""

    def setUp(self):
        """Empty folders under one temp directory."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_arb_crlf_")
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.project, self.backups = base / "app", base / "backups"
        self.project.mkdir()
        # The rule applies only where an l10n.yaml exists.
        self.put("l10n.yaml", b"arb-dir: lib/l10n\ntemplate-arb-file: app_en.arb\n")

    def put(self, rel: str, data: bytes) -> Path:
        """Write one project file."""
        path = self.project / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path


class NormalizeTests(unittest.TestCase):
    """The shared normalization."""

    def test_to_lf_changes_only_crlf_pairs(self):
        """A BOM, a lone CR and text stay; every CR LF pair becomes LF."""
        self.assertEqual(arb.to_lf(b"\xef\xbb\xbfa\r\nb\rc\n"), b"\xef\xbb\xbfa\nb\rc\n")

    def test_renderer_uses_the_same_function(self):
        """A render of a CRLF file equals the render of its to_lf form: one source of truth."""
        adapter = arb._Adapter.__new__(arb._Adapter)
        self.assertEqual(adapter.render(_CRLF, {"hi": "Bonjour"}), adapter.render(arb.to_lf(_CRLF), {"hi": "Bonjour"}))


class PlanTests(_Base):
    """What the fix writes and how it words the result."""

    def test_covers_every_finding_file_and_only_those(self):
        """Both CRLF files change in folders the finding counts; an LF file and a test-folder file stay out."""
        self.put("lib/l10n/app_de.arb", _BOM_CRLF)
        self.put("lib/l10n/app_fr.arb", _CRLF)
        self.put("lib/l10n/app_es.arb", _LF)
        self.put("test/fixtures/app_xx.arb", _CRLF)
        made = setting_fixes.plan(self.project, setting_fixes.ARB_CRLF, "apply")
        self.assertEqual(sorted(made.writes), ["lib/l10n/app_de.arb", "lib/l10n/app_fr.arb"])
        self.assertEqual(made.writes["lib/l10n/app_de.arb"], b'\xef\xbb\xbf{\n  "@@locale": "de",\n  "hi": "Hallo"\n}\n')
        self.assertEqual(made.writes["lib/l10n/app_fr.arb"], _CRLF.replace(b"\r\n", b"\n"))
        # The card's sentence carries the count; the files travel separately so each is a link, not repeated text.
        self.assertEqual(made.done, t("issues.done.arb_crlf", count=2))
        self.assertEqual(made.done_files, ("lib/l10n/app_de.arb", "lib/l10n/app_fr.arb"))

    def test_nothing_to_change_is_refused_plainly(self):
        """A project already on LF raises the 'no change' refusal, never an empty write."""
        self.put("lib/l10n/app_es.arb", _LF)
        with self.assertRaises(setting_fixes.FixError) as caught:
            setting_fixes.plan(self.project, setting_fixes.ARB_CRLF, "apply")
        self.assertEqual(caught.exception.key, "issues.fix_error.nothing")

    def test_rule_offers_the_apply_button(self):
        """The finding has one fix choice, so the card draws one button."""
        self.assertEqual(setting_fixes.choices(setting_fixes.ARB_CRLF), ["apply"])


class ApplyTests(_Base):
    """The write, its backup and its Undo."""

    def test_apply_writes_lf_clears_the_finding_and_undo_restores(self):
        """After apply the rule is silent and bytes are LF; Undo puts the exact CRLF bytes back."""
        self.put("lib/l10n/app_de.arb", _BOM_CRLF)
        self.put("lib/l10n/app_fr.arb", _CRLF)
        made = setting_fixes.plan(self.project, setting_fixes.ARB_CRLF, "apply")
        run = file_undo.new_run_id("issue-fix")
        folder = setting_fixes.apply(self.project, made, "app", run, self.backups)
        self.assertTrue(setting_fixes.undo_recorded(folder))
        for rel in made.writes:
            self.assertNotIn(b"\r", (self.project / rel).read_bytes())
        with files.session():
            self.assertEqual(rules_catalogs.crlf_arb_by_folder(self.project), {})
        done = file_undo.undo(self.backups, "app", self.project, run, apply=True)
        self.assertIsNone(done.refused)
        self.assertEqual((self.project / "lib/l10n/app_de.arb").read_bytes(), _BOM_CRLF)
        self.assertEqual((self.project / "lib/l10n/app_fr.arb").read_bytes(), _CRLF)


class WholeFileChangeTests(_Base):
    """A line-ending rewrite touches every line, so its preview change names the file with no line number."""

    def test_preview_change_has_no_line_number(self):
        """The change row carries line None, so the screens show the file alone, never "file:1"."""
        self.put("lib/l10n/app_fr.arb", _CRLF)
        made = setting_fixes.plan(self.project, setting_fixes.ARB_CRLF, "apply")
        self.assertEqual([(c["file"], c["line"]) for c in made.changes], [("lib/l10n/app_fr.arb", None)])

    def test_screens_omit_the_line_for_a_whole_file_change(self):
        """The dashboard's changeWhere helper returns the bare file for a null line (the extension reuses that code)."""
        js = (_REPO / "dashboard/js/screens/tabs/issues.js").read_text(encoding="utf-8")
        # Both preview lists (one fix, Fix All) go through the helper; none builds "file:line" by hand.
        self.assertEqual(js.count("text: changeWhere(change)"), 2)
        self.assertNotIn('change.file + ":" + change.line })', js)

    def test_cli_text_prints_the_file_without_a_line(self):
        """The command-line form of a whole-file change reads "file: after", not "file:None: after"."""
        out = io.StringIO()
        args = Namespace(json=False, apply=False, number=1, choice="apply")
        change = {"file": "lib/l10n/app_fr.arb", "line": None, "before": None, "after": "LF line endings"}
        with contextlib.redirect_stdout(out):
            cli_issues._fix_doc(self.project, args, changes=[change])
        self.assertEqual(out.getvalue().strip(), "lib/l10n/app_fr.arb: LF line endings")


class WriteGateTests(_Base):
    """The real write gate (no mock) stands between the fix button and the catalogs."""

    def _listed(self, hub: Path) -> None:
        """One open ARB line-ending issue on record for the project (the fix reads the issue's rule)."""
        note = {"rule_id": setting_fixes.ARB_CRLF, "severity": "low", "evidence": "lib/l10n/app_fr.arb"}
        doc = {"schema": "project-check.v1", "state": "ok", "project": {"folder": str(self.project)},
               "problems": [], "problems_truncated": False, "settings_notes": [note],
               "totals": {"unused": 0, "unused_pending": False}, "unused": [],
               "extra_keys": {"count": 0, "items": []}, "saved_translations": {"checked": 0, "found": 0}}
        sync.sync(hub, self.project, doc, at="2026-12-01T10:00:00Z")

    def _apply(self, hub: Path, target: str) -> tuple[int, dict]:
        """``issues fix <target> 1 --apply --json`` through the real command and gate."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(["--ui-locale", "en", "--settings-dir", str(hub), "issues", "fix", target, "1",
                             "--backup-root", str(self.backups), "--json", "--apply"])
        return code, json.loads(out.getvalue())

    def test_unregistered_and_protected_projects_are_never_written(self):
        """A folder given by path (not registered) and an approved project in a protected folder both refuse
        before apply, and the CRLF bytes stay exactly as they were."""
        hub = Path(self._tmp.name) / "hub"
        hub.mkdir()
        self.put("lib/l10n/app_fr.arb", _CRLF)
        self._listed(hub)
        # Not registered: the fix is refused with the gate's own reason.
        code, doc = self._apply(hub, str(self.project))
        self.assertEqual((code, doc["applied"], bool(doc["reason"])), (1, False, True))
        self.assertEqual((self.project / "lib/l10n/app_fr.arb").read_bytes(), _CRLF)
        # Registered and approved, but inside a protected folder (the saropa_lints rule): still refused.
        register.add(hub, self.project, "app", hub_config=True)
        register.set_approval(hub, "app", True)
        with mock.patch.dict(os.environ, {"SAROPA_TRANSLATE_PROTECTED": str(self.project)}):
            code, doc = self._apply(hub, "app")
        self.assertEqual((code, doc["applied"]), (1, False))
        self.assertEqual((self.project / "lib/l10n/app_fr.arb").read_bytes(), _CRLF)
        # Control: the same project, registered and approved and not protected, is written.
        code, doc = self._apply(hub, "app")
        self.assertEqual((code, doc["applied"]), (0, True))
        self.assertNotIn(b"\r", (self.project / "lib/l10n/app_fr.arb").read_bytes())


class WritesLocalesPinTests(_Base):
    """The extension declares every language written for the translation-writing fixes; both sides must agree."""

    def test_generated_ts_fix_list_is_not_stale(self):
        """The committed translationFileFixes.generated.ts equals what ts_fix_list renders from setting_fixes.

        Replaces the old regex comparison of two hand-kept lists: the TypeScript list is generated, so the
        only way to drift is a stale file, and build.py check regenerates it (guard generated_ts_fixes).
        """
        self.assertFalse(ts_fix_list.is_stale(), "run scripts/.shared/hub/issues/ts_fix_list.py to regenerate")

    def test_issues_model_imports_the_generated_list(self):
        """issuesModel.ts takes the list from the generated file and keeps no second literal copy."""
        ts = (_REPO / "extension/src/screens/tabs/issuesModel.ts").read_text(encoding="utf-8")
        self.assertIn("translationFileFixes.generated", ts)
        self.assertNotIn("new Set([", ts.split("translationFileFixes.generated", 1)[1].split("fixWritesTranslations")[0])

    def test_declared_fixes_exist_and_really_write_arb_files(self):
        """Each declared rule is a known fix, and the ARB fix writes .arb files only."""
        self.assertTrue(setting_fixes.TRANSLATION_FILE_FIXES <= set(setting_fixes.CHOICES))
        self.put("lib/l10n/app_fr.arb", _CRLF)
        made = setting_fixes.plan(self.project, setting_fixes.ARB_CRLF, "apply")
        self.assertTrue(made.writes and all(rel.endswith(".arb") for rel in made.writes))

    def test_every_other_fix_writes_no_arb_file(self):
        """The undeclared fixes are exactly the rest of CHOICES, and their writers name no .arb file."""
        others = set(setting_fixes.CHOICES) - set(setting_fixes.TRANSLATION_FILE_FIXES)
        self.assertEqual(others, {setting_fixes.TMP_IGNORED, setting_fixes.UNDECLARED, setting_fixes.PT_VARIANT})
        # Their targets are fixed in code: ignore files, requirements.txt and the file holding the label.
        src = (_REPO / "scripts/.shared/hub/issues/setting_fixes.py").read_text(encoding="utf-8")
        for fn in ("_plan_tmp", "_plan_requirements", "_plan_pt"):
            body = src.split(f"def {fn}", 1)[1].split("\ndef ", 1)[0]
            self.assertNotIn(".arb", body, fn)


class DocumentTests(_Base):
    """The issues-fix.v1 document carries the card's sentence and the files to link."""

    def test_fix_document_has_done_sentence_and_files(self):
        """done and files are present for this fix, so the card says the count and links each file."""
        out = io.StringIO()
        args = Namespace(json=True, apply=True, number=1, choice="apply")
        with contextlib.redirect_stdout(out):
            cli_issues._fix_doc(self.project, args, changes=[], backup="b", done="3 done", done_files=("a.arb",))
        doc = json.loads(out.getvalue())
        self.assertEqual((doc["done"], doc["files"]), ("3 done", ["a.arb"]))


if __name__ == "__main__":
    unittest.main()
