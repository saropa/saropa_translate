"""``translate.py try``: verdicts, nothing saved, the go-ahead refusal, partial failure and stop. Fake backend only."""
from __future__ import annotations

import contextlib
import importlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

from daemon import cli_queue, runner as child_runner  # noqa: E402
import target_paths  # noqa: E402 - scripts/.shared/i18n (on the path through _hub_env)

# "try" is a Python keyword, so the command module is loaded by name, as discovery loads it.
try_cli = importlib.import_module("hub.cli.try")
from hub.engines import settings as es  # noqa: E402
from hub.engines.fake import FakeBackend  # noqa: E402
from hub.engines.loaded_sizes import LoadedSizes  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.models import model_quality  # noqa: E402
from hub.translate import tm_reuse, try_texts  # noqa: E402

MODEL = "fake-model:9b"
ENGLISH = {f"k{n}": f"Save the file number {n}" for n in range(8)}
# The command's own backend factory, kept before any test replaces it: it chooses the measured-size store.
REAL_BACKEND = try_cli._backend  # noqa: SLF001
DIGEST = "sha256:abc"


def snapshot(folder: Path) -> dict[str, bytes]:
    """Every file under *folder* with its bytes: a new, changed or removed file all show."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


class Refusing(FakeBackend):
    """A backend whose model is not downloaded."""

    def prepare(self, model, num_ctx, keep_alive):
        """Refuse as Ollama does for a model that was never pulled."""
        from hub.engines.ollama import ModelNotPulled  # noqa: PLC0415

        raise ModelNotPulled(model)


class Measuring(FakeBackend):
    """A fake that keeps model sizes as the real backend does: it records one and drops one on every load."""

    sizes: LoadedSizes | None = None

    def prepare(self, model, num_ctx, keep_alive):
        """Write through the store the command chose, then load: the plain fake has no load step of its own."""
        held = {"digest": DIGEST, "size": 5_000, "size_vram": 5_000}
        self.sizes.record(model, DIGEST, num_ctx, held)
        self.sizes.failed("seeded-model", DIGEST, 2048)
        load = getattr(super(), "prepare", None)
        # A refusing fake behind this one still refuses; otherwise the asked window is what loaded.
        return load(model, num_ctx, keep_alive) if load else num_ctx


class _Case(unittest.TestCase):
    """A temp project (German empty, French finished) and a hub folder; no model, no socket, no lock."""

    locales = {"de": {}, "fr": {key: f"Traduit {key}" for key in ENGLISH}}

    def setUp(self):
        """Build the project; the backend, go-ahead, settings and GPU lock are fakes."""
        configure(locale="en")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.project = wp.make_project(self.tmp, ENGLISH, {k: dict(v) for k, v in self.locales.items()})
        self.hub = self.tmp / "hub"
        self.hub.mkdir()
        self.backend = FakeBackend()
        for patch in (mock.patch.object(try_cli, "_backend", lambda *_a: self.backend),
                      mock.patch.object(try_cli.engine_settings, "load", return_value=es.resolve({"model": MODEL})),
                      mock.patch.object(try_cli.gpu_lock, "holding", contextlib.nullcontext),
                      # A consulted translation memory would fail the try's languages, so it must not be asked.
                      mock.patch.object(tm_reuse.tm_sync, "in_use", return_value=True),
                      mock.patch.object(tm_reuse, "wrap", side_effect=AssertionError("memory consulted"))):
            patch.start()
            self.addCleanup(patch.stop)

    def cli(self, *args, go=True):
        """Run the command; *go* fakes the owner's go-ahead inside this test only."""
        gate = mock.patch.object(try_cli.GoAhead, "owner_run", return_value=None) if go else contextlib.nullcontext()
        with gate:
            return wp.run_cli(try_cli, ["--settings-dir", str(self.hub), str(self.project.root), *args])

    def doc(self, *args):
        """(exit code, the one JSON document) of ``try --json``."""
        code, out, err = self.cli("--json", *args)
        return code, json.loads(out) if out.strip() else self.fail(err)

    def rows(self, doc):
        """The document's languages by code."""
        return {row["locale"]: row for row in doc["languages"]}


class VerdictTests(_Case):
    """Every language gets its own few texts and its own verdict."""

    def test_every_language_gets_five_texts_and_works(self):
        """The limit is per language, and a finished language is translated again to show the result."""
        code, doc = self.doc()
        self.assertEqual(code, 0)
        rows = self.rows(doc)
        self.assertEqual({k: (v["verdict"], v["passed"], v["tried"]) for k, v in rows.items()},
                         {"de": ("works", 5, 5), "fr": ("works", 5, 5)})
        self.assertIn("Meaning is not judged", doc["summary"])
        self.assertTrue(rows["fr"]["items"][0]["value"])
        self.assertIsNone(rows["de"]["rating"])

    def test_twenty_is_the_other_choice(self):
        """Eight texts exist, so 20 takes all eight; any other number is refused."""
        _code, doc = self.doc("--per-language", "20")
        self.assertEqual(self.rows(doc)["de"]["tried"], 8)
        with self.assertRaises(SystemExit):
            self.cli("--per-language", "7")

    def test_broken_answers_do_not_work(self):
        """Empty answers fail every check: does not work, and the command itself still ran."""
        self.backend = FakeBackend(["empty"])
        code, doc = self.doc()
        self.assertEqual(code, 0)
        self.assertEqual({r["verdict"] for r in doc["languages"]}, {"does_not_work"})

    def test_one_failing_language_does_not_stop_the_others(self):
        """German's every request times out; French is still tried and works."""
        def answer(call):
            """Time out for German, translate the rest."""
            if "German" in json.dumps(call.messages):
                from hub.engines.base import Transient  # noqa: PLC0415

                raise Transient("timeout")
            return "Bonjour"

        self.backend = FakeBackend([answer])
        _code, doc = self.doc()
        rows = self.rows(doc)
        self.assertEqual((rows["de"]["verdict"], rows["de"]["reason"]), ("not_tested", "timed_out"))
        self.assertEqual(rows["fr"]["tried"], 5)

    def test_model_not_downloaded(self):
        """Nothing is tested, the reason says download, and the command fails so the screen shows the fix."""
        self.backend = Refusing()
        code, doc = self.doc()
        self.assertEqual(code, 1)
        self.assertEqual({(r["verdict"], r["reason"]) for r in doc["languages"]}, {("not_tested", "not_downloaded")})

    def test_rating_is_per_language_and_absent_for_greek(self):
        """A record for German rates German only; a language with no record has no rating."""
        record = {"metric": "rating_out_of_10", "source": "measured", "model_tag": MODEL, "locale": "de",
                  "value": 8.4, "test_date": "2026-12-01", "test_id": "T"}
        self.assertEqual(try_texts.rating_for([record], MODEL, "de"), 8.4)
        self.assertIsNone(try_texts.rating_for([record], MODEL, "el"))

    def test_text_output_says_what_the_checks_mean(self):
        """A console run prints a verdict per language and that nothing was saved."""
        code, out, _err = self.cli()
        self.assertEqual(code, 0)
        self.assertIn("works, 5 of 5", out)
        self.assertIn("Nothing was saved", out)


def _isolation_settings() -> Path:
    """The throwaway default settings folder of this test process (code that names no folder writes there)."""
    return Path(_isolation._SETTINGS.name)  # noqa: SLF001


class NeverSavedTests(_Case):
    """Everything a later real run reads is byte for byte what it was.

    Compared: the project, the hub folder (with the measured model sizes), the whole cache folder, the default
    settings folder and the rating store. Nothing is left out: in these folders a try is meant to write no file
    (its graphics card lock is faked here, its progress goes to stderr, its run log is the entry point's).
    """

    def setUp(self):
        """Seed the sizes store, and let the command build its own size store around a fake backend."""
        super().setUp()
        seeded = LoadedSizes(self.hub)
        seeded.record("seeded-model", DIGEST, 2048, {"digest": DIGEST, "size": 4_000, "size_vram": 4_000})
        self.assertTrue(seeded.path.is_file())

        def build(_settings, _go, _root, sizes=None):
            """Stands in for the real factory: the fake gets the store the command chose."""
            self.backend.sizes = sizes
            return self.backend

        for patch in (mock.patch.object(try_cli, "_backend", REAL_BACKEND),
                      mock.patch.object(try_cli.run_command, "build_backend", build),
                      # The sizes are read from the settings folder of this run, the same one the test seeded.
                      mock.patch.dict(os.environ, {"SAROPA_TRANSLATE_SETTINGS_DIR": str(self.hub)})):
            patch.start()
            self.addCleanup(patch.stop)

    def state(self):
        """Every file a later run could read, by folder."""
        cache = Path(target_paths.CACHE_DIR)
        # The cache under test must be the throwaway one the variable names, never the repository's own.
        self.assertEqual(cache.resolve(), Path(os.environ["SAROPA_TRANSLATE_CACHE_DIR"]).resolve())
        return snapshot(self.tmp), snapshot(cache), snapshot(_isolation_settings()), model_quality.STORE_PATH.read_bytes()

    def assert_untouched(self, script, *args, backend=Measuring):
        """Run with *script* as the fake model and compare every file before and after."""
        self.backend = backend(script)
        before = self.state()
        result = self.cli("--json", *args)
        self.assertEqual(self.state(), before)
        return result

    def test_the_measuring_fake_really_writes_a_writable_store(self):
        """The proof is not empty: the same calls on the normal store change the file."""
        backend = Measuring(["ok"])
        backend.sizes = LoadedSizes(self.hub)
        before = backend.sizes.path.read_bytes()
        backend.prepare(MODEL, 2048, "5m")
        self.assertNotEqual(backend.sizes.path.read_bytes(), before)

    def test_model_that_cannot_load_saves_nothing(self):
        """A refused load (not downloaded) fails the command and writes nothing either."""
        class RefusingAfterMeasuring(Measuring, Refusing):
            """Measures, then refuses as an absent model does."""

        code, _out, _err = self.assert_untouched(["ok"], backend=RefusingAfterMeasuring)
        self.assertEqual(code, 1)

    def test_passing_failing_and_echoed_answers_save_nothing(self):
        """A pass would write, a fail would park, an echo accepted twice would be remembered: none does."""
        for script in (["ok"], ["empty"], ["echo"]):
            with self.subTest(script=script):
                self.assert_untouched(script)

    def test_fully_translated_language(self):
        """French is finished: its texts are translated again and the file is left alone."""
        self.assert_untouched(["ok"], "--locale", "fr", "--partial")

    def test_stopped_midway(self):
        """Ctrl+C on the third request: what was answered is shown, nothing is written, the rest is stopped."""
        def answer(_call):
            """Two answers, then the person presses Ctrl+C."""
            if len(self.backend.calls) > 2:
                raise KeyboardInterrupt
            return "Datei speichern"

        code, out, _err = self.assert_untouched([answer])
        doc = json.loads(out)
        self.assertEqual(code, 1)
        self.assertTrue(doc["stopped"])
        self.assertEqual(self.rows(doc)["fr"]["reason"], "stopped")


class BusyCardTests(_Case):
    """Another run holds the graphics card: the try is refused and says nothing about any language."""

    def test_refused_try_prints_no_document(self):
        """A partial document would replace the earlier result on screen with every language "stopped"."""
        busy = try_cli.gpu_lock.GpuLockHeld(try_cli.gpu_lock.Holder("gpu", "translation", 1))
        with mock.patch.object(try_cli.gpu_lock, "holding", side_effect=busy):
            code, out, _err = self.cli("--json", "--partial")
        self.assertEqual((code, out.strip(), self.backend.calls), (1, "", []))


class PartialLineTests(_Case):
    """``--partial``: the helper keeps the last line, so a killed job still shows the finished languages."""

    def test_each_language_adds_a_line_and_the_last_is_whole(self):
        """One line at the start, one per language, one final line with the texts."""
        _code, out, _err = self.cli("--json", "--partial")
        lines = [json.loads(line) for line in out.strip().splitlines()]
        self.assertEqual([d["final"] for d in lines], [False, False, False, True])
        self.assertEqual(self.rows(lines[2])["de"]["verdict"], "works")
        # A finished language keeps its texts in the partial line, so a stopped job still shows them.
        self.assertTrue(self.rows(lines[2])["de"]["items"])
        self.assertEqual(self.rows(lines[1])["fr"]["items"], [])
        self.assertTrue(self.rows(lines[3])["de"]["items"])
        # A job killed after the first language: the helper reads the last line it got.
        reading = child_runner.Reading(out=out.splitlines(keepends=True)[:2], out_chars=len(out))
        self.assertEqual(child_runner.json_document(reading)["languages"][1]["reason"], "stopped")
        self.assertTrue(child_runner.json_document(reading)["languages"][0]["items"])

    def test_past_the_output_budget_partial_lines_drop_the_texts(self):
        """Once the lines so far are too much, later ones keep the verdicts and say the texts are left out."""
        with mock.patch.object(try_cli, "STREAM_MAX", 10):
            _code, out, _err = self.cli("--json", "--partial")
        lines = [json.loads(line) for line in out.strip().splitlines()]
        self.assertTrue(lines[2]["texts_omitted"])
        self.assertEqual(self.rows(lines[2])["de"]["items"], [])
        self.assertTrue(self.rows(lines[3])["de"]["items"])

    def test_large_results_drop_the_texts_not_the_verdicts(self):
        """A result too big for the helper to keep loses its sample texts only."""
        with mock.patch.object(try_cli, "DOCUMENT_MAX", 10):
            _code, doc = self.doc()
        self.assertTrue(doc["texts_omitted"])
        self.assertEqual(self.rows(doc)["de"]["verdict"], "works")


class GoAheadTests(_Case):
    """A shell or agent without the owner's go-ahead is refused."""

    def test_refused_with_exit_7_and_a_plain_message(self):
        """Exit 7, a sentence, nothing loaded and nothing changed."""
        before = snapshot(self.tmp)
        code, out, err = self.cli("--json", go=False)
        self.assertEqual(code, 7)
        self.assertIn("Not started", err)
        self.assertEqual(json.loads(out)["code"], "no_go_ahead")
        self.assertEqual((self.backend.calls, snapshot(self.tmp)), ([], before))


class QueueTests(unittest.TestCase):
    """A terminal ``try`` joins the helper's line as one trial job."""

    def test_queue_kind(self):
        """One model job; a help call stays in the terminal."""
        self.assertEqual(cli_queue.queue_kind("try", ["demo", "--per-language", "20"]), "trial")
        self.assertIsNone(cli_queue.queue_kind("try", ["--help"]))


if __name__ == "__main__":
    unittest.main()
