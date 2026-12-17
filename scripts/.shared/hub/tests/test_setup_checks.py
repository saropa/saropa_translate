"""Tests for the setup checks (WS22 task 1): C16 items from fixture profiles and settings.

Why: the setup screen shows one line per item, so each check must give the
right state for its evidence (one fixture per state: ok, fixable,
instructions, unknown), and checking must never change anything.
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
from hub.setup import (  # noqa: E402
    FIXABLE,
    INSTRUCTIONS,
    OK,
    STATES,
    UNKNOWN,
    SetupContext,
    check_all,
    find_item,
)
from hub.setup.checks import registry_size  # noqa: E402

FIX = _hub_env.fixture_dir("setup")
REGISTRY = json.loads((FIX / "registry.json").read_text(encoding="utf-8"))["models"]


def load(name: str) -> dict:
    """A fixture profile by stem."""
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


def ctx(**kw) -> SetupContext:
    """English context with the fixture registry; writers only when a test passes them."""
    kw.setdefault("registry", REGISTRY)
    return SetupContext(localizer=Localizer(locale="en", read_os=False), **kw)


class FakePull:
    """Download client that records tags; a check must never call it."""

    def __init__(self):
        """No pulls yet."""
        self.pulled: list[str] = []

    def pull(self, tag: str) -> None:
        """Record the tag only."""
        self.pulled.append(tag)


class CheckTests(unittest.TestCase):
    """States per fixture, capability fallbacks, and no side effects."""

    def setUp(self):
        """A temp hub root with every folder present, and settings pointing at it."""
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        for name in ("settings", "logs", "backups", "cache"):
            (self.root / name).mkdir()
        self.settings = {"paths": {"root": str(self.root)}, "model": {"tag": "fake-model:7b"}}

    def tearDown(self):
        """Remove the temp root."""
        self._tmp.cleanup()

    def states(self, items) -> dict:
        """item_id to state."""
        return {i.item_id: i.state for i in items}

    def test_ok_fixture_every_item_ok(self):
        """The clean profile with folders present gives only ok items."""
        items = check_all(load("profile_ok"), self.settings, ctx(ollama_up=lambda: True))
        self.assertTrue(items)
        self.assertEqual({i.state for i in items}, {OK}, self.states(items))
        for item_id in ("folders.settings", "folders.logs", "folders.backups", "folders.cache",
                        "ollama.installed", "python.version", "tools.nvidia_smi",
                        "models.selected", "ollama.running"):
            self.assertIn(item_id, self.states(items))

    def test_fixable_fixture(self):
        """Missing model, missing weights, a missing folder and a user variable are fixable."""
        settings = copy.deepcopy(self.settings)
        settings["model"]["tag"] = "fake-new:9b"
        (self.root / "backups").rmdir()
        items = check_all(load("profile_fixable"), settings,
                          ctx(pull_client=FakePull(), env_writer=object()))
        st = self.states(items)
        self.assertEqual(st["models.missing:fake-new:9b"], FIXABLE)
        self.assertEqual(st["store.blob_missing:fake-other:4b"], FIXABLE)
        self.assertEqual(st["folders.backups"], FIXABLE)
        self.assertEqual(st["env.ollama_models"], FIXABLE)
        for item in items:
            # Every fixable item says what it will change and is never an admin item.
            if item.state == FIXABLE:
                self.assertTrue(item.preview, item.item_id)
                self.assertFalse(item.needs_admin, item.item_id)
                self.assertIsNotNone(item.fix_kind)

    def test_admin_fixture_instructions_only(self):
        """Machine variables and exposure are instructions marked admin."""
        items = check_all(load("profile_admin"), self.settings,
                          ctx(pull_client=FakePull(), env_writer=object()))
        for item_id in ("env.ollama_models", "ollama.network_exposed"):
            item = find_item(items, item_id)
            self.assertIsNotNone(item, item_id)
            self.assertEqual(item.state, INSTRUCTIONS)
            self.assertTrue(item.needs_admin, item_id)
            self.assertTrue(item.instructions)
            self.assertEqual(item.preview, [])

    def test_unknown_fixture(self):
        """Failed probes make their checks unknown and are listed as probe failures."""
        items = check_all(load("profile_unknown"), self.settings, ctx())
        st = self.states(items)
        for item_id in ("ollama.installed", "python.version", "tools.nvidia_smi",
                        "models.selected"):
            self.assertEqual(st[item_id], UNKNOWN, item_id)
        self.assertEqual(st["probe.ollama_failed"], UNKNOWN)
        item = find_item(items, "probe.ollama_failed")
        self.assertEqual(item.params["section"], "ollama")

    def test_states_are_c16_values(self):
        """Every item of every fixture uses a C16 state and a setup catalog key."""
        for name in ("profile_ok", "profile_fixable", "profile_admin", "profile_unknown"):
            for item in check_all(load(name), self.settings, ctx()):
                self.assertIn(item.state, STATES)
                self.assertTrue(item.detail.startswith("setup."), item.detail)

    def test_ids_unique(self):
        """One item per id, even when a gap rule fires twice."""
        profile = load("profile_admin")
        profile["environment"]["user"] = {"OLLAMA_MODELS": "U:\\third"}
        ids = [i.item_id for i in check_all(profile, self.settings, ctx())]
        self.assertEqual(len(ids), len(set(ids)))

    def test_check_changes_nothing(self):
        """A check creates no folder and calls no client."""
        missing = self.root / "new-root"
        pull = FakePull()
        settings = {"paths": {"root": str(missing)}, "model": {"tag": "fake-new:9b"}}
        items = check_all(load("profile_ok"), settings, ctx(pull_client=pull))
        self.assertFalse(missing.exists())
        self.assertEqual(pull.pulled, [])
        self.assertEqual(find_item(items, "folders.logs").state, FIXABLE)

    def test_no_root_folders_unknown(self):
        """Without paths in the settings the folder checks are unknown."""
        items = check_all(load("profile_ok"), {"model": {"tag": "fake-model:7b"}}, ctx())
        self.assertEqual(find_item(items, "folders.cache").state, UNKNOWN)

    def test_folder_inside_project_not_fixable(self):
        """A hub folder inside a git working tree is instructions, never created there."""
        (self.root / ".git").mkdir()
        (self.root / "logs").rmdir()
        item = find_item(check_all(load("profile_ok"), self.settings, ctx()), "folders.logs")
        self.assertEqual(item.state, INSTRUCTIONS)
        self.assertEqual(item.detail, "setup.folder.in_project")

    def test_folder_relative_path_not_fixable(self):
        """A relative folder path is instructions (it would land in the working folder)."""
        settings = {"paths": {"logs": "relative-logs"}}
        item = find_item(check_all(load("profile_ok"), settings, ctx()), "folders.logs")
        self.assertEqual(item.state, INSTRUCTIONS)
        self.assertEqual(item.detail, "setup.folder.not_absolute")

    def test_file_in_the_way(self):
        """A file where a folder belongs is instructions."""
        (self.root / "cache").rmdir()
        (self.root / "cache").write_text("x", encoding="utf-8")
        item = find_item(check_all(load("profile_ok"), self.settings, ctx()), "folders.cache")
        self.assertEqual(item.detail, "setup.folder.not_a_folder")

    def test_download_without_client_is_instructions(self):
        """No download client: the missing model shows the ollama pull command."""
        settings = dict(self.settings, model={"tag": "fake-new:9b"})
        item = find_item(check_all(load("profile_ok"), settings, ctx()), "models.missing:fake-new:9b")
        self.assertEqual(item.state, INSTRUCTIONS)
        self.assertEqual(item.download_bytes, 5_000_000_000)
        self.assertIn("ollama pull fake-new:9b", item.instructions[0])

    def test_download_without_room_is_instructions(self):
        """A download larger than the store drive's free space is not offered as a click."""
        settings = dict(self.settings, model={"tag": "fake-huge:70b"})
        item = find_item(check_all(load("profile_ok"), settings, ctx(pull_client=FakePull())),
                         "models.missing:fake-huge:70b")
        self.assertEqual(item.state, INSTRUCTIONS)
        self.assertIn("300.0 GB", item.instructions[0])

    def test_download_without_ollama_is_instructions(self):
        """Without Ollama there is nothing to pull with."""
        profile = load("profile_ok")
        profile["ollama"]["installed"] = False
        settings = dict(self.settings, model={"tag": "fake-new:9b"})
        items = check_all(profile, settings, ctx(pull_client=FakePull()))
        self.assertEqual(find_item(items, "models.missing:fake-new:9b").state, INSTRUCTIONS)
        self.assertEqual(find_item(items, "ollama.installed").state, INSTRUCTIONS)

    def test_no_model_selected(self):
        """No selection: instructions to choose one."""
        items = check_all(load("profile_ok"), {"paths": {"root": str(self.root)}}, ctx())
        item = find_item(items, "models.selected")
        self.assertEqual(item.state, INSTRUCTIONS)
        self.assertEqual(item.detail, "setup.models.none_selected")

    def test_automatic_pick_note(self):
        """A model from the automatic pick adds one neutral info item that offers Make Default."""
        settings = dict(self.settings, model={"tag": "fake-new:9b", "automatic": True})
        item = find_item(check_all(load("profile_ok"), settings, ctx()), "models.automatic")
        self.assertEqual((item.state, item.neutral, item.fix_kind, item.detail),
                         (OK, True, "make_default", "setup.models.automatic"))
        self.assertEqual(item.params, {"tag": "fake-new:9b"})
        self.assertTrue(item.as_dict()["neutral"])

    def test_automatic_note_says_why(self):
        """The note names the card against the model's need, the model once; no card or no size say what was used."""
        def note(**more):
            settings = dict(self.settings, model={"tag": "fake-new:9b", "automatic": True, **more})
            return find_item(check_all(load("profile_ok"), settings, ctx()), "models.automatic")
        item = note(card_gb=12.0, need_gb=8.0)
        self.assertEqual((item.detail, item.params), ("setup.models.automatic_card", {"tag": "fake-new:9b", "card": "12", "need": "8"}))
        item = note(card_gb=2.0, need_gb=3.5)
        self.assertEqual((item.detail, item.params["card"], item.params["need"]), ("setup.models.automatic_small", "2", "3.5"))
        self.assertEqual(note(card_gb=None, need_gb=6.0).detail, "setup.models.automatic_no_card")
        # A card with no registry size for the tag: the short form, no invented number.
        item = note(card_gb=12.0, need_gb=None)
        self.assertEqual((item.detail, item.params), ("setup.models.automatic", {"tag": "fake-new:9b"}))
        # Each sentence names the model once and fills every placeholder.
        loc = Localizer(locale="en", read_os=False)
        for kw in ({"card_gb": 12.0, "need_gb": 8.0}, {"card_gb": 2.0, "need_gb": 3.5}, {"card_gb": None, "need_gb": 6.0}):
            n = note(**kw)
            text = loc.t(n.detail, **n.params)
            self.assertEqual(text.count("fake-new:9b"), 1, text)
            self.assertNotIn("{", text)

    def test_stored_model_has_no_automatic_note(self):
        """A stored or absent selection adds no automatic-pick note."""
        items = check_all(load("profile_ok"), self.settings, ctx())
        self.assertIsNone(find_item(items, "models.automatic"))
        items = check_all(load("profile_ok"), {"paths": {"root": str(self.root)}}, ctx())
        self.assertIsNone(find_item(items, "models.automatic"))

    def test_python_old(self):
        """Python older than 3.11 is instructions."""
        profile = load("profile_ok")
        profile["python"]["version"] = "3.10.4"
        item = find_item(check_all(profile, self.settings, ctx()), "python.version")
        self.assertEqual(item.state, INSTRUCTIONS)

    def test_nvidia_smi_windows_only(self):
        """nvidia-smi is checked on Windows only."""
        profile = load("profile_ok")
        profile["platform_name"] = "macos"
        self.assertIsNone(find_item(check_all(profile, self.settings, ctx()), "tools.nvidia_smi"))
        profile = load("profile_ok")
        profile["tools"]["found"] = {}
        item = find_item(check_all(profile, self.settings, ctx()), "tools.nvidia_smi")
        self.assertEqual(item.state, INSTRUCTIONS)

    def test_keys(self):
        """Key presence through C13 key_status: present ok, absent instructions, no store unknown."""
        settings = dict(self.settings, engines_needing_keys=["eng_a", "eng_b"])
        status = {"eng_a": "present", "eng_b": "absent"}
        items = check_all(load("profile_ok"), settings, ctx(key_status=status.get))
        self.assertEqual(find_item(items, "keys.present:eng_a").state, OK)
        absent = find_item(items, "keys.present:eng_b")
        self.assertEqual(absent.state, INSTRUCTIONS)
        # The instruction names the translate.py keys subcommand (formerly scripts/keys.py).
        self.assertIn("translate.py keys set eng_b", absent.instructions[0])
        items = check_all(load("profile_ok"), settings, ctx())
        self.assertEqual(find_item(items, "keys.present:eng_a").state, UNKNOWN)

    def test_keys_with_the_ws20_store(self):
        """The real C13 key store (fake protector, temp file): presence only, never a value."""
        from hub.keystore import FakeProtector, KeyStore, key_status

        store = KeyStore(self.root / "keys.dpapi", FakeProtector())
        store.set("eng_a", "fake-key-value-0001")
        settings = dict(self.settings, engines_needing_keys=["eng_a", "eng_b"])
        items = check_all(load("profile_ok"), settings,
                          ctx(key_status=lambda e: key_status(e, store=store)))
        self.assertEqual(find_item(items, "keys.present:eng_a").state, OK)
        self.assertEqual(find_item(items, "keys.present:eng_b").state, INSTRUCTIONS)
        # No item, line or parameter carries the stored value.
        text = json.dumps([i.as_dict() for i in items])
        self.assertNotIn("fake-key-value-0001", text)

    def test_keys_unreadable_store(self):
        """A key store that raises (damaged file, no protector) leaves the item unknown."""
        from hub.keystore import KeyStoreError

        def broken(engine):
            """Fail like a damaged key file."""
            raise KeyStoreError("damaged")

        settings = dict(self.settings, engines_needing_keys=["eng_a"])
        item = find_item(check_all(load("profile_ok"), settings, ctx(key_status=broken)),
                         "keys.present:eng_a")
        self.assertEqual(item.state, UNKNOWN)
        self.assertEqual(item.detail, "setup.keys.unreadable")

    def test_storage_recommendation(self):
        """C10: engines folder differs (instructions), cache differs (fixable with a writer)."""
        other = self.root / "fast"
        other.mkdir()
        settings = dict(self.settings, storage_recommendation={
            "engines": {"folder": "R:\\fast-store"}, "cache": {"folder": str(other)}})
        items = check_all(load("profile_ok"), settings, ctx(settings_writer=lambda k, v: None))
        engines = find_item(items, "storage.engines")
        self.assertEqual(engines.state, INSTRUCTIONS)
        self.assertFalse(engines.needs_admin)
        self.assertEqual(find_item(items, "storage.cache").state, FIXABLE)
        # Without a settings writer the cache change is shown as instructions.
        items = check_all(load("profile_ok"), settings, ctx())
        self.assertEqual(find_item(items, "storage.cache").state, INSTRUCTIONS)
        # Applied recommendation: both ok.
        settings = dict(self.settings, storage_recommendation={
            "engines": {"folder": "S:\\store"}, "cache": {"folder": str(self.root / "cache")}})
        st = self.states(check_all(load("profile_ok"), settings, ctx()))
        self.assertEqual((st["storage.engines"], st["storage.cache"]), (OK, OK))

    def test_storage_engines_machine_scope_is_admin(self):
        """Moving the store when OLLAMA_MODELS is a Machine variable needs administrator rights."""
        profile = load("profile_ok")
        profile["environment"]["machine"] = {"OLLAMA_MODELS": "S:\\store"}
        settings = dict(self.settings, storage_recommendation={"engines": {"folder": "R:\\f"}})
        item = find_item(check_all(profile, settings, ctx()), "storage.engines")
        self.assertTrue(item.needs_admin)

    def test_other_gaps_pass_through(self):
        """A WS18 gap without a dedicated item is shown with its own instruction text."""
        profile = load("profile_ok")
        profile["ram"]["visible_total_bytes"] = 8 * 1024 ** 3
        item = find_item(check_all(profile, self.settings, ctx()), "ram.low")
        self.assertEqual(item.state, INSTRUCTIONS)
        self.assertEqual(item.detail, "setup.gap.other")
        self.assertTrue(item.instructions[0])

    def test_registry_size(self):
        """Registry sizes: exact, estimate, unknown, absent."""
        self.assertEqual(registry_size(REGISTRY, "fake-model:7b"), (4_500_000_000, False))
        self.assertEqual(registry_size(REGISTRY, "fake-other:4b"), (2_500_000_000, True))
        self.assertEqual(registry_size(REGISTRY, "fake-nosize:1b"), (None, False))
        self.assertEqual(registry_size(REGISTRY, "absent:1b"), (None, False))
        self.assertEqual(registry_size(None, "fake-model:7b"), (None, False))


class CatalogTests(unittest.TestCase):
    """Every setup catalog key the code uses exists in English, with its placeholders filled."""

    def test_keys_exist(self):
        """Keys used in hub/setup and hub/cli/setup.py are in en/setup.json."""
        hub = _TESTS.parent
        catalog = json.loads((hub / "l10n" / "locales" / "en" / "setup.json")
                             .read_text(encoding="utf-8"))
        sources = [*sorted((hub / "setup").glob("*.py")), hub / "cli" / "setup.py"]
        text = "".join(p.read_text(encoding="utf-8") for p in sources)
        used = set(re.findall(r'"(setup\.[a-z0-9_.]+)"', text))
        # State labels are built as "setup.state." + state.
        used |= {f"setup.state.{s}" for s in STATES}
        self.assertEqual(sorted(used - set(catalog)), [])

    def test_no_missing_params(self):
        """Rendering every fixture's items reports no missing key or placeholder."""
        loc = Localizer(locale="en", read_os=False)
        c = SetupContext(localizer=loc, registry=REGISTRY, pull_client=FakePull(),
                         env_writer=object(), settings_writer=lambda k, v: None,
                         key_status=lambda e: "absent")
        with tempfile.TemporaryDirectory() as tmp:
            settings = {"paths": {"root": tmp}, "model": {"tag": "fake-new:9b"},
                        "engines_needing_keys": ["eng"],
                        "storage_recommendation": {"engines": {"folder": "R:\\x"},
                                                   "cache": {"folder": tmp}}}
            for name in ("profile_ok", "profile_fixable", "profile_admin", "profile_unknown"):
                for plat in ("windows", "macos"):
                    profile = load(name)
                    profile["platform_name"] = plat
                    for item in check_all(profile, settings, c):
                        loc.t(item.detail, **item.params)
        self.assertEqual(loc.report.as_dict()["missing"], [])


if __name__ == "__main__":
    unittest.main()
