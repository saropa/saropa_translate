"""Tests of ``test_select``: which test files a change selects.

A temporary folder stands in for the repository; no git, Node or test of the
real tree runs.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import test_select  # noqa: E402

HUB = "scripts/.shared/hub"
EXT = "extension"

# A small repository: path -> content.
FILES = {
    f"{HUB}/__init__.py": "",
    f"{HUB}/core.py": "VALUE = 1\n",
    f"{HUB}/shape.py": "from hub import core\n",
    f"{HUB}/other.py": "",
    f"{HUB}/plugin.py": "",
    f"{HUB}/lost/deep.py": "",
    f"{HUB}/lost/sibling.py": "",
    f"{HUB}/tests/_env.py": "from hub import other\n",
    f"{HUB}/tests/test_shape.py": "from hub import shape\n",
    f"{HUB}/tests/test_other.py": "import _env\n",
    f"{HUB}/tests/test_plugin.py": "",
    f"{HUB}/tests/test_sibling.py": "from hub.lost import sibling\n",
    f"{EXT}/src/a.ts": "export const a = 1;\n",
    f"{EXT}/src/b.ts": 'import { a } from "./a";\n',
    f"{EXT}/test/unit/b.test.ts": 'import { x } from "../../src/b";\n',
    f"{EXT}/test/unit/page.test.ts": 'read(path.join(DASHBOARD, "js", "page.js"));\n',
    f"{EXT}/src/screens/c.ts": "export const c = 1;\n",
    f"{EXT}/test/unit/c.test.ts": 'import { c } from "../../src/screens/c";\n',
    f"{EXT}/test/unit/c.more.test.ts": 'import { c } from "../../src/screens/c";\n',
    f"{EXT}/test/unit/guard.test.ts": 'const d = readdirSync(path.join(ROOT, "src", "screens"));\n',
    "dashboard/js/page.js": "",
    "docs/note.md": "",
}
SHAPE = f"{HUB}/tests/test_shape.py"
OTHER = f"{HUB}/tests/test_other.py"
PLUGIN = f"{HUB}/tests/test_plugin.py"
SIBLING = f"{HUB}/tests/test_sibling.py"
B_TEST = f"{EXT}/test/unit/b.test.ts"
PAGE_TEST = f"{EXT}/test/unit/page.test.ts"


class SelectTests(unittest.TestCase):
    """One change at a time against the small repository."""

    @classmethod
    def setUpClass(cls):
        """Write the files once and build their graph."""
        tmp = tempfile.TemporaryDirectory(prefix="test_select_")
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for name, text in FILES.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text, encoding="utf-8")
        cls.files = sorted(FILES)
        cls.sources = test_select.graph(root, cls.files)

    def picked(self, *changed: str) -> set[str]:
        """The test files selected for *changed*."""
        return test_select.select(list(changed), self.files, self.sources).files

    def test_an_imported_module_selects_its_tests_only(self):
        """A direct import selects; unrelated tests stay out."""
        self.assertEqual(self.picked(f"{HUB}/shape.py"), {SHAPE})

    def test_a_module_no_test_imports_is_covered_through_its_importer(self):
        """core.py is used by shape.py only, so shape's test covers it."""
        self.assertEqual(self.picked(f"{HUB}/core.py"), {SHAPE})

    def test_shared_test_helper_selects_its_users(self):
        """A helper change, and a module the helper imports, both reach the test using it."""
        self.assertEqual(self.picked(f"{HUB}/tests/_env.py"), {OTHER})
        self.assertEqual(self.picked(f"{HUB}/other.py"), {OTHER})

    def test_a_module_loaded_by_computed_name_selects_its_namesake(self):
        """Nothing imports plugin.py; test_plugin.py is its test by name."""
        self.assertEqual(self.picked(f"{HUB}/plugin.py"), {PLUGIN})

    def test_an_unmapped_source_file_never_selects_nothing(self):
        """No import and no namesake: the tests of its folder run."""
        self.assertEqual(self.picked(f"{HUB}/lost/deep.py"), {SIBLING})
        self.assertTrue(self.picked("scripts/unknown.py"))

    def test_extension_imports_and_files_read_by_path(self):
        """TypeScript imports are followed to the nearest tested file; a script read by name counts."""
        # The folder-listing guard of the fixture also covers any change under src.
        guard = f"{EXT}/test/unit/guard.test.ts"
        self.assertEqual(self.picked(f"{EXT}/src/b.ts"), {B_TEST, guard})
        self.assertEqual(self.picked(f"{EXT}/src/a.ts"), {B_TEST, guard})
        self.assertEqual(self.picked("dashboard/js/page.js"), {PAGE_TEST})

    def test_a_changed_test_selects_the_sibling_tests_of_its_module(self):
        """A test importing a module a changed test imports is selected, by its own path."""
        c_more = f"{EXT}/test/unit/c.more.test.ts"
        c_test = f"{EXT}/test/unit/c.test.ts"
        self.assertEqual(self.picked(c_test), {c_test, c_more})
        # A test with no sibling selects only itself.
        self.assertEqual(self.picked(B_TEST), {B_TEST})

    def test_a_guard_listing_a_folder_is_selected_for_a_change_there(self):
        """A readdirSync test is found by the folder names in its code, with no table entry."""
        guard = f"{EXT}/test/unit/guard.test.ts"
        self.assertNotIn(guard, test_select.SCANNERS)
        self.assertIn(guard, self.picked(f"{EXT}/src/a.ts"))
        # A change outside the folders it names does not select it.
        self.assertNotIn(guard, self.picked("dashboard/js/page.js"))

    def test_a_changed_test_runs_and_a_document_selects_nothing(self):
        """The test file itself is selected; a note no test reads changes no result."""
        self.assertEqual(self.picked(SHAPE), {SHAPE})
        self.assertEqual(self.picked("docs/note.md"), set())

    def test_headline_counts_the_selected_files(self):
        """The line names N of M and the tag."""
        chosen = test_select.select([f"{HUB}/shape.py"], self.files, self.sources)
        chosen.tag = "v1.0.0"
        line = chosen.headline(chosen.every)
        self.assertIn(f"1 of {len(chosen.every)} test files selected", line)
        self.assertIn("since v1.0.0", line)
        self.assertEqual(chosen.python("hub"), {"test_shape.py"})

    def test_all_tests_switch_selects_every_file(self):
        """With the variable set nothing is compared: every test file is selected."""
        with mock.patch.dict(os.environ, {test_select.ALL_ENV: "1"}):
            chosen = test_select.for_repo()
        self.assertEqual(chosen.files, chosen.every)
        self.assertTrue(chosen.all_reason)

    def test_the_repository_checks_listed_exist(self):
        """A renamed repository check would silently stop being selected."""
        missing = [name for name in test_select.SCANNERS if not (test_select.REPO / name).is_file()]
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
