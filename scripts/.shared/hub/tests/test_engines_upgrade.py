"""Engine upgrade (plans/history/2026.12/2026.12.13/engine_upgrade.md B1-B10): registry fields, status states, online check, download,
trial, make default, go back, remove and the old-strings count.

No model runs and nothing is downloaded or fetched: Ollama is a fake client
or a fake transport, the card and disk are ``FakeResources``, the online
fetcher is a function returning canned answers, and the trial uses the
scripted ``FakeBackend``. ``_hub_env`` makes any socket or subprocess fail.
The owner-run go-ahead is only tested for its refusals (tests never set it);
success paths use an owner record with an empty environment, as the Ollama
client tests do.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path, PureWindowsPath
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402
from daemon import schema  # noqa: E402
from hub import causes as causes_mod  # noqa: E402
from hub.cli import engines as engines_cli  # noqa: E402
from hub.engines import actions, eventlog, online, upgrade  # noqa: E402
from hub.engines import settings as es  # noqa: E402
from hub.engines.fake import FakeBackend  # noqa: E402
from hub.engines import ollama as ollama_module  # noqa: E402
from hub.engines.gate import GoAhead, NoGoAhead  # noqa: E402
from hub.engines.ollama import OllamaClient, OllamaError, OllamaUnavailable  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.models import model_choice, model_pick, model_registry, model_settings  # noqa: E402
from hub.pc_profile.live import MIB, FakeResources  # noqa: E402
from hub.redo import oldcache  # noqa: E402
from hub.settings import register  # noqa: E402
from hub.write.commit import commit_value, end_run  # noqa: E402

NOW = datetime(2026, 11, 29, 14, 14, tzinfo=timezone.utc)
GIB = 1024 * MIB
MODELS, META = model_pick.load()


def go_ahead() -> GoAhead:
    """A valid owner record (a dashboard click with a checked token) and no agent variables."""
    return GoAhead.owner_action(schema.owner_record("dashboard", NOW, session_verified=True), environ={})


def tags_entry(name: str, size_gb: float, digest: str = "ab" * 32) -> dict:
    """One /api/tags model entry."""
    return {"name": name, "model": name, "size": int(size_gb * 1e9), "digest": digest}


class FakeClient:
    """A stand-in for OllamaClient: canned version and models, recorded deletes and pulls."""

    def __init__(self, models=(), *, down=False, pull_events=()):
        """*down* makes every call fail as a refused connection."""
        self._models = list(models)
        self.down = down
        self.pull_events = list(pull_events)
        self.deleted: list[str] = []

    def version(self):
        """GET /api/version."""
        if self.down:
            raise OllamaUnavailable("refused")
        return {"version": "0.40.16"}

    def loaded(self):
        """GET /api/ps: the status reads it for the memory warning; nothing is loaded here."""
        return []

    def models(self):
        """GET /api/tags."""
        if self.down:
            raise OllamaUnavailable("refused")
        return list(self._models)

    def delete(self, tag):
        """DELETE /api/delete."""
        self.deleted.append(tag)

    def pull_stream(self, tag):
        """POST /api/pull, streamed."""
        yield from self.pull_events


def status(*, default_tag="qwen3:8b", installed=("qwen3:8b", "qwen3.5:9b"), card_gb=8.0, state="running",
           disk=None, selection=None, previous=None, engine_model=None, now=NOW, free=41 * 10 ** 9):
    """build_status with the real registry and the given PC facts."""
    local = upgrade.LocalOllama(state, "0.40.16" if state == "running" else None,
                                [tags_entry(t, 5.0) for t in installed] if state == "running" else [])
    default = model_pick.pick(MODELS, META, vram_gb=card_gb,
                              selection={"model": "x", "version": default_tag} if default_tag else None)
    return upgrade.build_status(models=MODELS, meta=META, local=local, disk=disk, card=upgrade.Card(card_gb, "GPU"),
                                free_disk=free, store="store", default=default, previous=previous,
                                engine_model=engine_model, selection=selection, trials={}, now=now)


class RegistryTests(unittest.TestCase):
    """B1: the registry carries the upgrade fields."""

    def test_meta_fields(self):
        """List date, watch list, ladder and the unproven digest check."""
        self.assertEqual(META["list_date"], "2026-11-29")
        self.assertIn("qwen4:8b", META["watch"])
        # D7: the hand-kept ladder is gone; the choice is derived from the registry (model_choice).
        self.assertNotIn("default_ladder", META)
        self.assertFalse(META["digest_check"]["proven"])

    def test_qwen4_is_listed_and_watched_but_never_picked(self):
        """The released Qwen4 tag is watched and listed; no automatic choice or offer reaches it on an 8 GB card."""
        tag = "qwen4:35b-a3b"
        self.assertIn(tag, META["watch"])
        # Never a default: not a runnable candidate (no stamp), not the no-card default.
        self.assertNotIn(tag, [c.tag for c in model_choice.candidates(MODELS)])
        self.assertNotEqual(META["no_gpu_default"], tag)
        self.assertNotIn(tag, [k.tag for k in model_pick.known_models(MODELS)])
        # Too big for the owner's card: shown, never offered for trial or download.
        row = {r["tag"]: r for r in status()["models"]}[tag]
        self.assertEqual((row["too_big"], row["offer"], row["vram_source"]), (True, "none", "estimate"))
        self.assertEqual(row["version"], "Qwen 4-35B-A3B")
        # Get License Text refuses a web page, so the link must be the plain license file.
        lic = model_registry.find_model(MODELS, "qwen4")["license"]
        self.assertTrue(lic["source_url"].endswith("/raw/main/LICENSE"), lic["source_url"])

    def test_qwen4_is_offered_only_as_a_download_where_it_fits(self):
        """A card with room gets it as the suggested download; the default stays until a person changes it."""
        s = status(card_gb=48.0, installed=("qwen3:8b",))
        rep = s["default"]["replacement"]
        self.assertEqual((rep["tag"], rep["offer"], rep["download_text"], rep["disk_ok"]),
                         ("qwen4:35b-a3b", "download", "37.0 GB", True))
        # With nobody choosing, the automatic choice on that card is still the rule's pick (qwen3.5:9b), not the new model.
        self.assertEqual(model_pick.pick(MODELS, META, vram_gb=48.0).tag, "qwen3.5:9b")

    def test_qwen4_records_its_license_read_and_required_ollama(self):
        """The license counts as verified with its hash; the required Ollama is a plain note, written once."""
        model, version = model_registry.find_version(MODELS, "qwen4:35b-a3b")
        self.assertEqual(model["license"]["verification"], "verified")
        self.assertIn("sha256 ", model["license"]["notes"])
        self.assertEqual(json.dumps(model).count("Ollama 0.40.21 or newer is required"), 1)
        self.assertIn("Ollama 0.40.21 or newer is required", version["status"])

    def test_every_model_has_a_family_and_every_version_a_need_block(self):
        """No model or version is missing the fields the upgrade check reads."""
        for model in MODELS:
            self.assertTrue(model.get("family"), model["id"])
            self.assertIsInstance(model.get("replaces"), list, model["id"])
            for version in model["versions"]:
                self.assertIn("vram_need_gb", version, model["id"])

    def test_status_text_never_claims_installed_state(self):
        """Installed state comes from Ollama or the store, never from prose (B1 stale-text fix)."""
        for model in MODELS:
            for version in model["versions"]:
                text = (version.get("status") or "").lower()
                self.assertNotIn("installed", text, version.get("tag"))
                self.assertNotIn("pulled", text, version.get("tag"))

    def test_family_chain(self):
        """qwen3.8 is newer than every older Qwen line; qwen3 is older than qwen3.5."""
        older = upgrade.family_generations(MODELS)
        self.assertEqual(older["qwen3.8"], {"qwen3.6", "qwen3.5", "qwen3", "qwen2.5"})
        self.assertEqual(upgrade.relation(MODELS, "qwen3", "qwen3.5"), upgrade.REL_NEWER)
        self.assertEqual(upgrade.relation(MODELS, "qwen3.5", "qwen3"), upgrade.REL_OLDER)
        # Index-Translate is a fine-tune, not a Qwen upgrade in Ollama's sense.
        self.assertEqual(upgrade.relation(MODELS, "qwen3", "index-translate"), upgrade.REL_OTHER)

    def test_vram_need_unknown_is_never_zero(self):
        """A null need is unknown, not a model that fits anything."""
        self.assertEqual(model_registry.vram_need({"vram_need_gb": {"value": None}}), (None, "unknown"))
        self.assertEqual(model_registry.vram_need({}), (None, "unknown"))
        self.assertEqual(model_registry.vram_need({"vram_need_gb": {"value": 5.5, "source": "measured"}}),
                         (5.5, "measured"))


class PickTests(unittest.TestCase):
    """B2: one choice for the old pipeline and the Engines page."""

    def test_eight_gb_card_without_a_choice_gets_the_latest_generation(self):
        """D7: an 8 GB card gets qwen3.5:9b (latest generation, largest version that fits)."""
        self.assertEqual(model_pick.pick(MODELS, META, vram_gb=8.0).tag, "qwen3.5:9b")

    def test_selection_wins(self):
        """A stored choice is used as is."""
        chosen = model_pick.pick(MODELS, META, vram_gb=8.0, selection={"model": "qwen3.5", "version": "qwen3.5:9b"})
        self.assertEqual((chosen.tag, chosen.source, chosen.stamp), ("qwen3.5:9b", "selection", "qwen3_5_9b_local"))

    def test_registry_without_a_runnable_model_is_refused(self):
        """No version with a tag, a stamp and a need is a registry defect, not a silent guess."""
        with self.assertRaises(ValueError):
            model_pick.pick([], {}, vram_gb=None)
        with self.assertRaises(ValueError):
            model_pick.pick([], {}, vram_gb=8.0)


class StatusTests(unittest.TestCase):
    """B3: every state of the default model and of Ollama."""

    @classmethod
    def setUpClass(cls):
        """English lines regardless of the machine's locale."""
        configure(locale="en")

    def test_catalog_says_download_state_and_size_of_every_listed_version(self):
        """Fix: a model that is not installed and not newer had no row, so screens called it unknown with no size."""
        built = status(installed=("qwen3.5:9b",))
        rows = {r["tag"]: r for r in built["catalog"]}
        self.assertEqual((rows["translategemma:4b"]["installed"], rows["translategemma:4b"]["download_bytes"]),
                         (False, 3_300_000_000))
        self.assertTrue(rows["qwen3.5:9b"]["installed"])
        # Neither Ollama nor the model folder answered: unknown, never "not downloaded".
        unknown = status(installed=(), state="not_running", disk=None)
        self.assertTrue(all(r["installed"] is None for r in unknown["catalog"]))

    def test_old_with_replacement_installed(self):
        """The owner's PC today: qwen3:8b is old, qwen3.5:9b is installed and fits."""
        s = status()
        self.assertEqual(s["schema"], "engines-status.v1")
        self.assertEqual(s["default"]["state"], upgrade.OLD)
        rep = s["default"]["replacement"]
        self.assertEqual((rep["tag"], rep["installed"], rep["offer"], rep["fits"]), ("qwen3.5:9b", True, "try", True))
        self.assertIn("OLD. Replaced by qwen3.5:9b (already installed", "\n".join(s["lines"]))
        self.assertEqual(s["checked_at_text"], "2:14 PM")
        # Newer but too big: listed, greyed out, never offered.
        big = {r["tag"]: r for r in s["models"]}["qwen3.6:27b"]
        self.assertTrue(big["too_big"])
        self.assertEqual(big["offer"], "none")
        self.assertIn("qwen3.6:27b - newer, but needs about 17 GB", "\n".join(s["lines"]))

    def test_old_with_replacement_to_download(self):
        """Not installed: the offer is a download with its size and the disk check."""
        s = status(installed=("qwen3:8b",))
        rep = s["default"]["replacement"]
        self.assertEqual((rep["tag"], rep["offer"], rep["download_text"], rep["disk_ok"]),
                         ("qwen3.5:9b", "download", "6.6 GB", True))
        self.assertIn("not installed (6.6 GB download, 41.0 GB free)", "\n".join(s["lines"]))

    def test_current_with_rollback_and_removal(self):
        """qwen3.5:9b as the default: current; qwen3:8b may be removed and is the way back."""
        previous = {"model": "qwen3", "version": "qwen3:8b"}
        s = status(default_tag="qwen3.5:9b", previous=previous)
        self.assertEqual(s["default"]["state"], upgrade.CURRENT)
        self.assertTrue(s["rollback"]["available"])
        self.assertEqual([(r["tag"], r["ends_rollback"]) for r in s["removable"]], [("qwen3:8b", True)])

    def test_offer_is_the_pick_and_nothing_else(self):
        """D7: the offer is the automatic pick for the card: qwen3.5:9b over qwen3:14b or qwen3:8b, never over itself."""
        for default in ("qwen3:14b", "qwen3:8b"):
            with self.subTest(default=default):
                s = status(default_tag=default, card_gb=12.0, installed=(default, "qwen3.5:9b"))
                self.assertEqual(s["default"]["replacement"]["tag"], "qwen3.5:9b")
                self.assertEqual(s["default"]["state"], upgrade.OLD)
        s = status(default_tag="qwen3.5:9b", card_gb=12.0, installed=("qwen3.5:9b",))
        self.assertIsNone(s["default"]["replacement"])
        self.assertEqual(s["default"]["state"], upgrade.CURRENT)

    def test_the_automatic_pick_is_current_on_every_card(self):
        """The pick and the upgrade check use one ranking: the automatic default is never reported old."""
        for card in (4.0, 6.0, 8.0, 12.0, 16.0):
            tag = model_pick.pick(MODELS, META, vram_gb=card).tag
            with self.subTest(card=card, tag=tag):
                s = status(default_tag=tag, card_gb=card, installed=(tag,))
                self.assertNotEqual(s["default"]["state"], upgrade.OLD)

    def test_not_installed(self):
        """A default that is not on this PC cannot run: that state comes first."""
        s = status(default_tag="qwen3.5:9b", installed=("qwen3:8b",))
        self.assertEqual(s["default"]["state"], upgrade.MISSING)

    def test_too_big(self):
        """A chosen model larger than the card."""
        s = status(default_tag="qwen3:8b", card_gb=4.0)
        self.assertEqual(s["default"]["state"], upgrade.TOO_BIG)

    def test_unknown_without_a_card(self):
        """No card read: fit unknown, so "current" would be a guess."""
        s = status(default_tag="qwen3:8b", card_gb=None)
        self.assertEqual(s["default"]["state"], upgrade.UNKNOWN)
        self.assertIn("not read", "\n".join(s["lines"]))

    def test_hf_default_without_a_memory_figure_is_current(self):
        """An installed hf.co default whose registry row has no memory figure is "current", not "unknown".

        Fix: Index-Translate-9B and Hy-MT3-7B have a null ``vram_need_gb`` (loaded fine, size never recorded),
        so their fit was unknown and the state read "unknown" with the line "the card was not read" on a card
        that was read. The tag matches the registry row (Ollama lists hf.co tags in their own case).
        """
        for tag in ("hf.co/IndexTeam/Index-Translate-9B-GGUF:Q4_K_M", "hf.co/tencent/Hy-MT3-7B-GGUF:Q4_K_M"):
            with self.subTest(tag=tag):
                s = status(default_tag=tag, installed=(tag,), card_gb=8.0)
                row = s["default"]["row"]
                # The row IS the registry's: matched by tag, no memory figure, installed, fit unknown.
                self.assertEqual((row["tag"], row["installed"], row["vram_need_gb"], row["fits"]),
                                 (tag, True, None, None))
                self.assertEqual(s["default"]["state"], upgrade.CURRENT)
                self.assertNotIn("not read", "\n".join(s["lines"]))
                # An unread card still makes "current" a guess, whatever the registry knows.
                self.assertEqual(status(default_tag=tag, installed=(tag,), card_gb=None)["default"]["state"],
                                 upgrade.UNKNOWN)
                # Not downloaded: that comes first, as for every model.
                self.assertEqual(status(default_tag=tag, installed=("qwen3:8b",), card_gb=8.0)["default"]["state"],
                                 upgrade.MISSING)

    def test_ollama_down_reads_the_store(self):
        """Ollama not running: installed models come from the manifests on disk."""
        disk = [{"tag": "qwen3:8b", "size_bytes": 5_200_000_000}, {"tag": "bad:1", "error": "damaged"}]
        s = status(state=upgrade.NOT_RUNNING, disk=disk)
        rows = {r["tag"]: r for r in s["models"]}
        self.assertTrue(rows["qwen3:8b"]["installed"])
        self.assertFalse(rows["qwen3.5:9b"]["installed"])
        self.assertNotIn("bad:1", rows)
        self.assertIn("Ollama is not running", s["lines"][0])

    def test_unchecked_without_store_is_unknown(self):
        """No answer and no store: installed is unknown (None), never "no"."""
        s = status(state=upgrade.UNCHECKED, disk=None)
        self.assertIsNone(s["default"]["row"]["installed"])

    def test_stale_list(self):
        """Past the warning age the page says the list may be out of date."""
        s = status(now=NOW + timedelta(days=75))
        self.assertTrue(s["model_list"]["stale"])
        self.assertIn("Model list is 75 days old", "\n".join(s["lines"]))

    def test_hub_override_is_said(self):
        """engine.model overrides the model table for hub runs; the page must say so."""
        s = status(engine_model="qwen2.5:7b")
        self.assertIn("Hub runs use qwen2.5:7b", "\n".join(s["lines"]))


class ReadOllamaTests(unittest.TestCase):
    """B3: how Ollama's state is read."""

    def test_states(self):
        """Running, not running, not installed and unchecked (agent session)."""
        self.assertEqual(upgrade.read_ollama(lambda: FakeClient([tags_entry("qwen3:8b", 5.2)]), installed=True).state,
                         upgrade.RUNNING)
        self.assertEqual(upgrade.read_ollama(lambda: FakeClient(down=True), installed=True).state, upgrade.NOT_RUNNING)
        self.assertEqual(upgrade.read_ollama(lambda: FakeClient(down=True), installed=False).state,
                         upgrade.NOT_INSTALLED)

        def refused():
            """The gate refusing, as in an agent session."""
            raise NoGoAhead("agent")
        self.assertEqual(upgrade.read_ollama(refused, installed=True).state, upgrade.UNCHECKED)

    def test_real_read_client_needs_no_go_ahead_and_only_reads(self):
        """In an agent session with no go-ahead: two local GETs, and nothing else can be sent."""
        sent = []

        def transport(method, url, body, timeout):
            """Record the request and answer like Ollama."""
            sent.append((method, url, body))
            return 200, b'{"version": "0.40.16", "models": []}'

        with mock.patch.dict("os.environ", {"CLAUDECODE": "1", "SAROPA_TRANSLATE_OWNER_GO": ""}), \
                mock.patch.object(ollama_module, "urllib_transport", transport), \
                mock.patch("subprocess.Popen", side_effect=AssertionError("started a process")):
            local = upgrade.read_ollama(engines_cli._read_client, installed=True)
        self.assertEqual(local.state, upgrade.RUNNING)
        self.assertEqual(sent, [("GET", "http://127.0.0.1:11434/api/version", None),
                                ("GET", "http://127.0.0.1:11434/api/tags", None)])
        reader = engines_cli._read_client()
        for name in ("pull", "pull_stream", "load", "chat", "chat_stream", "delete", "unload"):
            self.assertFalse(hasattr(reader, name), name)

    def test_stopped_server_is_reported_not_started(self):
        """No answer: not running, with no second kind of request and no process."""
        sent = []

        def transport(method, url, body, timeout):
            """Refuse the connection, as a stopped server does."""
            sent.append(method)
            raise ollama_module.OllamaUnavailable("refused")

        with mock.patch.object(ollama_module, "urllib_transport", transport), \
                mock.patch("subprocess.Popen", side_effect=AssertionError("started a process")):
            local = upgrade.read_ollama(engines_cli._read_client, installed=True)
        self.assertEqual((local.state, sent), (upgrade.NOT_RUNNING, ["GET"]))


class OnlineTests(unittest.TestCase):
    """B4: manifest hash against local digest, watch list, cache and log."""

    def setUp(self):
        """A temp hub folder for the cache."""
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def test_manifest_urls(self):
        """Library tags, namespaced tags, latest, and Hugging Face skipped."""
        self.assertEqual(online.manifest_url("qwen3:8b"),
                         "https://registry.ollama.ai/v2/library/qwen3/manifests/8b")
        self.assertEqual(online.manifest_url("user/m"), "https://registry.ollama.ai/v2/user/m/manifests/latest")
        self.assertIsNone(online.manifest_url("hf.co/IndexTeam/Index-Translate-9B-GGUF:Q4_K_M"))

    def fetch(self, answers):
        """A fetcher returning (status, body) by URL suffix; records the URLs asked."""
        asked = []

        def fetch(url, timeout):
            """Canned answer, or no connection when *answers* is None."""
            asked.append(url)
            if answers is None:
                raise OSError("no connection")
            for suffix, answer in answers.items():
                if url.endswith(suffix):
                    return answer
            return 404, b""
        return fetch, asked

    def test_unproven_reports_hashes_and_decides_nothing(self):
        """Hashes differ, but without the proof no newer build is claimed."""
        import hashlib  # noqa: PLC0415
        body = b'{"layers": []}'
        fetch, asked = self.fetch({"qwen3/manifests/8b": (200, body), "qwen4/manifests/8b": (200, b"{}")})
        r = online.check({"qwen3:8b": "sha256:" + "0" * 64, "hf.co/x/y:Q4": None}, ["qwen4:8b", "qwen4:4b"],
                         proven=False, fetch=fetch, now=NOW)
        build = {b["tag"]: b for b in r["builds"]}
        self.assertEqual(build["qwen3:8b"]["remote_sha256"], hashlib.sha256(body).hexdigest())
        self.assertFalse(build["qwen3:8b"]["same"])
        self.assertIsNone(build["qwen3:8b"]["newer_build"])
        self.assertEqual(build["hf.co/x/y:Q4"]["skipped"], "not_on_ollama_registry")
        self.assertEqual({w["tag"]: w["released"] for w in r["watch"]}, {"qwen4:8b": True, "qwen4:4b": False})
        # Only public tag names went out: three registry URLs, nothing for the Hugging Face tag.
        self.assertEqual(len(asked), 3)
        self.assertTrue(all(u.startswith("https://registry.ollama.ai/v2/") for u in asked))

    def test_proven_flags_a_newer_build(self):
        """With the proof recorded, a different hash is a newer build; the same hash is not."""
        import hashlib  # noqa: PLC0415
        body = b"manifest"
        fetch, _ = self.fetch({"manifests/8b": (200, body)})
        same = online.check({"qwen3:8b": hashlib.sha256(body).hexdigest()}, [], proven=True, fetch=fetch, now=NOW)
        self.assertFalse(same["builds"][0]["newer_build"])
        newer = online.check({"qwen3:8b": "f" * 64}, [], proven=True, fetch=fetch, now=NOW)
        self.assertTrue(newer["builds"][0]["newer_build"])

    def test_offline_is_said_and_not_cached(self):
        """Every request failing is "offline"; that result is never reused."""
        fetch, _ = self.fetch(None)
        r = online.check({"qwen3:8b": None}, ["qwen4:8b"], proven=False, fetch=fetch, now=NOW)
        self.assertTrue(r["offline"])
        online.save_cache(self.root, r)
        self.assertIsNone(online.load_cache(self.root, max_age_hours=12, now=NOW))

    def test_latest_ollama_release(self):
        """One more request: the newest release against the running version; unreadable stays unknown."""
        def fetch(url, timeout):
            """The release answer."""
            self.assertEqual(url, online.OLLAMA_RELEASE_URL)
            return 200, b'{"tag_name": "v0.41.0"}'
        r = online.check({}, [], proven=False, fetch=fetch, now=NOW, release=True, ollama_version="0.40.16")
        self.assertEqual((r["ollama_release"]["latest"], r["ollama_release"]["update_available"], r["requests"]),
                         ("0.41.0", True, 1))
        for have, expected in (("0.41.0", False), (None, None)):
            self.assertIs(online.latest_ollama(have, fetch, 1.0)["update_available"], expected)
        garbled = online.latest_ollama("0.41.0", lambda url, timeout: (200, b"<html>"), 1.0)
        self.assertEqual((garbled["latest"], garbled["update_available"]), (None, None))
        self.assertEqual(online.DEFAULT_MAX_AGE_HOURS, 24.0)

    def test_version_is_stated_plainly(self):
        """Every model row says its version the way a person would."""
        for name, tag, text in (("Qwen3", "qwen3:8b", "Qwen 3, 8B"), ("Qwen3.5", "qwen3.5:9b", "Qwen 3.5, 9B"),
                                ("Index-Translate-9B", "hf.co/x/y:Q4_K_M", "Index-Translate-9B"),
                                (None, "llama3:latest", "llama 3")):
            self.assertEqual(upgrade.version_text(name, tag), text)

    def test_cache_reused_until_it_ages(self):
        """A fresh result is reused (marked from_cache); an old one is not."""
        fetch, _ = self.fetch({})
        r = online.check({}, ["qwen4:8b"], proven=False, fetch=fetch, now=NOW)
        online.save_cache(self.root, r)
        self.assertTrue(online.load_cache(self.root, max_age_hours=12, now=NOW + timedelta(hours=1))["from_cache"])
        self.assertIsNone(online.load_cache(self.root, max_age_hours=12, now=NOW + timedelta(hours=13)))

    def test_each_request_is_logged(self):
        """B10: one log line per request and one for the check."""
        fetch, _ = self.fetch({})
        online.check({}, ["qwen4:8b"], proven=False, fetch=fetch, now=NOW)
        events = [e for _t, e, _f in eventlog.read(eventlog.log_path(datetime.now().astimezone()))]
        self.assertIn("engines.online.request", events)
        self.assertIn("engines.online", events)

    def test_real_fetcher_refuses_other_hosts(self):
        """Tag names never go anywhere but the Ollama registry."""
        with self.assertRaises(ValueError):
            online.urllib_fetch("https://example.com/v2/x", 1.0)


class PullTests(unittest.TestCase):
    """B5: disk check, progress events, go-ahead."""

    EVENTS = [{"status": "pulling manifest"},
              {"status": "pulling abc", "digest": "sha256:abc", "total": 6_600_000_000, "completed": 0},
              {"status": "pulling abc", "digest": "sha256:abc", "total": 6_600_000_000, "completed": 2_112_000_000},
              {"status": "pulling abc", "digest": "sha256:abc", "total": 6_600_000_000, "completed": 2_113_000_000},
              {"status": "success"}]

    def test_progress_text_and_dedupe(self):
        """Done of total and percent; a repeat of the same percent is not sent again."""
        out = []
        actions.pull(FakeClient(pull_events=self.EVENTS), "qwen3.5:9b", need_bytes=6_600_000_000,
                     free_bytes=41 * 10 ** 9, emit=out.append, now=lambda: NOW)
        texts = [e["text"] for e in out if e["event"] == "progress" and e["status"] == "pulling abc"]
        self.assertEqual(texts, ["0.0 of 6.6 GB, 0%", "2.1 of 6.6 GB, 32%"])
        self.assertEqual((out[0]["event"], out[0]["started_text"], out[-1]["event"]), ("start", "2:14 PM", "done"))

    def test_disk_too_small_refuses_before_any_request(self):
        """Not enough room: nothing is asked of Ollama."""
        client = FakeClient(pull_events=self.EVENTS)
        with self.assertRaises(actions.DiskTooSmall):
            actions.pull(client, "qwen3.5:9b", need_bytes=6_600_000_000, free_bytes=10 ** 9, emit=lambda e: None)

    def test_client_pull_stream_and_delete(self):
        """The real client streams /api/pull and sends DELETE /api/delete, behind the go-ahead."""
        sent = []

        def stream(url, body, first, idle):
            """Fake streamed answer."""
            sent.append((url, json.loads(body)))
            yield b'{"status":"pulling manifest"}\n'
            yield b'{"status":"success"}\n'

        def transport(method, url, body, timeout):
            """Fake JSON call."""
            sent.append((method, url, json.loads(body)))
            return 200, b"{}"

        client = OllamaClient(go_ahead(), transport=transport, stream_transport=stream)
        self.assertEqual([e["status"] for e in client.pull_stream("qwen3.5:9b")], ["pulling manifest", "success"])
        client.delete("qwen3:8b")
        self.assertEqual(sent[0], ("http://127.0.0.1:11434/api/pull", {"model": "qwen3.5:9b", "stream": True}))
        self.assertEqual(sent[1], ("DELETE", "http://127.0.0.1:11434/api/delete", {"model": "qwen3:8b"}))

    def test_stream_error_line_raises(self):
        """Ollama reports a failed pull inside the stream."""
        def stream(url, body, first, idle):
            """A stream that fails after one line."""
            yield b'{"error":"pull model manifest: file does not exist"}\n'
        client = OllamaClient(go_ahead(), transport=lambda *a: (200, b"{}"), stream_transport=stream)
        with self.assertRaises(OllamaError):
            list(client.pull_stream("nope:1"))

    def test_pull_error_text_reaches_the_caller(self):
        """An Ollama too old for a model (qwen4 on an old server) fails with Ollama's own words, not silently."""
        def stream(url, body, first, idle):
            """The refusal as Ollama v0.40.21 words it (server/images.go), as an in-stream error line."""
            yield b'{"status":"pulling manifest"}\n'
            yield b'{"error":"model requires ollama version 0.40.21 or newer (current version is v0.40.16)"}\n'
        client = OllamaClient(go_ahead(), transport=lambda *a: (200, b"{}"), stream_transport=stream)
        events = []
        with self.assertRaisesRegex(OllamaError, "requires ollama version 0.40.21") as caught:
            actions.pull(client, "qwen4:35b-a3b", need_bytes=None, free_bytes=None, emit=events.append)
        # The page got the start line and no false "done".
        self.assertEqual([e["event"] for e in events if e["event"] != "progress"], ["start"])
        self.assertTrue(actions.is_version_refusal(str(caught.exception)))

    def test_version_refusal_wordings(self):
        """Both of Ollama's wordings (local check and the registry's 412) are known; other errors are not."""
        self.assertTrue(actions.is_version_refusal("pull model manifest: 412: The model you are attempting to pull "
                                                   "requires a newer version of Ollama that may be in pre-release."))
        self.assertFalse(actions.is_version_refusal("pull model manifest: file does not exist"))
        self.assertFalse(actions.is_version_refusal(None))


class TrialTests(unittest.TestCase):
    """B6: the sample, old against new, nothing written."""

    def test_sample_is_even_and_shared(self):
        """20 strings: five each in de, ar, ja and zh, the same five in each."""
        pairs = actions.pick_sample(actions.load_sample(), 20, META["trial_locales"])
        self.assertEqual(len(pairs), 20)
        by_locale = {}
        for row, locale in pairs:
            by_locale.setdefault(locale, []).append(row["id"])
        self.assertEqual(sorted(by_locale), ["ar", "de", "ja", "zh"])
        self.assertEqual(len({tuple(ids) for ids in by_locale.values()}), 1)

    def test_old_against_new(self):
        """A clean new model passes; an old one that drops spans fails the hard checks."""
        rows = [r for r in actions.load_sample() if "{" in r["english"] and not r.get("icu")][:2]
        pairs = [(r, "de") for r in rows]
        backends = {"old:1": FakeBackend(script=("drop",)), "new:1": FakeBackend()}
        record = actions.run_trial("old:1", "new:1", backend_for=backends.__getitem__, settings=es.EngineSettings(),
                                   pairs=pairs, now=NOW)
        self.assertEqual(record["schema"], "engines-trial.v1")
        self.assertEqual((record["new"]["passed"], record["new"]["total"]), (2, 2))
        self.assertEqual(record["old"]["passed"], 0)
        self.assertTrue(record["side_by_side"][0]["old"]["hard"])

    def test_transient_stops_the_rest(self):
        """A server that goes away: the rest is not run, not counted as failed."""
        rows = actions.load_sample()[:3]
        record = actions.run_trial("a:1", "b:1", backend_for=lambda m: FakeBackend(script=("down",)),
                                   settings=es.EngineSettings(), pairs=[(r, "de") for r in rows], now=NOW)
        self.assertEqual((record["old"]["failed"], record["old"]["not_run"]), (0, 3))


class CliTests(unittest.TestCase):
    """The CLI on a temp hub with fake seams (status JSON, make default, go back, remove, refusals)."""

    @classmethod
    def setUpClass(cls):
        """English lines regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """Temp hub and store; fake card, disk and Ollama."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.hub = self.tmp / "hub"
        self.hub.mkdir()
        self.client = FakeClient([tags_entry("qwen3:8b", 5.2), tags_entry("qwen3.5:9b", 6.6)])
        res = FakeResources(vram={"Fake GPU": (6 * GIB, 8 * GIB)})
        self.patches = [mock.patch.object(engines_cli, "_resources", lambda: res),
                        mock.patch.object(engines_cli, "_read_client", lambda: self.client),
                        mock.patch.object(engines_cli, "_store", lambda: self.tmp / "store"),
                        mock.patch.object(engines_cli, "_which", lambda name: "ollama"),
                        # The status reads sign-in entries: never this PC's registry.
                        mock.patch.object(engines_cli, "_signin_entries", lambda _plat: None),
                        mock.patch.object(engines_cli, "_now", lambda: NOW)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        """Stop the patches and remove the temp folder."""
        for p in self.patches:
            p.stop()
        self._tmp.cleanup()

    def cli(self, *args):
        """Run ``engines`` with the temp hub; returns (code, stdout, stderr)."""
        return wp.run_cli(engines_cli, ["--settings-dir", str(self.hub), *args])

    def test_status_never_goes_online(self):
        """The on-open check does not touch the online fetcher."""
        with mock.patch.object(engines_cli, "_fetch", side_effect=AssertionError("went online")):
            code, _out, err = self.cli("status", "--format", "json")
        self.assertEqual(code, 0, err)

    def test_status_json(self):
        """The page's on-open call: JSON with the default and its state (D7: the 8 GB card's pick is current, not old)."""
        code, out, err = self.cli("status", "--format", "json")
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual((data["default"]["tag"], data["default"]["source"], data["default"]["state"]),
                         ("qwen3.5:9b", "card", "current"))
        self.assertEqual(data["card"]["total_gb"], 8.0)
        self.assertEqual(data["ollama"], {"state": "running", "version": "0.40.16", "reason": None})
        log = eventlog.read(eventlog.log_path(datetime.now().astimezone()))
        self.assertIn("engines.status", [e for _t, e, _f in log])

    def test_status_text(self):
        """The text view starts with the title and the checked time."""
        code, out, _ = self.cli("status")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("Saropa Translate - Engines. Checked 2:14 PM"))

    def test_make_default_then_go_back(self):
        """Make default stores the choice and remembers the card-size one; Go back restores it."""
        # The automatic pick on this 8 GB card is qwen3.5:9b (D7), so the older model is the change.
        code, out, err = self.cli("make-default", "qwen3:8b", "--format", "json")
        self.assertEqual(code, 0, err)
        made = json.loads(out)
        self.assertEqual(made["selection"]["version"], "qwen3:8b")
        self.assertEqual(made["previous"], {"model": None, "version": "qwen3.5:9b", "auto": True})
        data = json.loads(self.cli("status", "--format", "json")[1])
        # The chosen older model is old again: the automatic pick outranks it and fits.
        self.assertEqual((data["default"]["tag"], data["default"]["state"]), ("qwen3:8b", "old"))
        self.assertEqual(data["default"]["replacement"]["tag"], "qwen3.5:9b")
        self.assertTrue(data["rollback"]["available"])
        code, out, _ = self.cli("go-back", "--format", "json")
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)["restored_auto"])
        self.assertIsNone(model_settings.load_selection(self.hub / "models"))
        # The way forward is kept: a second Go back returns to the chosen model.
        self.cli("go-back")
        self.assertEqual(model_settings.load_selection(self.hub / "models")["version"], "qwen3:8b")

    def test_go_back_expect_refuses_a_changed_default(self):
        """Undo names the tag its Make Default stored; a different stored default refuses, and nothing is written."""
        self.cli("make-default", "qwen3:8b", "--format", "json")
        # Another window chose a third model after this click.
        self.cli("make-default", "qwen3:14b", "--format", "json")
        before = (self.hub / "models" / "selection.json").read_bytes()
        code, _, err = self.cli("go-back", "--expect", "qwen3:8b")
        self.assertEqual(code, 2)
        # What failed, why, and what to do, in the same message.
        self.assertIn("Not undone", err)
        self.assertIn("changed after this Make Default", err)
        self.assertIn("This PC > Models", err)
        self.assertEqual((self.hub / "models" / "selection.json").read_bytes(), before)
        self.assertEqual(model_settings.load_selection(self.hub / "models")["version"], "qwen3:14b")

    def test_go_back_expect_matching_default_undoes(self):
        """The stored default is still the one the click set (any letter case): Undo works as before."""
        self.cli("make-default", "qwen3:8b", "--format", "json")
        code, out, err = self.cli("go-back", "--expect", "QWEN3:8B", "--format", "json")
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["restored_auto"])
        self.assertIsNone(model_settings.load_selection(self.hub / "models"))

    def test_go_back_expect_trims_whitespace(self):
        """Leading and trailing whitespace on the expected tag does not cause a false refusal."""
        self.cli("make-default", "qwen3:8b", "--format", "json")
        code, _, err = self.cli("go-back", "--expect", "  qwen3:8b \t")
        self.assertEqual(code, 0, err)
        self.assertIsNone(model_settings.load_selection(self.hub / "models"))

    def test_go_back_expect_mixed_case_matches_registry_tag(self):
        """Case is ignored for registry tags: a mixed-case expectation still undoes."""
        self.cli("make-default", "qwen3:8b", "--format", "json")
        code, _, _ = self.cli("go-back", "--expect", "Qwen3:8B")
        self.assertEqual(code, 0)

    def test_go_back_expect_empty_refuses_and_writes_nothing(self):
        """An empty or blank expectation names nothing: refused, file untouched."""
        self.cli("make-default", "qwen3:8b", "--format", "json")
        before = (self.hub / "models" / "selection.json").read_bytes()
        for blank in ("", "   "):
            with self.subTest(blank=blank):
                code, _, err = self.cli("go-back", "--expect", blank)
                self.assertEqual(code, 2)
                self.assertIn("Not undone", err)
                self.assertEqual((self.hub / "models" / "selection.json").read_bytes(), before)

    def test_go_back_expect_with_no_stored_default_refuses(self):
        """Expecting a tag when no default is stored (selection cleared) is a changed default: refused."""
        self.cli("make-default", "qwen3:8b", "--format", "json")
        # Undo once: the stored choice is now cleared, the newer one is remembered as previous.
        self.cli("go-back")
        self.assertIsNone(model_settings.load_selection(self.hub / "models"))
        before = (self.hub / "models" / "selection.json").read_bytes()
        code, _, err = self.cli("go-back", "--expect", "qwen3:8b")
        self.assertEqual(code, 2)
        self.assertIn("Not undone", err)
        self.assertEqual((self.hub / "models" / "selection.json").read_bytes(), before)

    def test_go_back_expect_digest_tag_compares_exactly_after_trim(self):
        """A name@sha256:... tag is trimmed but never case-folded: a different-case digest refuses."""
        digest = "qwen3.5:9b@sha256:abcdef0123"
        self.cli("make-default", digest, "--format", "json")
        before = (self.hub / "models" / "selection.json").read_bytes()
        code, _, _ = self.cli("go-back", "--expect", digest.upper())
        self.assertEqual(code, 2)
        self.assertEqual((self.hub / "models" / "selection.json").read_bytes(), before)
        code, _, err = self.cli("go-back", "--expect", f"  {digest}  ")
        self.assertEqual(code, 0, err)

    def test_go_back_with_nothing_remembered(self):
        """Nothing to go back to: a usage refusal, nothing written."""
        code, _, err = self.cli("go-back")
        self.assertEqual(code, 2)
        self.assertIn("No previous default", err)

    def test_make_default_refuses_nllb(self):
        """NLLB is not an Ollama model and cannot be the Ollama default."""
        code, _, _ = self.cli("make-default", "JustFrederik/nllb-200-3.3B-ct2-float16")
        self.assertEqual(code, 2)

    def test_make_default_refuses_llamacpp_tags(self):
        """A llama.cpp id is not in the model registry; it must still be refused, with nothing stored."""
        for tag in ("qwen4-35b-a3b@llama.cpp", "Unlisted@LLAMA.CPP"):
            with self.subTest(tag=tag):
                code, out, err = self.cli("make-default", tag, "--format", "json")
                self.assertEqual((code, out), (2, ""))
                self.assertEqual(len(err.strip().splitlines()), 1, err)
                self.assertIn("This PC > Models", err)
        # Nothing was remembered, so there is nothing to go back to.
        self.assertEqual(self.cli("go-back")[0], 2)

    def test_actions_refuse_without_the_owner_go_ahead(self):
        """pull, trial and remove need SAROPA_TRANSLATE_OWNER_GO, which tests never set."""
        for args in (("pull", "qwen3.5:9b"), ("trial", "--old", "qwen3:8b", "--new", "qwen3.5:9b"),
                     ("remove", "qwen3:8b")):
            with self.subTest(args=args):
                code, _, err = self.cli(*args)
                self.assertEqual(code, 2)
                self.assertIn("Refused", err)

    def test_trial_is_refused_before_any_contact_for_the_missing_go_ahead_alone(self):
        """``engines trial`` asks Ollama nothing without the go-ahead, also when no model is named.

        Fix: without --old and --new the command read the installed models from the server before it refused.
        """
        contacted = AssertionError("model or server contacted")
        for tags in ((), ("--old", "qwen3:8b"), ("--old", "qwen3:8b", "--new", "qwen3.5:9b")):
            with self.subTest(tags=tags), _hub_env.only_go_ahead_missing(), \
                    mock.patch.object(engines_cli, "_read_client", side_effect=contacted) as reads, \
                    mock.patch.object(engines_cli, "_action_client", side_effect=contacted) as actions_, \
                    mock.patch.object(engines_cli, "_backend_for", side_effect=contacted) as backends:
                code, _out, err = self.cli("trial", *tags)
                for watched in (reads, actions_, backends):
                    watched.assert_not_called()
                self.assertEqual(code, 2)
                self.assertIn("SAROPA_TRANSLATE_OWNER_GO", err)

    def test_a_refused_page_run_says_why_in_the_summary(self):
        """The run bar reads the JSON summary: it names the agent variable and the fix."""
        with mock.patch.dict("os.environ", {"CLAUDE_AGENT_SDK_VERSION": "0.3.332"}):
            code, out, _ = self.cli("trial", "--old", "qwen3:8b", "--new", "qwen3.5:9b", "--format", "json")
        self.assertEqual(code, 2)
        summary = json.loads(out)["summary"]
        self.assertIn("CLAUDE_AGENT_SDK_VERSION", summary)
        self.assertIn("try again", summary)

    def test_ollama_refusing_the_pull_as_too_old_says_to_update(self):
        """engines pull on an Ollama too old for the model: the update fix and its code, not a bare error."""
        with mock.patch.object(engines_cli, "_action_client", self._refusing_client):
            code, out, _err = self.cli("pull", "qwen4:35b-a3b", "--format", "jsonl")
        self.assertEqual(code, 1)
        last = json.loads(out.strip().splitlines()[-1])
        self.assertEqual(last["code"], "ollama_too_old")
        for words in ("0.40.21", "Update Ollama", "engines ollama update"):
            self.assertIn(words, last["summary"])

    def _refusing_client(self):
        """A client whose pull is refused in-stream by an Ollama too old for the model."""
        client = FakeClient()

        def refused(tag):
            """The in-stream refusal, raised as the real client raises it."""
            raise OllamaError(500, f"pull {tag}: model requires ollama version 0.40.21 or newer (current version is v0.40.16)")
            yield  # pragma: no cover - makes this a generator like the real pull_stream
        client.pull_stream = refused
        return client

    def test_the_page_format_never_goes_online_after_a_refusal(self):
        """jsonl (the page): the page runs its own lookup with progress, so the CLI asks nothing online."""
        with mock.patch.object(engines_cli, "_action_client", self._refusing_client), \
                mock.patch.object(engines_cli, "_fetch", side_effect=AssertionError("went online")):
            code, _out, _err = self.cli("pull", "qwen4:35b-a3b", "--format", "jsonl")
        self.assertEqual(code, 1)

    def test_the_page_gets_the_cause_line_of_a_refusal(self):
        """With machine progress on, stderr carries the ollama_too_old cause with Ollama's own words."""
        with mock.patch.object(engines_cli, "_action_client", self._refusing_client), \
                mock.patch.dict(os.environ, {causes_mod.PROGRESS_ENV: causes_mod.PROGRESS_MODE}):
            _code, _out, err = self.cli("pull", "qwen4:35b-a3b", "--format", "jsonl")
        lines = [json.loads(line[len(causes_mod.CAUSE_PREFIX):]) for line in err.splitlines()
                 if line.startswith(causes_mod.CAUSE_PREFIX)]
        self.assertEqual([c["code"] for c in lines], ["ollama_too_old"])
        self.assertIn("0.40.21", lines[0]["detail"])

    def test_the_console_gets_the_update_command_after_the_lookup(self):
        """text: a newer release with an update command here prints that command; no other answer is guessed."""
        cases = (
            # A newer release, and this PC (Linux) has the installer command.
            ("linux", lambda url, timeout: (200, b'{"tag_name": "v0.40.21"}'), ("0.40.21 is out", "this PC has 0.40.16",
                                                                                  "install.sh", "download again")),
            # Already the newest release: only a test release can be newer.
            ("linux", lambda url, timeout: (200, b'{"tag_name": "v0.40.16"}'), ("No newer Ollama release", "ollama.com/download")),
        )
        for plat, fetch, expected in cases:
            with self.subTest(fetch=expected[0]), \
                    mock.patch.object(engines_cli, "_action_client", self._refusing_client), \
                    mock.patch.object(engines_cli, "_platform", lambda plat=plat: plat), \
                    mock.patch.object(engines_cli, "_fetch", fetch):
                code, out, _err = self.cli("pull", "qwen4:35b-a3b")
            self.assertEqual(code, 1)
            self.assertIn("Looking up the newest Ollama release online", out)
            for words in expected:
                self.assertIn(words, out)

    def test_the_console_is_told_the_way_when_no_button_or_answer_helps(self):
        """text: no update command on this PC names the download page; no answer says so and names it too."""
        def no_winget(name):
            """Ollama is installed, winget is not: Windows has no update command then."""
            return "ollama" if name == "ollama" else None

        def offline(url, timeout):
            """No connection, as urllib reports it."""
            raise OSError("no route to host")
        cases = ((no_winget, lambda url, timeout: (200, b'{"tag_name": "v0.40.21"}'), "no command that updates it"),
                 (lambda name: "ollama", offline, "could not be looked up (no route to host)"))
        for which, fetch, expected in cases:
            with self.subTest(expected=expected), \
                    mock.patch.object(engines_cli, "_action_client", self._refusing_client), \
                    mock.patch.object(engines_cli, "_platform", lambda: "windows"), \
                    mock.patch.object(engines_cli, "_which", which), \
                    mock.patch.object(engines_cli, "_fetch", fetch):
                _code, out, _err = self.cli("pull", "qwen4:35b-a3b")
            self.assertIn(expected, out)
            self.assertIn("https://ollama.com/download", out)

    def test_a_stopped_ollama_is_said_with_the_button_to_press(self):
        """A refused connection names the start command; a timeout keeps its own detail."""
        for exc, expected in ((OllamaUnavailable("refused"), "translate.py engines ollama start"),
                              (OllamaUnavailable("slow", timeout=True), "other")):
            with self.subTest(expected=expected), mock.patch.object(engines_cli, "_say") as say, \
                    mock.patch.object(engines_cli._common, "err"):
                engines_cli._failure(mock.Mock(format="json"), exc, "other")
                self.assertIn(expected, json.loads(say.call_args.args[0])["summary"])

    def test_remove_never_takes_the_default(self):
        """actions.remove refuses the default before any request."""
        client = FakeClient()
        with self.assertRaises(PermissionError):
            actions.remove(client, "QWEN3:8b", refuse=("qwen3:8b",))
        actions.remove(client, "qwen2.5:7b", refuse=("qwen3:8b",))
        self.assertEqual(client.deleted, ["qwen2.5:7b"])

    def test_online_uses_the_cache(self):
        """A second call within the age limit asks nothing."""
        asked = []

        def fetch(url, timeout):
            """Record and answer 404."""
            asked.append(url)
            return 404, b""
        with mock.patch.object(engines_cli, "_fetch", fetch):
            self.assertEqual(self.cli("online", "--format", "json")[0], 0)
            first = len(asked)
            code, out, _ = self.cli("online", "--format", "json")
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)["from_cache"])
        self.assertEqual(len(asked), first)


class OldStringsTests(unittest.TestCase):
    """B9: shipped strings made by an older model, per project."""

    @classmethod
    def setUpClass(cls):
        """English lines regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """A project with one hub value from an old model and one old-cache Qwen value."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        english = {"a": "Save", "b": "Close the window"}
        self.project = wp.make_project(self.tmp, english, {"de": {"b": "Fenster schließen"}})
        cache = self.project.root / "scripts" / "i18n" / ".cache"
        cache.mkdir(parents=True)
        key = oldcache.cache_key("de", "Close the window", "qwen")
        (cache / oldcache.STRINGS_FILE).write_text(json.dumps({key: "Fenster schließen"}), encoding="utf-8")
        (cache / oldcache.PROVENANCE_FILE).write_text(json.dumps({key: "qwen"}), encoding="utf-8")
        commit_value(self.project, wp.ref("de"), "a", "de", "Speichern", wp.engine(), run_id="seed-1")
        end_run("seed-1")
        self.hub = self.tmp / "hub"
        self.hub.mkdir()
        register.add(self.hub, self.project.root, self.project.name)

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def test_default_globs_are_older_families(self):
        """After an upgrade to qwen3.5:9b, qwen3 and qwen2.5 values count as old."""
        self.assertEqual(engines_cli.old_globs(MODELS, "qwen3.5:9b"), ["qwen2.5:*", "qwen3:*"])

    def test_counts_per_project(self):
        """The hub value by the old model and the old-cache Qwen value are counted apart."""
        with mock.patch.object(engines_cli, "_resources", lambda: FakeResources()):
            code, out, err = wp.run_cli(engines_cli, ["--settings-dir", str(self.hub), "old-strings",
                                                      "--old-model", "fake-model*", "--format", "json"])
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        row = data["projects"][0]
        self.assertEqual((row["hub_old_model"], row["old_cache_qwen_version_unknown"], data["total"]), (1, 1, 2))
        self.assertEqual(row["by_model"], {"fake-model": 1})
        self.assertEqual(row["redo_preview"][0][:4], ["redo", "preview", self.project.name, "--engine"])


class SettingsTests(unittest.TestCase):
    """B7: the remembered previous default."""

    def test_repeat_click_keeps_the_way_back(self):
        """Choosing the current default again does not erase the remembered one."""
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            model_settings.save_selection(folder, "qwen3", "qwen3:8b", "Q4", "2026-11-29", "preferred")
            model_settings.make_default(folder, "qwen3.5", "qwen3.5:9b", "Q4_K_M", "2026-11-29", "preferred")
            model_settings.make_default(folder, "qwen3.5", "qwen3.5:9b", "Q4_K_M", "2026-11-29", "preferred")
            self.assertEqual(model_settings.load_previous_selection(folder)["version"], "qwen3:8b")
            restored, _ = model_settings.go_back(folder)
            self.assertEqual(restored["version"], "qwen3:8b")
            self.assertEqual(model_settings.load_selection(folder)["version"], "qwen3:8b")


class GoBackExpectTests(unittest.TestCase):
    """``model_settings.go_back(expect=...)`` on its own."""

    def test_expect_none_keeps_the_old_swap(self):
        """Without expect the swap needs no tag (Engines Go Back from an older screen)."""
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            model_settings.save_selection(folder, "qwen3", "qwen3:8b", "Q4", "2026-11-29", "preferred")
            model_settings.make_default(folder, "qwen3.5", "qwen3.5:9b", "Q4_K_M", "2026-11-29", "preferred")
            restored, _ = model_settings.go_back(folder)
            self.assertEqual(restored["version"], "qwen3:8b")

    def test_expect_mismatch_raises_and_writes_nothing(self):
        """A stored default other than expect raises DefaultChanged and leaves the file as it was."""
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            model_settings.save_selection(folder, "qwen3", "qwen3:8b", "Q4", "2026-11-29", "preferred")
            model_settings.make_default(folder, "qwen3.5", "qwen3.5:9b", "Q4_K_M", "2026-11-29", "preferred")
            before = (folder / model_settings.SELECTION_FILE).read_bytes()
            with self.assertRaises(model_settings.DefaultChanged) as caught:
                model_settings.go_back(folder, expect="qwen3:8b")
            self.assertEqual(caught.exception.expected, "qwen3:8b")
            self.assertEqual((folder / model_settings.SELECTION_FILE).read_bytes(), before)

    def test_nothing_remembered_is_none_even_with_expect(self):
        """No remembered choice stays the "nothing to go back to" answer."""
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(model_settings.go_back(Path(tmp), expect="qwen3:8b"))


def windows_posix(path) -> str:
    """*path*, a Windows folder value, with forward slashes on any OS.

    ``Path("F:\\Ollama").as_posix()`` keeps the backslash off Windows (a backslash is a name character in a POSIX
    path), so these Windows values are read with the Windows rules wherever the test runs.
    """
    return PureWindowsPath(str(path)).as_posix()


class ModelFolderTests(unittest.TestCase):
    """The folder and free space come from what Ollama uses, and low space is flagged."""

    def _tree(self, tmp, *, log=None, app=None):
        """A fake home with an optional server log line and app database."""
        import sqlite3
        home = Path(tmp)
        (home / ".ollama" / "logs").mkdir(parents=True)
        if log:
            (home / ".ollama" / "logs" / "server.log").write_text(
                "msg=\"server config\" env=\"map[OLLAMA_MODELS:%s OLLAMA_HOST:x]\"" % log, encoding="utf-8")
        if app:
            con = sqlite3.connect(str(home / ".ollama" / "db.sqlite"))
            con.execute("CREATE TABLE settings (id INTEGER, models TEXT)")
            con.execute("INSERT INTO settings VALUES (1, ?)", (app,))
            con.commit()
            con.close()
        return home

    def _resolve(self, home, env):
        """resolve() reading only this fake home's two files."""
        from hub.pc_profile import active_store
        return active_store.resolve(env, home, (home / ".ollama" / "db.sqlite", home / ".ollama" / "logs" / "server.log"))

    def test_server_log_beats_variable(self):
        """The folder the server printed wins over this shell's OLLAMA_MODELS."""
        with tempfile.TemporaryDirectory() as tmp:
            home = self._tree(tmp, log="F:\\Ollama", app="X:\\other")
            path, source = self._resolve(home, {"OLLAMA_MODELS": "D:\\Ollama\\models"})
        self.assertEqual((windows_posix(path), source), ("F:/Ollama", "server"))

    def test_app_setting_beats_variable(self):
        """With no server record the app's Model location is next."""
        with tempfile.TemporaryDirectory() as tmp:
            home = self._tree(tmp, app="F:\\Ollama")
            path, source = self._resolve(home, {"OLLAMA_MODELS": "D:\\Ollama\\models"})
        self.assertEqual((windows_posix(path), source), ("F:/Ollama", "app"))

    def test_variable_then_default(self):
        """The variable is the fallback; with nothing set the per-user default."""
        with tempfile.TemporaryDirectory() as tmp:
            home = self._tree(tmp)
            path, source = self._resolve(home, {"OLLAMA_MODELS": "D:\\M"})
            self.assertEqual((windows_posix(path), source), ("D:/M", "env"))
            path, source = self._resolve(home, {})
            self.assertEqual((path, source), (home / ".ollama" / "models", "default"))

    def test_status_carries_source_and_low_flag(self):
        """7.4 GB free is low; 41 GB is not; the source reaches the page."""
        low = status(free=int(7.4 * 10 ** 9))["disk"]
        self.assertTrue(low["low"])
        self.assertFalse(status()["disk"]["low"])
        self.assertFalse(upgrade.disk_is_low(None, None))
        self.assertTrue(upgrade.disk_is_low(50 * 10 ** 9, 60 * 10 ** 9))


if __name__ == "__main__":
    unittest.main(verbosity=2)
