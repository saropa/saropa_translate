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
import tempfile  # noqa: E402
from argparse import Namespace  # noqa: E402
import unittest  # noqa: E402

from hub.adapters import arb  # noqa: E402
from hub.cli import issues as cli_issues  # noqa: E402
from hub.configcheck import files, rules_catalogs  # noqa: E402
from hub.issues import setting_fixes  # noqa: E402
from hub.l10n import t  # noqa: E402
from hub.write import file_undo  # noqa: E402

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
