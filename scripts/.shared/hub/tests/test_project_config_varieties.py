"""The ``varieties`` config key, per-resource ``variety_fallback`` and ``derived_locales`` (WS27 task 3).

Only config parsing and pure decisions: no project files are read or
written, no model is called. Covers Design 1 of
``plans/history/2026.12/2026.12.13/ws27_regional_varieties.md``: defaults, typos, the
``english_variants`` / ``varieties.en`` conflict, region tags without their
bare tag, ``written_in`` and ``variety_fallback`` values, a bare tag's
``file_tags`` region forcing the base, two resources disagreeing on it, and
the per-resource ``(resource, tag)`` skip list.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.locale_tags import TARGET_LOCALES  # noqa: E402
from hub.project_config import ConfigError, parse  # noqa: E402
from hub.variants import varieties  # noqa: E402


def resource(name: str = "app", locales: list[str] | None = None, **extra) -> dict:
    """One ARB resource entry; *locales* narrows the project list when given."""
    item = {"name": name, "adapter": "arb", "source": f"{name}/app_en.arb", "pattern": f"{name}/app_{{file_tag}}.arb"}
    if locales is not None:
        item["locales"] = locales
    item.update(extra)
    return item


def config(locales: list[str], resources: list[dict] | None = None, **extra):
    """A parsed config with *locales* and *resources* (default: one resource for every locale)."""
    data = {"schema": "project-config.v1", "locales": locales, "resources": resources or [resource()]}
    data.update(extra)
    return parse(data, "x")


def problems(locales: list[str], resources: list[dict] | None = None, **extra) -> str:
    """The ConfigError text of a config that must be refused."""
    with unittest.TestCase().assertRaises(ConfigError) as caught:
        config(locales, resources, **extra)
    return str(caught.exception)


class DefaultsTests(unittest.TestCase):
    """``varieties.json`` holds the defaults, and the registry knows every non-English variety."""

    def test_default_bases(self):
        """pt-BR, es-ES, fr-FR, zh-CN and en-US are the bases when the project picks none."""
        cfg = config(["pt", "es", "fr", "zh"])
        self.assertEqual({c: varieties.base_for(cfg, c) for c in ("pt", "es", "fr", "zh", "en")},
                         {"pt": "pt-BR", "es": "es-ES", "fr": "fr-FR", "zh": "zh-CN", "en": "en-US"})
        self.assertIsNone(varieties.base_for(cfg, "de"))

    def test_every_variety_is_a_target_tag(self):
        """Each non-English tag in varieties.json is in TARGET_LOCALES (English stays on the WS24 path)."""
        self.assertEqual(set(varieties.all_variety_tags()) - set(TARGET_LOCALES), set())

    def test_zh_allows_only_simplified_bases(self):
        """The bare zh catalog is checked as Simplified, so zh-CN is its only base choice."""
        self.assertEqual(varieties.language("zh").allowed_bases(), ("zh-CN",))
        self.assertEqual(set(varieties.language("es").allowed_bases()), {"es-ES", "es-419", "es-MX"})


class ParseTests(unittest.TestCase):
    """Values, typos and their messages."""

    def test_block_values(self):
        """Every key read; tags folded to the table's spelling; absent values stay defaults."""
        cfg = config(["pt", "pt-BR", "fr"], varieties={
            "pt": {"base": "pt_pt", "adapt": True, "enabled": True, "keep_base_keys": ["brand_*"],
                   "protected_phrases": ["Saropa"], "written_in": "pt-br"},
            "fr": {}})
        pt = cfg.varieties["pt"]
        self.assertEqual((pt.base, pt.adapt, pt.written_in, pt.keep_base_keys), ("pt-PT", True, "pt-BR", ("brand_*",)))
        self.assertTrue(pt.keeps_base("brand_name"))
        self.assertEqual((cfg.varieties["fr"].base, cfg.varieties["fr"].adapt), (None, False))
        self.assertEqual(varieties.base_for(cfg, "pt"), "pt-PT")

    def test_typos_and_types_refused(self):
        """Unknown language, unknown sub-key, wrong types and bad tags are each named."""
        cases = [({"pr": {}}, "varieties.pr"), ({"pt": {"bse": "pt-BR"}}, "varieties.pt.bse"),
                 ({"pt": {"adapt": "false"}}, "varieties.pt.adapt"), ({"pt": "pt-BR"}, "varieties.pt"),
                 ({"pt": {"base": "pt-AO"}}, "varieties.pt.base"), ({"pt": {"written_in": "es-ES"}}, "written_in"),
                 ({"pt": {"keep_base_keys": "a*"}}, "keep_base_keys"), (["pt"], "varieties")]
        for raw, where in cases:
            with self.subTest(raw=raw):
                self.assertIn(where, problems(["pt"], varieties=raw))

    def test_zh_base_other_than_simplified_refused(self):
        """A Traditional base would fail the script check on every bare value; the message lists zh-CN."""
        text = problems(["zh"], varieties={"zh": {"base": "zh-TW"}})
        self.assertIn("zh-CN", text)

    def test_written_in_any_script(self):
        """Old bare values may be Traditional (Design 6b), so written_in accepts zh-TW."""
        self.assertEqual(config(["zh"], varieties={"zh": {"written_in": "zh-TW"}}).varieties["zh"].written_in, "zh-TW")

    def test_english_block(self):
        """varieties.en is read as english_variants; both at once, written_in, or another base are refused."""
        cfg = config(["en-GB"], varieties={"en": {"keep_base_keys": ["brand_*"], "enabled": False}})
        self.assertEqual((cfg.english_variants.keep_us_keys, cfg.english_variants.enabled), (("brand_*",), False))
        self.assertIn("english_variants", problems(["en-GB"], varieties={"en": {}}, english_variants={}))
        self.assertIn("varieties.en.written_in", problems(["en-GB"], varieties={"en": {"written_in": "en-GB"}}))
        self.assertIn("varieties.en.base", problems(["en-GB"], varieties={"en": {"base": "en-GB"}}))

    def test_variety_fallback(self):
        """full or base per resource, kept out of the adapter's cfg; anything else refused; absent is full."""
        cfg = config(["pt", "pt-PT"], [resource(variety_fallback="base"), resource("web")])
        app, web = cfg.resources
        self.assertEqual((app.variety_fallback, varieties.variety_fallback(app)), ("base", "base"))
        self.assertNotIn("variety_fallback", app.cfg)
        self.assertEqual((web.variety_fallback, varieties.variety_fallback(web)), (None, "full"))
        self.assertIn("variety_fallback", problems(["pt"], [resource(variety_fallback="none")]))


class FileTagTests(unittest.TestCase):
    """A bare tag written to a region-named file fixes the base (Design 1)."""

    def test_file_name_fixes_the_base(self):
        """file_tags {pt: pt_PT} makes pt-PT the base without a varieties block."""
        cfg = config(["pt"], [resource(file_tags={"pt": "pt_PT"})])
        self.assertEqual(varieties.base_for(cfg, "pt"), "pt-PT")

    def test_explicit_base_must_match_the_file(self):
        """A base that disagrees with the file name is refused, naming the file's region."""
        text = problems(["pt"], [resource(file_tags={"pt": "pt_BR"})], varieties={"pt": {"base": "pt-PT"}})
        self.assertIn("pt-BR", text)
        config(["pt"], [resource(file_tags={"pt": "pt_BR"})], varieties={"pt": {"base": "pt-BR"}})

    def test_region_listed_beside_its_file(self):
        """pt written to pt_BR plus pt-BR listed would be two files of one variety."""
        self.assertIn("pt-BR is listed beside pt", problems(["pt", "pt-BR"], [resource(file_tags={"pt": "pt_BR"})]))

    def test_two_resources_disagree(self):
        """One base per language: pt_BR in one resource and pt_PT in another are refused, naming both."""
        text = problems(["pt"], [resource(file_tags={"pt": "pt_BR"}), resource("web", file_tags={"pt": "pt_PT"})])
        self.assertIn("'app'", text)
        self.assertIn("pt-PT", text)

    def test_file_named_for_a_traditional_region(self):
        """A zh file named zh_TW cannot be zh's base (it is checked as Simplified)."""
        self.assertIn("cannot be zh's base", problems(["zh"], [resource(file_tags={"zh": "zh_TW"})]))


class DerivedLocalesTests(unittest.TestCase):
    """Which ``(resource, tag)`` pairs the engines skip."""

    def test_variety_made_and_same_as_base(self):
        """pt-PT is derived from a pt-BR base; pt-BR equals the base; both are skipped."""
        cfg = config(["pt", "pt-BR", "pt-PT", "de"])
        res = cfg.resources[0]
        self.assertEqual(varieties.classify(cfg, res, "pt-PT"), varieties.VARIETY_MADE)
        self.assertEqual(varieties.classify(cfg, res, "pt-BR"), varieties.SAME_AS_BASE)
        self.assertIsNone(varieties.classify(cfg, res, "pt"))
        self.assertIsNone(varieties.classify(cfg, res, "de"))
        self.assertEqual(varieties.derived_locales(cfg), (("app", "pt-BR"), ("app", "pt-PT")))

    def test_region_without_bare_tag_is_an_engine_target(self):
        """A project (or resource) with pt-PT and no pt keeps engine translation for it."""
        self.assertEqual(varieties.derived_locales(config(["pt-PT"])), ())
        cfg = config(["pt", "pt-PT"], [resource(locales=["pt", "pt-PT"]), resource("web", locales=["pt-PT"])])
        self.assertEqual(varieties.derived_locales(cfg), (("app", "pt-PT"),))

    def test_script_varieties_never_derived(self):
        """zh-TW and zh-HK against a Simplified zh are translated by the engines (D1)."""
        cfg = config(["zh", "zh-TW", "zh-HK"])
        self.assertEqual(varieties.derived_locales(cfg), ())
        self.assertEqual(varieties.classify(cfg, cfg.resources[0], "zh-HK"), varieties.SCRIPT_VARIETY)
        self.assertEqual(varieties.classify(config(["zh", "zh-Hant"]), config(["zh", "zh-Hant"]).resources[0],
                                            "zh-Hant"), varieties.SCRIPT_VARIETY)

    def test_unknown_region_is_an_engine_target(self):
        """A region with no variety of its own (pt-AO) is not derived."""
        cfg = config(["pt", "pt-AO"])
        self.assertIsNone(varieties.classify(cfg, cfg.resources[0], "pt-AO"))

    def test_disabled_language_handed_back(self):
        """enabled: false hands the language's tags back to the engines; other languages stay derived."""
        cfg = config(["pt", "pt-PT", "fr", "fr-CA"], varieties={"pt": {"enabled": False}})
        self.assertEqual(varieties.derived_locales(cfg), (("app", "fr-CA"),))

    def test_base_switch_moves_same_as_base(self):
        """With a pt-PT base, pt-BR becomes variety-made and pt-PT same-as-base."""
        cfg = config(["pt", "pt-BR", "pt-PT"], varieties={"pt": {"base": "pt-PT"}})
        res = cfg.resources[0]
        self.assertEqual(varieties.classify(cfg, res, "pt-BR"), varieties.VARIETY_MADE)
        self.assertEqual(varieties.classify(cfg, res, "pt-PT"), varieties.SAME_AS_BASE)

    def test_engine_skip_only_for_explicit_base(self):
        """Task 9: the engines skip base-covered pairs only of a language with an explicit base, never English here."""
        self.assertEqual(varieties.engine_skip_pairs(config(["pt", "pt-BR", "pt-PT", "en-GB"])), ())
        cfg = config(["pt", "pt-BR", "pt-PT", "fr", "fr-CA", "zh", "zh-TW", "en-GB"],
                     varieties={"pt": {"base": "pt-BR"}, "zh": {"base": "zh-CN"}})
        self.assertEqual(varieties.engine_skip_pairs(cfg), (("app", "pt-BR"), ("app", "pt-PT")))
        off = config(["pt", "pt-PT"], varieties={"pt": {"base": "pt-BR", "enabled": False}})
        self.assertEqual(varieties.engine_skip_pairs(off), ())
        split = config(["pt", "pt-PT"], [resource(locales=["pt", "pt-PT"]), resource("web", locales=["pt-PT"])],
                       varieties={"pt": {"base": "pt-BR"}})
        self.assertEqual(varieties.engine_skip_pairs(split), (("app", "pt-PT"),))

    def test_prompt_name_is_the_base(self):
        """The bare tag of an active language is asked for its base by name; other tags keep language_names."""
        names = {"pt": "European Portuguese and Canadian French", "pt-PT": "Portuguese (Portugal)"}
        cfg = config(["pt", "pt-PT", "fr"], varieties={"pt": {"base": "pt-BR"}}, language_names=names)
        self.assertEqual(varieties.prompt_name(cfg, "pt"), "Brazilian Portuguese")
        self.assertEqual(varieties.prompt_name(cfg, "pt-PT"), "Portuguese (Portugal)")
        self.assertIsNone(varieties.prompt_name(cfg, "fr"))
        inactive = config(["pt"], language_names={"pt": "European Portuguese"})
        self.assertEqual(varieties.prompt_name(inactive, "pt"), "European Portuguese")

    def test_english_rule_tags_included(self):
        """WS24's rule-made English tags are base-covered too, unless English variants are off."""
        self.assertEqual(varieties.derived_locales(config(["en-GB", "de"])), (("app", "en-GB"),))
        self.assertEqual(varieties.derived_locales(config(["en-GB"], english_variants={"enabled": False})), ())


if __name__ == "__main__":
    unittest.main()
