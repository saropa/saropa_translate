"""Placeholder metadata in the prompt ("What the elements hold:"): ARB placeholders and VS Code comments.

Covers the single prompt, tag and sentinel forms, ICU branches, split
sentences, retries, batches, the second adapter, num_ctx growth and the run
plan that fills the request context. Every model call goes to the scripted
fake backend.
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

sys.path.insert(0, str(_hub_env.fixture_dir("engine")))
sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import engine_cases as ec  # noqa: E402
import write_project as wp  # noqa: E402
from hub.engines import settings as es  # noqa: E402
from hub.engines.fake import FakeBackend  # noqa: E402
from hub.prompts import builder, element_notes, units  # noqa: E402
from hub.prompts import encode as en  # noqa: E402
from hub.prompts import modes as md  # noqa: E402
from hub.spans import parse  # noqa: E402
from hub.translate import runner  # noqa: E402
from hub.write.commit import ProjectRef  # noqa: E402
from hub.translate.ladder import LadderEngine  # noqa: E402

PLACEHOLDERS = json.dumps({"name": {"type": "String", "example": "Math"}, "count": {"type": "int"}})
CONTEXT = {element_notes.META_KEY: PLACEHOLDERS}
NAME_NOTE = '{name}: type String, sample value "Math"'
LABEL = "What the elements hold:"


def prompts(backend: FakeBackend) -> list[str]:
    """The user message of every call the backend received."""
    return [call.messages[-1]["content"] for call in backend.calls]


def encoded(english: str, mode: str = "raw", profile: str = "arb") -> en.Encoded:
    """The top unit of *english*, encoded in one mode."""
    return en.encode(units.plan(parse(english, profile), "de").unit.items, md.ModeConfig(mode, {}))


def translate(english: str, script, context=CONTEXT, **kw) -> FakeBackend:
    """Run one ARB string through the ladder; the backend holds the calls."""
    backend = FakeBackend(list(script))
    split = kw.pop("split_chars", 200)
    LadderEngine(backend, split_chars=split).translate(ec.request(english, "arb", context=context, **kw))
    return backend


class NotesTests(unittest.TestCase):
    """The line itself."""

    def test_type_and_sample_with_copy_instruction(self):
        """Type and sample are named, and the model is told to keep the element."""
        line = element_notes.notes(CONTEXT, encoded("Open {name}"))
        self.assertEqual(line, f"{NAME_NOTE}. {element_notes.KEEP_ELEMENT}")

    def test_type_alone_has_no_sample_sentence(self):
        """Nothing about samples when there is none."""
        self.assertEqual(element_notes.notes(CONTEXT, encoded("{count} items")), "{count}: type int.")

    def test_stand_in_forms(self):
        """Sentinel mode names the stand-in the model sees, never the original."""
        line = element_notes.notes(CONTEXT, encoded("Open {name}", "sentinel"))
        self.assertTrue(line.startswith('ZZ0ZZ: type String'))
        self.assertNotIn("{name}", line)

    def test_bad_or_unrelated_metadata_is_left_out(self):
        """Unreadable JSON, a non-object, or no matching element: no line."""
        for raw in ("{nope", "[1]", '{"other":{"type":"int"}}', '{"name":"x"}', '{"name":{}}'):
            with self.subTest(raw=raw):
                self.assertEqual(element_notes.notes({element_notes.META_KEY: raw}, encoded("Open {name}")), "")

    def test_comment_routing(self):
        """A comment naming a placeholder explains elements; any other comment says where the string appears."""
        naming = element_notes.meta_context({"comment": "{0} is a rule set"})
        self.assertEqual((naming["where"], naming[element_notes.COMMENT_KEY]), ("", "{0} is a rule set"))
        general = element_notes.meta_context({"comment": "Button label"})
        self.assertEqual(general["where"], "Button label")
        self.assertNotIn(element_notes.COMMENT_KEY, general)
        line = element_notes.notes(naming, encoded("Use {0}", "sentinel", "vscode_l10n"))
        self.assertEqual(line, "ZZ0ZZ is a rule set")
        self.assertEqual(element_notes.notes(naming, encoded("Save", profile="vscode_l10n")), "")


class PathTests(unittest.TestCase):
    """Every request path carries the line."""

    def test_single_and_retry(self):
        """The first prompt and the retry both hold the note."""
        sent = prompts(translate("Open {name}", ["drop", "ok"]))
        self.assertEqual(len(sent), 2)
        for text in sent:
            self.assertIn(f"{LABEL} {NAME_NOTE}", text)

    def test_icu_branches_name_only_their_elements(self):
        """A branch holding {name} gets its note; a branch without it gets none."""
        sent = prompts(translate("{count, plural, one{One file in {name}} other{Many files}}", ["ok"]))
        with_name = [t for t in sent if "One file in" in t.split("English source string:")[1]]
        without = [t for t in sent if t.split("English source string:")[1].strip() == "Many files"]
        self.assertTrue(with_name and without)
        self.assertIn(NAME_NOTE, with_name[0])
        self.assertNotIn(LABEL, without[0])

    def test_sentence_split(self):
        """Each split sentence carries the note of its own placeholder only."""
        sent = prompts(translate("Open {name} now. Then close every window.", ["drop", "drop", "drop", "ok"],
                                 split_chars=10))
        parts = {t.split("English source string:\n")[1]: t for t in sent}
        self.assertIn(NAME_NOTE, parts["Open {name} now."])
        self.assertNotIn(LABEL, parts["Then close every window."])

    def test_batch(self):
        """A batch lists the note under its own string only."""
        backend = FakeBackend(["ok"])
        LadderEngine(backend).translate_many([ec.request("Open {name}", "arb", context=CONTEXT),
                                              ec.request("Save", "arb", context=CONTEXT)])
        text = prompts(backend)[0]
        first, second = text.split("String 1:")[1].split("String 2:")
        self.assertIn(NAME_NOTE, first)
        self.assertNotIn(LABEL, second)

    def test_index_translate_adapter(self):
        """The second adapter words it among its notes."""
        content = builder.IndexTranslateAdapter().messages(
            builder.PromptInput(encoded("Open {name}"), "de", CONTEXT))[0]["content"]
        self.assertIn(NAME_NOTE, content)

    def test_num_ctx_grows_with_long_notes(self):
        """A note too long for the set num_ctx raises it."""
        long = json.dumps({"name": {"description": "word " * 3000}})
        backend = translate("Open {name}", ["ok"], context={element_notes.META_KEY: long})
        self.assertGreater(backend.calls[0].options["num_ctx"], 4096)


class PlanTests(unittest.TestCase):
    """The run plan fills the context from the English file."""

    def setUp(self):
        """A temp folder for one synthetic project."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def first_prompts(self, project) -> tuple[dict, dict]:
        """(work item by key, first prompt by key) of a German run plan."""
        plan = runner.plan_run(project, locales=["de"], settings=es.resolve({}),
                               model_for=lambda _l: "fake-model:9b")
        items = {i.key: i for i in plan.items}
        out = {}
        for key, item in items.items():
            backend = FakeBackend(["ok"])
            LadderEngine(backend).translate(item.request)
            out[key] = prompts(backend)[0]
        return items, out

    def test_arb_metadata_reaches_the_prompt(self):
        """@key description and placeholders end up in the built messages and in the token estimate."""
        project = wp.make_project(self.tmp, {"a": "Open"}, {"de": {}})
        root = project.root
        data = {"@@locale": "en", "a": "Open {name}",
                "@a": {"description": "A button", "placeholders": {"name": {"type": "String", "example": "Math"}}},
                "b": "Save {name}"}
        (root / "l10n" / "app_en.arb").write_text(json.dumps(data), encoding="utf-8")
        config = root / ".saropa/translate" / "config.json"
        cfg = json.loads(config.read_text(encoding="utf-8"))
        # The synthetic project is a VS Code bundle; point its one resource at the ARB file instead.
        cfg["locales"] = ["de"]
        cfg["resources"] = [{"name": wp.RESOURCE, "adapter": "arb", "source": "l10n/app_en.arb",
                             "pattern": "l10n/app_{file_tag}.arb"}]
        config.write_text(json.dumps(cfg), encoding="utf-8")
        items, sent = self.first_prompts(ProjectRef.load(root, "synthetic", backup_root=self.tmp / "backups"))
        self.assertIn("Where it appears: A button", sent["a"])
        self.assertIn(NAME_NOTE, sent["a"])
        self.assertNotIn(LABEL, sent["b"])
        self.assertGreater(items["a"].est_prompt_tokens, items["b"].est_prompt_tokens + 10)

    def test_vscode_comments_reach_the_prompt(self):
        """A comment naming a placeholder fills the elements line; a general one says where the string appears."""
        english = {"a": {"message": "Use {0}", "comment": ["{0} is a rule set name"]},
                   "b": {"message": "Save", "comment": "Button label"}}
        _items, sent = self.first_prompts(wp.make_project(self.tmp, english, {"de": {}}))
        self.assertIn(f"{LABEL} {{0}} is a rule set name", sent["a"])
        self.assertNotIn("Where it appears", sent["a"])
        self.assertIn("Where it appears: Button label", sent["b"])


if __name__ == "__main__":
    unittest.main()
