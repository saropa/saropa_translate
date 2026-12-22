"""Tests for the one automatic-pick rule shared by the pick and the Engines upgrade check (D7).

Mock registries only for the rule; one table reads the tracked registry (read only) to pin the decision.
No Ollama, no card, no model, no network.
"""
import _isolation  # noqa: F401  (must be first: temp settings, no network)

import unittest

from hub.models import model_choice, model_pick


def version(tag: str, need: float | None, stamp: bool = True) -> dict:
    """One registry version row; ``stamp`` False makes it unrunnable by the old pipeline."""
    row = {"tag": tag, "size": "5.0 GB", "vram_need_gb": {"value": need, "source": "estimate"}}
    if stamp:
        row["stamp"] = tag.replace(":", "_") + "_local"
    return row


def model(model_id: str, family: str, replaces: list[str], *versions: dict, engine: str = "ollama") -> dict:
    """One registry model."""
    return {"id": model_id, "family": family, "replaces": replaces, "engine": engine, "versions": list(versions)}


# An old line (big, mid, small), a newer line (mid, small), and rows that are never candidates:
# no stamp, unknown need, another engine.
MODELS = [
    model("old", "old", [], version("old:big", 11.0), version("old:mid", 6.7), version("old:small", 3.6)),
    model("new", "new", ["old"], version("new:mid", 5.5), version("new:small", 3.0)),
    model("huge", "huge", ["new"], version("huge:27b", 17.0, stamp=False)),
    model("blank", "blank", [], version("blank:1b", None)),
    model("other", "other", [], version("other:7b", 4.0), engine="nllb"),
]


class RuleTests(unittest.TestCase):
    """Latest generation that fits, then the largest version in it."""

    def test_only_stamped_sized_ollama_versions_are_candidates(self):
        """No stamp, no need or another engine: not a candidate (the old pipeline cannot run it)."""
        self.assertEqual([c.tag for c in model_choice.candidates(MODELS)],
                         ["old:big", "old:mid", "old:small", "new:mid", "new:small"])

    def test_table_by_card_size(self):
        """Card size to pick: the newest line that fits wins even when an older line has a bigger fit."""
        table = ((None, None), (2.0, None), (3.0, "new:small"), (5.4, "new:small"), (5.5, "new:mid"),
                 (11.0, "new:mid"), (40.0, "new:mid"))
        for gb, expected in table:
            with self.subTest(gb=gb):
                got = model_choice.best(MODELS, gb)
                self.assertEqual(got.tag if got else None, expected)

    def test_older_line_is_used_when_the_newer_one_does_not_fit(self):
        """A line whose smallest version is too big for the card is skipped."""
        models = [model("old", "old", [], version("old:big", 11.0), version("old:small", 3.6)),
                  model("new", "new", ["old"], version("new:big", 9.0))]
        self.assertEqual(model_choice.best(models, 8.0).tag, "old:small")
        self.assertEqual(model_choice.best(models, 9.0).tag, "new:big")

    def test_smallest_is_the_fallback(self):
        """When nothing fits the smallest need is named; no candidates gives None."""
        self.assertEqual(model_choice.smallest(MODELS).tag, "new:small")
        self.assertIsNone(model_choice.smallest([]))


class UsableMemoryTests(unittest.TestCase):
    """The pick fits a model to the memory the load can really get, not the card's total."""

    def test_literals_match_their_owners(self):
        """One truth: the headroom is the load gate's, the desktop share is the llama.cpp planner's."""
        from hub.engines import ollama
        from hub.engines.llamacpp import fit
        self.assertEqual(model_choice.LOAD_HEADROOM_GB, ollama.VRAM_HEADROOM / ollama.GIB)
        self.assertEqual(model_choice.DESKTOP_RESERVE_GB, fit.DESKTOP_RESERVE_GB)

    def test_usable_is_total_minus_desktop_and_headroom(self):
        """8 GiB gives 6.5; unknown stays unknown; a tiny card gives 0, never negative."""
        self.assertEqual(model_choice.usable_gb(8.0), 6.5)
        self.assertIsNone(model_choice.usable_gb(None))
        self.assertEqual(model_choice.usable_gb(1.0), 0.0)

    def test_a_model_the_load_would_refuse_is_not_picked(self):
        """A 6.7 GB need on an 8 GB card passes the total but not the free memory: the pick takes the smaller one."""
        models = [model("old", "old", [], version("old:mid", 6.7), version("old:small", 3.6))]
        self.assertEqual(model_choice.best(models, 8.0).tag, "old:mid")
        self.assertEqual(model_pick.pick(models, {}, vram_gb=8.0).tag, "old:small")
        self.assertEqual(model_pick.pick(models, {}, vram_gb=10.0).tag, "old:mid")

    def test_no_card_size_is_not_reduced(self):
        """The no-GPU size is a model's own need, so the default model is still chosen without a card."""
        meta = {"no_gpu_default": "new:mid"}
        self.assertEqual(model_pick.pick(MODELS, meta, vram_gb=None).tag, "new:mid")


class PickTests(unittest.TestCase):
    """The pick applies the rule, and the no-card case applies it with the default's assumed size."""

    def test_no_card_uses_the_default_literal_through_the_rule(self):
        """Unreadable or zero memory: the assumed size is the registry default's own need, so it is that model."""
        meta = {"no_gpu_default": "new:mid"}
        for gb in (None, 0.0):
            with self.subTest(gb=gb):
                got = model_pick.pick(MODELS, meta, vram_gb=gb)
                self.assertEqual((got.tag, got.source), ("new:mid", "no_gpu"))

    def test_no_card_without_a_usable_default_is_refused(self):
        """A registry defect is raised, not guessed around."""
        for meta in ({}, {"no_gpu_default": "missing:1b"}):
            with self.subTest(meta=meta), self.assertRaises(ValueError):
                model_pick.pick(MODELS, meta, vram_gb=None)

    def test_card_too_small_takes_the_smallest(self):
        """Below every need the pick is the smallest, with the reason in the note."""
        got = model_pick.pick(MODELS, {}, vram_gb=1.0)
        self.assertEqual(got.tag, "new:small")
        self.assertIn("below smallest", got.note)

    def test_pin_and_selection_still_win(self):
        """Pin first, then the stored choice, whatever the card says."""
        sel = {"model": "old", "version": "old:big"}
        self.assertEqual(model_pick.pick(MODELS, {}, vram_gb=40.0, selection=sel).tag, "old:big")
        self.assertEqual(model_pick.pick(MODELS, {}, vram_gb=40.0, selection=sel, pin="old:small").tag, "old:small")


class TrackedRegistryTests(unittest.TestCase):
    """The decision itself, read from the tracked registry."""

    def test_pick_by_card_size(self):
        """0 and unreadable give the registry's no-GPU default; the rest follow the rule."""
        models, meta = model_pick.load()
        table = ((None, "qwen3.5:9b"), (0.0, "qwen3.5:9b"), (4.0, "qwen3.5:4b"), (6.0, "qwen3.5:4b"), (7.0, "qwen3.5:9b"),
                 (8.0, "qwen3.5:9b"), (12.0, "qwen3.5:9b"), (16.0, "qwen3.5:9b"), (24.0, "qwen3.5:9b"))
        for gb, expected in table:
            with self.subTest(gb=gb):
                self.assertEqual(model_pick.pick(models, meta, vram_gb=gb).tag, expected)
        self.assertEqual(meta["no_gpu_default"], "qwen3.5:9b")

    def test_hy_mt3_is_listed_but_never_picked(self):
        """No cache stamp and no measured memory need: not a candidate at any card size."""
        models, _meta = model_pick.load()
        tag = "hf.co/tencent/Hy-MT3-7B-GGUF:Q4_K_M"
        self.assertIn(tag, [v["tag"] for m in models for v in m["versions"]])
        self.assertNotIn(tag, [c.tag for c in model_choice.candidates(models)])


if __name__ == "__main__":
    unittest.main()
