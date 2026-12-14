"""The install checks (``hub.engines.install_checks``), their gate and their CLI glue.

Only fakes and mocks: a scripted Ollama client, a scripted llama.cpp backend and ``FakeResources``.
No engine, model, download or network is touched, and the owner go-ahead variable is never set
(the CLI test only proves the refusal; the success paths pass a fake client in the place of the
go-ahead-holding one). ``_hub_env`` makes any socket or subprocess fail.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402
from hub.cli import engines as engines_cli  # noqa: E402
from hub.engines import install_checks as ic  # noqa: E402
from hub.engines import ollama  # noqa: E402
from hub.engines import settings as es  # noqa: E402
from hub.engines.base import ModelReply  # noqa: E402
from hub.engines.loaded_sizes import LoadedSizes  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.pc_profile.live import MIB, FakeResources  # noqa: E402

GIB = 1024 * MIB
TAG = "big:14b"
DIGEST = "ab" * 32
START = datetime(2026, 12, 14, 14, 3, tzinfo=timezone.utc)


class Clock:
    """A clock that moves by *step* seconds on every read, so elapsed times are exact and the same each run."""

    def __init__(self, step: float = 2.0) -> None:
        """Start at ``START``."""
        self.at, self.step = START, step

    def __call__(self) -> datetime:
        """The current fake time, then advance."""
        now = self.at
        self.at += timedelta(seconds=self.step)
        return now


class FakeClient:
    """Scripted Ollama client: model list, ``/api/ps`` rows, loads and one canned chat answer."""

    def __init__(self, size: int = 5 * GIB, ps=None, load_ps=None, eval_ms: int = 100, tokens: int = 10,
                 listed: bool = True, load_error: Exception | None = None) -> None:
        """*ps* is what is resident before the load; *load_ps* replaces it once the model is loaded."""
        self.size, self.ps_rows, self.load_ps = size, list(ps or []), load_ps
        self.eval_ms, self.tokens, self.listed, self.load_error = eval_ms, tokens, listed, load_error
        self.loads: list[str] = []
        self.unloads: list[str] = []

    def version(self):
        """GET /api/version (the status reads it)."""
        return {"version": "0.40.16"}

    def loaded(self):
        """The status reader's name for the loaded-model list."""
        return list(self.ps_rows)

    def models(self):
        """The installed model list."""
        return [{"name": TAG, "model": TAG, "size": self.size, "digest": DIGEST}] if self.listed else []

    def ps(self):
        """The loaded models."""
        return list(self.ps_rows)

    def resident(self, model):
        """True when the model is fully on the card (the same rule the real client uses)."""
        return ollama.fully_resident(self.ps_rows, model)

    def load(self, model, num_ctx, keep_alive):
        """Load the model; the loaded-model list then shows it."""
        if self.load_error is not None:
            raise self.load_error
        self.loads.append(model)
        if self.load_ps is not None:
            self.ps_rows = list(self.load_ps)
        return {}

    def chat(self, body):
        """One answer with a generation time, so the speed is tokens over ``eval_ms``."""
        return {"message": {"content": "Hallo"}, "done_reason": "stop", "eval_count": self.tokens,
                "eval_duration": self.eval_ms * 1_000_000, "total_duration": (self.eval_ms + 50) * 1_000_000}

    def unload(self, model):
        """Unload at the end."""
        self.unloads.append(model)
        self.ps_rows = []
        return {}


def resident_row(name: str, size: int, vram: int, digest: str = DIGEST) -> dict:
    """One ``/api/ps`` row."""
    return {"name": name, "model": name, "size": size, "size_vram": vram, "digest": digest, "context_length": 4096}


def run(client: FakeClient, tmp: Path, *, free_gib: float = 7.0, total_gib: float = 8.0, offload_ok=(),
        resources=None):
    """Run the Ollama checks on *client*; returns ``(record, events, store, backend)``."""
    resources = resources or FakeResources(vram={"Fake GPU": (int(free_gib * GIB), int(total_gib * GIB))})
    store = ic.CheckStore(tmp)
    sizes = LoadedSizes(tmp)
    backend = ollama.OllamaBackend(client, resources=resources, offload_ok=tuple(offload_ok), sizes=sizes,
                                   measuring=True)
    events: list[dict] = []
    record = ic.run_ollama(TAG, name="Big 14B", backend=backend, client=client, resources=resources, store=store,
                           num_ctx=4096, keep_alive="0", offload_ok=tuple(offload_ok), sizes=sizes,
                           headroom=ollama.VRAM_HEADROOM, emit=events.append, now=Clock())
    return record, events, store, backend


def by_id(record: dict) -> dict:
    """The record's rows by id."""
    return {r["id"]: r for r in record["checks"]}


class OllamaChecksTests(unittest.TestCase):
    """The five steps on a scripted client."""

    @classmethod
    def setUpClass(cls):
        """English wording regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """A temp hub folder."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        """Remove the temp hub."""
        self._tmp.cleanup()

    def test_a_model_that_fits_is_checked_end_to_end(self):
        """Fit, load, speed, split and CPU use all run; the verdict is ok with nothing to do."""
        client = FakeClient(load_ps=[resident_row(TAG, 5 * GIB, 5 * GIB)])
        record, events, store, _ = run(client, self.tmp)
        rows = by_id(record)
        self.assertEqual(list(rows), ["fit", "load", "speed", "split", "offload"])
        self.assertEqual((record["state"], record["next"]), ("ok", "No action needed."))
        # 10 tokens in 100 ms of generation is 100 tokens a second.
        self.assertIn("100.0 tokens a second", rows["speed"]["value"])
        # Plan 5.6: the model is unloaded at the end of the checks.
        self.assertEqual(client.unloads, [TAG])
        # Kept: the screen reads it from the store.
        self.assertEqual(store.records()[TAG]["state"], "ok")
        # The whole model sits on the card, so there is no partly-on-the-CPU speed to keep.
        self.assertFalse(store.offload_usable(TAG, DIGEST))

    def test_progress_counts_done_of_total_with_percent_and_elapsed(self):
        """Every step announces done of total; the run ends at 100% with a 12-hour start time."""
        client = FakeClient(load_ps=[resident_row(TAG, 5 * GIB, 5 * GIB)])
        record, events, _store, _ = run(client, self.tmp)
        progress = [e for e in events if e["event"] == "progress"]
        self.assertEqual([e["done"] for e in progress], [1, 2, 3, 4, 5])
        self.assertEqual({e["total"] for e in events}, {5})
        self.assertEqual(progress[-1]["percent"], 100)
        self.assertEqual(events[0]["started_text"], "2:03 PM")
        self.assertTrue(all(e["elapsed_text"] for e in events))
        self.assertTrue(record["elapsed_text"].endswith("s"))

    def test_other_resident_models_count_as_freed_by_the_load(self):
        """Free memory 2 GiB is too little for a 5 GiB model, but another model holding 5 GiB is unloaded to make room."""
        other = resident_row("chat:7b", 5 * GIB, 5 * GIB, digest="cd" * 32)
        client = FakeClient(ps=[other], load_ps=[resident_row(TAG, 5 * GIB, 5 * GIB)])
        record, _events, _store, _ = run(client, self.tmp, free_gib=2.0)
        fit = by_id(record)["fit"]
        self.assertEqual(fit["state"], "ok")
        self.assertIn("chat:7b", fit["detail"])
        # Without the other model resident the same memory is refused.
        refused, _e, _s, _b = run(FakeClient(load_ps=[resident_row(TAG, 5 * GIB, 5 * GIB)]), self.tmp, free_gib=2.0)
        self.assertEqual(by_id(refused)["fit"]["state"], "neutral")

    def test_the_gate_check_counts_resident_models_too(self):
        """The load gate and the check share one rule: the gate admits the same load once others are unloadable."""
        client = FakeClient(ps=[resident_row("chat:7b", 5 * GIB, 5 * GIB)],
                            load_ps=[resident_row(TAG, 5 * GIB, 5 * GIB)])
        backend = ollama.OllamaBackend(client, resources=FakeResources(vram={"Fake GPU": (2 * GIB, 8 * GIB)}))
        backend.prepare(TAG, 4096, "0")
        self.assertEqual(client.loads, [TAG])

    def test_a_slow_offload_is_a_warning_with_its_fix_and_keeps_the_gate_shut(self):
        """3 tokens a second partly on the CPU: attention with a fix; the model stays refused before loading."""
        client = FakeClient(size=12 * GIB, tokens=3, eval_ms=1000,
                            load_ps=[resident_row(TAG, 12 * GIB, 6 * GIB)])
        record, _events, store, _ = run(client, self.tmp, free_gib=2.0, offload_ok=(TAG,))
        gate = by_id(record)["offload"]
        self.assertEqual(gate["state"], "attention")
        self.assertTrue(gate["fix"])
        self.assertEqual((record["state"], record["next"]), ("attention", gate["fix"]))
        self.assertFalse(store.offload_usable(TAG, DIGEST))
        # The real backend still refuses that model before loading.
        guarded = ollama.OllamaBackend(FakeClient(size=12 * GIB), resources=FakeResources(vram={"Fake GPU": (2 * GIB, 8 * GIB)}),
                                       offload_ok=(TAG,), sizes=LoadedSizes(self.tmp))
        with self.assertRaises(ollama.NotEnoughVram):
            guarded.prepare(TAG, 4096, "0")

    def test_a_usable_offload_opens_the_gate_only_for_a_listed_model(self):
        """8 tokens a second partly on the CPU: info when not listed; ok and the pre-load check skipped when listed."""
        def make():
            return FakeClient(size=12 * GIB, tokens=8, eval_ms=1000, load_ps=[resident_row(TAG, 12 * GIB, 6 * GIB)])
        record, _e, store, _ = run(make(), self.tmp, free_gib=2.0)
        gate = by_id(record)["offload"]
        self.assertEqual((gate["state"], record["state"]), ("neutral", "ok"))
        self.assertTrue(store.offload_usable(TAG, DIGEST))
        # Not listed in offload_models: still refused, the measurement alone does not allow it.
        sizes = LoadedSizes(self.tmp)
        not_listed = ollama.OllamaBackend(FakeClient(size=12 * GIB), resources=FakeResources(vram={"Fake GPU": (2 * GIB, 8 * GIB)}),
                                          sizes=sizes)
        with self.assertRaises(ollama.NotEnoughVram):
            not_listed.prepare(TAG, 4096, "0")
        # Listed and measured: the pre-load check is skipped; the load goes ahead.
        client = FakeClient(size=12 * GIB, load_ps=[resident_row(TAG, 12 * GIB, 6 * GIB)])
        listed = ollama.OllamaBackend(client, resources=FakeResources(vram={"Fake GPU": (2 * GIB, 8 * GIB)}),
                                      offload_ok=(TAG,), sizes=sizes)
        listed.prepare(TAG, 4096, "0")
        self.assertEqual(client.loads, [TAG])
        # A pulled-again build (another digest) is unmeasured again.
        self.assertFalse(sizes.offload_usable(TAG, "ee" * 32))

    def test_a_listed_model_is_refused_before_it_was_measured(self):
        """The owner's gate: offload_models alone never skips the check; the measured speed does."""
        guarded = ollama.OllamaBackend(FakeClient(size=12 * GIB), resources=FakeResources(vram={"Fake GPU": (2 * GIB, 8 * GIB)}),
                                       offload_ok=(TAG,), sizes=LoadedSizes(self.tmp))
        with self.assertRaises(ollama.NotEnoughVram):
            guarded.prepare(TAG, 4096, "0")

    def test_the_status_warning_follows_the_gate(self):
        """The screen's earlier memory warning leaves out a listed model with a usable measured speed."""
        sizes = LoadedSizes(self.tmp)
        ic.CheckStore(self.tmp).save_offload(TAG, DIGEST, 8.0, 50, "2026-12-14T14:03:00+00:00")

        class Reader:
            """A status reader: one installed 12 GiB model, nothing loaded."""

            def models(self):
                return [{"name": TAG, "size": 12 * GIB, "digest": DIGEST}]

            def loaded(self):
                return []
        res = FakeResources(vram={"Fake GPU": (2 * GIB, 8 * GIB)})
        self.assertEqual(len(engines_cli.load_memory(Reader(), res, sizes, 4096)), 1)
        self.assertEqual(engines_cli.load_memory(Reader(), res, sizes, 4096, (TAG,)), [])

    def test_a_load_that_fails_is_a_problem_with_a_fix_and_the_install_stands(self):
        """The load error becomes a row; later steps do not run; the bar still ends at 100%."""
        client = FakeClient(load_error=ollama.OllamaError(500, "CUDA out of memory"))
        record, events, _store, _ = run(client, self.tmp)
        rows = by_id(record)
        self.assertEqual(list(rows), ["fit", "load"])
        self.assertEqual((rows["load"]["state"], record["state"]), ("problem", "problem"))
        self.assertTrue(rows["load"]["fix"])
        self.assertEqual(events[-1]["done"], 5)

    def test_a_model_that_is_not_installed_says_to_download_it(self):
        """Nothing to check: a problem row whose fix names the download."""
        record, _e, _s, _b = run(FakeClient(listed=False), self.tmp)
        self.assertEqual(record["state"], "problem")
        self.assertIn("Download Big 14B", record["next"])

    def test_every_warning_row_carries_a_fix(self):
        """UI guide 7.11: a row asked to be attention or problem without a fix is turned into plain information."""
        bare = ic.row("x", "attention", "engines.checks.row.fit", "v")
        self.assertEqual(bare["state"], "neutral")
        self.assertEqual(ic.row("x", "problem", "engines.checks.row.fit", "v", fix="Do this.")["state"], "problem")

    def test_text_uses_the_12_hour_clock_and_whole_minutes(self):
        """Clock and elapsed wording."""
        self.assertEqual(ic.clock_text(datetime(2026, 12, 14, 9, 5)), "9:05 AM")
        self.assertEqual(ic.elapsed_text(45), "45 s")
        self.assertEqual(ic.elapsed_text(80), "1 min 20 s")


class StoreTests(unittest.TestCase):
    """The file the results live in."""

    def test_a_damaged_file_means_no_result_and_never_raises(self):
        """Unreadable JSON, a wrong schema and a missing folder all read as empty."""
        with tempfile.TemporaryDirectory() as tmp:
            store = ic.CheckStore(tmp)
            self.assertEqual(store.records(), {})
            store.path.parent.mkdir(parents=True)
            store.path.write_text("{not json", encoding="utf-8")
            self.assertEqual(store.records(), {})
            store.path.write_text(json.dumps({"schema": "other", "records": {"a": {}}}), encoding="utf-8")
            self.assertEqual(store.records(), {})
            self.assertFalse(store.offload_usable("a", "d"))

    def test_the_speed_is_kept_per_build_and_the_minimum_decides(self):
        """4.9 is unusable, 5.0 is usable, another digest is unmeasured."""
        with tempfile.TemporaryDirectory() as tmp:
            store = ic.CheckStore(tmp)
            store.save_offload("m", "d1", 4.9, 50, "t")
            self.assertFalse(store.offload_usable("m", "d1"))
            store.save_offload("m", "d1", 5.0, 50, "t")
            self.assertTrue(store.offload_usable("m", "d1"))
            self.assertFalse(store.offload_usable("m", "d2"))
            self.assertFalse(store.offload_usable("m", None))

    def test_shared_graphics_memory_is_read_for_one_process(self):
        """The performance counter's CSV: only the named process's columns count."""
        csv_text = ('"(PDH-CSV 4.0)","\\\\H\\GPU Process Memory(pid_10_luid_0x0_0x1_phys_0)\\Shared Usage",'
                    '"\\\\H\\GPU Process Memory(pid_11_luid_0x0_0x1_phys_0)\\Shared Usage"\n"t","1000","5"\n')
        self.assertEqual(ic.parse_shared_usage(csv_text, 10), 1000)
        self.assertIsNone(ic.parse_shared_usage(csv_text, 99))
        self.assertIsNone(ic.parse_shared_usage("", 10))


# ---- llama.cpp ---------------------------------------------------------------------------------------------


class FakeSplit:
    """The split the fake server started with."""

    def __init__(self, n_cpu_moe: int) -> None:
        """Layers whose experts sit in system memory."""
        self.n_cpu_moe = n_cpu_moe


class FakeStarted:
    """What a started server holds."""

    def __init__(self, n_cpu_moe: int) -> None:
        """Only the split is read."""
        self.split = FakeSplit(n_cpu_moe)


class ServerMissing(Exception):
    """Named like the real refusal: the fix is chosen by class name."""


class FakeLlama:
    """Scripted ``LlamaCppBackend``: records restarts, speeds depend on the settings in force."""

    def __init__(self, refuse: Exception | None = None, fail_at: tuple | None = None, n_cpu_moe: int = 25) -> None:
        """*fail_at* is a ``(setting, value)`` pair that makes that start fail."""
        self.refuse, self.fail_at, self.base_moe = refuse, fail_at, n_cpu_moe
        self.n_cpu_moe: int | None = None
        self.moe_cache_mib: int | None = None
        self.started = None
        self.starts: list[tuple] = []
        self.finished = 0
        self.server = mock.Mock(process=mock.Mock(pid=4242))

    def check_fits(self, model):
        """Raise the scripted refusal, else pass."""
        if self.refuse is not None:
            raise self.refuse

    def prepare(self, model, num_ctx, keep_alive):
        """Start with the settings in force; a scripted failure raises."""
        setting = (("n_cpu_moe", self.n_cpu_moe), ("moe_cache_mib", self.moe_cache_mib))
        self.starts.append(setting)
        if self.fail_at and self.fail_at in setting:
            raise RuntimeError("llama-server stopped while loading the model")
        self.started = FakeStarted(self.n_cpu_moe or self.base_moe)
        return num_ctx

    def complete(self, call):
        """A faster answer with a bigger cache: 10 tokens in 1 s, less when the cache is off."""
        ms = 1000 if self.moe_cache_mib else 2000
        return ModelReply("Hallo", "stop", {"output_tokens": 10, "eval_ms": ms})

    def finish(self):
        """Stop the server."""
        self.finished += 1
        self.started = None


class LlamaChecksTests(unittest.TestCase):
    """The llama.cpp model's six steps."""

    @classmethod
    def setUpClass(cls):
        """English wording."""
        configure(locale="en")

    def run_llama(self, backend: FakeLlama, *, free_gib: float, shared: int | None = 0, clock=None):
        """Run the checks; returns ``(record, events, store)``."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        resources = FakeResources(vram={"Fake GPU": (int(free_gib * GIB), 8 * GIB)})
        store = ic.CheckStore(tmp.name)
        events: list[dict] = []
        record = ic.run_llamacpp("qwen4-35b-a3b@llama.cpp", name="Qwen 4, 35B-A3B", make_backend=lambda: backend,
                                 resources=resources, store=store, num_ctx=8192, emit=events.append,
                                 now=clock or Clock(), shared_gpu=lambda pid: shared)
        return record, events, store

    def test_all_steps_run_and_the_trials_use_the_checks_files_settings(self):
        """More than 1 GB free after load: the split trial lowers n_cpu_moe by 4; both caches are tried; settings are put back."""
        backend = FakeLlama()
        record, events, store = self.run_llama(backend, free_gib=3.0)
        rows = by_id(record)
        for wanted in ("fit", "load", "card", "ram", "shared", "split_moe", "speed", "trial_split", "trial_cache_1024",
                       "trial_cache_2048"):
            self.assertIn(wanted, rows)
        self.assertIn("21", rows["trial_split"]["value"])
        self.assertEqual(backend.starts[0], (("n_cpu_moe", None), ("moe_cache_mib", None)))
        self.assertIn((("n_cpu_moe", 21), ("moe_cache_mib", None)), backend.starts)
        self.assertIn((("n_cpu_moe", None), ("moe_cache_mib", 1024)), backend.starts)
        self.assertIn((("n_cpu_moe", None), ("moe_cache_mib", 2048)), backend.starts)
        # A trial never stays in force, and the server is stopped at the end.
        self.assertEqual((backend.n_cpu_moe, backend.moe_cache_mib), (None, None))
        self.assertGreaterEqual(backend.finished, 1)
        self.assertEqual((events[-1]["done"], events[-1]["total"]), (6, 6))
        self.assertEqual(record["state"], "ok")
        self.assertEqual(store.records()["qwen4-35b-a3b@llama.cpp"]["state"], "ok")

    def test_no_split_trial_when_the_card_memory_is_used_well(self):
        """Under 1 GB free after load: the trial is not needed and says so."""
        backend = FakeLlama()
        record, _e, _s = self.run_llama(backend, free_gib=0.4)
        self.assertIn("Not needed", by_id(record)["trial_split"]["value"])
        self.assertNotIn((("n_cpu_moe", 21), ("moe_cache_mib", None)), backend.starts)

    def test_a_trial_that_does_not_start_is_reported_and_the_run_goes_on(self):
        """A start refusal at the lower split is the trial's answer, not a failure of the checks."""
        backend = FakeLlama(fail_at=("n_cpu_moe", 21))
        record, _e, _s = self.run_llama(backend, free_gib=3.0)
        self.assertIn("did not start", by_id(record)["trial_split"]["value"])
        self.assertIn("trial_cache_2048", by_id(record))

    def test_spilled_shared_graphics_memory_is_a_warning_with_the_driver_fix(self):
        """More than 256 MiB of shared graphics memory: attention, with the NVIDIA setting to change."""
        record, _e, _s = self.run_llama(FakeLlama(), free_gib=0.4, shared=2 * GIB)
        shared = by_id(record)["shared"]
        self.assertEqual(shared["state"], "attention")
        self.assertIn("Sysmem Fallback", shared["fix"])
        self.assertEqual(record["next"], shared["fix"])

    def test_an_unreadable_shared_memory_counter_is_plain_information(self):
        """Not readable here: neutral gray, never a warning."""
        record, _e, _s = self.run_llama(FakeLlama(), free_gib=0.4, shared=None)
        self.assertEqual(by_id(record)["shared"]["state"], "neutral")

    def test_a_refused_fit_names_the_fix_for_that_refusal(self):
        """A missing program says to install it; the run ends at 100% with nothing started."""
        backend = FakeLlama(refuse=ServerMissing("llama-server missing"))
        record, events, _s = self.run_llama(backend, free_gib=3.0)
        self.assertEqual(record["state"], "problem")
        self.assertIn("Install llama.cpp", record["next"])
        self.assertEqual(backend.starts, [])
        self.assertEqual(events[-1]["done"], 6)

    def test_a_start_failure_is_a_problem_row(self):
        """The first start failing ends the run with the load row and its fix."""
        backend = FakeLlama(fail_at=("n_cpu_moe", None))
        record, _e, _s = self.run_llama(backend, free_gib=3.0)
        self.assertEqual(by_id(record)["load"]["state"], "problem")
        self.assertTrue(record["next"])


# ---- the command line ----------------------------------------------------------------------------------------


class CliTests(unittest.TestCase):
    """``engines check-model``, the chained run after ``pull`` and the status document."""

    @classmethod
    def setUpClass(cls):
        """English wording."""
        configure(locale="en")

    def setUp(self):
        """A temp hub, a fake card and a fake client in place of the go-ahead-holding one."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.hub = self.tmp / "hub"
        self.hub.mkdir()
        self.client = FakeClient(load_ps=[resident_row(TAG, 5 * GIB, 5 * GIB)])
        res = FakeResources(vram={"Fake GPU": (7 * GIB, 8 * GIB)})
        self.patches = [mock.patch.object(engines_cli, "_resources", lambda: res),
                        mock.patch.object(engines_cli, "_action_client", lambda: self.client),
                        mock.patch.object(engines_cli, "_read_client", lambda: self.client),
                        mock.patch.object(engines_cli, "_store", lambda: self.tmp / "store"),
                        mock.patch.object(engines_cli, "_which", lambda name: "ollama"),
                        mock.patch.object(engines_cli, "_signin_entries", lambda _plat: None),
                        mock.patch.object(engines_cli, "_now", lambda: START)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        """Stop the patches and remove the temp folder."""
        for p in self.patches:
            p.stop()
        self._tmp.cleanup()

    def cli(self, *args):
        """Run ``engines`` on the temp hub; returns (code, stdout, stderr)."""
        return wp.run_cli(engines_cli, ["--settings-dir", str(self.hub), *args])

    def test_check_model_refuses_without_the_owner_go_ahead(self):
        """Loading a model needs the go-ahead; tests never set it, so the real client builder refuses."""
        with mock.patch.object(engines_cli, "_action_client", self._refuse):
            code, _out, err = self.cli("check-model", TAG)
        self.assertEqual(code, 2)
        self.assertIn("Refused", err)

    @staticmethod
    def _refuse():
        """The real builder's refusal."""
        from hub.engines.gate import NoGoAhead  # noqa: PLC0415
        raise NoGoAhead("no owner go-ahead")

    def test_check_model_jsonl_ends_with_the_record_and_status_carries_it(self):
        """The run's last line is the record; ``engines status`` then lists it for the Engine screen."""
        code, out, err = self.cli("check-model", TAG, "--format", "jsonl")
        self.assertEqual(code, 0, err)
        last = json.loads(out.strip().splitlines()[-1])
        self.assertEqual((last["event"], last["record"]["state"]), ("done", "ok"))
        kinds = {json.loads(line)["event"] for line in out.strip().splitlines()}
        self.assertEqual(kinds, {"step", "progress", "done"})
        _code, status_out, _err = self.cli("status", "--format", "json")
        self.assertEqual(json.loads(status_out)["install_checks"][TAG]["state"], "ok")

    def test_check_model_text_says_the_verdict_and_what_to_do(self):
        """The console form: headline, each row, and nothing about commands or paths in the sentences."""
        code, out, _err = self.cli("check-model", TAG)
        self.assertEqual(code, 0)
        self.assertIn("fits this PC", out)
        self.assertIn("No action needed.", out)

    def test_pull_runs_the_checks_after_the_download(self):
        """A finished download is followed, in the same run, by the install checks."""
        self.client.pull_stream = lambda tag: iter([{"status": "success"}])
        code, out, err = self.cli("pull", TAG, "--format", "jsonl")
        self.assertEqual(code, 0, err)
        events = [json.loads(line) for line in out.strip().splitlines()]
        self.assertEqual(events[-1]["event"], "done")
        self.assertEqual(events[-1]["record"]["tag"], TAG)
        pull_done = [i for i, e in enumerate(events) if e.get("schema") == "engines-pull.v1" and e["event"] == "done"]
        self.assertTrue(pull_done and pull_done[0] < len(events) - 1)

    def test_a_check_that_cannot_run_never_fails_the_download(self):
        """The checks raising still leaves the pull's exit code at 0."""
        self.client.pull_stream = lambda tag: iter([{"status": "success"}])
        with mock.patch.object(engines_cli._engines_checks, "execute", side_effect=RuntimeError("boom")):
            code, _out, err = self.cli("pull", TAG, "--format", "jsonl")
        self.assertEqual(code, 0, err)

    def test_the_default_settings_keep_the_offload_list_empty(self):
        """Nothing is allowed partly on the CPU until the owner lists it."""
        self.assertEqual(es.EngineSettings().offload_models, [])


if __name__ == "__main__":
    unittest.main()
