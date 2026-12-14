"""A project's stored brand layers (accepted terms, switched-off defaults) reach every reader that has the project."""
from __future__ import annotations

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

from hub.health import oldchecks, sourcelint  # noqa: E402
from hub.spans import brand_list, parse  # noqa: E402
from hub.validate import ValidateContext, validate  # noqa: E402


def _dnt_texts(text: str, project: str | None) -> list[str]:
    """The texts the parser marks as do-not-translate spans in *text* for *project*."""
    return [s.text for s in parse(text, "generic", project=project).items if getattr(s, "kind", "") == "dnt"]


def _ids(english: str, value: str, project: str | None) -> list[str]:
    """Check ids the validators raise for *value* under a context bound to *project*."""
    ctx = ValidateContext(locale="de", profile="generic", project=project)
    return [f.check_id for f in validate(english, value, ctx)]


class _Hub(unittest.TestCase):
    """Each test gets its own empty hub folder, never the developer's real one."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="saropa_translate_test_brandwire_")
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"SAROPA_TRANSLATE_SETTINGS_DIR": tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)


class ParserAndCountTests(_Hub):
    def test_accepted_term_is_masked_and_counted_only_for_its_project(self):
        """An accepted term becomes a dnt span and a dnt.count finding for that project, not for another."""
        text = "Open Zorblax now"
        self.assertEqual(_dnt_texts(text, "p"), [])
        brand_list.accept("p", "Zorblax")
        self.assertEqual(_dnt_texts(text, "p"), ["Zorblax"])
        self.assertEqual(_dnt_texts(text, "q"), [])
        self.assertEqual(_dnt_texts(text, None), [])
        self.assertIn("dnt.count", _ids(text, "Jetzt Zorblaks oeffnen", "p"))
        self.assertNotIn("dnt.count", _ids(text, "Jetzt Zorblaks oeffnen", "q"))
        self.assertNotIn("dnt.count", _ids(text, "Zorblax jetzt oeffnen", "p"))

    def test_switched_off_default_is_not_masked_or_counted_for_its_project(self):
        """A shipped term switched off for a project is plain text there and still a brand elsewhere."""
        text = "Sign in with Google"
        self.assertEqual(_dnt_texts(text, "p"), ["Google"])
        self.assertIn("dnt.count", _ids(text, "Mit Gugl anmelden", "p"))
        brand_list.set_default_off("Google", True, project="p")
        self.assertEqual(_dnt_texts(text, "p"), [])
        self.assertNotIn("dnt.count", _ids(text, "Mit Gugl anmelden", "p"))
        # Another project and the tool-wide answer keep the shipped term.
        self.assertEqual(_dnt_texts(text, "q"), ["Google"])
        self.assertIn("dnt.count", _ids(text, "Mit Gugl anmelden", "q"))
        self.assertIn("dnt.count", _ids(text, "Mit Gugl anmelden", None))

    def test_change_is_seen_without_a_restart(self):
        """The parse and verdict caches are keyed by the project's list, so a new decision shows at once."""
        text = "Open Zorblax now"
        self.assertNotIn("dnt.count", _ids(text, "Jetzt Zorblaks oeffnen", "p"))
        brand_list.accept("p", "Zorblax")
        self.assertIn("dnt.count", _ids(text, "Jetzt Zorblaks oeffnen", "p"))
        brand_list.reject("p", "Zorblax")
        self.assertNotIn("dnt.count", _ids(text, "Jetzt Zorblaks oeffnen", "p"))

    def test_fingerprint_is_per_project_and_empty_until_it_differs(self):
        """Cache keys gain a part only for a project whose list differs from the shipped one."""
        self.assertEqual(brand_list.fingerprint(project="p"), "")
        brand_list.accept("p", "Zorblax")
        self.assertIn("Zorblax", brand_list.fingerprint(project="p"))
        self.assertEqual(brand_list.fingerprint(project="q"), "")
        self.assertEqual(brand_list.fingerprint(), "")


class OtherReadersTests(_Hub):
    def test_source_lint_table_and_old_checks_see_accepted_terms(self):
        """The source lint brand table and the old identical-word allowance include the project's decisions."""
        brand_list.accept("p", "DiceBear")
        self.assertIn("DiceBear", sourcelint.brand_table((), "p"))
        self.assertNotIn("DiceBear", sourcelint.brand_table((), "q"))
        brand_list.set_default_off("GitHub", True, project="p")
        self.assertNotIn("GitHub", sourcelint.brand_table((), "p"))
        self.assertIn("GitHub", sourcelint.brand_table((), "q"))
        self.assertIn("dicebear", oldchecks.OldChecks((), project="p")._words)
        self.assertNotIn("dicebear", oldchecks.OldChecks((), project="q")._words)

    def test_bad_translations_strips_the_projects_brands(self):
        """The saved-translation judge strips the same brands the project's shield protects."""
        import bad_translations  # noqa: PLC0415
        brand_list.accept("p", "Zorblax")
        self.assertIn("Zorblax", bad_translations._brand_terms("p"))
        self.assertNotIn("Zorblax", bad_translations._brand_terms("q"))
        self.assertNotIn("Zorblax", bad_translations._strip_literals("Open Zorblax", "p"))
        self.assertIn("Zorblax", bad_translations._strip_literals("Open Zorblax", "q"))


class LegacyShieldTests(_Hub):
    def tearDown(self) -> None:
        """Back to the import-time list so no other test sees a project's terms."""
        import mt_fallback  # noqa: PLC0415
        mt_fallback.use_project_brands(None)

    def test_shield_follows_the_selected_project(self):
        """Accepted terms are shielded, switched-off defaults are not, and None restores the shipped list."""
        import mt_fallback  # noqa: PLC0415
        brand_list.accept("p", "Zorblax")
        brand_list.set_default_off("Flutter", True, project="p")
        text = "Zorblax and Flutter"
        masked, _ = mt_fallback.shield_placeholders(text)
        self.assertIn("Zorblax", masked)
        self.assertNotIn("Flutter", masked)
        mt_fallback.use_project_brands("p")
        masked, holders = mt_fallback.shield_placeholders(text)
        self.assertNotIn("Zorblax", masked)
        self.assertIn("Flutter", masked)
        self.assertEqual(mt_fallback.unshield_placeholders(masked, holders), text)
        self.assertTrue(mt_fallback.should_skip_machine_translate("Zorblax"))
        self.assertFalse(mt_fallback._cache_value_is_clean("Open Zorblax", "Oeffne"))
        mt_fallback.use_project_brands(None)
        self.assertIn("Zorblax", mt_fallback.shield_placeholders(text)[0])
        self.assertFalse(mt_fallback.should_skip_machine_translate("Zorblax"))


class BracketedProjectTests(_Hub):
    def test_accepted_brand_in_brackets_is_not_left_over_english(self):
        """english.bracketed reads the project's accepted terms, so "(Acme)" is kept for that project only."""
        english, value = "Sign in", "تسجيل الدخول (Acme)"
        ids = lambda project: [f.check_id for f in validate(english, value, ValidateContext("ar", "generic", project=project))]
        self.assertIn("english.bracketed", ids("p"))
        brand_list.accept("p", "Acme")
        self.assertNotIn("english.bracketed", ids("p"))
        self.assertIn("english.bracketed", ids("q"))


class BrandLayerNameTests(unittest.TestCase):
    def test_layer_name_is_the_configs_name_and_falls_back_to_the_registry_name(self):
        """accept/reject store under the name the readers use (config name), not the registry name."""
        from hub import project_config  # noqa: PLC0415
        from hub.cli import brands  # noqa: PLC0415

        target = mock.Mock(root="r", hub_config="h")
        target.name = "registry_name"
        with mock.patch.object(project_config, "load", return_value=mock.Mock(**{"name": "config_name"})) as load:
            load.return_value.name = "config_name"
            self.assertEqual(brands.layer_name(target), "config_name")
        with mock.patch.object(project_config, "load", side_effect=project_config.ConfigError(["bad"], "x")):
            self.assertEqual(brands.layer_name(target), "registry_name")


if __name__ == "__main__":
    unittest.main()
