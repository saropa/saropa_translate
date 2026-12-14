"""A new static_json file keeps the English shape, lists included (owner gap: lists were refused).

Why: a created file starts empty and the adapter's insert builds an object for every missing step, so
English ``{"items": [{"title": ...}]}`` used to come out as ``{"items": {"0": {...}}}``. The write path now
builds a skeleton (lists and the objects inside them, no texts) so the same insert fills the right items; a
list of plain texts cannot start empty and is still refused in plain words with no file left behind. No model
is contacted.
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
    """Lists of objects keep their shape; a list of plain texts is refused; object English still creates."""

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

    def _fr_json(self, project) -> object:
        """The created French file, parsed."""
        return json.loads((Path(project.root) / "data/fr.json").read_text(encoding="utf-8"))

    def test_list_of_objects_keeps_its_shape(self):
        """A run creating the file from a list-of-objects catalog writes the value into the right item."""
        project = _project(self.tmp, {"items": [{"title": "Open the panel"}, {"title": "Close it"}]})
        commit.commit_value(project, _fr(), "/items/1/title", "fr", "Fermer", wp.engine(),
                            run_id="r-arr", create_missing=True)
        # The first item is still an (empty) object: the list has its two items, only the second holds a text.
        self.assertEqual(self._fr_json(project), {"items": [{}, {"title": "Fermer"}]})

    def test_top_level_list_keeps_its_shape(self):
        """A top-level list catalog is built as a list, not as an object keyed by numbers."""
        project = _project(self.tmp, [{"title": "Open the panel"}])
        commit.commit_value(project, _fr(), "/0/title", "fr", "Ouvrir le panneau", wp.engine(),
                            run_id="r-top", create_missing=True)
        self.assertEqual(self._fr_json(project), [{"title": "Ouvrir le panneau"}])

    def test_create_locale_file_builds_the_skeleton_without_texts(self):
        """The second write path creates the skeleton: nested lists kept, no English text copied, ids and flags dropped."""
        project = _project(self.tmp, {"name": "Menu", "sections": [{"id": "a1", "rows": [{"label": "Open"}]}]})
        create.create_locale_file(project, _fr())
        self.assertEqual(self._fr_json(project), {"sections": [{"rows": [{}]}]})

    def test_list_of_plain_texts_is_refused(self):
        """A list of bare strings cannot start empty: refused in plain words, no file left behind."""
        project = _project(self.tmp, {"tips": ["Save often", "Back up"]})
        with self.assertRaises(commit.RefusedWrite) as caught:
            create.create_locale_file(project, _fr())
        self.assertIn("list of plain texts", str(caught.exception))
        self._assert_plain_words(str(caught.exception))
        self.assertFalse((Path(project.root) / "data/fr.json").exists())

    def test_commit_value_refuses_list_of_plain_texts(self):
        """The run's own create path has the same refusal and writes nothing."""
        project = _project(self.tmp, {"tips": ["Save often"]})
        with self.assertRaises(commit.RefusedWrite) as caught:
            commit.commit_value(project, _fr(), "/tips/0", "fr", "Sauvez", wp.engine(),
                                run_id="r-tips", create_missing=True)
        self._assert_plain_words(str(caught.exception))
        self.assertFalse((Path(project.root) / "data/fr.json").exists())

    def test_object_catalog_still_creates(self):
        """An object-only English file keeps working: the file is created with the value."""
        project = _project(self.tmp, {"a": {"title": "Open the panel"}})
        commit.commit_value(project, _fr(), "/a/title", "fr", "Ouvrir le panneau", wp.engine(),
                            run_id="r-obj", create_missing=True)
        self.assertEqual(self._fr_json(project), {"a": {"title": "Ouvrir le panneau"}})


if __name__ == "__main__":
    unittest.main()
