"""Harness defects: small default, counts and progress without estimates, resume, timeouts, HTTP errors.

Everything runs against fakes. Sockets and subprocesses are blocked by
``_bench_env``, and no test sets the owner go-ahead.
"""
import sys
from pathlib import Path

# Repo rule: the isolation helper is imported first, before any pipeline module.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bench_env  # noqa: E402

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
import urllib.error  # noqa: E402
from unittest import mock  # noqa: E402

from bench import report, resume, runner, testset  # noqa: E402
from bench.adapters import INDEX_TAG, resolve  # noqa: E402
from bench.ollama_client import OllamaClient, OllamaError, OllamaTimeout, OllamaUnavailable  # noqa: E402

sys.path.insert(0, str(_bench_env.SHARED / "commands"))
import cmd_bench_run as bench_run  # noqa: E402

ROWS = testset.load(_bench_env.SET_PATH)
QWEN = "qwen3.5:9b"
# No estimate of any kind may appear in what the owner reads.
ESTIMATE = re.compile(r"\bETA\b|\bestimate\b|remaining|time left|about [\d.]+ ?h\b", re.I)


def _plan(cands=("A",), limit=4, phases=("full",), slots=(1,)):
    """A tiny plan: *limit* German strings per candidate."""
    return runner.plan_run(resolve(list(cands)), ROWS, ["de"], ["raw"], ["plain"], list(slots),
                           phases=phases, full_limit=limit)


def _folder():
    """A fresh run folder in the temp area."""
    return Path(tempfile.mkdtemp(prefix="bench_resume_"))


def _run(plan, client, out, lines=None):
    """Execute *plan* into *out*, collecting log lines into *lines*."""
    log = lines.append if lines is not None else (lambda _m: None)
    runner.Executor(plan, client, out, _bench_env.FakeSampler, log=log).run()


def _rows(out, name="results.jsonl"):
    """Stored rows of one run file."""
    return [json.loads(x) for x in (out / name).read_text(encoding="utf-8").splitlines()]


def _chats(client):
    """Number of chat requests a fake received."""
    return sum(c[0] == "chat" for c in client.calls)


class _Failing(_bench_env.FakeClient):
    """Fake whose chosen chat calls (1-based) raise *error*."""

    def __init__(self, error, fail_calls, **kw):
        """Remember which calls fail."""
        super().__init__(pulled=[QWEN, INDEX_TAG], **kw)
        self.error, self.fail_calls, self.n = error, set(fail_calls), 0

    def chat(self, body):
        """Fail on the chosen calls, else answer."""
        self.n += 1
        if self.n in self.fail_calls:
            raise self.error
        return super().chat(body)


class SizeTest(unittest.TestCase):
    """The default is the small comparison; the matrix runs only when chosen."""

    def _plan_for(self, *argv):
        """The command's plan for *argv*."""
        return bench_run.make_plan(bench_run.build_parser().parse_args(list(argv)))[0]

    def test_default_is_forty_strings(self):
        """A and B, de, 40 distinct strings each, full phase only, one slot."""
        plan = self._plan_for()
        self.assertEqual([c.id for c in plan.candidates], ["A", "B"])
        self.assertEqual({p.phase for p in plan.requests}, {"full"})
        self.assertEqual({p.locale for p in plan.requests}, {"de"})
        self.assertEqual(len(plan.requests), 80)
        self.assertEqual(len({p.row["id"] for p in plan.requests}), 40)
        self.assertEqual(plan.slots, [1])

    def test_full_only_when_chosen(self):
        """--size full brings back every phase and all 24 locales."""
        plan = self._plan_for("--size", "full", "--candidates", "A")
        self.assertEqual({p.phase for p in plan.requests}, {"matrix", "full", "timing"})
        self.assertEqual(len({p.locale for p in plan.requests}), 24)

    def test_dry_run_counts_without_estimate(self):
        """The counts come before the request list, and no time is estimated."""
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(bench_run.main(["--dry-run"]), 0)
        text = buf.getvalue()
        self.assertLess(text.index("total: 80 requests"), text.index(" hash="))
        # "est_prompt" is a token count per request, not a time.
        self.assertIsNone(ESTIMATE.search(text.split("== candidate")[0]))
        self.assertNotIn("s each", text)


class ProgressTest(unittest.TestCase):
    """Done of total, percent, elapsed."""

    def test_lines(self):
        """One line per request, ending at 100%, with no estimate."""
        lines = []
        _run(_plan(), _bench_env.FakeClient(pulled=[QWEN]), _folder(), lines)
        progress = [x for x in lines if " of " in x]
        self.assertEqual(len(progress), 4)
        self.assertRegex(progress[0], r"^\[bench\] 1 of 4 \(25%\), elapsed \d+:\d\d:\d\d, ")
        self.assertIn("4 of 4 (100%)", progress[-1])
        self.assertFalse(any(ESTIMATE.search(x) for x in lines))


class ResumeTest(unittest.TestCase):
    """A second run into the same folder sends only what is missing and writes nothing twice."""

    def test_rerun_of_finished_run_adds_nothing(self):
        """No load, no request, no new row."""
        out, plan = _folder(), _plan(phases=("full", "timing"))
        _run(plan, _bench_env.FakeClient(pulled=[QWEN]), out)
        before = {n: _rows(out, n) for n in ("results.jsonl", "loads.jsonl", "timing.jsonl")}
        again = _bench_env.FakeClient(pulled=[QWEN])
        _run(plan, again, out)
        self.assertEqual(again.calls, [])
        self.assertEqual({n: _rows(out, n) for n in before}, before)

    def test_interrupted_run_continues(self):
        """Server loss on the third request: the rerun sends the other two only."""
        out, plan = _folder(), _plan()
        with self.assertRaises(runner.RunAborted):
            _run(plan, _Failing(OllamaUnavailable("gone"), [3]), out)
        # A crash mid-write leaves a cut-off line, which must not break the resume.
        with open(out / "results.jsonl", "a", encoding="utf-8") as handle:
            handle.write('{"candidate": "A", "att')
        client = _bench_env.FakeClient(pulled=[QWEN])
        _run(plan, client, out)
        self.assertEqual(_chats(client), 2)
        self.assertEqual(sorted(r["row_id"] for r in _rows(out)), sorted(p.row["id"] for p in plan.requests))
        self.assertEqual(len(_rows(out, "loads.jsonl")), 1)

    def test_owed_retry_only(self):
        """A failing first answer whose retry never ran gets the retry, not a second first attempt."""
        out, plan = _folder(), _plan(limit=1)
        with self.assertRaises(runner.RunAborted):
            _run(plan, _Failing(OllamaUnavailable("gone"), [2], responder=lambda _b: ""), out)
        client = _bench_env.FakeClient(pulled=[QWEN])
        _run(plan, client, out)
        self.assertEqual(_chats(client), 1)
        self.assertEqual([r["attempt"] for r in _rows(out)], [1, 2])

    def test_other_prompts_refused(self):
        """A folder whose stored prompt is not this plan's is never appended to."""
        out = _folder()
        _run(_plan(), _bench_env.FakeClient(pulled=[QWEN]), out)
        with self.assertRaises(resume.ResumeError):
            resume.scan(out, _plan(cands=("B",)))


class TimeoutTest(unittest.TestCase):
    """One timeout is a failed request; a hung server still stops the run."""

    def test_one_timeout_goes_on_and_is_redone(self):
        """The run finishes; the rerun sends only the timed-out request and drops its error row."""
        out, plan = _folder(), _plan()
        client = _Failing(OllamaTimeout("slow"), [2])
        _run(plan, client, out)
        self.assertEqual(client.n, 4)
        self.assertEqual(sum(r["attempt"] == 0 for r in _rows(out)), 1)
        again = _bench_env.FakeClient(pulled=[QWEN])
        _run(plan, again, out)
        self.assertEqual(_chats(again), 1)
        self.assertEqual([r["attempt"] for r in _rows(out)], [1, 1, 1, 1])

    def test_three_in_a_row_stop(self):
        """Consecutive timeouts abort with the rest left for a resume."""
        client = _Failing(OllamaTimeout("slow"), [1, 2, 3])
        with self.assertRaises(runner.RunAborted):
            _run(_plan(limit=6), client, _folder())
        self.assertEqual(client.n, 3)

    def test_timing_timeout_remeasured(self):
        """A timing group with an error is replaced, not duplicated, on the next run."""
        out, plan = _folder(), _plan(phases=("timing",))
        _run(plan, _Failing(OllamaTimeout("slow"), [5]), out)
        _run(plan, _bench_env.FakeClient(pulled=[QWEN]), out)
        timing = _rows(out, "timing.jsonl")
        self.assertEqual(len(timing), runner.TIMING_REPEATS)
        self.assertFalse(any(t["errors"] for t in timing))


class _Opener:
    """urllib opener stand-in that raises *error*."""

    def __init__(self, error):
        """Keep the error."""
        self.error = error

    def open(self, req, timeout):
        """Raise it, as a real request would."""
        raise self.error


class ClientErrorTest(unittest.TestCase):
    """The client sorts failures into timeout, HTTP error and server gone."""

    def _raises(self, error, expected):
        """GET /api/ps with *error* underneath raises *expected*."""
        client = OllamaClient()
        client._opener = _Opener(error)
        with self.assertRaises(expected):
            client.ps()

    def test_mapping(self):
        """Bare and wrapped timeouts, an HTTP 500 and a refused connection."""
        self._raises(TimeoutError("read"), OllamaTimeout)
        self._raises(urllib.error.URLError(TimeoutError("connect")), OllamaTimeout)
        self._raises(urllib.error.HTTPError("u", 500, "boom", {}, io.BytesIO(b"bad")), OllamaError)
        self._raises(urllib.error.URLError(ConnectionRefusedError()), OllamaUnavailable)


class _HttpFails(_bench_env.FakeClient):
    """Fake whose *method* answers with an HTTP error, for one model on load."""

    def __init__(self, method):
        """Remember the failing call."""
        super().__init__(pulled=[QWEN, INDEX_TAG])
        self.method = method

    def models(self):
        """/api/tags, failing when chosen."""
        if self.method == "tags":
            raise OllamaError("GET /api/tags: HTTP 500")
        return super().models()

    def ps(self):
        """/api/ps, failing when chosen."""
        if self.method == "ps":
            raise OllamaError("GET /api/ps: HTTP 500")
        return super().ps()

    def load(self, model, num_ctx, keep_alive):
        """Load, failing for Qwen only when chosen."""
        if self.method == "load" and model == QWEN:
            raise OllamaError("POST /api/generate: HTTP 500")
        return super().load(model, num_ctx, keep_alive)


class HttpErrorTest(unittest.TestCase):
    """HTTP errors on tags, ps and load end in a message, never a traceback."""

    def _execute(self, client, plan, out):
        """The command's run step with fakes; returns (exit code, stdout, stderr)."""
        args = bench_run.build_parser().parse_args([])
        bench_run.make_plan(args)
        meta = bench_run.run_meta(args, plan, ["de"], bench_run.server_settings.Setting(1, "test"))
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = bench_run.execute(plan, meta, out, client, lambda wait_s: contextlib.nullcontext(),
                                     _bench_env.FakeSampler, None, 0.0)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_a_stopped_server_is_named_for_the_screens(self):
        """The cause line lets the page offer Start Ollama and then Run Again."""

        class Stopped(_bench_env.FakeClient):
            def version(self):
                raise OllamaUnavailable("gone")

        with mock.patch.object(bench_run.causes, "report_handled") as report:
            code, _out, _err = self._execute(Stopped(), _plan(), _folder())
        self.assertEqual(code, 3)
        self.assertIsInstance(report.call_args.args[0], OllamaUnavailable)

    def test_tags_and_ps_stop_cleanly(self):
        """Exit 3 with the reason and the resume hint."""
        for method in ("tags", "ps"):
            code, _out, err = self._execute(_HttpFails(method), _plan(), _folder())
            self.assertEqual(code, 3, method)
            self.assertIn(f"STOPPED: GET /api/{method}: HTTP 500", err)
            self.assertIn("resume", err)

    def test_load_skips_that_candidate(self):
        """The other candidate still runs, the counts were printed first, and the run does not end as done."""
        out = _folder()
        code, text, err = self._execute(_HttpFails("load"), _plan(cands=("A", "B")), out)
        # Fix: a skipped model used to end with exit 0, so a comparison missing a model looked complete.
        self.assertEqual(code, 3)
        self.assertIn("A (", err)
        self.assertLess(text.index("total: 8 requests"), text.index("1 of 8"))
        self.assertEqual({r["candidate"] for r in _rows(out)}, {"B"})
        loads = {r["candidate"]: r for r in _rows(out, "loads.jsonl")}
        self.assertIn("load failed", loads["A"]["skipped"])
        # Resuming runs the skipped candidate and keeps one load record each.
        code, text, _err = self._execute(_bench_env.FakeClient(pulled=[QWEN, INDEX_TAG]),
                                         _plan(cands=("A", "B")), out)
        self.assertEqual(code, 0)
        self.assertIn("4 already done, 4 to send", text)
        self.assertEqual(len(_rows(out, "loads.jsonl")), 2)
        self.assertEqual(len(_rows(out)), 8)

    def test_different_flags_refused(self):
        """A folder from another run exits 2 before anything is contacted."""
        out = _folder()
        (out / "run_meta.json").write_text(json.dumps({"size": "full"}), encoding="utf-8")
        client = _bench_env.FakeClient(pulled=[QWEN])
        code, _out, err = self._execute(client, _plan(), out)
        self.assertEqual(code, 2)
        self.assertIn("different", err)
        self.assertEqual(client.calls, [])

    def test_a_model_not_installed_stops_before_any_load(self):
        """Fix: the missing model was skipped mid-run; now it is named, with its cause, before anything loads."""
        client = _bench_env.FakeClient(pulled=[QWEN])
        with mock.patch.object(bench_run.causes, "report") as report:
            code, _out, err = self._execute(client, _plan(cands=("A", "B")), _folder())
        self.assertEqual(code, 3)
        self.assertIn(INDEX_TAG, err)
        # The cause names the missing model, so the screen offers its download.
        self.assertEqual(report.call_args.args[0], "not_pulled")
        self.assertIn(INDEX_TAG, report.call_args.kwargs["model"])
        # Nothing was loaded or sent.
        self.assertFalse([c for c in client.calls if c[0] in ("load", "chat")])


class _Sizes:
    """LoadedSizes stand-in: one measured size for every model, and a record of what was kept or dropped."""

    def __init__(self, measured):
        """The bytes every get() answers."""
        self.measured, self.kept, self.dropped = measured, [], []

    def get(self, model, digest, num_ctx):
        """The measured size, as the hub's record answers."""
        return self.measured

    def record(self, model, digest, num_ctx, entry):
        """Remember a full fit."""
        self.kept.append(model)

    def failed(self, model, digest, num_ctx):
        """Remember a dropped figure."""
        self.dropped.append(model)


class MeasuredSizeTest(unittest.TestCase):
    """The free-memory check uses the measured loaded size, as translation does, not the file size."""

    # 3000 of 8192 MiB used: 5192 free. The fake file (5e9 bytes) needs 5281 MiB with the spare; 4e9 measured needs 4327.
    MEMORY = staticmethod(lambda: (3000, 8192))

    def _executor(self, sizes, client):
        """An executor with no wait, so a blocked admission stops at once."""
        return runner.Executor(_plan(), client, _folder(), _bench_env.FakeSampler, log=lambda _m: None,
                               wait_s=0, memory_query=self.MEMORY, sizes=sizes, sleep=lambda _s: None)

    def test_measured_size_admits_what_the_file_size_blocks(self):
        """Fix: a model that loads in less than its file size waited for memory it did not need."""
        client = _bench_env.FakeClient(pulled=[QWEN])
        sizes = _Sizes(4_000_000_000)
        self._executor(sizes, client).run()
        self.assertTrue(any(c[0] == "load" for c in client.calls))
        self.assertEqual(sizes.kept, [QWEN])

    def test_file_size_still_blocks_without_a_measure(self):
        """Nothing measured: the file size is the need, and 5192 MiB free is not enough."""
        client = _bench_env.FakeClient(pulled=[QWEN])
        with self.assertRaises(runner.RunAborted):
            self._executor(_Sizes(None), client).run()
        self.assertFalse(any(c[0] == "load" for c in client.calls))

    def test_a_spill_after_a_measured_admission_drops_the_figure(self):
        """The measure was wrong for this load: it is dropped, and the candidate is reported as skipped."""
        client = _bench_env.FakeClient(pulled=[QWEN], fits=False)
        sizes = _Sizes(4_000_000_000)
        executor = self._executor(sizes, client)
        executor.run()
        self.assertEqual(sizes.dropped, [QWEN])
        self.assertEqual([s["model"] for s in executor.skipped], [QWEN])


class _BusyCard(_bench_env.FakeClient):
    """Another client's model is on the card for the first two /api/ps reads; llama.cpp fits only once it is gone."""

    def __init__(self):
        """Nothing of ours pulled in Ollama; the llama.cpp model is checked by check_fits."""
        super().__init__(pulled=[QWEN])
        self.busy_reads = 2

    def ps(self):
        """The other client's model until its turn is over."""
        if self.busy_reads:
            self.busy_reads -= 1
            return [{"name": "other:7b"}]
        return []

    def check_fits(self, model):
        """A busy card pushes more of the model into system memory, so the check refuses while it is busy."""
        from hub.engines.ollama import LoadRefused  # noqa: PLC0415 - the base of every llama.cpp refusal
        if self.busy_reads:
            raise LoadRefused("too little free memory", model=model)


class BusyCardPreflightTest(unittest.TestCase):
    """Compare Models waits for a busy graphics card before it checks a llama.cpp model's memory."""

    def test_waits_for_the_card_before_the_memory_check(self):
        """Fix: the check ran while another model held the card, so the run was refused instead of waiting."""
        lines = []
        executor = runner.Executor(_plan(cands=("Q4",)), _BusyCard(), _folder(), _bench_env.FakeSampler,
                                   log=lines.append, wait_s=60, sleep=lambda _s: None)
        self.assertEqual(executor.preflight(), [])
        executor.close()
        self.assertTrue(any(line.startswith(bench_run.WAIT_PREFIX) for line in lines))


class SpilledModelTest(unittest.TestCase):
    """A model that does not fit on the card is reported as that, never as "not downloaded"."""

    def test_the_cause_names_needed_and_free_memory(self):
        """Fix: a skip without an error object was sent as not_pulled, with advice to download it."""
        client = _bench_env.FakeClient(pulled=[QWEN], fits=False)
        executor = runner.Executor(_plan(), client, _folder(), _bench_env.FakeSampler, log=lambda _m: None)
        executor.run()
        stderr = io.StringIO()
        with mock.patch.object(bench_run.causes, "report") as report, contextlib.redirect_stderr(stderr):
            bench_run.report_unrunnable(executor.skipped, before=False)
        self.assertEqual(report.call_args.args[0], "not_resident")
        facts = report.call_args.kwargs
        self.assertGreater(facts["need_bytes"], facts["free_bytes"])
        self.assertIn("graphics memory", stderr.getvalue())
        self.assertNotIn("Download", stderr.getvalue())


class SlotLabelTest(unittest.TestCase):
    """2 and 4 slot rows are never reported as plain throughput."""

    def test_label(self):
        """Even a setting of 4 does not prove the server's -np."""
        self.assertEqual(report._slot_label(1, {"value": 4}), "throughput")
        self.assertIn("-np 1", report._slot_label(2, {"value": 4}))
        self.assertEqual(report._slot_label(4, {"value": 1}), "queueing only")


if __name__ == "__main__":
    unittest.main()
