"""Setup advice never deletes or moves a program folder, a store in use, or a project.

Why: on the owner's PC (bug infra_setup_check_store_advice_risks_data_loss)
``setup check`` said "Move the folder D:\\src\\contacts ..." (a source
project named by a stale Machine-scope OLLAMA_MODELS) and "Delete an
inactive store's folder" for D:\\Ollama, which holds ollama.exe, the
uninstaller, a store of its own and the active store D:\\Ollama\\models.
These tests build that layout in a temp folder and check every line the
setup check, the profile gaps and the fix actions produce.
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
import json  # noqa: E402
import re  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.l10n import Localizer  # noqa: E402
from hub.pc_profile import model_store  # noqa: E402
from hub.pc_profile.gaps import find_gaps  # noqa: E402
from hub.setup import FIXABLE, SetupContext, check_all, find_item  # noqa: E402
from hub.setup.fixes import apply  # noqa: E402

FIX = _hub_env.fixture_dir("setup")
# Words that start a sentence which forbids the action instead of advising it.
_NEGATIVE = ("never", "do not", "keep")


def _store(folder: Path, model: str) -> None:
    """Make a minimal Ollama store in *folder*: one manifest and its weight blob."""
    digest = "sha256:" + model.encode().hex().ljust(16, "0")
    (folder / "blobs").mkdir(parents=True)
    (folder / "blobs" / digest.replace(":", "-")).write_bytes(b"w")
    manifest = folder / "manifests" / "registry.ollama.ai" / "library" / model / "latest"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"layers": [{
        "mediaType": "application/vnd.ollama.image.model", "digest": digest, "size": 1}]}),
        encoding="utf-8")


class OwnerLayout(unittest.TestCase):
    """The owner's PC: D:\\Ollama (program + store + models\\ store) and D:\\src\\contacts (project)."""

    def setUp(self):
        """Build the layout, a hub root, and a profile that reads it like pc_profile does."""
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.ollama = base / "Ollama"
        self.models = self.ollama / "models"
        self.contacts = base / "src" / "contacts"
        self.home = base / "home"
        # The install folder: program files next to a store of its own.
        _store(self.ollama, "old-model")
        for name in ("ollama.exe", "ollama app.exe", "unins000.exe", "unins000.dat"):
            (self.ollama / name).write_bytes(b"x")
        (self.ollama / "lib" / "ollama").mkdir(parents=True)
        # The active store inside it, with the newer layout's extra folders.
        _store(self.models, "fake-model")
        (self.models / "manifests-v2").mkdir()
        (self.models / "metadata").mkdir()
        # A source project with code and history.
        (self.contacts / ".git").mkdir(parents=True)
        (self.contacts / "lib").mkdir()
        (self.contacts / "pubspec.yaml").write_text("name: contacts\n", encoding="utf-8")
        self.root = base / "hub"
        for name in ("settings", "logs", "backups", "cache"):
            (self.root / name).mkdir(parents=True)
        self.settings = {"paths": {"root": str(self.root)}, "model": {"tag": "fake-model:latest"}}
        self.profile = self.make_profile(server_store=str(self.ollama))

    def tearDown(self):
        """Remove the temp layout."""
        self._tmp.cleanup()

    def make_profile(self, server_store: str | None, machine: str | None = None,
                     user: str | None = None, process: str | None = None) -> dict:
        """The fixture profile with this layout's variables and stores (read as collect.py does)."""
        profile = json.loads((FIX / "profile_ok.json").read_text(encoding="utf-8"))
        machine = str(self.contacts) if machine is None else machine
        user = str(self.models) if user is None else user
        process = str(self.models) if process is None else process
        profile["environment"] = {"process": {"OLLAMA_MODELS": process},
                                  "user": {"OLLAMA_MODELS": user},
                                  "machine": {"OLLAMA_MODELS": machine}}
        active = Path(process)
        app = {"models": str(self.ollama)}
        server = {"OLLAMA_MODELS": server_store} if server_store else {}
        profile["ollama_settings"] = {"app": app, "server": server}
        extra = [self.home / ".ollama" / "models", app["models"], None, user, machine]
        found = model_store.candidate_stores(active, extra)
        profile["model_store"] = {"active_path": str(active),
                                  "stores": [model_store.read_store(p, i == 0)
                                             for i, p in enumerate(found)]}
        return profile

    def ctx(self, **kw) -> SetupContext:
        """English context; writers only when a test passes them."""
        return SetupContext(localizer=Localizer(locale="en", read_os=False), **kw)

    def protected(self) -> list[Path]:
        """Folders no advice may move or delete whole."""
        return [self.ollama, self.models, self.contacts]

    def assert_safe(self, text: str) -> None:
        """No sentence advises moving or deleting a protected folder itself.

        A protected path followed by a separator and more (a subfolder such as
        ``Ollama\\blobs``) is fine; the folder itself may appear only in a
        sentence that forbids the action.
        """
        for sentence in re.split(r"(?<=[.;:])\s+", text):
            if not re.search(r"\b(move|delete|remove|rmdir|rd)\b", sentence, re.IGNORECASE):
                continue
            for folder in self.protected():
                whole = re.escape(str(folder)) + r"(?![\\/][^\s,]+)"
                # The folder itself named in an action sentence must be a "never" sentence.
                if re.search(whole, sentence):
                    self.assertTrue(sentence.strip().lower().startswith(_NEGATIVE),
                                    f"unsafe advice: {sentence!r}")

    def all_lines(self, items) -> list[str]:
        """Every line the setup screen shows for *items*: sentence params, instructions, previews."""
        loc = Localizer(locale="en", read_os=False)
        lines = []
        for item in items:
            lines.append(loc.t(item.detail, **item.params))
            lines.extend(item.instructions)
            lines.extend(item.preview)
        return lines

    def test_project_not_listed_as_a_store(self):
        """The stale Machine value's project folder is not a model store record (Settings folder list)."""
        paths = [s["path"] for s in self.profile["model_store"]["stores"]]
        self.assertNotIn(str(self.contacts), paths)
        self.assertIn(str(self.ollama), paths)
        rec = {s["path"]: s for s in self.profile["model_store"]["stores"]}
        self.assertTrue(rec[str(self.ollama)]["holds_program"])
        self.assertFalse(rec[str(self.models)]["holds_program"])

    def test_stale_machine_value_removes_variable_not_folder(self):
        """The Machine value naming a project: remove the variable (admin), never move the folder."""
        items = check_all(self.profile, self.settings, self.ctx(env_writer=object()))
        item = find_item(items, "env.ollama_models")
        self.assertEqual(item.detail, "setup.env.models_in_project_unused")
        self.assertEqual(item.params["scope"], "machine")
        self.assertTrue(item.needs_admin)
        text = " ".join(item.instructions)
        self.assertIn("reg delete", text)
        self.assertIn("OLLAMA_MODELS", text)
        self.assertNotIn("Move the folder", text)
        self.assert_safe(text)

    def test_every_setup_line_is_safe(self):
        """No setup item line (screen sentence, instruction or preview) moves or deletes a protected folder."""
        for server_store in (str(self.ollama), None):
            profile = self.make_profile(server_store)
            settings = dict(self.settings, storage_recommendation={
                "engines": {"folder": str(self.root / "fast")}, "cache": {"folder": str(self.root)}})
            items = check_all(profile, settings, self.ctx(env_writer=object(),
                                                          settings_writer=lambda k, v: None))
            for line in self.all_lines(items):
                self.assert_safe(line)

    def test_every_gap_fix_is_safe(self):
        """The profile gaps (printed by pc_profile, shown via setup.gap.other) are safe too."""
        for server_store in (str(self.ollama), None):
            for gap in find_gaps(self.make_profile(server_store), ["fake-model:latest"]):
                self.assert_safe(gap["detail"] + " " + gap["fix"])

    def test_store_multiple_in_use_store_is_kept(self):
        """The server log names D:\\Ollama: the "inactive" store is in use and is kept."""
        gap = next(g for g in find_gaps(self.profile) if g["gap_id"] == "store.multiple")
        self.assertIn(f"The Ollama server uses {self.ollama}", gap["detail"])
        self.assertIn("keep it", gap["fix"])
        self.assertNotIn("delete only", gap["fix"])

    def test_store_multiple_names_only_subfolders(self):
        """With no server record, freeing space names only blobs and manifests, and says why the folder stays."""
        profile = self.make_profile(server_store=None)
        profile["ollama_settings"]["app"] = {}
        gap = next(g for g in find_gaps(profile) if g["gap_id"] == "store.multiple")
        self.assertIn(f"The Ollama server uses {self.models}", gap["detail"])
        self.assertIn(str(self.ollama / "blobs"), gap["fix"])
        self.assertIn(str(self.ollama / "manifests"), gap["fix"])
        self.assertIn("holds the Ollama program", gap["fix"])
        self.assertIn("holds another model store", gap["fix"])
        self.assert_safe(gap["fix"])

    def test_move_store_names_only_store_parts(self):
        """The drive recommendation moves blobs, manifests, manifests-v2 and metadata, never the folder."""
        profile = self.make_profile(server_store=None, process=str(self.ollama),
                                    user=str(self.ollama), machine="")
        settings = dict(self.settings, storage_recommendation={"engines": {"folder": str(self.root / "fast")}})
        item = find_item(check_all(profile, settings, self.ctx()), "storage.engines")
        text = " ".join(item.instructions)
        self.assertIn(str(self.ollama / "blobs"), text)
        self.assertIn(str(self.ollama / "manifests"), text)
        self.assertNotIn(str(self.ollama / "lib"), text)
        self.assert_safe(text)
        # The newer store layout's extra folders move with it.
        item = find_item(check_all(self.make_profile(None), settings, self.ctx()), "storage.engines")
        text = " ".join(item.instructions)
        for name in ("blobs", "manifests", "manifests-v2", "metadata"):
            self.assertIn(str(self.models / name), text)

    def test_recommended_folder_inside_project_moves_nothing(self):
        """A recommendation inside a project is refused: choose another folder."""
        settings = dict(self.settings, storage_recommendation={
            "engines": {"folder": str(self.contacts / "models")}})
        item = find_item(check_all(self.profile, settings, self.ctx()), "storage.engines")
        self.assertEqual(item.instructions, [Localizer(locale="en", read_os=False).t(
            "setup.instr.move_store.target_in_project", target=str(self.contacts / "models"))])

    def test_store_in_use_inside_project_moves_only_subfolders(self):
        """When the store in use really sits in a project, only its store subfolders move."""
        inside = self.contacts / "ollama_store"
        _store(inside, "proj-model")
        profile = self.make_profile(None, machine="", user=str(inside), process=str(inside))
        item = find_item(check_all(profile, self.settings, self.ctx(env_writer=object())),
                         "env.ollama_models")
        self.assertEqual(item.detail, "setup.env.models_in_project")
        text = " ".join(item.instructions)
        self.assertIn(str(inside / "blobs"), text)
        self.assert_safe(text)
        self.assertNotIn(f"Move the folder {inside}", text)

    def test_fix_actions_never_touch_protected_folders(self):
        """Every fixable item creates, sets or downloads only; none names a protected folder."""
        writes: list = []

        class Env:
            """Records user variable writes."""

            def set_user(self, name, value):
                """Record only."""
                writes.append((name, value))

        settings = copy.deepcopy(self.settings)
        settings["storage_recommendation"] = {"cache": {"folder": str(self.root / "c2")}}
        context = self.ctx(env_writer=Env(), settings_writer=lambda k, v: writes.append((k, v)),
                           log_path=self.root / "logs" / "fixes.jsonl")
        for profile in (self.profile, self.make_profile(None)):
            items = check_all(profile, settings, context)
            for item in items:
                if item.state != FIXABLE:
                    continue
                values = [str(v) for v in item.fix_args.values()]
                for folder in self.protected():
                    self.assertNotIn(str(folder), values, item.item_id)
                apply(item.item_id, "click", profile=profile, settings=settings, context=context)
        # The layout is intact after every fix ran.
        for folder in (self.ollama / "ollama.exe", self.ollama / "blobs", self.models / "blobs",
                       self.contacts / ".git", self.contacts / "pubspec.yaml"):
            self.assertTrue(folder.exists(), folder)
        # No variable write names a project folder.
        for _name, value in writes:
            self.assertFalse(model_store.inside_git_repo(Path(str(value))), value)


class Helpers(unittest.TestCase):
    """The folder safety helpers."""

    def test_whole_folder_risks(self):
        """Program, project and nested store are each a reason; a plain store has none."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "app").mkdir()
            (base / "app" / "ollama.exe").write_bytes(b"x")
            (base / "proj" / ".git").mkdir(parents=True)
            (base / "plain").mkdir()
            self.assertEqual(model_store.whole_folder_risks(base / "app", []), ["program"])
            self.assertEqual(model_store.whole_folder_risks(base / "proj", []), ["project"])
            self.assertEqual(model_store.whole_folder_risks(base / "plain", [str(base / "plain" / "m")]),
                             ["holds_store"])
            self.assertEqual(model_store.whole_folder_risks(base / "plain", [str(base / "plain")]), [])


if __name__ == "__main__":
    unittest.main()
