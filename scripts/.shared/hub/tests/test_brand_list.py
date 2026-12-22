"""The one brand list: shipped scopes keep their old content, every stored layer reaches every reader."""
from __future__ import annotations

import json
import os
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

from hub.spans import brand_list, parse  # noqa: E402
from hub.validate import ValidateContext, validate  # noqa: E402


def _write(path: Path, doc: dict) -> None:
    """Write a settings file the way the settings store lays it out."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc), encoding="utf-8")
    # The list re-stats its files at most once a second; a test edits and asks again at once, so the memo goes.
    brand_list._stamp_seen.clear()


class _Hub(unittest.TestCase):
    """Each test gets its own empty hub folder, never the developer's real one."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="saropa_translate_test_brandlist_")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        patcher = mock.patch.dict(os.environ, {"SAROPA_TRANSLATE_SETTINGS_DIR": tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        # A previous test's window must not hide this test's fresh hub folder.
        brand_list._stamp_seen.clear()

    def shared(self, terms) -> None:
        """Set the tool-wide do_not_translate setting."""
        _write(self.root / "settings" / "shared.json",
               {"schema": "settings-shared.v1", "shared": {"do_not_translate": terms}})


class ShippedTests(_Hub):
    def test_scopes_keep_their_old_sizes_and_shield_order(self):
        """The three old lists are the three scopes: same counts, shield order untouched (sentinel numbers)."""
        self.assertEqual(len(brand_list.shipped("parser")), 17)
        self.assertEqual(len(brand_list.shipped("shield")), 26)
        self.assertEqual(len(brand_list.shipped("whole_string")), 20)
        shield = brand_list.shipped("shield")
        self.assertEqual(shield[:3], ("workspace.textDocuments", "analysis_options", "dev_dependencies"))
        self.assertEqual(shield[-1], "Saropa")
        # With nothing stored the answer is exactly the shipped list.
        self.assertEqual(brand_list.effective("shield"), shield)

    def test_every_literal_is_written_once(self):
        """A term appears in one SHIPPED row only; scopes are listed on that row."""
        terms = [t for t, _ in brand_list.SHIPPED]
        self.assertEqual(len(terms), len(set(terms)))

    def test_unknown_scope_is_an_error(self):
        with self.assertRaises(ValueError):
            brand_list.shipped("nope")

    def test_old_lists_read_the_resolver(self):
        """mt_fallback and dictionaries hold no list of their own."""
        import dictionaries  # noqa: PLC0415
        import mt_fallback  # noqa: PLC0415
        self.assertEqual(tuple(mt_fallback._DO_NOT_TRANSLATE), brand_list.shipped("shield"))
        self.assertEqual(dictionaries.DO_NOT_TRANSLATE, list(brand_list.shipped("whole_string")))


class ToolWideTests(_Hub):
    def test_tool_wide_setting_reaches_the_parser_and_dnt_count(self):
        """A term set tool-wide is masked as a dnt span and counted by dnt.count; a change is seen at once."""
        text = "Open Zorblax now"
        kinds = lambda: [s.kind for s in parse(text, "generic").items if hasattr(s, "kind")]  # noqa: E731
        self.assertNotIn("dnt", kinds())
        self.shared(["Zorblax"])
        self.assertIn("dnt", kinds())
        ctx = ValidateContext(locale="de", profile="generic")
        found = validate(text, "Jetzt Zorblaks oeffnen", ctx)
        self.assertIn("dnt.count", [f.check_id for f in found])
        # Removing the term in the settings file takes effect without a restart.
        self.shared([])
        self.assertNotIn("dnt", kinds())
        self.assertNotIn("dnt.count", [f.check_id for f in validate(text, "Jetzt Zorblaks oeffnen", ctx)])

    def test_damaged_settings_file_falls_back_to_shipped(self):
        """A broken shared.json never crashes a parse; the shipped list stays in force."""
        path = self.root / "settings" / "shared.json"
        path.parent.mkdir(parents=True)
        path.write_text("{not json", encoding="utf-8")
        self.assertEqual(brand_list.effective("parser"), brand_list.shipped("parser"))

    def test_fingerprint_is_empty_until_the_list_differs(self):
        """Cache keys gain a part only when the list changed, so stored keys stay valid."""
        self.assertEqual(brand_list.fingerprint(), "")
        self.shared(["Zorblax"])
        self.assertIn("Zorblax", brand_list.fingerprint())


class StampWindowTests(_Hub):
    """The file stamp is trusted for a short window, so a scan of thousands of texts does not stat per parse."""

    def test_files_are_stat_ed_once_per_window(self):
        """Many asks inside the window make one look at the files, and a later ask looks again."""
        calls = []
        real = brand_list._stamp

        def counting(root, project=None):
            calls.append(1)
            return real(root, project)

        with mock.patch.object(brand_list, "_stamp", counting):
            for _ in range(500):
                brand_list.effective("parser")
            self.assertEqual(len(calls), 1)
            # Past the window the files are read again, so an edit by another process is still seen.
            brand_list._stamp_seen.clear()
            brand_list.effective("parser")
            self.assertEqual(len(calls), 2)

    def test_a_settings_write_in_this_process_is_seen_at_once(self):
        """A writer outside brand_list (the settings store writes shared.json) must not leave a stale stamp: the
        very next ask inside the window sees the new tool-wide term."""
        from hub.project_config._io import write_json_atomic
        self.assertNotIn("Zorblax", brand_list.effective("parser"))
        # Inside the same window: a stale stamp would answer from memory.
        write_json_atomic(self.root / "settings" / "shared.json", {"shared": {"do_not_translate": ["Zorblax"]}})
        self.assertIn("Zorblax", brand_list.effective("parser"))

    def test_a_save_in_this_process_is_seen_at_once(self):
        """accept() writes the state file; the very next ask sees it without waiting for the window."""
        before = brand_list.effective("parser", project="demo")
        brand_list.accept("demo", "Zorblax")
        self.assertIn("Zorblax", brand_list.effective("parser", project="demo"))
        self.assertNotIn("Zorblax", before)


class ProjectLayerTests(_Hub):
    def test_layers_add_in_order_without_repeats(self):
        """Shipped, tool-wide, project override, project config terms, accepted: each once."""
        self.shared(["Alpha", "Saropa"])
        _write(self.root / "settings" / "projects" / "p.json",
               {"schema": "settings-project.v1", "project": "p", "settings": {"do_not_translate": ["Beta"]}})
        brand_list.accept("p", "Gamma")
        got = brand_list.effective("parser", project="p", project_terms=["Delta", "Alpha"])
        self.assertEqual(got[-4:], ("Alpha", "Beta", "Delta", "Gamma"))
        self.assertEqual(len(got), len(set(got)))
        # Another project sees only the tool-wide layer.
        self.assertNotIn("Gamma", brand_list.effective("parser", project="q"))

    def test_override_file_of_a_case_variant_name_is_never_read(self):
        """Another project's file that differs only in letter case is not this project's override, on any OS.

        The guard reads the folder's own name list, so it does not depend on ``resolve`` restoring case
        (it does not on macOS). Bug: "Foo" read the override file of "foo" on a case-insensitive disk.
        """
        _write(self.root / "settings" / "projects" / "foo.json",
               {"schema": "settings-project.v1", "project": "foo", "settings": {"do_not_translate": ["OnlyFoo"]}})
        self.assertIn("OnlyFoo", brand_list.effective("parser", project="foo"))
        self.assertNotIn("OnlyFoo", brand_list.effective("parser", project="Foo"))
        # The guard itself, without the answer memo: the variant maps to a path that never exists.
        self.assertNotEqual(brand_list._override_file("Foo", self.root).name, "Foo.json")  # noqa: SLF001
        self.assertEqual(brand_list._override_file("foo", self.root).name, "foo.json")  # noqa: SLF001

    def test_override_folder_is_listed_once_until_it_changes(self):
        # The case-collision guard lists the settings folder; per text in a big run that listing must be cached.
        _write(self.root / "settings" / "projects" / "alpha.json", {"settings": {"do_not_translate": ["A"]}})
        brand_list._NAMES_CACHE.clear()
        folder = self.root / "settings" / "projects"
        # A folder changed moments ago is never trusted (see the racy-clock test below), so age it first.
        st = folder.stat()
        os.utime(folder, ns=(st.st_atime_ns, st.st_mtime_ns - 60_000_000_000))
        real = os.listdir
        with mock.patch.object(brand_list.os, "listdir", side_effect=real) as spy:
            for _ in range(5):
                brand_list._override_file("alpha", self.root)
            self.assertEqual(spy.call_count, 1)
            # A new file changes the folder; force a distinct mtime so a coarse clock cannot hide the change.
            _write(folder / "beta.json", {})
            st = folder.stat()
            os.utime(folder, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
            brand_list._override_file("alpha", self.root)
            self.assertEqual(spy.call_count, 2)

    def test_override_folder_change_inside_one_clock_tick_is_seen(self):
        """A rename made within the folder clock's tick leaves the mtime as it was; the guard must still see it.

        Bug: the listing was cached on the mtime alone, so "Foo.json" deleted and "foo.json" made in the same tick
        kept naming "Foo.json", and project "foo" was told another project owned its file.
        """
        folder = self.root / "settings" / "projects"
        _write(folder / "Foo.json", {"settings": {"do_not_translate": ["Other"]}})
        brand_list._NAMES_CACHE.clear()
        self.assertNotEqual(brand_list._override_file("foo", self.root).name, "foo.json")  # noqa: SLF001
        before = folder.stat()
        (folder / "Foo.json").unlink()
        _write(folder / "foo.json", {"settings": {"do_not_translate": ["Mine"]}})
        # The same mtime as the first listing saw: what a coarse clock leaves after a quick change.
        os.utime(folder, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertEqual(brand_list._override_file("foo", self.root).name, "foo.json")  # noqa: SLF001

    def test_switch_off_applies_to_one_project_or_all(self):
        """A shipped term can be switched off for a project or everywhere, and back on."""
        self.assertTrue(brand_list.set_default_off("Google", True, project="p"))
        self.assertNotIn("Google", brand_list.effective("parser", project="p"))
        self.assertIn("Google", brand_list.effective("parser", project="q"))
        self.assertIn("Google", brand_list.effective("parser"))
        brand_list.set_default_off("Google", True)
        self.assertNotIn("Google", brand_list.effective("parser"))
        self.assertTrue(brand_list.set_default_off("Google", False))
        self.assertIn("Google", brand_list.effective("parser"))

    def test_accept_and_reject_persist_and_exclude_each_other(self):
        """Decisions are stored hub-side; accepting after rejecting moves the word; repeats write nothing."""
        self.assertTrue(brand_list.reject("p", "Widget"))
        self.assertFalse(brand_list.reject("p", "Widget"))
        self.assertTrue(brand_list.accept("p", "Widget"))
        stored = brand_list.state()
        self.assertEqual(stored["accepted"], {"p": ["Widget"]})
        self.assertEqual(stored["rejected"], {})
        self.assertEqual(json.loads((self.root / "settings" / "brand_list.json").read_text("utf-8"))["schema"],
                         "brand-list.v1")
        with self.assertRaises(ValueError):
            brand_list.accept("p", "  ")

    def test_shield_masks_a_longer_added_term_first(self):
        """An added "Saropa Translate" must come before the shipped "Saropa" so it is masked as a unit."""
        self.shared(["Saropa Translate"])
        order = brand_list.effective("shield")
        self.assertLess(order.index("Saropa Translate"), order.index("Saropa"))

    def test_extra_layers_reach_only_the_masking_scopes(self):
        """An accepted word ("Update") masks in parser and shield but never joins whole_string or kept."""
        brand_list.accept("p", "Update")
        self.shared(["Frobnicate"])
        for scope in ("parser", "shield"):
            self.assertIn("Update", brand_list.effective(scope, project="p"))
            self.assertIn("Frobnicate", brand_list.effective(scope, project="p"))
        for scope in ("whole_string", "kept"):
            now = brand_list.effective(scope, project="p", project_terms=("Acme",))
            self.assertEqual(now, brand_list.shipped(scope))
        # The standalone English string stays translatable: it is not a whole-string passthrough.
        self.assertNotIn("Update", brand_list.effective("whole_string", project="p"))

    def test_override_stamp_follows_the_safe_file_name(self):
        """The stamp and the reader name the same override file, and an unsafe name reads no file."""
        _write(self.root / "settings" / "projects" / "p.json", {"settings": {"do_not_translate": ["Zed"]}})
        self.assertIn("Zed", brand_list.effective("parser", project="p"))
        self.assertEqual(brand_list._file_stem("p"), "p")
        # A separator in the name must not climb out of the projects folder.
        self.assertNotIn("/", brand_list._file_stem("../p"))
        self.assertEqual(brand_list.effective("parser", project="../p"), brand_list.shipped("parser"))


if __name__ == "__main__":
    unittest.main()
