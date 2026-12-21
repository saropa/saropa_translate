"""Model profiles (hub.prompts.profiles): selection by tag, exact message shape, no change for other models,
and the hub run path matching the benchmark adapters. Fakes only: no model, no server, no network.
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

from bench import adapters as bench_adapters  # noqa: E402
from bench import locales as bench_locales  # noqa: E402
from hub.engines import base as eb  # noqa: E402
from hub.engines import ollama  # noqa: E402
from hub.engines import settings as es  # noqa: E402
from hub.prompts import builder, languages, profiles, units  # noqa: E402
from hub.prompts import encode as en  # noqa: E402
from hub.prompts import modes as md  # noqa: E402
from hub.spans import parse  # noqa: E402
from hub.translate import ladder, loading  # noqa: E402

INDEX = "hf.co/IndexTeam/Index-Translate-9B-GGUF:Q4_K_M"
HY3 = "hf.co/tencent/Hy-MT3-7B-GGUF:Q4_K_M"
HY2 = "hf.co/unsloth/Hy-MT2-7B-GGUF:Q4_K_M"
QWEN = "qwen3.5:9b"


def encoded(text: str, mode: str = "native") -> en.Encoded:
    """*text* as the model sees it under *mode* (the hub's own encoder)."""
    return en.encode(units.plan(parse(text, "generic"), "de").unit.items, md.ModeConfig(mode, {}))


def hub_messages(adapter: str, text: str, locale: str = "de", **kw) -> list[dict]:
    """The hub adapter's messages for one unit of *text*."""
    return builder.get_adapter(adapter).messages(builder.PromptInput(encoded(text), locale, kw.pop("context", {}), **kw))


class SelectionTests(unittest.TestCase):
    """The profile is found by the model tag, whatever its case, and only for these families."""

    def test_known_tags(self):
        """Each benchmarked tag finds its own profile and adapter."""
        self.assertIs(profiles.profile_for(INDEX), profiles.INDEX_TRANSLATE)
        self.assertIs(profiles.profile_for(HY3), profiles.HY_MT3)
        self.assertIs(profiles.profile_for(HY2), profiles.HY_MT2)
        self.assertIs(profiles.profile_for(INDEX.upper()), profiles.INDEX_TRANSLATE)
        self.assertEqual([profiles.profile_for(t).adapter for t in (INDEX, HY3, HY2)],
                         ["index_translate", "hy_mt3", "hy_mt2"])
        for profile in profiles.PROFILES:
            self.assertIn(profile.adapter, builder.ADAPTERS)

    def test_other_models_have_none(self):
        """A model without a profile is not matched, including near names and empty input."""
        for tag in (QWEN, "qwen3:8b", "translategemma:4b", "qwen4-35b-a3b@llama.cpp", "hy-mt", "", None):
            self.assertIsNone(profiles.profile_for(tag), tag)

    def test_bench_candidates_use_the_profile_values(self):
        """The benchmark's sampling, context floor and thinking flag are the profile's, not copies."""
        cands = bench_adapters.CANDIDATES
        self.assertEqual(cands["B"].options, dict(profiles.INDEX_TRANSLATE.options))
        self.assertEqual(cands["H"].options, dict(profiles.HY_MT3.options))
        self.assertEqual(cands["H"].adapter.min_num_ctx, profiles.HY_MT3.min_num_ctx)
        self.assertEqual(cands["H"].options, {"temperature": 0.7, "top_p": 0.6, "top_k": 20, "repeat_penalty": 1.05})
        self.assertEqual(profiles.HY_MT3.min_num_ctx, 8192)
        self.assertFalse(cands["H"].adapter.send_think)
        # Every candidate's tag resolves to the profile its adapter belongs to.
        for cid, profile in (("B", profiles.INDEX_TRANSLATE), ("H", profiles.HY_MT3), ("C", profiles.HY_MT2)):
            self.assertIs(profiles.profile_for(cands[cid].model), profile, cid)


class MessageShapeTests(unittest.TestCase):
    """Exact messages: roles, wrapper and language name."""

    def test_index_translate_bare_string(self):
        """One user message, no system message, Chinese template and Chinese language name.

        A string with nothing to constrain still gets the constrained template (native mode, the format the
        model was rated in), with the constraints block left out.
        """
        self.assertEqual(hub_messages("index_translate", "Save changes"), [
            {"role": "user", "content": "请将以下英语软件界面文本翻译成德语，并且严格遵循所有约束要求。\n【源文】\nSave changes\n"
                                        "只输出译文，不要有任何额外说明。"}])

    def test_index_translate_constrained(self):
        """A unit with a placeholder gets the card's constrained template, source block and closing line."""
        msgs = hub_messages("index_translate", "Hello {name}")
        self.assertEqual([m["role"] for m in msgs], ["user"])
        self.assertEqual(msgs[0]["content"], "\n".join([
            "请将以下英语软件界面文本翻译成德语，并且严格遵循所有约束要求。", "【源文】", "Hello {name}", "【约束要求】",
            "1. 【硬性要求】以下占位符和标记必须原样保留，不得翻译、修改、增加或删除，出现次数与源文相同：{name}（1次）",
            "只输出译文，不要有任何额外说明。"]))

    def test_hy_mt3_bare_string(self):
        """One user message, English wrapper, English language name, the structured-data form (native mode)."""
        self.assertEqual(hub_messages("hy_mt3", "Save changes"), [
            {"role": "user", "content": "\n".join([
                "Translate the following software interface text into German.",
                "Translate only the user-facing text. Never translate or alter code tags, keys or variable "
                "placeholders.",
                "Only output the translated result without any additional explanation:", "", "Save changes"])}])

    def test_hy_mt3_structured_data_form(self):
        """A placeholder moves to the structured-data form: opening, rule, element line, closing, blank, source."""
        msgs = hub_messages("hy_mt3", "Hello {name}", output=builder.STRUCTURED)
        self.assertEqual([m["role"] for m in msgs], ["user"])
        lines = msgs[0]["content"].split("\n")
        self.assertEqual(lines[0], "Translate the following software interface text into German.")
        self.assertTrue(lines[1].startswith("Translate only the user-facing text."))
        self.assertTrue(lines[2].startswith("Keep these elements exactly, each as often as in the source: {name}"))
        self.assertEqual(lines[-4:], ['Answer as JSON: {"translation": "..."}',
                                      "Only output the translated result without any additional explanation:", "",
                                      "Hello {name}"])

    def test_hy_mt2_uses_chinese_wording_and_names(self):
        """Hy-MT2: the Chinese structured-data wording and the Chinese language name."""
        self.assertEqual(hub_messages("hy_mt2", "Save changes"), [
            {"role": "user", "content": "\n".join([
                "请将以下软件界面文本翻译为德语。", "只翻译用户可见的文字；代码标记、键名和变量占位符不得翻译、修改、增加或删除。",
                "只需要输出翻译后的结果，不要额外解释：", "", "Save changes"])}])

    def test_project_language_name_wins(self):
        """The project's own name for a locale still reaches the prompt (English name for Hy-MT3)."""
        text = hub_messages("hy_mt3", "Save", context={"language": "Austrian German"})[0]["content"]
        self.assertIn("into Austrian German.", text)

    def test_language_name_uses_the_hub_tables(self):
        """One name table: the benchmark's Chinese names are the hub's, for every benchmark locale."""
        for tag in bench_locales.ALL_LOCALES:
            self.assertEqual(bench_locales.CHINESE_NAMES[tag], languages.name(tag, languages.CHINESE_NAMES), tag)
            self.assertEqual(profiles.language_name(profiles.INDEX_TRANSLATE, tag), bench_locales.CHINESE_NAMES[tag])
            self.assertEqual(profiles.language_name(profiles.HY_MT3, tag), languages.name(tag), tag)


class NoChangeTests(unittest.TestCase):
    """A model without a profile keeps today's behavior byte for byte."""

    def test_plan_of_an_unprofiled_model_is_the_old_plan(self):
        """Adapter ``default``, the global modes, no extra options, think untouched, the setting's window."""
        settings = es.EngineSettings()
        for tag in (QWEN, "qwen3:8b", "translategemma:4b"):
            plan = settings.plan_for(tag)
            self.assertEqual((plan.adapter, plan.modes, plan.structured, dict(plan.options), plan.min_num_ctx,
                              plan.send_think),
                             ("default", md.from_mapping(settings.modes, md.ModeConfig()), False, {}, 0, True), tag)
            self.assertEqual(settings.num_ctx_for(tag), settings.num_ctx)

    def test_request_of_an_unprofiled_model_is_the_old_request(self):
        """The options pass through unchanged and ``think`` is still sent."""
        settings = es.EngineSettings()
        options = {"num_ctx": 2048, "temperature": 0.1, "seed": 42}
        req = ladder.request_for("Save", parse("Save", "generic"), "de", model=QWEN, plan=settings.plan_for(QWEN),
                                 options=options)
        self.assertEqual(dict(req.options), options)
        self.assertTrue(req.send_think)
        call = eb.ModelCall(QWEN, (), req.options, False, "10m")
        self.assertEqual(ollama.chat_body(call, True)["think"], False)

    def test_default_adapter_messages_are_unchanged(self):
        """The generic adapter still sends a system message and an English user message."""
        msgs = hub_messages("default", "Save changes")
        self.assertEqual([m["role"] for m in msgs], ["system", "user"])
        self.assertEqual(msgs[0]["content"], builder.SYSTEM)

    def test_batch_wording_is_the_default_adapters_only(self):
        """No profile adapter can word a batch; the ladder sends those models one string per request."""
        self.assertEqual(builder.BATCH_ADAPTERS, ("default",))
        for profile in profiles.PROFILES:
            self.assertFalse(profile.batch)


class RunPathTests(unittest.TestCase):
    """The hub run path applies the profile: adapter, mode, sampling, window, thinking flag, log lines."""

    def test_index_translate_plan(self):
        """Native mode, the card's greedy sampling, thinking field kept (the card asks for thinking off)."""
        settings = es.EngineSettings()
        plan = settings.plan_for(INDEX)
        self.assertEqual((plan.adapter, plan.modes.base, dict(plan.options), plan.send_think),
                         ("index_translate", "native", {"temperature": 0.0}, True))
        req = ladder.request_for("Save", parse("Save", "generic"), "de", model=INDEX, plan=plan,
                                 options={"num_ctx": 2048, "temperature": 0.1, "seed": 42})
        self.assertEqual(dict(req.options), {"num_ctx": 2048, "temperature": 0.0, "seed": 42})
        call = eb.ModelCall(INDEX, (), req.options, False, "10m", send_think=req.send_think)
        self.assertEqual(ollama.chat_body(call, True)["think"], False)

    def test_hy_mt3_plan(self):
        """Card sampling, a window of at least 8192, and no ``think`` field in the request."""
        settings = es.EngineSettings()
        plan = settings.plan_for(HY3)
        self.assertEqual(plan.adapter, "hy_mt3")
        req = ladder.request_for("Save", parse("Save", "generic"), "de", model=HY3, plan=plan,
                                 options={"num_ctx": 2048, "temperature": 0.1, "seed": 42})
        self.assertEqual(dict(req.options), {"num_ctx": 8192, "temperature": 0.7, "seed": 42, "top_p": 0.6,
                                             "top_k": 20, "repeat_penalty": 1.05})
        call = eb.ModelCall(HY3, (), req.options, False, "10m", send_think=req.send_think)
        self.assertNotIn("think", ollama.chat_body(call, True))
        self.assertEqual(settings.num_ctx_for(HY3), 8192)
        # A larger setting is kept.
        self.assertEqual(es.resolve({"num_ctx": 16384}).num_ctx_for(HY3), 16384)

    def test_the_persons_choices_still_win(self):
        """A per-model adapter or modes setting, and an ``adapters`` pattern, override the profile."""
        own = es.resolve({"per_model": {INDEX: {"adapter": "default", "modes": {"base": "tag"}}}}).plan_for(INDEX)
        self.assertEqual((own.adapter, own.modes.base), ("default", "tag"))
        pat = es.resolve({"adapters": {"*Index-Translate*": "default"}}).plan_for(INDEX)
        self.assertEqual(pat.adapter, "default")
        # A project's placeholder_modes block applies last.
        proj = es.EngineSettings().plan_for(INDEX, {"base": "sentinel"})
        self.assertEqual(proj.modes.base, "sentinel")

    def test_step_down_drops_the_left_models_sampling(self):
        """Stepping from Hy-MT3 to an unprofiled model removes the card's sampling and restores the temperature."""
        settings = es.EngineSettings()
        plan = settings.plan_for(HY3)
        req = ladder.request_for("Save", parse("Save", "generic"), "de", model=HY3, plan=plan,
                                 options={"num_ctx": 2048, "temperature": 0.1, "seed": 42})

        import dataclasses as dc  # noqa: PLC0415

        @dc.dataclass(frozen=True)
        class Work:
            """A stand-in work item; ``retarget`` replaces its request."""

            request: eb.TranslateRequest
        moved = loading.retarget(Work(req), loading.Loaded(HY3, QWEN, 2048), settings, None).request
        self.assertEqual(dict(moved.options), {"num_ctx": 2048, "temperature": 0.1, "seed": 42})
        self.assertTrue(moved.send_think)
        self.assertEqual(moved.adapter, "default")

    def test_log_lines(self):
        """The run log names the model and format; a batch ask names the mode and the reason in plain words."""
        self.assertEqual(profiles.describe(QWEN, profiles.profile_for(QWEN), 5), [])
        quiet = profiles.describe(INDEX, profiles.INDEX_TRANSLATE, 1)
        self.assertEqual(len(quiet), 1)
        self.assertIn(INDEX, quiet[0])
        loud = profiles.describe(HY3, profiles.HY_MT3, 5)
        self.assertEqual(len(loud), 2)
        self.assertIn(HY3, loud[1])
        self.assertIn("one string per request", loud[1])
        self.assertIn("native", loud[1])
        self.assertIn("batches of 5", loud[1])


class BenchHubParityTests(unittest.TestCase):
    """The benchmark adapter and the hub adapter send the same message for the same input."""

    CASES = ("Save changes", "Settings", "Hello {name}", "Open https://example.org/a now")
    # Strings with no fixed element: nothing in the message is worded by the two code bases separately.
    BARE = ("Save changes", "Settings")

    def _bench(self, cid: str, text: str, locale: str = "de", output: str = "plain") -> list[dict]:
        """The benchmark's messages for candidate *cid* in its default (native) mode."""
        cand = bench_adapters.CANDIDATES[cid]
        return cand.adapter.build(cand.model, {}, {"english": text}, locale, cand.adapter.default_mode,
                                  output).body["messages"]

    def test_identical_messages(self):
        """Plain and placeholder strings, in several languages, for all three profiled models."""
        for cid, adapter in (("B", "index_translate"), ("H", "hy_mt3"), ("C", "hy_mt2")):
            for locale in ("de", "ja", "ar", "zh"):
                for text in self.CASES:
                    for output in (builder.PLAIN, builder.STRUCTURED):
                        with self.subTest(cand=cid, locale=locale, text=text, output=output):
                            hub = hub_messages(adapter, text, locale, output=output)
                            bench = self._bench(cid, text, locale, output)
                            # Element descriptions are the one wording the two code bases still own separately;
                            # a string without elements has none, so it must match exactly. With a placeholder
                            # the lead and the closing lines must match and the source must be the same string.
                            if text in self.BARE:
                                self.assertEqual(hub, bench)
                            else:
                                self.assertEqual([m["role"] for m in hub], [m["role"] for m in bench])
                                h, b = hub[0]["content"].split("\n"), bench[0]["content"].split("\n")
                                self.assertEqual((h[0], h[-1]), (b[0], b[-1]))

    def test_constrained_index_translate_is_identical(self):
        """Index-Translate with a brace placeholder: the whole message matches, byte for byte."""
        self.assertEqual(hub_messages("index_translate", "Hello {name}"), self._bench("B", "Hello {name}"))


    # -- edge spaces and plurals (hardening: the shared wording and what the hub really sends) ---------
    EDGE = ("  Save changes", "Settings  ", " Open file ")
    PLURAL = "{count, plural, one{# file} other{# files}}"

    @staticmethod
    def _hub_raw(adapter: str, text: str, locale: str = "de") -> list[dict]:
        """The hub adapter's messages for *text* sent exactly as it is (edges kept), the way the benchmark sends it."""
        enc = en.encode(parse(text, "generic").items, md.ModeConfig("native", {}))
        return builder.get_adapter(adapter).messages(builder.PromptInput(enc, locale, {}))

    def test_edge_space_strings_are_identical_for_all_three_models(self):
        """A source with an edge space gets the same keep-the-spaces line in the hub and in the benchmark."""
        for cid, adapter in (("B", "index_translate"), ("H", "hy_mt3"), ("C", "hy_mt2")):
            for locale in ("de", "ja", "zh"):
                for text in self.EDGE:
                    with self.subTest(cand=cid, locale=locale, text=text):
                        hub = self._hub_raw(adapter, text, locale)
                        self.assertEqual(hub, self._bench(cid, text, locale))
                        # The line itself comes from the profile, once.
                        line = (profiles.INDEX_KEEP_EDGES if cid == "B" else
                                (profiles.HY_MT3_WORDING if cid == "H" else profiles.HY_MT2_WORDING).keep_edges)
                        self.assertEqual(hub[0]["content"].count(line), 1)

    def test_the_hub_cuts_edges_so_a_unit_never_carries_the_line(self):
        """Through the unit planner an edge space never reaches the prompt: code puts it back (units.strip_edges)."""
        for adapter in ("index_translate", "hy_mt3", "hy_mt2"):
            for text in self.EDGE:
                with self.subTest(adapter=adapter, text=text):
                    unit = units.plan(parse(text, "generic"), "de").unit
                    self.assertFalse(profiles.has_edge_space(unit.text))
                    self.assertEqual(hub_messages(adapter, text), hub_messages(adapter, text.strip()))

    def test_plain_strings_stay_identical_and_carry_no_edge_line(self):
        """Plain strings: the same message in both paths and no keep-the-spaces line."""
        for cid, adapter in (("B", "index_translate"), ("H", "hy_mt3"), ("C", "hy_mt2")):
            for text in self.BARE:
                with self.subTest(cand=cid, text=text):
                    msg = hub_messages(adapter, text)
                    self.assertEqual(msg, self._bench(cid, text))
                    for wording in (profiles.HY_MT3_WORDING.keep_edges, profiles.HY_MT2_WORDING.keep_edges,
                                    profiles.INDEX_KEEP_EDGES):
                        self.assertNotIn(wording, msg[0]["content"])

    def test_a_plural_is_never_sent_whole_by_the_hub(self):
        """The hub sends one unit per ICU branch with its own hint; the benchmark's whole-message plural lines
        have no hub input to describe, so the two paths cannot be byte-equal for a plural by design. What must hold:
        no unit text is the ICU message, each branch message carries the branch hint, and the benchmark names forms."""
        level = units.plan(parse(self.PLURAL, "arb"), "de")
        for adapter in ("index_translate", "hy_mt3", "hy_mt2"):
            sent = [u for u in level.units() if u.needs_model]
            self.assertGreaterEqual(len(sent), 1)
            for unit in sent:
                with self.subTest(adapter=adapter, path=unit.path):
                    # The unit as the model sees it (the encoder), never the whole ICU message.
                    enc = en.encode(unit.items, md.ModeConfig("native", {}))
                    self.assertNotIn("plural", enc.text)
                    content = builder.get_adapter(adapter).messages(
                        builder.PromptInput(enc, "de", {}, hint=unit.hint))[0]["content"]
                    self.assertNotIn("plural,", content)
                    self.assertIn(unit.hint, content)
        for cid in ("B", "H", "C"):
            with self.subTest(cand=cid):
                cand = bench_adapters.CANDIDATES[cid]
                body = cand.adapter.build(cand.model, {}, {"english": self.PLURAL, "icu": True}, "de",
                                          cand.adapter.default_mode, "plain").body["messages"]
                self.assertIn("plural", body[0]["content"])


class PromptStampTests(unittest.TestCase):
    """The provenance stamp tells a profiled model's prompt from the generic one without a PROMPT_VERSION bump."""

    def test_stamp_names_profile_and_revision_and_leaves_other_models_alone(self):
        self.assertEqual(profiles.stamp("13", INDEX), "13+index-translate-9b.1")
        self.assertEqual(profiles.stamp("13", HY3), "13+hy-mt3-7b.1")
        self.assertEqual(profiles.stamp("13", HY2), "13+hy-mt2-7b.1")
        # No profile: the plain version, byte for byte.
        self.assertEqual(profiles.stamp("13", QWEN), "13")
        self.assertEqual(profiles.stamp("13", None), "13")

    def test_base_of_gives_the_global_version_back(self):
        for stamped, base in (("13+hy-mt3-7b.1", "13"), ("13", "13"), ("12+index-translate-9b.2", "12")):
            self.assertEqual(profiles.base_of(stamped), base)
        self.assertIsNone(profiles.base_of(None))

    def test_the_global_prompt_version_is_not_bumped(self):
        """A bump would send held texts again on the next run; the stamp carries the change instead."""
        from hub.prompts import PROMPT_VERSION  # noqa: PLC0415
        self.assertEqual(PROMPT_VERSION, "13")

    def test_a_ladder_result_carries_the_stamp(self):
        """A real ladder run on the scripted fake backend: profiled model stamped, unprofiled model plain."""
        import dataclasses as dc  # noqa: PLC0415

        from hub.engines.fake import FakeBackend  # noqa: PLC0415
        from hub.translate.ladder import LadderEngine  # noqa: PLC0415
        sys.path.insert(0, str(_hub_env.fixture_dir("engine")))
        import engine_cases as ec  # noqa: PLC0415
        for model, expected in ((HY3, "13+hy-mt3-7b.1"), (INDEX, "13+index-translate-9b.1"), (QWEN, "13"),
                                ("fake-model:9b", "13")):
            with self.subTest(model=model):
                req = dc.replace(ec.request("Save changes", "generic"), model=model)
                result = LadderEngine(FakeBackend(["ok"])).translate(req)
                self.assertEqual(result.meta["prompt_version"], expected)

    def test_a_job_stamp_carries_the_profile_too(self):
        """``jobs`` re-stamps results with the global version; for a profiled model the profile stays in it."""
        import types  # noqa: PLC0415

        from hub.translate import jobs  # noqa: PLC0415
        cls = next(c for c in vars(jobs).values() if isinstance(c, type) and "_stamped" in vars(c))
        state = types.SimpleNamespace(backend=types.SimpleNamespace(model_digest=lambda model: "d1"))
        for model, expected in ((HY2, "13+hy-mt2-7b.1"), (QWEN, "13")):
            with self.subTest(model=model):
                item = types.SimpleNamespace(request=types.SimpleNamespace(model=model))
                result = eb.TranslateResult("v", [], 1, eb.OK, None, {}, 1, {})
                stamped = cls._stamped(object.__new__(cls), state, item, result)
                self.assertEqual((stamped.meta["prompt_version"], stamped.meta["model_digest"]), (expected, "d1"))

    def test_holding_a_stamped_park_keeps_it_held_like_a_plain_one(self):
        """A held text of a profiled model, stamped or not, is the same prompt for the held rule (no resend)."""
        from hub.engines import base as eb2  # noqa: PLC0415
        from hub.memory._common import value_hash  # noqa: PLC0415
        from hub.prompts import PROMPT_VERSION  # noqa: PLC0415
        from hub.translate import runner  # noqa: PLC0415
        from hub.translate.parking import HOLD_REPEAT  # noqa: PLC0415
        english = "Keep {count} files"
        for version in (PROMPT_VERSION, profiles.stamp(PROMPT_VERSION, HY3)):
            with self.subTest(version=version):
                park = {"source_hash": value_hash(english), "model": HY3, "prompt_version": version,
                        "reason": eb2.REASON_FINDINGS, "hold": HOLD_REPEAT}
                self.assertTrue(runner.held_reason(park, english, HY3))
        # An older global version is still released, stamped or not (the rule is unchanged).
        old = {"source_hash": value_hash(english), "model": HY3, "prompt_version": "11+hy-mt3-7b.1",
               "reason": eb2.REASON_FINDINGS, "hold": HOLD_REPEAT}
        self.assertFalse(runner.held_reason(old, english, HY3))


if __name__ == "__main__":
    unittest.main()
