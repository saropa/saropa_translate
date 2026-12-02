"""Tests for the setup gap rules (WS18 task 9): one triggering and one passing case per gap.

Why: the configuration screens show these gaps and their "what to do" text
to the owner, so each rule must fire on its evidence, stay quiet on a clean
profile and give the instruction for the right platform.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment (WS01).
_TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(_TESTS.parents[1] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(_TESTS))
import _hub_env  # noqa: E402,F401  (after _isolation)

import copy  # noqa: E402
import os  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.pc_profile import gaps  # noqa: E402

NOW = "2026-01-01T10:00:00+00:00"
GIB = 1024 ** 3


def sec(**fields) -> dict:
    """A section with provenance."""
    return {"measured": NOW, "source": "fixture", **fields}


def clean(platform_name: str = "windows") -> dict:
    """A profile with no gaps: one store, safe settings, enough RAM and disk."""
    return {
        "profile_version": 1, "created": NOW, "platform_name": platform_name,
        "system": sec(cpu="Fake CPU", apple_silicon=True), "python": sec(version="3.14.0"),
        "gpu": sec(devices=[{"name": "Fake GPU", "vram_total_mib": 12288}], sysmem_fallback=None),
        "ram": sec(visible_total_bytes=32 * GIB),
        "ollama": sec(installed=True, version="0.13.0"),
        "ollama_settings": sec(app={"expose": False, "context_length": 4096, "models": ""},
                               server={"OLLAMA_HOST": "http://127.0.0.1:11434"}),
        "model_store": sec(active_path="S:\\store", stores=[
            {"path": "S:\\store", "active": True, "exists": True,
             "models": [{"name": "qwen3:8b", "weight_blobs_present": True}]}]),
        "environment": sec(process={"OLLAMA_MODELS": "S:\\store"}, user={}, machine={}),
        "disk": sec(volumes=[{"role": "model_store", "free_bytes": 200 * GIB}]),
        "tools": sec(found={"nvidia-smi": "C:\\x\\nvidia-smi.exe"}),
    }


def ids(profile: dict, expected=None) -> list:
    """Gap ids found in *profile*."""
    return [g["gap_id"] for g in gaps.find_gaps(profile, expected)]


class GapTests(unittest.TestCase):
    """Each rule: fires on its evidence; the clean profile has none."""

    def test_clean_profile_has_no_gaps(self):
        """Both platforms: a clean profile gives an empty list."""
        self.assertEqual(ids(clean()), [])
        self.assertEqual(ids(clean("macos")), [])

    def mutate(self, fn, platform_name="windows"):
        """Return gap ids after *fn* changes a clean profile copy."""
        p = copy.deepcopy(clean(platform_name))
        fn(p)
        return ids(p)

    def test_ollama_missing(self):
        """No install gives an error with install instructions."""
        self.assertIn("ollama.not_installed",
                      self.mutate(lambda p: p["ollama"].update(installed=False)))

    def test_env_scope_conflict(self):
        """A Machine value different from the User value is a real conflict (both are saved scopes)."""
        def conflict(p):
            p["environment"]["user"].update(OLLAMA_MODELS="S:\\store")
            p["environment"]["machine"].update(OLLAMA_MODELS="D:\\other")
        self.assertIn("env.ollama_models_machine_project", self.mutate(conflict))

    def test_stale_process_copy_is_not_a_conflict(self):
        """A process copy differing from the saved User value is stale by design: no gap, no fix to offer."""
        def stale(p):
            p["environment"]["user"].update(OLLAMA_MODELS="S:\\store")
            p["environment"]["process"].update(OLLAMA_MODELS="D:\\old")
        self.assertNotIn("env.ollama_models_machine_project", self.mutate(stale))

    def test_store_in_project(self):
        """A store inside a git working tree is reported."""
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / ".git").mkdir()
            inside = str(Path(t) / "models")
            found = self.mutate(lambda p: p["environment"].update(
                process={"OLLAMA_MODELS": inside}, machine={"OLLAMA_MODELS": inside}))
        self.assertIn("env.ollama_models_machine_project", found)

    def test_relative_store_path_ignores_current_folder(self):
        """A relative value is never walked, so a repository at the current folder is not reported."""
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / ".git").mkdir()
            old = os.getcwd()
            os.chdir(t)
            # Restore before the temp folder is removed (Windows cannot delete the current folder).
            try:
                self.assertFalse(gaps.inside_git_repo(Path("models")))
            finally:
                os.chdir(old)

    def test_texts_come_from_the_catalog(self):
        """Every gap text is rendered through the translator, with no placeholder left unfilled."""
        p = clean()
        p["ollama"]["installed"] = False
        p["ram"]["visible_total_bytes"] = 8 * GIB
        keys: list = []
        gaps.find_gaps(p, ["bge-m3:latest"], lambda key, **params: keys.append(key) or key)
        self.assertIn("profile.gap.not_installed.fix_windows", keys)
        self.assertIn("profile.gap.ram_low.detail", keys)
        for gap in gaps.find_gaps(p, ["bge-m3:latest"]):
            for text in (gap["detail"], gap["fix"]):
                self.assertNotIn("profile.gap.", text)
                self.assertNotRegex(text, r"\{[a-z_]+\}")

    def test_multiple_stores(self):
        """A second store with models."""
        self.assertIn("store.multiple", self.mutate(lambda p: p["model_store"]["stores"].append(
            {"path": "T:\\old", "active": False, "exists": True, "models": [{"name": "a:1"}]})))

    def test_blob_missing(self):
        """A manifest without its weight blob."""
        self.assertIn("store.blob_missing", self.mutate(
            lambda p: p["model_store"]["stores"][0]["models"][0].update(weight_blobs_present=False)))

    def test_active_store_missing(self):
        """The active folder does not exist."""
        self.assertIn("store.active_missing", self.mutate(
            lambda p: p["model_store"]["stores"][0].update(exists=False)))

    def test_network_exposed_per_platform(self):
        """App switch on; the fix names the tray (Windows) or the menu bar and launchctl (macOS)."""
        def expose(p):
            """Turn on the app's expose switch."""
            p["ollama_settings"]["app"]["expose"] = True
        for plat, word in (("windows", "tray"), ("macos", "launchctl")):
            p = copy.deepcopy(clean(plat))
            expose(p)
            gap = [g for g in gaps.find_gaps(p) if g["gap_id"] == "ollama.network_exposed"]
            self.assertEqual(len(gap), 1)
            self.assertIn(word, gap[0]["fix"])
        self.assertIn("ollama.network_exposed", self.mutate(
            lambda p: p["ollama_settings"]["server"].update(OLLAMA_HOST="http://0.0.0.0:11434")))

    def test_context_length(self):
        """262144 configured against 4096 sent."""
        self.assertIn("ollama.context_length", self.mutate(
            lambda p: p["ollama_settings"]["server"].update(OLLAMA_CONTEXT_LENGTH="262144")))
        self.assertNotIn("ollama.context_length", self.mutate(
            lambda p: p["ollama_settings"]["app"].update(context_length=8192)))

    def test_app_store_mismatch(self):
        """App model location differs from the active store."""
        self.assertIn("ollama.app_store_mismatch", self.mutate(
            lambda p: p["ollama_settings"]["app"].update(models="Q:\\elsewhere")))

    def test_models_missing(self):
        """An expected tag that is not installed; an installed one passes."""
        self.assertIn("models.missing", ids(clean(), ["bge-m3:latest"]))
        self.assertNotIn("models.missing", ids(clean(), ["qwen3:8b"]))

    def test_gpu_and_intel_mac(self):
        """No GPU on Windows; Intel Mac flagged."""
        self.assertIn("gpu.none", self.mutate(lambda p: p["gpu"].update(devices=[])))
        self.assertIn("gpu.mac_intel", self.mutate(
            lambda p: p["system"].update(apple_silicon=False), "macos"))

    def test_sysmem_fallback_only_when_read(self):
        """Unknown policy is silent; a read non-preferred value is a gap."""
        self.assertIn("gpu.sysmem_fallback", self.mutate(
            lambda p: p["gpu"].update(sysmem_fallback="driver_default")))
        preferred, other = "prefer_no_sysmem_fallback", "prefer_sysmem_fallback"
        # An Ollama program profile overrides the global value in both directions.
        self.assertIn("gpu.sysmem_fallback", self.mutate(lambda p: p["gpu"].update(
            sysmem_fallback=preferred, sysmem_fallback_programs={"ollama.exe": other})))
        self.assertNotIn("gpu.sysmem_fallback", self.mutate(lambda p: p["gpu"].update(
            sysmem_fallback=other, sysmem_fallback_programs={
                "ollama.exe": preferred, "llama-server.exe": preferred})))

    def test_ram_disk_python_tools(self):
        """Low RAM, low store disk, old Python, missing nvidia-smi on Windows only."""
        self.assertIn("ram.low", self.mutate(lambda p: p["ram"].update(visible_total_bytes=8 * GIB)))
        self.assertIn("disk.store_low", self.mutate(
            lambda p: p["disk"]["volumes"][0].update(free_bytes=5 * GIB)))
        self.assertIn("python.old", self.mutate(lambda p: p["python"].update(version="3.9.7")))
        self.assertIn("tools.nvidia_smi_missing", self.mutate(
            lambda p: p["tools"].update(found={})))
        self.assertNotIn("tools.nvidia_smi_missing", self.mutate(
            lambda p: p["tools"].update(found={}), "macos"))

    def test_failed_probe_is_visible(self):
        """A section with error becomes an info gap."""
        self.assertIn("probe.gpu_failed", self.mutate(lambda p: p["gpu"].update(error="boom")))


if __name__ == "__main__":
    unittest.main()
