"""Written-in variety of existing bare values (WS27 task 8, Design 6b).

Detection is read only and runs no model: a bare tag's ``language_names``
entry when it names one known variety, marker words from the language's
rule table, or for Chinese the Simplified-only against Traditional-only
characters. Synthetic ``vscode_l10n_bundle`` projects in temp folders;
regional text comes from ``fixtures/variants/variety_cases.json``.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

from hub.variants import varieties  # noqa: E402
from hub.write.commit import ProjectRef, commit_value, end_run  # noqa: E402

_CASES = json.loads((_hub_env.fixture_dir("variants") / "variety_cases.json").read_text(encoding="utf-8"))["cases"]
# A pt-BR text with Brazilian marker words and its pt-PT form with European ones.
PT = next(c for c in _CASES if (c["base"], c["target"]) == ("pt-BR", "pt-PT") and c.get("profile") is None)
# A Traditional Chinese text (the zh-CN -> zh-TW case is written in Traditional characters).
ZH_TRADITIONAL = next(c for c in _CASES if c["target"] == "zh-TW")["text"]
ENGLISH = {"a": "Open the file of the user", "b": "Open"}


class DetectTests(unittest.TestCase):
    """detect_written_in and written_in over bare catalogs."""

    def setUp(self):
        """Temp folder per test."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.n = 0

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def project(self, bare: dict, *, lang: str = "pt", base: str = "pt-BR", names: dict | None = None,
                written_in: str | None = None) -> ProjectRef:
        """A project with bare *lang* holding *bare* and ``varieties.<lang>.base`` set."""
        self.n += 1
        raw = wp.make_project(self.tmp / str(self.n), ENGLISH, {lang: bare})
        path = Path(raw.root) / ".saropa-translate" / "config.json"
        cfg = json.loads(path.read_text(encoding="utf-8"))
        block = {"base": base}
        # Only when given: an absent written_in means "detected".
        if written_in:
            block["written_in"] = written_in
        cfg["varieties"] = {lang: block}
        # language_names is the old projconf variety pick (Design 6b step 1).
        if names:
            cfg["language_names"] = names
        path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        return ProjectRef.load(raw.root, raw.name, raw.backup_root)

    def test_markers(self):
        """Base words only: match; other variety only: other; both: mixed; none: none."""
        cases = [({"a": PT["text"]}, "match"), ({"a": PT["expected"]}, "other:pt-PT"),
                 ({"a": PT["text"], "b": PT["expected"]}, "mixed"), ({"b": "Abrir"}, "none")]
        for bare, want in cases:
            with self.subTest(want=want):
                found = varieties.detect_written_in(self.project(bare), "pt")
                self.assertEqual(found.result, want)
                self.assertEqual(found.source, None if want == "none" else varieties.SOURCE_MARKERS)

    def test_language_names(self):
        """One variety name decides; an " and " join is mixed; a hand-written name falls to the text."""
        found = varieties.detect_written_in(self.project({"a": PT["text"]}, names={"pt": "European Portuguese"}),
                                            "pt")
        self.assertEqual((found.result, found.source), ("other:pt-PT", varieties.SOURCE_NAME))
        joined = "Brazilian Portuguese and European Portuguese"
        self.assertEqual(varieties.detect_written_in(self.project({}, names={"pt": joined}), "pt").result, "mixed")
        own = varieties.detect_written_in(self.project({"a": PT["text"]}, names={"pt": "Portuguese (app)"}), "pt")
        self.assertEqual((own.result, own.source), ("match", varieties.SOURCE_MARKERS))

    def test_chinese_script(self):
        """A Traditional bare zh catalog is other:zh-TW; Simplified is a match."""
        trad = self.project({"a": ZH_TRADITIONAL}, lang="zh", base="zh-CN")
        self.assertEqual(varieties.detect_written_in(trad, "zh").result, "other:zh-TW")
        simp = self.project({"a": "下载软件"}, lang="zh", base="zh-CN")
        self.assertEqual(varieties.detect_written_in(simp, "zh").result, "match")

    def test_stamped_values_ignored(self):
        """A value whose record has a variety says its own variety; only unstamped values are evidence."""
        project = self.project({})
        commit_value(project, wp.ref("pt"), "a", "pt", PT["expected"], wp.engine(), run_id="w1")
        end_run("w1")
        self.assertEqual(varieties.detect_written_in(project, "pt").result, "none")

    def test_written_in_defaults(self):
        """Explicit written_in wins; match and none default to the base; other and mixed have no default."""
        other = self.project({"a": PT["expected"]})
        self.assertIsNone(varieties.written_in(other.config, "pt", varieties.detect_written_in(other, "pt")))
        none = self.project({"b": "Abrir"})
        self.assertEqual(varieties.written_in(none.config, "pt", varieties.detect_written_in(none, "pt")), "pt-BR")
        told = self.project({"a": PT["expected"]}, written_in="pt-PT")
        self.assertEqual(varieties.written_in(told.config, "pt", varieties.detect_written_in(told, "pt")), "pt-PT")


if __name__ == "__main__":
    unittest.main()
