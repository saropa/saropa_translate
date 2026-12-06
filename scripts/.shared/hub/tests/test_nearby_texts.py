"""Nearby texts as reference only (issue 4 of the prompt review): picking, prompts, echo refusal, the run.

Why these tests: each string used to go to the model alone, so wording
drifted across one screen. The owner chose to send a few finished
translations of the same screen with each string, as reference only. The
risks are that a doubtful or rejected translation is shown as the way to say
something, that the model copies the reference instead of translating, that
the block makes the context grow, and that turning the setting off changes
any prompt. Each has a test here. No model, no socket: the scripted fake.
"""
from __future__ import annotations

import dataclasses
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

sys.path.insert(0, str(_hub_env.fixture_dir("engine")))
sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import engine_cases as ec  # noqa: E402
import write_project as wp  # noqa: E402
from hub.audit.levels import Row  # noqa: E402
from hub.engines import base as eb  # noqa: E402
from hub.engines import settings as es  # noqa: E402
from hub.engines.fake import FakeBackend, pseudo_translate  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.memory._common import value_hash  # noqa: E402
from hub.prompts import builder, element_notes  # noqa: E402
from hub.prompts import encode as en  # noqa: E402
from hub.prompts import modes as md  # noqa: E402
from hub.prompts import units  # noqa: E402
from hub.settings import fields  # noqa: E402
from hub.spans import parse  # noqa: E402
from hub.translate import ladder, nearby, runner  # noqa: E402
from hub.translate.ladder import LadderEngine  # noqa: E402

REFS = (("Weather", "Wetter"), ("Try again", "Erneut versuchen"))


def row(key: str, value: str | None, *, level: str = "translated", findings=(), english: str | None = None,
        locale: str = "de", changed: bool = False) -> Row:
    """One C12 row of resource "app"; *changed* makes the English newer than the translation (stale)."""
    text = english if english is not None else key.capitalize()
    known = value_hash("older English") if changed else value_hash(text)
    return Row(f"l10n/app_{locale}.arb", key, locale, level, True, text, value, tuple(findings),
               value_hash(text), known, "app")


def prompt(references=(), whole: str = "", adapter: str = "default", english: str = "Now") -> str:
    """The user message of one unit with the given reference blocks."""
    encoded = en.encode(units.plan(parse(english, "generic"), "de").units()[0].items, md.ModeConfig("tag"))
    p = builder.PromptInput(encoded, "de", {}, references=tuple(references), whole=whole)
    return builder.get_adapter(adapter).messages(p)[-1]["content"]


class PrefixTests(unittest.TestCase):
    """The screen of a key, from the projects' real key naming."""

    def test_camel_dotted_snake_and_short(self):
        """camelCase head, first part of a separated key; too short a head is no screen."""
        self.assertEqual(nearby.screen_prefix("weatherTitle"), "weather")
        self.assertEqual(nearby.screen_prefix("weatherTryAgain"), "weather")
        self.assertEqual(nearby.screen_prefix("settings.general.title"), "settings")
        self.assertEqual(nearby.screen_prefix("Settings_Title"), "settings")
        self.assertIsNone(nearby.screen_prefix("okButton"))
        self.assertIsNone(nearby.screen_prefix("_x"))

    def test_setting_default_on_and_only_false_turns_off(self):
        """Default on; only the boolean False turns it off; the field is a project setting with that default."""
        self.assertTrue(nearby.enabled(None))
        self.assertTrue(nearby.enabled({}))
        self.assertFalse(nearby.enabled({nearby.SETTING: False}))
        self.assertTrue(nearby.enabled({nearby.SETTING: True}))
        self.assertIs(fields.default(fields.PROJECT, nearby.SETTING), True)
        self.assertTrue(fields.PROJECT[nearby.SETTING][1]("yes", "x"), "a string is refused")


class PoolTests(unittest.TestCase):
    """Only trusted translations are shown, nearest first, bounded."""

    def test_untrusted_values_are_never_references(self):
        """failed, outdated, blocked, missing, failing, stale, known bad, parked, English copies and non-plain text
        stay out."""
        rows = [row("weatherNow", None, level="missing"),
                row("weatherA", "A-de", level="failed"), row("weatherB", "B-de", level="outdated"),
                row("weatherC", "C-de", level="blocked"), row("weatherD", "D-de", findings=("x",)),
                row("weatherE", "E-de", changed=True), row("weatherF", "bad-de"), row("weatherG", "G-de"),
                row("weatherH", "Weatherh"), row("weatherI", "Hallo {name}", english="Hello {name}"),
                row("weatherJ", "J-de", level="native_approved")]
        pool = nearby.from_rows(rows, known_bad=lambda sid: ["bad-de"] if sid.key == "weatherF" else [],
                                parked={("l10n/app_de.arb", "weatherG", "de")})
        self.assertEqual(pool.references("app", "weatherNow", "de"), (("Weatherj", "J-de"),))

    def test_nearest_first_bounded_and_doubtful_skipped(self):
        """Nearest in file order first, at most three, a doubtful value skipped and judged once."""
        keys = ["weatherA", "weatherB", "weatherC", "weatherNow", "weatherD", "weatherE", "otherX"]
        asked: list[str] = []

        def doubtful(_res, _loc, key, _value):
            """weatherC is doubtful; every question is recorded."""
            asked.append(key)
            return key == "weatherC"

        pool = nearby.from_rows([row(k, None if k == "weatherNow" else k + "-de") for k in keys], doubtful=doubtful)
        refs = pool.references("app", "weatherNow", "de")
        self.assertEqual([r[1] for r in refs], ["weatherD-de", "weatherB-de", "weatherE-de"])
        pool.references("app", "weatherNow", "de")
        self.assertEqual(asked.count("weatherC"), 1)
        # Another screen's text is never a neighbor.
        self.assertNotIn("otherX-de", [r[1] for r in refs])

    def test_total_size_bound(self):
        """Pairs past MAX_TOTAL_CHARS are left out, however near."""
        long = "x" * 110
        rows = [row(f"weather{n}", long, english="y" * 110) for n in "ABCD"] + [row("weatherNow", None)]
        refs = nearby.from_rows(rows).references("app", "weatherNow", "de")
        self.assertLessEqual(sum(len(a) + len(b) for a, b in refs), nearby.MAX_TOTAL_CHARS)
        self.assertEqual(len(refs), 2)

    def test_written_in_this_run_is_offered(self):
        """A value written in the run becomes a neighbor at once and is not judged again."""
        pool = nearby.from_rows([row("weatherA", None, level="missing"), row("weatherNow", None, level="missing")],
                                doubtful=lambda *_a: True)
        self.assertEqual(pool.references("app", "weatherNow", "de"), ())
        pool.offer("app", "de", "weatherA", "A neu", fresh=True)
        self.assertEqual(pool.references("app", "weatherNow", "de"), (("Weathera", "A neu"),))


class PromptTests(unittest.TestCase):
    """The block is marked, absent when empty, and present in every template."""

    def test_no_references_no_change(self):
        """A request without references words exactly as before (setting off gives the old prompts)."""
        encoded = en.encode(units.plan(parse("Now", "generic"), "de").units()[0].items, md.ModeConfig("tag"))
        for name in builder.ADAPTERS:
            with self.subTest(adapter=name):
                old = builder.get_adapter(name).messages(builder.PromptInput(encoded, "de", {}))
                empty = builder.PromptInput(encoded, "de", {}, references=(), whole="")
                new = builder.get_adapter(name).messages(empty)
                self.assertEqual(old, new)
                self.assertNotIn(builder.REFERENCE_MARK, old[-1]["content"])

    def test_default_block_is_marked_and_before_the_source(self):
        """Marked reference only, says not to translate or copy, and sits before the English source line."""
        text = prompt(REFS, whole="Weather now, updated hourly.")
        self.assertIn(builder.REFERENCE_MARK + ": nearby texts", text)
        self.assertIn("do not copy them into your answer", text)
        self.assertIn('"Try again" = "Erneut versuchen"', text)
        self.assertIn("whole English message", text)
        self.assertLess(text.index(builder.REFERENCE_MARK), text.index("English source string:"))

    def test_index_translate_items_are_chinese_and_marked(self):
        """The Chinese template gets both items under its own mark, as soft items."""
        text = prompt(REFS, whole="Weather now, updated hourly.", adapter="index_translate")
        self.assertIn(builder.IndexTranslateAdapter.SOFT_MARK + builder.REFERENCE_MARK_ZH, text)
        self.assertEqual(text.count(builder.REFERENCE_MARK_ZH), 2)
        self.assertIn('"Weather" = "Wetter"', text)

    def test_batch_line_per_string(self):
        """Each string of a batch carries its own one-line block."""
        encoded = en.encode(units.plan(parse("Now", "generic"), "de").units()[0].items, md.ModeConfig("tag"))
        msgs = builder.batch_messages([builder.PromptInput(encoded, "de", {}, references=REFS),
                                       builder.PromptInput(encoded, "de", {})])
        self.assertEqual(msgs[-1]["content"].count(builder.REFERENCE_MARK), 1)

    def test_retry_line_names_the_copy(self):
        """The retry after a copied reference says so."""
        lines = builder.defect_lines(en.encode((), md.ModeConfig("tag")), None, (), [builder.REFERENCE_ECHO])
        self.assertIn(builder.REFERENCE_ECHO_LINE, lines)


class EchoTests(unittest.TestCase):
    """What counts as copying a reference."""

    def test_cases(self):
        """Mark, another text's translation, a long one inside, the whole message; a shared short word is fine."""
        refs = (("Try again later", "Später erneut versuchen"), ("Weather", "Wetter"))
        self.assertTrue(builder.reference_echo("Reference only: Wetter", "Now", refs))
        self.assertTrue(builder.reference_echo("【参考】Wetter", "Now", refs))
        self.assertTrue(builder.reference_echo("Wetter", "Now", refs))
        self.assertTrue(builder.reference_echo("Jetzt. Später erneut versuchen", "Now", refs))
        self.assertTrue(builder.reference_echo("Gleich: one of many", "one of", (), whole="one of many"))
        # The source holds the reference's English: holding its translation is right, not a copy.
        self.assertFalse(builder.reference_echo("Später erneut versuchen, bitte", "Try again later, please", refs))
        # A short reference translation inside a longer answer is a shared word.
        self.assertFalse(builder.reference_echo("Wetter für Berlin", "Weather for Berlin", refs))
        self.assertFalse(builder.reference_echo("Jetzt", "Now", refs))


def _req(english: str = "Now", profile: str = "generic", **kw) -> eb.TranslateRequest:
    """A fake-model request with nearby texts."""
    return dataclasses.replace(ec.request(english, profile), **{"references": REFS, **kw})


class LadderTests(unittest.TestCase):
    """The ladder sends the block, refuses a copy and never grows num_ctx for it."""

    def test_copied_reference_is_retried_with_the_defect_named(self):
        """First answer copies a reference; the retry names it; the second answer is written."""
        backend = FakeBackend(["Wetter", "ok"])
        result = LadderEngine(backend).translate(_req())
        self.assertEqual(result.status, eb.OK)
        self.assertIn(builder.REFERENCE_MARK, backend.calls[0].messages[-1]["content"])
        self.assertIn(builder.REFERENCE_ECHO_LINE, backend.calls[1].messages[-1]["content"])

    def test_always_copying_parks(self):
        """An answer that keeps copying never becomes a translation."""
        result = LadderEngine(FakeBackend(["Wetter"])).translate(_req())
        self.assertEqual(result.status, eb.PARKED)
        self.assertIsNone(result.value)

    def test_block_dropped_when_it_alone_grows_num_ctx(self):
        """With a context that fits only the bare prompt, the call goes without the block and keeps its num_ctx."""
        req = _req()
        encoded = en.encode(units.plan(req.parsed, "de").units()[0].items, md.ModeConfig(req.mode, req.kind_modes))
        bare = builder.get_adapter("default").messages(builder.PromptInput(encoded, "de", {}))
        fit = ladder._need(bare, "Now")
        backend = FakeBackend(["ok"])
        LadderEngine(backend).translate(dataclasses.replace(req, options={**req.options, "num_ctx": fit}))
        self.assertNotIn(builder.REFERENCE_MARK, backend.calls[0].messages[-1]["content"])
        self.assertEqual(backend.calls[0].options["num_ctx"], fit)

    def test_icu_branches_see_the_whole_message_only_when_asked(self):
        """show_whole: every branch prompt shows the whole English; without it none does."""
        english, profile = ec.CASES["icu_plural"]
        for show in (True, False):
            backend = FakeBackend(["ok"])
            LadderEngine(backend).translate(_req(english, profile, references=(), show_whole=show))
            shown = ["whole English message" in c.messages[-1]["content"] for c in backend.calls]
            with self.subTest(show=show):
                self.assertTrue(shown)
                self.assertTrue(all(shown) if show else not any(shown))

    def test_batch_carries_block_and_copy_falls_back(self):
        """Both strings carry their block; a copied answer climbs the single ladder and passes there."""
        def answer(call):
            """A batch answer copying a reference for string 1; a clean one for single calls."""
            if call.batch:
                return '{"items": [{"id": 1, "translation": "Wetter"}, {"id": 2, "translation": "Späterë"}]}'
            return pseudo_translate(call.unit_text, call.forms)

        backend = FakeBackend([answer])
        results = LadderEngine(backend).translate_many([_req("Now"), _req("Later")])
        self.assertEqual([r.status for r in results], [eb.OK, eb.OK])
        self.assertEqual(backend.calls[0].messages[-1]["content"].count(builder.REFERENCE_MARK), 2)
        self.assertNotIn("batch", results[0].timings)
        self.assertEqual(results[1].timings.get("batch"), 1)


class RunTests(unittest.TestCase):
    """plan_run fills the block from the project, and execute adds what the run wrote."""

    ENGLISH = {"weatherA": "Sunny", "weatherB": "Cloudy", "weatherC": "Windy", "weatherD": "Rainy",
               "settingsTitle": "Settings"}

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """A temp project whose de file holds one finished text of the weather screen."""
        self._tmp = tempfile.TemporaryDirectory()
        self.project = wp.make_project(Path(self._tmp.name), self.ENGLISH, {"de": {"weatherA": "Sonnig"}})

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def plan(self, **kw):
        """A plan with a fixed model."""
        return runner.plan_run(self.project, locales=["de"], settings=es.resolve({}), model_for=lambda _l: "m:1", **kw)

    def test_off_by_default_in_the_library(self):
        """A caller that does not ask gets the old requests: no references, no whole message."""
        plan = self.plan()
        self.assertIsNone(plan.nearby)
        self.assertTrue(all(not i.request.references and not i.request.show_whole for i in plan.items))

    def test_screen_neighbors_and_in_run_writes(self):
        """weatherB starts with weatherA's text; weatherD's prompt also shows weatherB, written earlier in the run."""
        plan = self.plan(nearby=True)
        by_key = {i.key: i for i in plan.items}
        self.assertEqual(by_key["weatherB"].request.references, (("Sunny", "Sonnig"),))
        self.assertEqual(by_key["settingsTitle"].request.references, ())
        backend = FakeBackend(["ok"])
        runner.execute(plan, LadderEngine(backend), run_id="run-nearby-1")
        sent = {c.unit_text: c.messages[-1]["content"] for c in backend.calls}
        self.assertIn('"Cloudy" = "Cloudyë"', sent["Rainy"])
        # Key names are never sent (plan 4.2).
        self.assertFalse(any("weather" in text for text in sent.values()))


class ComposedTests(unittest.TestCase):
    """App description, tone, placeholder notes and nearby texts reach every prompt together.

    Why: four features each add lines to the same prompt (product lines,
    the register line with base-language inheritance, "What the elements
    hold:", and the reference-only block). Each was tested alone; this
    checks they compose on every path (single, retry, ICU branch, split
    sentence, batch, the Chinese template), that the reference-copy check
    does not mistake the new lines for a copied reference, and that num_ctx
    is sized from the full prompt.
    """

    ABOUT, AUDIENCE, TONE = "A weather app for hikers", "Hikers planning a trip", "informal, tú"

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """A temp project: description, a tone set for es only, a placeholder comment and one finished neighbor."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        english = {"weatherA": "Sunny",
                   "weatherNow": {"message": "Weather in {0}", "comment": ["{0} is the city name"]}}
        project = wp.make_project(Path(self._tmp.name), english, {"es-MX": {"weatherA": "Soleado"}})
        config = Path(project.root) / ".saropa-translate" / "config.json"
        cfg = json.loads(config.read_text(encoding="utf-8"))
        # The tone names the base language only, so es-MX must inherit it (tone fix); the context is the
        # project's own description and audience (app description feature).
        cfg["register"] = [{"value": self.TONE, "locales": ["es"]}]
        cfg["context"] = {"description": self.ABOUT, "audience": self.AUDIENCE}
        config.write_text(json.dumps(cfg), encoding="utf-8")
        self.project = runner.ProjectRef.load(project.root, project.name, backup_root=Path(self._tmp.name) / "b")

    def assert_all_four(self, text: str, *, references: bool = True) -> None:
        """One prompt holds the product lines, the inherited tone, the placeholder note and (optionally) the block."""
        self.assertIn(f"About the product: {self.ABOUT}", text)
        self.assertIn(f"Its users: {self.AUDIENCE}", text)
        self.assertIn(self.TONE, text)
        self.assertIn("is the city name", text)
        if references:
            self.assertIn('"Sunny" = "Soleado"', text)

    def test_all_four_features_in_every_prompt_path(self):
        """Run plan, single, retry, branch, split, batch and Chinese template all carry every line."""
        plan = runner.plan_run(self.project, locales=["es-MX"], settings=es.resolve({}),
                               model_for=lambda _l: "m:1", nearby=True)
        req = {i.key: i for i in plan.items}["weatherNow"].request
        # The run plan filled every context key: product, inherited tone, comment, and the neighbor.
        self.assertEqual((req.context.get("about"), req.context.get("audience"), req.context.get("register")),
                         (self.ABOUT, self.AUDIENCE, self.TONE))
        self.assertEqual(req.references, (("Sunny", "Soleado"),))

        # Single then retry: the first answer drops the placeholder, the retry carries everything again. The
        # clean answer must pass: the new lines are no reference, so reference_echo must not refuse it.
        backend = FakeBackend(["drop", "ok"])
        result = LadderEngine(backend).translate(req)
        self.assertEqual(result.status, eb.OK)
        self.assertEqual(len(backend.calls), 2)
        for call in backend.calls:
            self.assert_all_four(call.messages[-1]["content"])
            # num_ctx is sized from the full built prompt, every added line included.
            self.assertGreaterEqual(call.options["num_ctx"], ladder._need(call.messages, call.unit_text))
        # An answer that repeats the description or audience words is not a copied reference.
        self.assertFalse(builder.reference_echo(f"{self.ABOUT}: Clima en {{0}}", req.english, req.references))
        self.assertFalse(builder.reference_echo(self.AUDIENCE, req.english, req.references))

        # Batch: the product lines once at the top, the tone, note and block under the string.
        batch = FakeBackend(["ok"])
        LadderEngine(batch).translate_many([req, dataclasses.replace(req)])
        text = batch.calls[0].messages[-1]["content"]
        self.assert_all_four(text)
        self.assertEqual(text.count("About the product:"), 1)

        # The Chinese template, from the same request context.
        encoded = en.encode(units.plan(req.parsed, "es-MX").units()[0].items, md.ModeConfig(req.mode, req.kind_modes))
        zh = builder.IndexTranslateAdapter().messages(
            builder.PromptInput(encoded, "es-MX", req.context, references=req.references))[0]["content"]
        self.assert_all_four(zh)

        # ICU branches and split sentences of an ARB string with the same context: each part sees all four.
        # The ARB placeholder metadata replaces the bundle comment here, so the note on {city} reads "trail spots".
        ctx = {k: v for k, v in req.context.items() if k != element_notes.COMMENT_KEY}
        ctx[element_notes.META_KEY] = json.dumps({"city": {"type": "String", "description": "trail spots"}})
        # The split case drops the placeholder until the ladder splits the string into sentences.
        for english, split, script in (("{count, plural, one{# spot in {city}} other{# spots in {city}}}", 200,
                                        ["ok"]),
                                       ("Rain at {city} today. Then sun for the whole long afternoon.", 10,
                                        ["drop", "drop", "drop", "ok"])):
            with self.subTest(english=english):
                parts = FakeBackend(script)
                LadderEngine(parts, split_chars=split).translate(dataclasses.replace(
                    ec.request(english, "arb", locale="es-MX", context=ctx), references=req.references,
                    show_whole=True))
                sent = [c.messages[-1]["content"] for c in parts.calls]
                # More than one part was asked for, so the branch or sentence prompts were really built.
                self.assertGreater(sum(1 for t in sent if "whole English message" in t), 1)
                for text in sent:
                    # Product lines, tone, neighbor and the whole message go with every part.
                    self.assertIn(f"About the product: {self.ABOUT}", text)
                    self.assertIn(f"Its users: {self.AUDIENCE}", text)
                    self.assertIn(self.TONE, text)
                    self.assertIn('"Sunny" = "Soleado"', text)
                    # Only a real part (smaller than the message) is shown the whole message.
                    # (The source line shows stand-ins, so the whole split string is told by its two sentences.)
                    source = text.split("English source string:\n")[1]
                    if not ("Rain at" in source and "Then sun" in source):
                        self.assertIn("whole English message", text)
                # The placeholder note goes only with the parts that hold {city}, and at least one does.
                self.assertTrue(any("trail spots" in text for text in sent))


if __name__ == "__main__":
    unittest.main()
