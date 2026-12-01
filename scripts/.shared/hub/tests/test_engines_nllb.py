"""Old NLLB model folder detection (``hub.engines.nllb``) and ``engines nllb-folder``.

Read only: every test builds a Hugging Face cache layout of empty files in a temp folder. Nothing imports
the NLLB engine, loads a model or downloads anything. One extra test reads the owner's real folder
(``D:\\tools\\meta_nllb``) with the same read-only code, and is skipped when that folder is absent.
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
from hub.cli import engines as engines_cli  # noqa: E402
from hub.engines import commands, nllb  # noqa: E402
from hub.l10n import configure  # noqa: E402

REPO = "JustFrederik--nllb-200-3.3B-ct2-float16"
HASH = "32092a96c60613f74819b9090e81f812056b805c"
REAL_FOLDER = Path("D:/tools/meta_nllb")


def make_cache(root: Path, repo: str = REPO, revision: str = HASH, files=("model.bin", "config.json")) -> Path:
    """A Hugging Face cache folder of empty files: ``models--<repo>/snapshots/<hash>`` plus ``refs/main``."""
    hf = root / f"models--{repo}"
    snap = hf / "snapshots" / revision
    snap.mkdir(parents=True)
    (hf / "refs").mkdir()
    (hf / "refs" / "main").write_text(revision, encoding="utf-8")
    for name in files:
        (snap / name).write_text("{}" if name.endswith(".json") else "", encoding="utf-8")
    return snap


class FindModelTests(unittest.TestCase):
    """What the folder says about the model."""

    def test_finds_the_ct2_cache_layout_under_the_folder(self):
        """The layout of D:\\tools\\meta_nllb: variant, size, format, precision and the short revision."""
        with tempfile.TemporaryDirectory() as tmp:
            make_cache(Path(tmp))
            # A folder that is not a model (the engine's pip target) sits beside it, as on the real disk.
            (Path(tmp) / "packages").mkdir()
            model = nllb.find_model(tmp)
        self.assertEqual(model["label"], "NLLB-200 3.3B, CTranslate2 float16")
        self.assertEqual((model["params"], model["format"], model["precision"]), ("3.3B", "CTranslate2", "float16"))
        self.assertEqual((model["revision_short"], model["engine_model"]), ("32092a96", True))

    def test_accepts_a_models_folder_or_a_snapshot_folder_chosen_directly(self):
        """A person may pick the models-- folder or the snapshot itself; both describe the same model."""
        with tempfile.TemporaryDirectory() as tmp:
            snap = make_cache(Path(tmp))
            self.assertEqual(nllb.find_model(snap.parents[1])["label"], "NLLB-200 3.3B, CTranslate2 float16")
            self.assertEqual(nllb.find_model(snap)["revision"], HASH)

    def test_no_weights_or_no_nllb_means_none(self):
        """A snapshot without a weights file, another model or a missing folder is not a found model."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_cache(root, files=("config.json",))
            make_cache(root, repo="org--other-model-7B")
            self.assertIsNone(nllb.find_model(root))
            self.assertIsNone(nllb.find_model(root / "absent"))

    def test_other_variants_are_named_by_their_own_folder_name(self):
        """A distilled 600M model and a Transformers copy read from their names and config, not from the 3.3B model."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap = make_cache(root, repo="facebook--nllb-200-distilled-600M", files=("model.safetensors", "config.json"))
            (snap / "config.json").write_text(json.dumps({"torch_dtype": "float32"}), encoding="utf-8")
            model = nllb.find_model(root)
        self.assertEqual(model["label"], "NLLB-200 distilled 600M, Transformers float32")
        self.assertFalse(model["engine_model"])

    def test_the_engines_own_model_wins(self):
        """With two NLLB copies the card names the one a run would load."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_cache(root, repo="facebook--nllb-200-distilled-600M", files=("model.safetensors",))
            make_cache(root)
            self.assertEqual(nllb.find_model(root)["repo"], nllb.ENGINE_REPO)

    @unittest.skipUnless(REAL_FOLDER.is_dir(), "the owner's NLLB folder is not on this PC")
    def test_real_owner_folder_read_only(self):
        """The real D:\\tools\\meta_nllb is found by the same read-only code (lists folders, reads small JSON)."""
        model = nllb.find_model(REAL_FOLDER)
        self.assertIsNotNone(model)
        self.assertEqual(model["label"], "NLLB-200 3.3B, CTranslate2 float16")


class FolderChoiceTests(unittest.TestCase):
    """Which folder is read, and the state the page gets."""

    def test_priority_is_variable_then_saved_then_default(self):
        """Same order as the engine: the variable, the saved choice, the default."""
        with tempfile.TemporaryDirectory() as tmp:
            cache, default = Path(tmp) / "cache", Path(tmp) / "default"
            self.assertEqual(nllb.resolve_folder({}, cache_dir=cache, default=default), (str(default), "default"))
            nllb.save_folder(tmp, cache_dir=cache)
            self.assertEqual(nllb.resolve_folder({}, cache_dir=cache, default=default), (tmp, "saved"))
            self.assertEqual(nllb.resolve_folder({nllb.ENV_VAR: "X:/env"}, cache_dir=cache, default=default),
                             ("X:/env", "env"))

    def test_save_refuses_a_folder_that_does_not_exist(self):
        """A typo is never stored: it would make every later check say "not found" with no reason."""
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                nllb.save_folder(str(Path(tmp) / "absent"), cache_dir=Path(tmp) / "cache")
            self.assertFalse((Path(tmp) / "cache" / nllb.CONFIG_NAME).exists())

    def test_state_is_found_with_the_model_and_where_the_folder_came_from(self):
        """The default folder alone is enough: no setting is needed when the model is where the engine looks."""
        with tempfile.TemporaryDirectory() as tmp:
            make_cache(Path(tmp))
            got = commands.nllb_state({}, cache_dir=Path(tmp) / "cache", default=Path(tmp))
        self.assertEqual((got["state"], got["source"]), ("found", "default"))
        self.assertEqual(got["model"]["revision_short"], "32092a96")
        row = commands.engine_rows({"ollama": {}}, got)[1]
        # "found" is never "ready": nothing has run the model here.
        self.assertEqual((row["state"], row["version"], row["revision"]), ("found", "NLLB-200 3.3B, CTranslate2 float16", "32092a96"))


class FolderCommandTests(unittest.TestCase):
    """``engines nllb-folder PATH`` stores the path only."""

    @classmethod
    def setUpClass(cls):
        """English lines regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """The saved folder lives in the isolated cache folder; remove it so no test sees another's choice."""
        self.addCleanup(lambda: nllb._config_file(None).unlink(missing_ok=True))

    def test_stores_the_path_and_reports_what_it_found(self):
        """The saved path lands in the (isolated) cache folder's config file; the answer names the model."""
        with tempfile.TemporaryDirectory() as tmp:
            make_cache(Path(tmp))
            hub = Path(tmp) / "hub"
            hub.mkdir()
            code, out, err = wp.run_cli(engines_cli, ["--settings-dir", str(hub), "nllb-folder", tmp, "--format", "json"])
            self.assertEqual(code, 0, err)
            data = json.loads(out)
            self.assertEqual((data["schema"], data["state"], data["model"]["revision_short"]),
                             ("engines-nllb-folder.v1", "found", "32092a96"))
            self.assertEqual(nllb.saved_folder(), tmp)

    def test_a_missing_folder_stores_nothing(self):
        """A path that is not a folder exits with the usage code and stores nothing."""
        with tempfile.TemporaryDirectory() as tmp:
            before = nllb.saved_folder()
            code, _, err = wp.run_cli(engines_cli, ["--settings-dir", tmp, "nllb-folder", str(Path(tmp) / "absent")])
            self.assertEqual(code, 2)
            self.assertIn("not a folder", err)
            self.assertEqual(nllb.saved_folder(), before)


if __name__ == "__main__":
    unittest.main()
