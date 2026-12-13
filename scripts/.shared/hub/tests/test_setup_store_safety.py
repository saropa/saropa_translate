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
import os  # noqa: E402
import re  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub.l10n import Localizer  # noqa: E402
from hub.pc_profile import model_store  # noqa: E402
from hub.pc_profile.gaps import find_gaps, store_in_use  # noqa: E402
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


class _Layout(unittest.TestCase):
    """The owner's PC layout and helpers, with no tests of its own.

    Why a base without tests: EdgeCases used to inherit OwnerLayout, so
    every OwnerLayout test ran twice. Both classes now share this base.
    """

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


class OwnerLayout(_Layout):
    """The owner's PC: D:\\Ollama (program + store + models\\ store) and D:\\src\\contacts (project)."""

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
        """Server on the nested store, nothing names the outer one: free only its parts, keep the folder.

        The outer store (the install folder) holds the server's store in its
        models subfolder; deleting its own blobs and manifests leaves that
        nested store intact, so this is the one case that may free space.
        """
        profile = self.make_profile(server_store=str(self.models))
        # Only the variables name the nested store; no setting names the outer folder.
        profile["ollama_settings"]["app"] = {}
        profile["environment"]["machine"] = {}
        gap = next(g for g in find_gaps(profile) if g["gap_id"] == "store.multiple")
        self.assertIn(f"The Ollama server uses {self.models}", gap["detail"])
        self.assertIn("delete only", gap["fix"])
        self.assertNotIn(str(self.models / "blobs"), gap["fix"])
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
                # Set Model Folder points OLLAMA_MODELS at the store in use, which is the Ollama
                # folder itself here: it writes one variable and moves nothing. The layout checks
                # below still prove no folder changed after it ran.
                if item.item_id != "ollama.store_conflict":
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


class EdgeCases(_Layout):
    """Scopes that differ or are unset, server store unknown, spelling differences, overlap."""

    def store_gap(self, profile: dict) -> dict:
        """The store.multiple gap of *profile* (fails the test when it is missing)."""
        return next(g for g in find_gaps(profile) if g["gap_id"] == "store.multiple")

    def test_server_store_unknown_frees_nothing(self):
        """No server log record: the detail says unknown and no store gets delete advice."""
        profile = self.make_profile(server_store=None)
        profile["ollama_settings"]["app"] = {}
        gap = self.store_gap(profile)
        self.assertIn("is not known", gap["detail"])
        self.assertNotIn("The Ollama server uses", gap["detail"])
        self.assertNotIn("delete only", gap["fix"])
        self.assertIn("delete nothing yet", gap["fix"])
        self.assert_safe(gap["detail"] + " " + gap["fix"])

    def test_folder_list_is_plain_text(self):
        """The folders are listed as paths, not a Python list with doubled backslashes."""
        gap = self.store_gap(self.make_profile(server_store=None))
        self.assertIn(str(self.ollama), gap["detail"])
        self.assertIn(str(self.models), gap["detail"])
        self.assertNotIn("['", gap["detail"])

    def test_detail_never_calls_a_folder_inactive(self):
        """The server's folder is not the hub's store: it is named as used, never as inactive or "other".

        Why: the message once listed one folder as inactive and then said the server uses it.
        """
        gap = self.store_gap(self.make_profile(server_store=str(self.ollama)))
        self.assertEqual(gap["detail"],
                         f"2 model folders hold models. The Ollama server uses {self.ollama}. "
                         f"Other folders with models: {self.models}.")
        # Another spelling of the server's folder is still not listed among the others.
        spelled = str(self.ollama).upper() + "\\"
        gap = self.store_gap(self.make_profile(server_store=spelled))
        self.assertTrue(gap["detail"].endswith(f"Other folders with models: {self.models}."))
        # Server unknown: nothing is labeled inactive either.
        gap = self.store_gap(self.make_profile(server_store=None))
        self.assertNotIn("inactive", gap["detail"])
        self.assertIn("2 model folders hold models: ", gap["detail"])

    def test_store_named_by_another_scope_is_kept(self):
        """Scopes differ: a store only the Machine scope names can be a service's store; keep it."""
        other = Path(self._tmp.name) / "machine_store"
        _store(other, "svc-model")
        profile = self.make_profile(server_store=str(self.models), machine=str(other))
        profile["ollama_settings"]["app"] = {}
        gap = self.store_gap(profile)
        # The advice names the one source that names the folder (the Machine scope), not a generic "a variable or the app".
        self.assertIn(f"{other} is still named by the System variable OLLAMA_MODELS", gap["fix"])
        self.assertNotIn(str(other / "blobs"), gap["fix"])

    def test_in_project_store_in_server_log_is_not_called_unused(self):
        """A project folder holding the store the server started with: move its parts, never "remove, not in use"."""
        inside = self.contacts / "ollama_store"
        _store(inside, "proj-model")
        profile = self.make_profile(str(inside), machine=str(inside))
        item = find_item(check_all(profile, self.settings, self.ctx(env_writer=object())),
                         "env.ollama_models")
        self.assertEqual(item.detail, "setup.env.models_in_project")
        self.assertIn(str(inside / "blobs"), " ".join(item.instructions))
        gap = next(g for g in find_gaps(profile) if g["gap_id"] == "env.ollama_models_machine_project"
                   and g["evidence"] == "environment.machine.OLLAMA_MODELS")
        self.assertIn("move only", gap["fix"])
        self.assertNotIn("not the model folder in use", gap["fix"])
        self.assert_safe(" ".join(item.instructions) + " " + gap["fix"])

    def test_case_and_trailing_slash_name_one_folder(self):
        """Scopes spelled differently but naming one folder: no conflict item, no conflict gap."""
        spelled = str(self.models).upper() + "\\"
        # The server runs from the same folder the spelled variable names, so nothing disagrees.
        profile = self.make_profile(str(self.models), machine="", user=spelled)
        self.assertIsNone(find_item(check_all(profile, self.settings, self.ctx()),
                                    "env.ollama_models"))
        self.assertNotIn("env.ollama_models_machine_project",
                         [g["gap_id"] for g in find_gaps(profile)])
        # The server log spelling differs from the store path: still the store in use.
        profile = self.make_profile(str(self.ollama).lower() + "\\")
        self.assertIn("keep it", self.store_gap(profile)["fix"])
        self.assertNotIn("delete only", self.store_gap(profile)["fix"])

    def test_unset_scopes(self):
        """No scope sets OLLAMA_MODELS: no env item, and an unset value is never a store in use."""
        profile = self.make_profile(str(self.ollama), machine="", user="", process=str(self.models))
        profile["environment"] = {"process": {}, "user": {}, "machine": {}}
        self.assertIsNone(find_item(check_all(profile, self.settings, self.ctx()), "env.ollama_models"))
        self.assertFalse(store_in_use(None, profile))
        self.assertFalse(store_in_use("", profile))

    def test_app_store_mismatch_changes_settings_only(self):
        """The mismatch fix names the server's store and says to move or delete no folder."""
        # The server last started with the nested store while the app names the outer folder. The
        # server's store is the one active store, so the sentence and the fix name the same folder
        # (they used to name two different "active" stores).
        profile = self.make_profile(str(self.models))
        gap = next(g for g in find_gaps(profile) if g["gap_id"] == "ollama.app_store_mismatch")
        self.assertIn("move or delete no folder", gap["fix"])
        self.assertIn(f"The server last started with {self.models}", gap["fix"])
        self.assertIn(f"differs from the active store {self.models}", gap["detail"])
        # The app agreeing with the server's store is no mismatch at all.
        self.assertNotIn("ollama.app_store_mismatch",
                         [g["gap_id"] for g in find_gaps(self.profile)])
        # Without a server record the fix still forbids moving or deleting.
        gap = next(g for g in find_gaps(self.make_profile(None))
                   if g["gap_id"] == "ollama.app_store_mismatch")
        self.assertIn("move or delete no folder", gap["fix"])
        # Same folder, other spelling: no mismatch.
        profile = self.make_profile(str(self.models))
        profile["ollama_settings"]["app"]["models"] = str(self.models).upper() + "\\"
        self.assertNotIn("ollama.app_store_mismatch", [g["gap_id"] for g in find_gaps(profile)])

    def test_store_low_fix_names_every_store_part(self):
        """The low-space fix names every STORE_PARTS subfolder, so a move leaves none behind."""
        profile = copy.deepcopy(self.profile)
        profile["disk"] = {"volumes": [{"role": "model_store", "free_bytes": 1024 ** 3}]}
        gap = next(g for g in find_gaps(profile) if g["gap_id"] == "disk.store_low")
        for name in model_store.STORE_PARTS:
            self.assertIn(name, gap["fix"])

    def engines_item(self, target: Path, profile: dict | None = None):
        """The storage.engines item when the drive recommendation names *target*."""
        settings = dict(self.settings, storage_recommendation={"engines": {"folder": str(target)}})
        return find_item(check_all(profile or self.profile, settings, self.ctx()), "storage.engines")

    def test_move_target_holding_a_store_is_refused(self):
        """A target that holds a store, sits in one, or holds any store part gets no move advice."""
        refused = Localizer(locale="en", read_os=False).t
        partial = Path(self._tmp.name) / "partial"
        (partial / "manifests-v2").mkdir(parents=True)
        # D:\Ollama holds a store of its own: moving models\ parts there merges two stores.
        for target in (self.ollama, self.models / "fast", self.ollama / "blobs" / "x", partial):
            item = self.engines_item(target)
            self.assertEqual(item.instructions, [refused("setup.instr.move_store.target_holds_store",
                                                         target=str(target))], str(target))
        # An empty folder outside every store still gets the parts-only move.
        empty = Path(self._tmp.name) / "fast"
        empty.mkdir()
        text = " ".join(self.engines_item(empty).instructions)
        self.assertIn(str(self.models / "blobs"), text)
        self.assert_safe(text)

    def test_unreadable_target_is_refused(self):
        """A target folder that cannot be listed may hold a store: treated as a conflict."""
        target = Path(self._tmp.name) / "locked"
        target.mkdir()
        with mock.patch.object(Path, "iterdir", side_effect=PermissionError("denied")):
            self.assertTrue(model_store.move_target_conflict(target, []))
        self.assertFalse(model_store.move_target_conflict(target, []))

    def test_scope_values_are_plain_text(self):
        """The scope-conflict gap lists folders as text, not a Python list."""
        other = Path(self._tmp.name) / "elsewhere"
        profile = self.make_profile(str(self.ollama), machine=str(other))
        gap = next(g for g in find_gaps(profile) if g["evidence"] == "environment.*.OLLAMA_MODELS")
        self.assertNotIn("['", gap["detail"])
        self.assertIn(str(other), gap["detail"])
        self.assertIn(str(self.models), gap["detail"])

    def test_every_stale_scope_is_reported(self):
        """Two stale in-project scopes: both gaps in one run, and one item removing both variables."""
        second = Path(self._tmp.name) / "src" / "other"
        (second / ".git").mkdir(parents=True)
        profile = self.make_profile(str(self.ollama), user=str(second))
        evidence = [g["evidence"] for g in find_gaps(profile)
                    if g["gap_id"] == "env.ollama_models_machine_project"]
        self.assertIn("environment.machine.OLLAMA_MODELS", evidence)
        self.assertIn("environment.user.OLLAMA_MODELS", evidence)
        item = find_item(check_all(profile, self.settings, self.ctx(env_writer=object())),
                         "env.ollama_models")
        self.assertEqual(item.detail, "setup.env.models_in_project_unused")
        self.assertTrue(item.needs_admin)
        text = " ".join(item.instructions)
        self.assertIn("HKLM", text.upper().replace("HKEY_LOCAL_MACHINE", "HKLM"))
        self.assertIn("HKCU", text.upper().replace("HKEY_CURRENT_USER", "HKCU"))
        self.assertIn(str(self.contacts), text)
        self.assertIn(str(second), text)
        # One restart, at the end, not one per variable.
        restart = item.instructions[-1]
        self.assertEqual(item.instructions.count(restart), 1)
        # Line by line: a command line has no closing period to split sentences on.
        for line in item.instructions:
            self.assert_safe(line)

    def test_link_to_the_store_in_use_is_the_same_store(self):
        """A junction to the store in use is that store: no delete advice for its parts."""
        try:
            import _winapi
            alias = Path(self._tmp.name) / "alias"
            _winapi.CreateJunction(str(self.models), str(alias))
        except (ImportError, AttributeError, OSError) as exc:
            self.skipTest(f"no junction support: {exc}")
        self.assertTrue(model_store.same_folder(alias, self.models))
        profile = self.make_profile(server_store=str(self.models))
        profile["ollama_settings"]["app"] = {}
        profile["environment"]["machine"] = {}
        # The alias listed as a second store, as a profile from another reader could.
        profile["model_store"]["stores"].append(model_store.read_store(alias, False))
        gap = self.store_gap(profile)
        self.assertNotIn(str(alias / "blobs"), gap["fix"])
        self.assertNotIn(str(alias / "manifests"), gap["fix"])

    def test_unexpanded_variable_names_its_store(self):
        """A REG_EXPAND_SZ value (%TEMP%\\...) names its folder: that store is kept, never freed."""
        other = Path(self._tmp.name) / "machine_store"
        _store(other, "svc-model")
        # %VAR% values are Windows registry text (REG_EXPAND_SZ); os.path.expandvars reads them only on Windows.
        if os.name != "nt":
            self.skipTest("%VAR% expansion is Windows only")
        temp = os.environ.get("TEMP")
        real_other = os.path.realpath(other)
        # Only testable when the temp layout sits under %TEMP%.
        if not temp or not real_other.lower().startswith(os.path.realpath(temp).lower()):
            self.skipTest("temp folder not under %TEMP%")
        raw = "%TEMP%" + real_other[len(os.path.realpath(temp)):]
        profile = self.make_profile(server_store=str(self.models), machine=raw)
        profile["ollama_settings"]["app"] = {}
        # candidate_stores expands the raw value, so the store is read where it really is.
        self.assertIn(str(other).lower(), [s["path"].lower() for s in profile["model_store"]["stores"]])
        gap = self.store_gap(profile)
        self.assertNotIn(str(other / "blobs"), gap["fix"])
        self.assertIn("is still named by the System variable OLLAMA_MODELS", gap["fix"])


class Helpers(unittest.TestCase):
    """The folder safety helpers."""

    def test_overlaps_store_portable(self):
        """The same rules with this OS's own absolute paths, so they are checked on every OS."""
        base = Path(os.path.abspath(os.path.join(os.sep, "x", "o")))
        self.assertTrue(model_store.overlaps_store(base, base))
        self.assertTrue(model_store.overlaps_store(Path(base.anchor), base))
        self.assertTrue(model_store.overlaps_store(base / "blobs", base))
        self.assertTrue(model_store.overlaps_store(base / "manifests" / "registry", base))
        # Case and a trailing separator are ignored (the comparison lowers case on every OS).
        self.assertTrue(model_store.overlaps_store(str(base / "blobs").upper() + os.sep, base))
        self.assertFalse(model_store.overlaps_store(base / "blobs", base / "models"))
        self.assertFalse(model_store.overlaps_store(base / "models" / "blobs", base))
        self.assertFalse(model_store.overlaps_store(base / "blobs", None))

    def test_dot_dot_segments_portable(self):
        """``..`` segments name one folder with this OS's own absolute paths."""
        base = os.path.abspath(os.path.join(os.sep, "x", "o"))
        self.assertTrue(model_store.same_folder(os.path.join(base, "models", ".."), base))
        self.assertTrue(model_store.folder_within(os.path.join(base, "models", "..", "blobs"), base))

    @unittest.skipUnless(os.name == "nt", "drive letters and backslashes are Windows path rules")
    def test_overlaps_store(self):
        """A folder overlaps a store when it is, holds, or sits in one of the store's parts."""
        base = Path("X:\\o")
        self.assertTrue(model_store.overlaps_store(base, base))
        self.assertTrue(model_store.overlaps_store(Path("X:\\"), base))
        self.assertTrue(model_store.overlaps_store(base / "blobs", base))
        self.assertTrue(model_store.overlaps_store(base / "manifests" / "registry", base))
        self.assertTrue(model_store.overlaps_store(Path("x:\\O\\BLOBS\\"), base))
        # The nested-store layout: the outer store's blobs do not touch the inner store.
        self.assertFalse(model_store.overlaps_store(base / "blobs", base / "models"))
        self.assertFalse(model_store.overlaps_store(base / "models" / "blobs", base))
        self.assertFalse(model_store.overlaps_store(base / "blobs", None))

    def test_expand(self):
        """Unset values name nothing; ~ expands."""
        self.assertIsNone(model_store.expand_folder(None))
        self.assertIsNone(model_store.expand_folder("   "))
        self.assertEqual(model_store.expand_folder("~"), os.path.expanduser("~"))

    @unittest.skipUnless(os.name == "nt", "drive letters and backslashes are Windows path rules")
    def test_normalize_windows(self):
        """.. segments and mixed separators name one folder."""
        self.assertTrue(model_store.same_folder("X:\\o\\models\\..", "X:\\o"))
        self.assertTrue(model_store.same_folder("X:/o/models", "X:\\o\\models"))
        self.assertTrue(model_store.folder_within("X:\\o\\models\\..\\blobs", "X:\\o"))

    def test_move_target_conflict(self):
        """Store parts in the target, or a target that is or sits in a known store, conflict."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "full" / "blobs").mkdir(parents=True)
            (base / "empty").mkdir()
            self.assertTrue(model_store.move_target_conflict(base / "full", []))
            self.assertFalse(model_store.move_target_conflict(base / "empty", []))
            self.assertTrue(model_store.move_target_conflict(base / "empty", [str(base / "empty")]))
            self.assertTrue(model_store.move_target_conflict(base / "empty" / "x", [str(base / "empty")]))
            # A target above a store is not inside it: the parts land beside the store folder.
            self.assertFalse(model_store.move_target_conflict(base / "new", [str(base / "new" / "s")]))
            self.assertFalse(model_store.move_target_conflict(base / "missing", [None, ""]))

    def test_distinct_folders(self):
        """Unset values drop out; case and trailing slash duplicates count once."""
        self.assertEqual(model_store.distinct_folders(["D:\\A", "d:\\a\\", None, "", "D:\\B"]),
                         ["D:\\A", "D:\\B"])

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
