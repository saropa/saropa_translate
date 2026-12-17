"""Qwen model selection: pins, stored choices and the registry-derived card pick (WS14 task 3b, D7).

The VRAM probe (``nvidia-smi``) is mocked in every test and no model is
contacted, pulled or started; selection is a pure function of the probe result
and the ``SAROPA_QWEN_MODEL`` variable.
"""

from __future__ import annotations

# Process-wide cache isolation; must precede every pipeline import.
import _isolation  # noqa: F401

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import qwen_engine as qe  # noqa: E402 - path injected above
from hub.models import model_settings  # noqa: E402 - qwen_engine put scripts/.shared on the path


def _select(vram_gb: float | None, pin: str | None = None, selection: dict | None = None):
    """Run model selection with a mocked VRAM probe, an optional pin and an optional stored choice.

    Each call gets its own empty settings folder, so a stored choice comes
    only from *selection* (B2: the stored choice wins over the card size).
    """
    settings = tempfile.mkdtemp(prefix="qwen_ladder_settings_")
    # A stored choice is written the way "models choose" writes it.
    if selection:
        model_settings.save_selection(Path(settings) / "models", selection["model"], selection["version"],
                                      None, "2026-11-29", "preferred")
    env = {"SAROPA_TRANSLATE_SETTINGS_DIR": settings}
    if pin:
        env["SAROPA_QWEN_MODEL"] = pin
    with mock.patch.dict(os.environ, env), \
            mock.patch.object(qe, "_detect_gpu_vram_gb", return_value=vram_gb) as probe, \
            mock.patch.object(qe.subprocess, "run") as run:
        if not pin:
            # An ambient pin in the runner's shell must not steer these tests.
            os.environ.pop("SAROPA_QWEN_MODEL", None)
        result = qe._select_qwen_model()
    # The real nvidia-smi is never spawned.
    run.assert_not_called()
    return result, probe


class TestQwen35Pinnable(unittest.TestCase):
    def test_qwen35_tags_are_known(self) -> None:
        tags = [row[0] for row in qe._QWEN_KNOWN_MODELS]
        self.assertIn("qwen3.5:9b", tags)
        self.assertIn("qwen3.5:4b", tags)

    def test_pinned_qwen35_9b_gets_its_recorded_size(self) -> None:
        (tag, stamp, size, note), probe = _select(8.0, pin="qwen3.5:9b")
        self.assertEqual((tag, stamp, size), ("qwen3.5:9b", "qwen3_5_9b_local", "~6.6 GB"))
        self.assertIn("SAROPA_QWEN_MODEL", note)
        # A pin skips the probe entirely.
        probe.assert_not_called()

    def test_pinned_qwen35_4b_gets_its_recorded_size(self) -> None:
        (tag, _stamp, size, _note), _ = _select(None, pin="qwen3.5:4b")
        self.assertEqual((tag, size), ("qwen3.5:4b", "~3.3 GB"))


class TestRegistryDerivedPick(unittest.TestCase):
    """D7: the automatic pick is derived from the registry and the measured quality, with no ladder literal."""

    def test_no_ladder_literal_is_kept(self) -> None:
        # The module no longer holds a ladder; the pick ranks the registry rows.
        self.assertFalse(hasattr(qe, "_QWEN_MODEL_LADDER"))
        self.assertNotIn("default_ladder", qe._REGISTRY_META)

    def test_vram_tiers_pick_by_measured_quality(self) -> None:
        # One VRAM value per tier. 8 GB gets qwen3.5:9b (Q1: 65% good, 5.6% wrong against qwen3:8b 45%, 16.2%).
        # 11 GB and more keep qwen3:14b: no Q1 figure beats it. Below 3 GB nothing fits: the smallest.
        for vram, expected in ((24.0, "qwen3:14b"), (12.0, "qwen3:14b"), (8.0, "qwen3.5:9b"),
                               (6.0, "qwen3.5:9b"), (4.0, "qwen3.5:4b"), (2.0, "qwen3.5:4b")):
            with self.subTest(vram=vram):
                (tag, *_rest), probe = _select(vram)
                self.assertEqual(tag, expected)
                probe.assert_called_once()

    def test_no_gpu_keeps_the_registry_default(self) -> None:
        (tag, *_rest), _ = _select(None)
        self.assertEqual(tag, "qwen3:8b")

    def test_new_pick_carries_the_new_cache_stamp(self) -> None:
        # The stamp follows the model, so cached strings from qwen3_8b_local are not reused by the new pick.
        (tag, stamp, size, note), _ = _select(8.0)
        self.assertEqual((tag, stamp, size), ("qwen3.5:9b", "qwen3_5_9b_local", "~6.6 GB"))
        self.assertIn("measured 65% good, 5.6% wrong", note)


class TestOneSourceOfTruth(unittest.TestCase):
    """B2: the ladder comes from the registry, and a stored choice wins over the card size."""

    def test_known_rows_keep_their_stamps_and_needs(self) -> None:
        # The cache stamps must not change: old provenance records name them.
        rows = {row[0]: row for row in qe._QWEN_KNOWN_MODELS}
        self.assertEqual(rows["qwen3:14b"], ("qwen3:14b", "qwen3_14b_local", "~9.3 GB", 11.0))
        self.assertEqual(rows["qwen3:8b"], ("qwen3:8b", "qwen3_8b_local", "~5.2 GB", 6.7))
        self.assertEqual(rows["qwen3:4b"], ("qwen3:4b", "qwen3_4b_local", "~2.6 GB", 3.6))

    def test_stored_selection_wins_and_skips_the_probe(self) -> None:
        (tag, stamp, size, note), probe = _select(8.0, selection={"model": "qwen3.5", "version": "qwen3.5:9b"})
        self.assertEqual((tag, stamp, size), ("qwen3.5:9b", "qwen3_5_9b_local", "~6.6 GB"))
        self.assertIn("model table selection", note)
        probe.assert_not_called()

    def test_pin_wins_over_a_stored_selection(self) -> None:
        (tag, *_rest), _ = _select(8.0, pin="qwen3:4b", selection={"model": "qwen3.5", "version": "qwen3.5:9b"})
        self.assertEqual(tag, "qwen3:4b")

    def test_nllb_selection_is_ignored(self) -> None:
        # The Ollama pipeline cannot run NLLB; the card size decides instead.
        (tag, *_rest), probe = _select(8.0, selection={"model": "nllb-200",
                                                       "version": "JustFrederik/nllb-200-3.3B-ct2-float16"})
        self.assertEqual(tag, "qwen3.5:9b")
        probe.assert_called_once()

    def test_unknown_selected_tag_gets_a_derived_stamp(self) -> None:
        (tag, stamp, size, _note), _ = _select(8.0, selection={"model": "local:custom:1b", "version": "custom:1b"})
        self.assertEqual((tag, stamp, size), ("custom:1b", "custom_1b_local", "?"))


class TestStatusOutputEncoding(unittest.TestCase):
    """qwen_status prints the selection note (it holds an arrow) when its output is piped."""

    def test_piped_cp1252_stdout_takes_the_arrow(self) -> None:
        """Fix: a cp1252 pipe raised UnicodeEncodeError on U+2192; stdout is switched to UTF-8 first."""
        import io  # noqa: PLC0415

        raw = io.BytesIO()
        piped = io.TextIOWrapper(raw, encoding="cp1252")
        with mock.patch.object(qe.sys, "stdout", piped):
            qe._utf8_stdout()
            print("Selection note: a → b")
            piped.flush()
        self.assertIn("a → b".encode("utf-8"), raw.getvalue())

    def test_stdout_without_reconfigure_is_left_alone(self) -> None:
        """A replaced stdout with no reconfigure (a test's StringIO) is not an error."""
        import io  # noqa: PLC0415

        with mock.patch.object(qe.sys, "stdout", io.StringIO()):
            qe._utf8_stdout()


if __name__ == "__main__":
    unittest.main(verbosity=2)
