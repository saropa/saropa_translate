"""Tests for the one ranking behind the automatic model pick and the Engines upgrade check (D7).

Mock registries and mock quality records only: no Ollama, no card, no model, no network. A final
table test reads the tracked registry and quality files (read only) to pin the decision itself.
"""
import _isolation  # noqa: F401  (must be first: temp settings, no network)

import unittest

from hub.engines import upgrade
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


def record(model_id: str, tag: str | None, metric: str, value: float, test_id: str = "t1", date: str = "2026-11-29",
           source: str = "measured", locale: str = "*") -> dict:
    """One quality.v1 record with only the fields the ranking reads."""
    return {"test_id": test_id, "test_date": date, "source": source, "locale": locale, "model_id": model_id,
            "model_tag": tag, "metric": metric, "value": value}


def pair(model_id: str, tag: str, good: float, wrong: float, **kw) -> list[dict]:
    """The good and wrong records of one measurement."""
    return [record(model_id, tag, "good_rate", good, **kw), record(model_id, tag, "wrong_rate", wrong, **kw)]


# A small registry shaped like the real one: an old line (big, mid, small), a newer line (mid, small),
# a model with no stamp and one that needs an unknown amount.
MODELS = [
    model("old", "old", [], version("old:big", 11.0), version("old:mid", 6.7), version("old:small", 3.6)),
    model("new", "new", ["old"], version("new:mid", 5.5), version("new:small", 3.0)),
    model("huge", "huge", ["new"], version("huge:27b", 17.0, stamp=False)),
    model("blank", "blank", [], version("blank:1b", None)),
    model("other", "other", [], version("other:7b", 4.0), engine="nllb"),
]
# Measured like Q1: new:mid best, new:small and old:mid worse; old:big and old:small never measured.
Q = (pair("new", "new:mid", 0.65, 0.056) + pair("new", "new:small", 0.51, 0.144) + pair("old", "old:mid", 0.45, 0.162))
META = {model_choice.MEASURED_KEY: Q, "no_gpu_default": "old:mid"}


def ranked(vram: float | None, meta: dict | None = META, models: list[dict] = MODELS) -> list[str]:
    """The tags the ranking returns for a card, best first."""
    return [c.tag for c in model_choice.rank(models, meta, vram)]


class CandidateTests(unittest.TestCase):
    """What may be ranked at all."""

    def test_only_stamped_sized_ollama_versions(self):
        """No stamp, no need or another engine: not a candidate (the old pipeline cannot run it)."""
        tags = [c.tag for c in model_choice.candidates(MODELS)]
        self.assertEqual(tags, ["old:big", "old:mid", "old:small", "new:mid", "new:small"])


class RankTests(unittest.TestCase):
    """The rule, case by case."""

    def test_without_measurements_the_larger_model_leads(self):
        """No records: need descending, which is the old ladder order."""
        # Inside one line the larger need leads.
        self.assertEqual([t for t in ranked(12.0, {}) if t.startswith("old:")], ["old:big", "old:mid", "old:small"])
        # Across lines, nothing measured: the newer generation first, then the larger need.
        self.assertEqual(ranked(12.0, {}), ["new:mid", "new:small", "old:big", "old:mid", "old:small"])

    def test_measured_best_wins_where_nothing_larger_is_unmeasured(self):
        """On a card the unmeasured big model does not fit, the best measured one leads."""
        self.assertEqual(ranked(8.0)[0], "new:mid")
        # Good rate, then wrong rate: new:small (51%) beats old:mid (45%).
        self.assertEqual(ranked(8.0)[:3], ["new:mid", "new:small", "old:mid"])

    def test_unmeasured_larger_model_keeps_its_place(self):
        """old:big has no figure and needs more than the best measured model: kept ahead (today's result)."""
        self.assertEqual(ranked(12.0)[0], "old:big")
        self.assertEqual(ranked(48.0)[0], "old:big")

    def test_smaller_sibling_is_bounded_by_the_measured_larger_one(self):
        """old:small has no figure but old:mid does: it ranks just below old:mid, so new:small outranks it."""
        got = ranked(4.0)
        self.assertEqual(got, ["new:small", "old:small"])
        self.assertLess(got.index("new:small"), got.index("old:small"))
        self.assertTrue({c.tag: c for c in model_choice.with_evidence(MODELS, Q)}["old:small"].bounded)

    def test_nothing_fits_and_no_card(self):
        """Nothing fits: empty ranking (the pick then names the smallest). No card read: empty too."""
        self.assertEqual(ranked(1.0), [])
        self.assertEqual(ranked(None), [])
        self.assertEqual(model_choice.smallest(MODELS).tag, "new:small")

    def test_only_measured_records_with_both_rates_and_the_exact_tag_count(self):
        """Vendor scores, per-locale records, wrong-only tests, other tags and a lone rate give no figure."""
        junk = (pair("new", "new:mid", 0.99, 0.0, source="vendor")
                + pair("new", "new:mid", 0.99, 0.0, locale="de")
                + [record("new", "new:mid", "wrong_rate", 0.0, test_id="wrong-only")]
                + pair("new", None, 0.99, 0.0))
        found = model_choice.figures_by_test(model_choice.candidates(MODELS), junk)
        self.assertEqual(found, {})

    def test_different_tests_are_not_mixed(self):
        """The test covering the most candidates is the reference; a figure from another test is ignored."""
        other = pair("old", "old:big", 0.99, 0.0, test_id="other-test", date="2026-12-01")
        meta = {model_choice.MEASURED_KEY: Q + other}
        # old:big's 99% sits in a test that covers one model: it earns no figure, so it keeps the larger-model place.
        figures = {c.tag: c.figure for c in model_choice.with_evidence(MODELS, meta[model_choice.MEASURED_KEY])}
        self.assertIsNone(figures["old:big"])
        self.assertEqual(figures["new:mid"].test_id, "t1")

    def test_newest_test_wins_for_one_model(self):
        """A model measured twice uses its newest complete test (when that test is the reference)."""
        older = pair("new", "new:mid", 0.10, 0.9, date="2026-01-01", test_id="t0")
        found = model_choice.figures_by_test(model_choice.candidates(MODELS), Q + older)
        # Both tests are kept per model; the reference test (t1: three models, t0: one) decides the figure used.
        self.assertEqual(set(found), {"t0", "t1"})
        used = {c.tag: c.figure for c in model_choice.with_evidence(MODELS, Q + older)}
        self.assertEqual((used["new:mid"].test_id, used["new:mid"].good), ("t1", 0.65))

    def test_a_model_with_a_newer_test_elsewhere_keeps_its_reference_figure(self):
        """Review fix: a newer test for one model must not drop its figure from the reference test."""
        newer = pair("new", "new:mid", 0.2, 0.5, test_id="t2", date="2026-12-10")
        used = {c.tag: c.figure for c in model_choice.with_evidence(MODELS, Q + newer)}
        self.assertEqual((used["new:mid"].test_id, used["new:mid"].good), ("t1", 0.65))

    def test_bounded_model_ranks_after_every_measured_model(self):
        """Review fix: a ceiling borrowed from a bigger sibling never lifts a model above a measured one."""
        # old:mid is measured at 45%; give new:small 40%: it is measured, so it must stay ahead of bounded old:small
        # even though old:small's ceiling (old:mid's 45%) is higher than new:small's own 40%.
        records = pair("new", "new:mid", 0.65, 0.056) + pair("new", "new:small", 0.40, 0.2) + pair("old", "old:mid", 0.45, 0.162)
        self.assertEqual(ranked(4.0, {model_choice.MEASURED_KEY: records}), ["new:small", "old:small"])

    def test_a_better_new_measurement_changes_the_pick_without_code(self):
        """Recording old:small as best moves it ahead: the pick follows the data."""
        better = Q + pair("old", "old:small", 0.9, 0.01)
        self.assertEqual(ranked(4.0, {model_choice.MEASURED_KEY: better})[0], "old:small")

    def test_outranks(self):
        """A tag outranks the default only when it sits above it; a default outside the ranking loses."""
        ranking = model_choice.rank(MODELS, META, 12.0)
        self.assertTrue(model_choice.outranks(ranking, "new:mid", "old:mid"))
        self.assertFalse(model_choice.outranks(ranking, "new:mid", "old:big"))
        self.assertTrue(model_choice.outranks(ranking, "new:mid", "not-listed:1b"))
        self.assertFalse(model_choice.outranks(ranking, "huge:27b", "old:mid"))


class PickTests(unittest.TestCase):
    """The pick on the mock registry: derived, never a literal list."""

    def test_pick_follows_the_ranking(self):
        """Card by card: the first ranked tag, its measured note when measured, the smallest when none fits."""
        self.assertEqual(model_pick.pick(MODELS, META, vram_gb=8.0).tag, "new:mid")
        self.assertEqual(model_pick.pick(MODELS, META, vram_gb=12.0).tag, "old:big")
        low = model_pick.pick(MODELS, META, vram_gb=1.0)
        self.assertEqual(low.tag, "new:small")
        self.assertIn("below smallest", low.note)
        self.assertIn("measured 65% good, 5.6% wrong", model_pick.pick(MODELS, META, vram_gb=8.0).note)

    def test_no_card_uses_the_registry_default_then_the_second_largest(self):
        """The registry's no-GPU default wins; without one the second-largest model stands in."""
        got = model_pick.pick(MODELS, META, vram_gb=None)
        self.assertEqual((got.tag, got.source), ("old:mid", "no_gpu"))
        self.assertEqual(model_pick.pick(MODELS, {}, vram_gb=None).tag, "old:mid")

    def test_precedence_is_unchanged(self):
        """A pin beats a stored selection, which beats the card; the ranking is never installed-aware."""
        sel = {"model": "old", "version": "old:small"}
        self.assertEqual(model_pick.pick(MODELS, META, vram_gb=8.0, selection=sel).source, "selection")
        self.assertEqual(model_pick.pick(MODELS, META, vram_gb=8.0, selection=sel, pin="new:small").tag, "new:small")

    def test_default_ladder_in_meta_is_ignored(self):
        """A stale ``default_ladder`` key changes nothing: the registry is the only source."""
        stale = dict(META, default_ladder=["old:small"])
        self.assertEqual(model_pick.pick(MODELS, stale, vram_gb=8.0).tag, "new:mid")


class UpgradeAgreesTests(unittest.TestCase):
    """The upgrade check offers only what the pick's ranking puts above the default."""

    @staticmethod
    def replacement(default_tag: str, card_gb: float) -> str | None:
        """The offered replacement tag for a default on a card, from the mock registry."""
        rows = []
        for m in MODELS:
            for v in m["versions"]:
                if not v.get("tag") or m["engine"] != "ollama":
                    continue
                need = v["vram_need_gb"]["value"]
                rows.append({"tag": v["tag"], "family": m["family"], "installed": False, "vram_need_gb": need,
                             "fits": None if need is None else need <= card_gb,
                             "relation": upgrade.relation(MODELS, "old", m["family"])})
        got = upgrade._best_replacement(MODELS, rows, META, upgrade.Card(card_gb), default_tag)
        return got["tag"] if got else None

    def test_pick_is_never_offered_a_replacement(self):
        """The model the pick chooses is never told to upgrade to another candidate."""
        for card in (3.5, 4.0, 6.0, 8.0, 12.0):
            tag = model_pick.pick(MODELS, META, vram_gb=card).tag
            with self.subTest(card=card, tag=tag):
                self.assertIsNone(self.replacement(tag, card))

    def test_a_lower_ranked_default_is_offered_the_better_one(self):
        """old:mid on a card where new:mid outranks it: the upgrade is offered."""
        self.assertEqual(self.replacement("old:mid", 8.0), "new:mid")

    def test_unrankable_newer_models_keep_the_old_rule(self):
        """huge:27b has no stamp (never picked); where it fits it is still offered, as before."""
        self.assertEqual(self.replacement("old:big", 24.0), "huge:27b")


class DecisionTableTests(unittest.TestCase):
    """The decision on the tracked registry and quality files (read only): card size to pick."""

    def test_card_sizes(self):
        """D7: 8 GB gets qwen3.5:9b; 11 GB and more keep qwen3:14b; no card keeps qwen3:8b."""
        models, meta = model_pick.load()
        got = {gb: model_pick.pick(models, meta, vram_gb=gb).tag for gb in (None, 4.0, 6.0, 8.0, 12.0, 16.0, 24.0)}
        self.assertEqual(got, {None: "qwen3:8b", 4.0: "qwen3.5:4b", 6.0: "qwen3.5:9b", 8.0: "qwen3.5:9b",
                               12.0: "qwen3:14b", 16.0: "qwen3:14b", 24.0: "qwen3:14b"})

    def test_registry_keeps_no_ladder(self):
        """The literal list is gone: the registry meta has no ``default_ladder``."""
        _models, meta = model_pick.load()
        self.assertNotIn("default_ladder", meta)


if __name__ == "__main__":
    unittest.main()
