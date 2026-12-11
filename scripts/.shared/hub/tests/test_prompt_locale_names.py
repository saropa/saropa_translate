"""Language names by locale tag, the per-project name override and the per-locale / per-key register.

Covers three reports: Traditional Chinese and Brazilian Portuguese tags
written in another case were named as the base language; a project could
not say what its bare ``pt`` means; and ``register`` was one string for
every locale and key. No model is called: prompts are only built, or sent
to a recording stand-in backend.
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
from hub.engines import settings as es  # noqa: E402
from hub.project_config import schema as pc  # noqa: E402
from hub.prompts import PROMPT_VERSION, builder, languages, units  # noqa: E402
from hub.prompts import encode as en  # noqa: E402
from hub.prompts import modes as md  # noqa: E402
from hub.spans import parse  # noqa: E402
from hub.translate import runner  # noqa: E402
from hub.translate.ladder import LadderEngine  # noqa: E402


def config(**extra) -> pc.ProjectConfig:
    """A minimal parsed config with *extra* top-level keys."""
    data = {"schema": pc.SCHEMA, "locales": ["fr", "pt"],
            "resources": [{"name": "app", "adapter": "arb", "source": "en.arb", "pattern": "{file_tag}.arb"}]}
    data.update(extra)
    return pc.parse(data, "x")


def prompt_input(locale: str, context: dict | None = None) -> builder.PromptInput:
    """One plain unit for *locale*."""
    unit = units.plan(parse("Save the file", "generic"), locale).unit
    return builder.PromptInput(en.encode(unit.items, md.ModeConfig()), locale, context or {})


class TagLookupTests(unittest.TestCase):
    """The name follows the tag's language, script and region, in any letter case."""

    def test_traditional_chinese_tags(self):
        """Traditional script or a region with no row of its own, however the tag is written."""
        for tag in ("zh-mo", "zh-Hant", "zh-hant", "zh-Hant-TW", "zh_Hant_HK", "zh-Hant-CN"):
            with self.subTest(tag=tag):
                self.assertEqual(languages.name(tag), "Traditional Chinese")
                self.assertEqual(languages.name(tag, languages.CHINESE_NAMES), "繁体中文")

    def test_chinese_region_rows(self):
        """WS27: zh-TW, zh-HK and zh-CN read their own rows in any case (they used to fall to the script row)."""
        cases = {"zh-TW": ("Traditional Chinese (Taiwan)", "繁体中文（台湾）"),
                 "zh-tw": ("Traditional Chinese (Taiwan)", "繁体中文（台湾）"),
                 "ZH_TW": ("Traditional Chinese (Taiwan)", "繁体中文（台湾）"),
                 "zh-HK": ("Traditional Chinese (Hong Kong)", "繁体中文（香港）"),
                 "zh-CN": ("Simplified Chinese (Mainland China)", "简体中文（中国大陆）"),
                 "zh-cn": ("Simplified Chinese (Mainland China)", "简体中文（中国大陆）")}
        for tag, (english, chinese) in cases.items():
            with self.subTest(tag=tag):
                self.assertEqual(languages.name(tag), english)
                self.assertEqual(languages.name(tag, languages.CHINESE_NAMES), chinese)

    def test_simplified_chinese_tags(self):
        """No Traditional marker, or an explicit Hans script, stays Simplified."""
        for tag in ("zh", "zh-SG", "zh-Hans", "zh-hans", "zh-Hans-TW", "zh-Hans-HK"):
            with self.subTest(tag=tag):
                self.assertEqual(languages.name(tag), "Simplified Chinese")

    def test_spanish_and_french_varieties(self):
        """WS27 region varieties have names; a region without a row stays the language."""
        cases = {"es-ES": "European Spanish", "es-419": "Latin American Spanish", "es_mx": "Mexican Spanish",
                 "fr-FR": "European French", "fr-ca": "Canadian French", "es-AR": "Spanish", "fr-BE": "French"}
        for tag, expected in cases.items():
            with self.subTest(tag=tag):
                self.assertEqual(languages.name(tag), expected)

    def test_portuguese_variants(self):
        """Regional Portuguese in any case; other regions and the bare tag stay 'Portuguese'."""
        for tag in ("pt-BR", "pt-br", "PT_br", "pt-Latn-BR"):
            self.assertEqual(languages.name(tag), "Brazilian Portuguese", tag)
            self.assertEqual(languages.name(tag, languages.CHINESE_NAMES), "巴西葡萄牙语", tag)
        self.assertEqual(languages.name("pt-pt"), "European Portuguese")
        self.assertEqual(languages.name("pt"), "Portuguese")
        self.assertEqual(languages.name("pt-AO"), "Portuguese")

    def test_other_tags_and_unknown(self):
        """The language subtag is the fallback; an unnamed language still refuses."""
        self.assertEqual(languages.name("DE-at"), "German")
        with self.assertRaises(languages.UnknownLanguage):
            languages.name("xx-TW")


class OverrideNameTests(unittest.TestCase):
    """A project's own name for a locale reaches every prompt text."""

    def test_adapters_use_the_override(self):
        """Default, batch and Index-Translate prompts name the project's variant."""
        p = prompt_input("pt", {"language": "Brazilian Portuguese"})
        self.assertIn("into Brazilian Portuguese (pt)", builder.DefaultAdapter().messages(p)[-1]["content"])
        self.assertIn("into Brazilian Portuguese (pt)", builder.batch_messages([p])[-1]["content"])
        self.assertIn("翻译为巴西葡萄牙语", builder.IndexTranslateAdapter().messages(p)[0]["content"])

    def test_free_text_override(self):
        """A name the tables do not hold is used as written, even for a locale with no table entry."""
        p = prompt_input("gsw", {"language": "Swiss German"})
        self.assertIn("into Swiss German (gsw)", builder.DefaultAdapter().messages(p)[-1]["content"])
        self.assertIn("Swiss German", builder.IndexTranslateAdapter().messages(p)[0]["content"])

    def test_branch_hint_uses_the_override(self):
        """The hint of a plural form the English lacks names the project's variant too."""
        parsed = parse("{n, plural, one{# file} other{# files}}", "arb")
        hints = " ".join(u.hint for u in units.plan(parsed, "pl", "Test Polish").units())
        self.assertIn("In Test Polish this form is used", hints)

    def test_ladder_passes_the_override_to_hint_and_retry(self):
        """Hints and retry lines of one request use the same name as its first line."""
        sent: list[str] = []

        class Echo:
            """Answers with the English, so every call is refused and retried."""

            def complete(self, call):
                """Record the user message and echo the source."""
                sent.append(call.messages[-1]["content"])
                return type("R", (), {"content": "Save the file", "done_reason": "stop", "timings": {}})()

        plan = es.resolve({}).plan_for("fake-model:9b", None)
        from hub.translate.ladder import request_for  # noqa: PLC0415 - helper used once
        english = "Save the file"
        req = request_for(english, parse(english, "generic"), "pt", model="fake-model:9b", plan=plan,
                          options={"num_ctx": 2048, "temperature": 0.0, "seed": 1},
                          context={"language": "Brazilian Portuguese"})
        LadderEngine(Echo()).translate(req)
        self.assertIn("translate it into Brazilian Portuguese.", sent[1])

    def test_schema(self):
        """Lookup is by exact tag, case and separator tolerant."""
        cfg = config(language_names={"pt": "Brazilian Portuguese"})
        self.assertEqual(cfg.language_name("PT"), "Brazilian Portuguese")
        self.assertIsNone(cfg.language_name("pt-PT"))
        self.assertIsNone(config().language_name("pt"))

    def test_schema_refuses_bad_values(self):
        """Wrong container, bad tag, empty or multi-line name, and a tag given twice."""
        for raw in (["pt"], {"not a tag": "X"}, {"pt": ""}, {"pt": 3}, {"pt": "a\nb"},
                    {"pt-BR": "A", "pt_br": "B"}):
            with self.subTest(raw=raw), self.assertRaises(pc.ConfigError) as caught:
                config(language_names=raw)
            self.assertIn("language_names", str(caught.exception))

    def test_prompt_version_bumped(self):
        """Language names are prompt wording, so values made now are told apart."""
        self.assertNotIn(PROMPT_VERSION, ("1", "2"))


class RegisterTests(unittest.TestCase):
    """``register`` as one string, or rules by locale, key pattern and resource."""

    RULES = [{"value": "neutral"},
             {"locales": ["fr"], "value": "formal (vous)"},
             {"locales": ["fr"], "key": "child_*", "value": "informal (tu)"},
             {"resource": "app", "key": "io_*", "value": "playful"}]

    def test_plain_string(self):
        """The old form applies everywhere."""
        cfg = config(register="informal")
        self.assertEqual(cfg.register, "informal")
        self.assertEqual(cfg.register_for("app", "k", "fr"), "informal")
        self.assertIsNone(config().register_for("app", "k", "fr"))

    def test_rules_last_match_wins(self):
        """Later entries override earlier ones; scopes narrow."""
        cfg = config(register=self.RULES)
        self.assertEqual(cfg.register_for("app", "title", "pt"), "neutral")
        self.assertEqual(cfg.register_for("app", "title", "FR"), "formal (vous)")
        self.assertEqual(cfg.register_for("app", "child_hello", "fr"), "informal (tu)")
        self.assertEqual(cfg.register_for("app", "child_hello", "pt"), "neutral")
        self.assertEqual(cfg.register_for("app", "io_line", "fr"), "playful")
        self.assertEqual(cfg.register_for("web", "io_line", "fr"), "formal (vous)")

    def test_no_default_rule(self):
        """A string no rule covers gets no register line."""
        cfg = config(register=[{"locales": ["fr"], "value": "formal"}])
        self.assertIsNone(cfg.register_for("app", "k", "pt"))

    def test_region_inherits_its_base_language(self):
        """Fix: es-MX got no tone while es had one; a region now takes its base's rules until it has its own."""
        cfg = config(register=self.RULES)
        # fr-CA takes every fr rule (the key-scoped one too); the later resource rule still wins on its texts.
        self.assertEqual(cfg.register_for("app", "title", "fr-CA"), "formal (vous)")
        self.assertEqual(cfg.register_for("app", "child_hello", "fr_CA"), "informal (tu)")
        self.assertEqual(cfg.register_for("app", "io_line", "fr-CA"), "playful")
        # A rule naming the region itself wins over the base's.
        own = config(register=[*self.RULES, {"locales": ["fr-CA"], "value": "Québec, tu"}])
        self.assertEqual(own.register_for("app", "title", "fr-CA"), "Québec, tu")
        # A bare tag never inherits from a region, and a region of another language takes nothing.
        only_region = config(register=[{"locales": ["es-MX"], "value": "usted"}])
        self.assertIsNone(only_region.register_for("app", "k", "es"))
        self.assertIsNone(config(register=[{"locales": ["es"], "value": "tú"}]).register_for("app", "k", "pt-BR"))
        # The whole-language view ignores key and resource scopes and says where the tone comes from.
        self.assertEqual(cfg.language_register("fr-CA"), ("formal (vous)", "base"))
        self.assertEqual(cfg.language_register("pt"), ("neutral", "project"))
        self.assertEqual(config().language_register("pt"), (None, "none"))

    def test_bad_rules_refused(self):
        """Typos and incomplete entries are problems, never silently wider rules."""
        for raw in ([], ["formal"], [{"value": ""}], [{"keys": "a*", "value": "x"}], [{"key": "", "value": "x"}],
                    [{"resource": "nope", "value": "x"}], [{"locales": "fr", "value": "x"}],
                    [{"locales": [], "value": "x"}], {"fr": "formal"}, 3, ""):
            with self.subTest(raw=raw), self.assertRaises(pc.ConfigError) as caught:
                config(register=raw)
            self.assertIn("register", str(caught.exception))


class RunnerContextTests(unittest.TestCase):
    """``plan_run`` puts the string's register and the project's language name in the request."""

    def test_requests(self):
        """Register by key and locale; the language name only for the overridden locale."""
        with tempfile.TemporaryDirectory() as tmp:
            project = wp.make_project(Path(tmp), {"child_a": "Open", "b": "Save"}, {"pt": None, "fr": None})
            path = Path(project.root) / ".saropa/translate" / "config.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["language_names"] = {"pt": "Brazilian Portuguese"}
            data["register"] = [{"value": "formal"}, {"key": "child_*", "locales": ["fr"], "value": "tu"}]
            path.write_bytes(wp.dump(data))
            project = wp.ProjectRef.load(project.root, project.name, backup_root=Path(tmp) / "backups")
            plan = runner.plan_run(project, locales=["pt", "fr"], settings=es.resolve({}),
                                   model_for=lambda _l: "fake-model:9b")
        got = {(i.locale, i.key): i.request.context for i in plan.items}
        self.assertEqual(got[("fr", "child_a")]["register"], "tu")
        self.assertEqual(got[("fr", "b")]["register"], "formal")
        self.assertEqual(got[("pt", "child_a")]["register"], "formal")
        self.assertEqual(got[("pt", "b")]["language"], "Brazilian Portuguese")
        self.assertNotIn("language", got[("fr", "b")])
        # No ``context`` in the settings: no product lines, so the prompt keeps "for a software product".
        self.assertFalse({"about", "audience"} & set(got[("fr", "b")]))

    def test_app_description_and_audience_reach_every_request(self):
        """The project's ``context`` goes into each request as ``about`` and ``audience``."""
        with tempfile.TemporaryDirectory() as tmp:
            project = wp.make_project(Path(tmp), {"b": "Save"}, {"fr": None})
            path = Path(project.root) / ".saropa/translate" / "config.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["context"] = {"description": "A notes app", "audience": "Students"}
            path.write_bytes(wp.dump(data))
            project = wp.ProjectRef.load(project.root, project.name, backup_root=Path(tmp) / "backups")
            plan = runner.plan_run(project, locales=["fr"], settings=es.resolve({}),
                                   model_for=lambda _l: "fake-model:9b")
        context = plan.items[0].request.context
        self.assertEqual((context["about"], context["audience"]), ("A notes app", "Students"))


if __name__ == "__main__":
    unittest.main()
