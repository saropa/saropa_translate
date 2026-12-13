"""A new static_json file must keep the English shape or be refused (bug: arrays became objects).

Why: a created file starts as ``{}`` and the adapter's insert builds an object for every missing
step, so English ``{"items": [{"title": ...}]}`` came out as ``{"items": {"0": {...}}}`` and read
back fine. The write path now refuses to create the file when English holds an array; an
object-only English file still creates normally. No model is contacted.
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
import tempfile  # noqa: E402
import unittest  # noqa: E402

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402
from hub.adapters.base import ResourceRef  # noqa: E402
from hub.write import commit, create  # noqa: E402

SOURCE = "data/en.json"
PATTERN = "data/{file_tag}.json"


def _project(tmp: Path, english: object) -> commit.ProjectRef:
    """A project with one static_json resource and no French file."""
    root = tmp / "proj"
    (root / "data").mkdir(parents=True)
    (root / SOURCE).write_text(json.dumps(english, indent=2) + "\n", encoding="utf-8")
    cfg = {"schema": "project-config.v1", "name": "proj", "locales": ["fr"],
           "resources": [{"name": "data", "adapter": "static_json", "source": SOURCE, "pattern": PATTERN}],
           "dnt_terms": [], "parity_exceptions": [], "identical_allowed": []}
    state = root / ".saropa/translate"
    state.mkdir(parents=True)
    (state / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    return commit.ProjectRef.load(root, "proj", backup_root=tmp / "backups")


def _fr() -> ResourceRef:
    """The missing French file's ref."""
    return ResourceRef("static_json", "data/fr.json", "fr", "fr", False)


class StaticJsonCreateShapeTests(unittest.TestCase):
    """Array English is refused with no file left behind; object English still creates."""

    def setUp(self):
        """A temp folder."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_sj_shape_")
        self.tmp = Path(self._tmp.name).resolve()

    def tearDown(self):
        """Remove it."""
        self._tmp.cleanup()

    def _assert_plain_words(self, message: str) -> None:
        """The refusal names the existing English file (the extension links it) and not the file never made."""
        # The English file exists, so pathLinks.ts turns it into a clickable link in the card.
        self.assertIn(SOURCE, message)
        # The new file does not exist, so a raw path to it would stay plain prose: it is described in words.
        self.assertNotIn("data/fr.json", message)

    def test_commit_value_refuses_array_catalog(self):
        """A run creating the file from an array catalog is refused and writes nothing."""
        project = _project(self.tmp, {"items": [{"title": "Open the panel"}]})
        with self.assertRaises(commit.RefusedWrite) as caught:
            commit.commit_value(project, _fr(), "/items/0/title", "fr", "Ouvrir le panneau", wp.engine(),
                                run_id="r-arr", create_missing=True)
        self.assertIn("list", str(caught.exception))
        self._assert_plain_words(str(caught.exception))
        self.assertFalse((Path(project.root) / "data/fr.json").exists())

    def test_top_level_array_is_refused(self):
        """A top-level array catalog is refused the same way."""
        project = _project(self.tmp, [{"title": "Open the panel"}])
        with self.assertRaises(commit.RefusedWrite):
            commit.commit_value(project, _fr(), "/0/title", "fr", "Ouvrir le panneau", wp.engine(),
                                run_id="r-top", create_missing=True)
        self.assertFalse((Path(project.root) / "data/fr.json").exists())

    def test_create_locale_file_refuses_array_catalog(self):
        """The second write path (create_locale_file) has the same refusal and leaves no file."""
        project = _project(self.tmp, {"items": [{"title": "Open the panel"}]})
        with self.assertRaises(commit.RefusedWrite) as caught:
            create.create_locale_file(project, _fr())
        self._assert_plain_words(str(caught.exception))
        self.assertFalse((Path(project.root) / "data/fr.json").exists())

    def test_object_catalog_still_creates(self):
        """An object-only English file keeps working: the file is created with the value."""
        project = _project(self.tmp, {"a": {"title": "Open the panel"}})
        commit.commit_value(project, _fr(), "/a/title", "fr", "Ouvrir le panneau", wp.engine(),
                            run_id="r-obj", create_missing=True)
        data = json.loads((Path(project.root) / "data/fr.json").read_text(encoding="utf-8"))
        self.assertEqual(data, {"a": {"title": "Ouvrir le panneau"}})


if __name__ == "__main__":
    unittest.main()
