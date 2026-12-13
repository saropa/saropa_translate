"""Older made-by labels protect values; subprocess output decodes without crashing.

Why: saropa.com stamps hand-written (manual), dictionary and cognate-accepted values in its made-by file
as a text label, a per-sentence list or (the hub) an object. A machine run must never overwrite, prune
or clear such a value, and a list there once crashed a set lookup. Separately, a step or probe printing
a byte that is not UTF-8 (0xd7) crashed on the Windows code page; output now decodes with replacement.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import json  # noqa: E402
import subprocess  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

import test_after_run as tar  # noqa: E402
import test_saropa_com_support as sc  # noqa: E402

from hub.adapters import base, html_tm  # noqa: E402
from hub.after_run import python, runner, steps  # noqa: E402
from hub.write import commit  # noqa: E402
from hub.write.commit import RefusedWrite, commit_value, end_run  # noqa: E402
from hub.write import arb_manifest  # noqa: E402


class LabelTests(unittest.TestCase):
    """``is_legacy_protected`` reads every record shape."""

    def test_each_label_as_text(self):
        """manual, dictionary and cognate protect; machine labels do not."""
        for label in ("manual", "dictionary", "cognate"):
            self.assertTrue(html_tm.is_legacy_protected(label), label)
        for label in ("qwen3_8b_local", "google", "nllb", "english", "saropa_translate"):
            self.assertFalse(html_tm.is_legacy_protected(label), label)

    def test_list_form(self):
        """One curated sentence protects the entry; a list of machine labels does not; no crash on junk."""
        self.assertTrue(html_tm.is_legacy_protected(["google", "manual"]))
        self.assertTrue(html_tm.is_legacy_protected(["cognate", "qwen"]))
        self.assertFalse(html_tm.is_legacy_protected(["google", "english"]))
        self.assertFalse(html_tm.is_legacy_protected([["x"], None, 3, {"a": 1}]))

    def test_object_form(self):
        """An object counts by its ``by``; the tool's own record does not."""
        self.assertTrue(html_tm.is_legacy_protected({"by": "dictionary"}))
        self.assertFalse(html_tm.is_legacy_protected({"by": "saropa_translate", "engine": "manual"}))
        self.assertFalse(html_tm.is_legacy_protected({}))
        self.assertFalse(html_tm.is_legacy_protected(None))


class ReadAndWriteTests(sc._Base):
    """Read marks the entry; the write path refuses the machine."""

    def _stamp(self, root: Path, records: dict) -> None:
        """Replace the German made-by file with *records*."""
        (root / sc.DATA / "tm" / "de.prov.json").write_bytes(sc._site_json(records))

    def test_read_marks_every_shape(self):
        """String, list and object records of the three labels set the meta flag; others do not."""
        root = sc.make_site(self.tmp)
        self._stamp(root, {sc.HOME: "manual", sc.KEPT: ["google", "cognate"], sc.ABOUT: {"by": "dictionary"}})
        src = base.ResourceRef("html_tm", f"{sc.DATA}/catalogs/index.en.json", "en", "en", True)
        entries = {e.key: e for e in html_tm.read(root, sc.de_ref(), src)}
        self.assertEqual(entries[sc.HOME].meta.get(base.LEGACY_PROTECTED), "1")
        self.assertEqual(entries[sc.KEPT].meta.get(base.LEGACY_PROTECTED), "1")
        self._stamp(root, {sc.HOME: "qwen3_8b_local", sc.KEPT: ["google", "english"]})
        entries = {e.key: e for e in html_tm.read(root, sc.de_ref(), src)}
        self.assertNotIn(base.LEGACY_PROTECTED, entries[sc.HOME].meta)

    def test_machine_cannot_overwrite_or_clear_each_label(self):
        """A machine write or removal over a curated value is refused; the owner may still change it."""
        for n, record in enumerate(("manual", "dictionary", "cognate", ["google", "manual"], {"by": "cognate"})):
            with self.subTest(record=record):
                project = sc.site_project(self.tmp / f"p{n}")
                self._stamp(Path(project.root), {sc.HOME: record})
                with self.assertRaises(RefusedWrite) as raised:
                    commit_value(project, sc.de_ref(), sc.HOME, "de", "Hallo zusammen", sc.engine(), run_id=f"m{n}")
                self.assertIn(commit.PROTECTED, raised.exception.reasons)
                with self.assertRaises(RefusedWrite):
                    commit_value(project, sc.de_ref(), sc.HOME, "de", None, sc.engine(), run_id=f"m{n}", reason="t")
                end_run(f"m{n}")
                owner = sc.Provenance("manual", None, None, None, None, sc.VALIDATOR_VERSION, "owner")
                commit_value(project, sc.de_ref(), sc.HOME, "de", "Hallo zusammen", owner, run_id=f"o{n}")
                end_run(f"o{n}")

    def test_machine_label_stays_writable(self):
        """A value stamped with an engine label is still replaced by a machine run."""
        project = sc.site_project(self.tmp)
        commit_value(project, sc.de_ref(), sc.HOME, "de", "Herzlich willkommen", sc.engine(), run_id="w1")
        end_run("w1")


class DecodeTests(tar._Base):
    """Non-UTF-8 output never crashes a reader."""

    def project(self):
        """The fixture project as the runner sees it."""
        return steps.load_project(self.hub, self.folder)

    def test_step_output_with_byte_d7(self):
        """A step printing byte 0xd7 finishes; the line holds a replacement character."""
        code = "import sys; sys.stdout.buffer.write(b'caf\\xd7 ok\\n'); sys.stdout.flush()"
        self.settings([{"name": "Bad", "command": [sys.executable, "-c", code]}])
        project = self.project()
        seen: list[str] = []
        result = runner.run_step(self.hub, project, project.step("Bad"), seen.append)
        self.assertEqual(result["status"], "done")
        self.assertIn("\ufffd", seen[0])

    def test_text_mode_calls_name_utf8(self):
        """The Python probe and the manifest git call decode as UTF-8 with replacement, not the code page."""
        seen = {}

        def fake(argv, **kwargs):
            """Records the decoding arguments."""
            seen.update(kwargs)
            return subprocess.CompletedProcess(argv, 1, "", "")

        python.probe(str(Path(sys.executable)), runner=fake)
        self.assertEqual((seen.get("encoding"), seen.get("errors")), ("utf-8", "replace"))
        seen.clear()
        with mock.patch.object(subprocess, "run", side_effect=lambda a, **k: (seen.update(k), subprocess.CompletedProcess(a, 0, "x\n", ""))[1]):
            arb_manifest._git(Path("."), "status")  # noqa: SLF001
        self.assertEqual((seen.get("encoding"), seen.get("errors")), ("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
