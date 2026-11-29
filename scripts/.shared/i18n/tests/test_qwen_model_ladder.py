"""Qwen model selection: qwen3.5 is pinnable, the default is unchanged (WS14 task 3b).

The VRAM probe (``nvidia-smi``) is mocked in every test and no model is
contacted, pulled or started; selection is a pure function of the probe result
and the ``SAROPA_QWEN_MODEL`` variable.
"""

from __future__ import annotations

# Process-wide cache isolation; must precede every pipeline import.
import _isolation  # noqa: F401

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import qwen_engine as qe  # noqa: E402 - path injected above


def _select(vram_gb: float | None, pin: str | None = None):
    """Run model selection with a mocked VRAM probe and an optional pin."""
    env = {"SAROPA_QWEN_MODEL": pin} if pin else {}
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


class TestDefaultUnchangedUntilE1(unittest.TestCase):
    """D7: the default stays on the qwen3 ladder until E1 decides."""

    def test_auto_ladder_holds_only_qwen3(self) -> None:
        self.assertEqual([row[0] for row in qe._QWEN_MODEL_LADDER],
                         ["qwen3:14b", "qwen3:8b", "qwen3:4b"])

    def test_vram_tiers_pick_qwen3(self) -> None:
        # One VRAM value per tier, including 8 GB where qwen3.5:9b would fit.
        for vram, expected in ((24.0, "qwen3:14b"), (8.0, "qwen3:8b"),
                               (6.0, "qwen3:4b"), (2.0, "qwen3:4b")):
            with self.subTest(vram=vram):
                (tag, *_rest), probe = _select(vram)
                self.assertEqual(tag, expected)
                probe.assert_called_once()

    def test_no_gpu_uses_mid_ladder_default(self) -> None:
        (tag, *_rest), _ = _select(None)
        self.assertEqual(tag, "qwen3:8b")


if __name__ == "__main__":
    unittest.main(verbosity=2)
