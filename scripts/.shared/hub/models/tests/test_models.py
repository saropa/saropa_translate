"""Tests for model license learning, ranking, the table and the stored choice.

Every test uses temporary folders only: a fake Ollama store built from JSON
manifests and blob files, and a temporary settings folder. No network, no
Ollama, no model.
"""
import _isolation  # noqa: F401  (must be first: temp settings, no network)

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import model_license
import model_local
import model_rank
import model_registry
import model_settings
import models_cli

APACHE = ("Apache License\nVersion 2.0, January 2004\nhttp://www.apache.org/licenses/\n"
          "TERMS AND CONDITIONS FOR USE, REPRODUCTION, AND DISTRIBUTION")
MIT = "Permission is hereby granted, free of charge, to any person obtaining a copy"


def make_store(root: Path, models: dict[tuple, str | None]) -> Path:
    """Build a fake Ollama store: {(host, ns, repo, tag): license text or None}."""
    store = root / "store"
    for index, ((host, ns, repo, tag), text) in enumerate(models.items()):
        layers = [{"mediaType": "application/vnd.ollama.image.model",
                   "digest": f"sha256:{index:064x}", "size": 1_000_000_000}]
        # Only models given a text get a license layer and blob.
        if text is not None:
            digest = f"sha256:{index + 100:064x}"
            layers.append({"mediaType": model_local.LICENSE_MEDIA_TYPE, "digest": digest,
                           "size": len(text)})
            blob = model_local.blob_path(store, digest)
            blob.parent.mkdir(parents=True, exist_ok=True)
            blob.write_text(text, encoding="utf-8")
        manifest = store / "manifests" / host / ns / repo / tag
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(json.dumps({"layers": layers}), encoding="utf-8")
    return store


def run_cli(*argv: str) -> tuple[int, str, str]:
    """Run the CLI in-process and capture stdout and stderr."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = models_cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class ClassifyTests(unittest.TestCase):
    """The classifier must never call an unknown text permissive."""

    def test_apache_is_strong(self):
        """A plain Apache text is recognized and strong."""
        found = model_license.classify(APACHE)
        self.assertEqual(found["id"], "Apache-2.0")
        self.assertTrue(found["strong"])
        self.assertEqual(found["territory_excluded"], [])

    def test_unknown_text_is_unknown(self):
        """Unrecognized text is unknown with no permissive answers."""
        found = model_license.classify("Some custom terms. All rights reserved.")
        self.assertIsNone(found["id"])
        self.assertEqual(found["commercial_use"], "unknown")
        self.assertIsNone(found["territory_excluded"])
        self.assertFalse(found["strong"])

    def test_empty_text_is_unknown(self):
        """An empty license file proves nothing."""
        self.assertIsNone(model_license.classify("   ")["id"])

    def test_territory_wording_blocks_strong(self):
        """Region names inside a license are flagged and stop a strong match."""
        found = model_license.classify(APACHE + "\nThis license does not apply in the European Union.")
        self.assertEqual(found["territory_excluded"], ["EU"])
        self.assertFalse(found["strong"])

    def test_two_licenses_are_multiple(self):
        """Two license texts in one file are not resolved by guessing."""
        found = model_license.classify(APACHE + "\n" + MIT)
        self.assertIsNone(found["id"])
        self.assertTrue(found["name"].startswith("multiple"))

    def test_noncommercial(self):
        """A Creative Commons non-commercial text forbids commercial use."""
        found = model_license.classify("Creative Commons Attribution-NonCommercial 4.0 International")
        self.assertEqual(found["id"], "CC-BY-NC-4.0")
        self.assertEqual(found["commercial_use"], "no")


class RegistryTests(unittest.TestCase):
    """The shipped registry holds the documented facts."""

    def setUp(self):
        """Load the real registry file (read-only)."""
        self.models = model_registry.load_registry()

    def test_hy_mt2_is_conflicting_with_hf_read_recorded(self):
        """Hy-MT2 records the 2026-11-29 HF read and the conflict with plan 5.3."""
        hy = model_registry.find_model(self.models, "hy-mt2-7b")
        self.assertEqual(hy["license"]["verification"], "conflicting")
        self.assertEqual(hy["license"]["date_checked"], "2026-11-29")
        self.assertIn("no territory exclusion", hy["license"]["notes"])

    def test_nothing_verified_from_statements(self):
        """Only an entry whose full license text read is recorded (date, source and hash) claims verified.

        Qwen4's LICENSE file was downloaded and read in full on 2026-12-04; every other entry rests on a
        statement only.
        """
        verified = [m for m in self.models if m["license"]["verification"] == "verified"]
        self.assertEqual([m["id"] for m in verified], ["qwen4"])
        lic = verified[0]["license"]
        # A verified read names its source file, its date and the hash of the text read.
        self.assertTrue(lic["source_url"].endswith("/raw/main/LICENSE"))
        self.assertEqual(lic["date_checked"], "2026-12-04")
        self.assertIn("sha256 50cbab8a", lic["notes"])


class RankTests(unittest.TestCase):
    """Preference ordering follows the license tiers."""

    def setUp(self):
        """Rank the real registry with no learned evidence."""
        view = model_registry.build_view(model_registry.load_registry(), {}, {})
        self.ranked = {m["id"]: m for m in model_rank.rank(view)}

    def test_nllb_excluded_by_owner_ruling(self):
        """NLLB is excluded and unranked (D4)."""
        self.assertEqual(self.ranked["nllb-200"]["tier"], "excluded")
        self.assertIsNone(self.ranked["nllb-200"]["rank"])

    def test_nllb_excluded_even_for_noncommercial(self):
        """The owner ruling holds whatever the intended use."""
        view = model_registry.build_view(model_registry.load_registry(), {}, {})
        ranked = {m["id"]: m for m in model_rank.rank(view, "noncommercial")}
        self.assertEqual(ranked["nllb-200"]["tier"], "excluded")

    def test_unclear_below_permitted(self):
        """Hy-MT2 and TranslateGemma rank below Apache-stated models."""
        self.assertEqual(self.ranked["index-translate-9b"]["tier"], "permitted-unverified")
        self.assertEqual(self.ranked["hy-mt2-7b"]["tier"], "unclear")
        self.assertEqual(self.ranked["translategemma"]["tier"], "unclear")
        self.assertLess(self.ranked["qwen2.5"]["rank"], self.ranked["hy-mt2-7b"]["rank"])

    def test_verified_ranks_first(self):
        """A verified permissive license moves to the top tier."""
        model = model_registry.find_model(model_registry.load_registry(), "qwen3")
        model["license"]["verification"] = "verified"
        self.assertEqual(model_rank.assess(model)[0], "preferred")

    def test_territory_exclusion(self):
        """A known exclusion of the user's territory excludes the model."""
        model = model_registry.find_model(model_registry.load_registry(), "qwen3")
        model["license"]["territory_excluded"] = ["EU"]
        self.assertEqual(model_rank.assess(model, territory="eu")[0], "excluded")
        self.assertEqual(model_rank.assess(model)[0], "unclear")


class CliTests(unittest.TestCase):
    """learn, table, choose and selection end to end in temp folders."""

    def setUp(self):
        """Fresh temp settings folder and fake store per test."""
        self._tmp = tempfile.TemporaryDirectory(prefix="models_cli_test_")
        self.root = Path(self._tmp.name)
        self.settings = self.root / "settings"

    def tearDown(self):
        """Remove the temp folders."""
        self._tmp.cleanup()

    def test_learn_verifies_matching_strong_license(self):
        """An Apache license layer for qwen3:8b verifies the registry entry."""
        store = make_store(self.root, {("registry.ollama.ai", "library", "qwen3", "8b"): APACHE})
        code, out, _ = run_cli("learn", "--models-dir", str(store), "--settings-dir", str(self.settings))
        self.assertEqual(code, 0, out)
        code, out, _ = run_cli("table", "--json", "--settings-dir", str(self.settings))
        models = {m["id"]: m for m in json.loads(out)["models"]}
        self.assertEqual(models["qwen3"]["license"]["verification"], "verified")
        self.assertEqual(models["qwen3"]["tier"], "preferred")
        self.assertEqual(models["qwen3"]["rank"], 1)
        self.assertTrue(models["qwen3"]["versions"][0]["installed"])

    def test_learn_json_counts_recorded_and_unclear(self):
        """``--json`` prints only the document, with the models recorded and those needing a person."""
        store = make_store(self.root, {
            ("registry.ollama.ai", "library", "alpha", "1b"): APACHE,
            ("registry.ollama.ai", "library", "beta", "1b"): "Some terms nobody wrote down before.",
            ("registry.ollama.ai", "library", "bare", "1b"): None,
        })
        code, out, err = run_cli("learn", "--json", "--models-dir", str(store), "--settings-dir", str(self.settings))
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        # The model without a license layer is listed as unknown, not recorded.
        self.assertEqual((doc["recorded"], doc["needs_person"]), (2, 1))
        self.assertEqual(doc["unknown"], ["bare:1b"])
        self.assertEqual(len(doc["licenses"]), 2)

    def test_learn_mismatch_marks_conflicting(self):
        """A local MIT text for an Apache-stated model is a conflict, not a pass."""
        store = make_store(self.root, {("registry.ollama.ai", "library", "qwen2.5", "7b"): MIT})
        run_cli("learn", "--models-dir", str(store), "--settings-dir", str(self.settings))
        _, out, _ = run_cli("table", "--json", "--settings-dir", str(self.settings))
        models = {m["id"]: m for m in json.loads(out)["models"]}
        self.assertEqual(models["qwen2.5"]["license"]["verification"], "conflicting")
        self.assertEqual(models["qwen2.5"]["tier"], "unclear")

    def test_unregistered_model_without_license_is_unknown(self):
        """An installed model not in the registry, with no license, shows unknown."""
        store = make_store(self.root, {("hf.co", "someone", "Mystery-GGUF", "Q4_K_M"): None})
        run_cli("learn", "--models-dir", str(store), "--settings-dir", str(self.settings))
        _, out, _ = run_cli("table", "--json", "--settings-dir", str(self.settings))
        models = {m["id"]: m for m in json.loads(out)["models"]}
        local = models["local:hf.co/someone/Mystery-GGUF:Q4_K_M"]
        self.assertEqual(local["license"]["name"], "unknown")
        self.assertEqual(local["license"]["commercial_use"], "unknown")
        self.assertEqual(local["tier"], "unclear")

    def test_hy_mt2_stays_conflicting_after_learning_apache(self):
        """A supplied Apache file does not settle the recorded Hy-MT2 conflict."""
        lic = self.root / "LICENSE.txt"
        lic.write_text(APACHE, encoding="utf-8")
        code, _, err = run_cli("learn", "--license-file", str(lic), "--model", "hy-mt2-7b",
                               "--settings-dir", str(self.settings))
        self.assertEqual(code, 0, err)
        _, out, _ = run_cli("table", "--json", "--settings-dir", str(self.settings))
        hy = {m["id"]: m for m in json.loads(out)["models"]}["hy-mt2-7b"]
        self.assertEqual(hy["license"]["verification"], "conflicting")
        self.assertEqual(len(hy["license"]["evidence"]), 1)

    def test_choose_and_selection(self):
        """A choice is stored in the settings folder and shown by selection."""
        code, _, err = run_cli("choose", "qwen3.5", "--version", "qwen3.5:9b",
                               "--settings-dir", str(self.settings))
        self.assertEqual(code, 0, err)
        stored = model_settings.load_selection(model_settings.settings_dir(self.settings))
        self.assertEqual((stored["model"], stored["version"]), ("qwen3.5", "qwen3.5:9b"))
        _, out, _ = run_cli("table", "--settings-dir", str(self.settings))
        self.assertIn("Selected: qwen3.5 qwen3.5:9b", out)

    def test_choose_needs_version_when_several(self):
        """A model with several versions requires --version."""
        code, _, err = run_cli("choose", "qwen3.5", "--settings-dir", str(self.settings))
        self.assertEqual(code, 2)
        self.assertIn("pick a version", err)

    def test_choose_refuses_excluded(self):
        """NLLB cannot be chosen (D4) and nothing is stored."""
        code, _, err = run_cli("choose", "nllb-200", "--settings-dir", str(self.settings))
        self.assertEqual(code, 2)
        self.assertIn("refused", err)
        self.assertIsNone(model_settings.load_selection(model_settings.settings_dir(self.settings)))

    def test_choose_refuses_untagged_version(self):
        """A version without a known tag cannot be chosen."""
        # Qingqiu-MT-9B is the untagged example: Hy-MT2 gained its GGUF tags in WS15.
        code, _, err = run_cli("choose", "qingqiu-mt-9b", "--version", "Q4",
                               "--settings-dir", str(self.settings))
        self.assertEqual(code, 2)
        self.assertIn("no known tag", err)

    def test_choose_unclear_warns(self):
        """An unclear license can be chosen but warns."""
        code, _, err = run_cli("choose", "translategemma", "--version", "translategemma:4b",
                               "--settings-dir", str(self.settings))
        self.assertEqual(code, 0)
        self.assertIn("unclear", err)

    def test_fetch_refuses_http_without_network(self):
        """Plain http is refused before any network call."""
        code, _, err = run_cli("fetch-license", "--model", "qwen3", "--url", "http://example.com/L",
                               "--settings-dir", str(self.settings))
        self.assertEqual(code, 2)
        self.assertIn("https", err)

    def test_table_text_lists_every_model(self):
        """The plain table prints a row for each registry model."""
        code, out, _ = run_cli("table", "--settings-dir", str(self.settings))
        self.assertEqual(code, 0)
        for model in model_registry.load_registry():
            self.assertIn(model["id"], out)


if __name__ == "__main__":
    unittest.main()
