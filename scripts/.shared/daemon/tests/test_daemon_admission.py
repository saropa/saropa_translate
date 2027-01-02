"""Tests for debounce and admission against fake signals (WS11 task 3).

Why: plan 6.4 lists the rules that must all hold before and during a run,
with starting thresholds, and plan 6.5 the order in which a failing rule
preempts. The acceptance is a table test per threshold (just under and just
over each value) and the preemption order. Debounce (plan 6.3) gets tests
for the per-key quiet timer, each blocking condition and the candidate
order. Git states are made in temp folders; no git process runs.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests")]
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _daemon_env as env  # noqa: E402

import unittest  # noqa: E402
from datetime import timedelta  # noqa: E402

from daemon import admission as adm  # noqa: E402
from daemon import debounce as db  # noqa: E402
from daemon import signals as sg  # noqa: E402
from daemon import status as st  # noqa: E402

GIB = adm.GIB
GB = adm.GB


def history_for(clock, fake, minutes: float = 6.0, step: float = 2.0) -> sg.SignalHistory:
    """Poll *fake* every *step* seconds for *minutes*, so timed rules are covered."""
    hist = sg.SignalHistory()
    for _ in range(int(minutes * 60 / step) + 1):
        hist.add(fake.read())
        clock.advance(step)
    clock.advance(-step)
    return hist


class AdmissionTableTests(unittest.TestCase):
    """One row per threshold: the value just inside admits, just outside names the reason."""

    def setUp(self):
        self.clock = env.fake_clock()
        # The busy cap is out of reach here (longer than the history keeps) so rows test the rule itself;
        # the caps have their own tests in test_daemon_busy_node.py.
        self.th = adm.Thresholds(idle_seconds=300.0, busy_cap_seconds=3600.0, user_input_cap_seconds=3600.0)
        self.ctx = adm.Context(owner_ok=True, model_vram_bytes=6 * GIB)

    def _decide(self, ctx=None, **values):
        fake = sg.FakeSignals(self.clock, **values)
        hist = history_for(self.clock, fake)
        return adm.decide(hist.last(), hist, ctx or self.ctx, self.th)

    def test_quiet_machine_is_admitted(self):
        decision = self._decide()
        self.assertTrue(decision.admitted, decision.reasons)
        self.assertIsNone(decision.reason)

    def test_someone_at_a_quiet_pc_holds_nothing_by_default(self):
        """The owner's report: single-digit load, and the job still waited because the mouse had moved."""
        self.th = adm.Thresholds()
        for idle in (0.0, None):
            with self.subTest(idle=idle):
                self.assertTrue(self._decide(idle_seconds=idle, other_cpu_pct=5.0, gpu_util_pct=5.0).admitted)
        # Load, not the mouse, is what holds it.
        self.assertEqual(self._decide(idle_seconds=0.0, other_cpu_pct=50.0).reasons, ("cpu",))

    def test_presets_saved_before_follow_the_new_rule(self):
        """A preset saved with its old idle wait is still that preset; a wait set by hand is kept."""
        for name, old in (("recommended", 300.0), ("later", 120.0)):
            with self.subTest(name=name):
                fixed = adm.upgraded({**adm.preset(name), "idle_seconds": old, "require_ac": False})
                self.assertEqual((fixed["idle_seconds"], adm.preset_of(fixed), fixed["require_ac"]), (0.0, name, False))
        self.assertEqual(adm.upgraded({"idle_seconds": 300.0}), {"idle_seconds": 300.0})
        self.assertEqual(adm.upgraded(adm.preset("sooner")), adm.preset("sooner"))

    def test_signal_thresholds(self):
        need = 6 * GIB + GIB // 2
        rows = [
            ("user_input", {"idle_seconds": 300.0}, {"idle_seconds": 299.0}),
            ("vram", {"free_vram_bytes": need}, {"free_vram_bytes": need - 1}),
            ("gpu_busy", {"gpu_util_pct": 14.9}, {"gpu_util_pct": 15.0}),
            ("gpu_busy", {"other_gpu_process_bytes": {"app": GIB}}, {"other_gpu_process_bytes": {"app": GIB + 1}}),
            ("ram", {"free_ram_bytes": 8 * GB}, {"free_ram_bytes": 8 * GB - 1}),
            ("cpu", {"other_cpu_pct": 39.9}, {"other_cpu_pct": 40.0}),
            ("power", {"on_ac": True}, {"on_ac": False}),
            ("busy_process", {"busy_processes": ()}, {"busy_processes": ("flutter",)}),
        ]
        for reason, inside, outside in rows:
            with self.subTest(reason=reason, side="inside"):
                self.assertTrue(self._decide(**inside).admitted, inside)
            with self.subTest(reason=reason, side="outside"):
                self.assertEqual(self._decide(**outside).reasons, (reason,), outside)

    def test_fullscreen_states(self):
        for state in sg.NOTIFY_STATES:
            with self.subTest(state=state):
                blocked = "fullscreen" in self._decide(notification_state=state).reasons
                self.assertEqual(blocked, state in sg.FULLSCREEN_STATES)

    def test_context_rules(self):
        rows = [
            ("owner_record", adm.Context(owner_ok=False)),
            ("expired", adm.Context(owner_ok=True, expired=True)),
            ("repo_state", adm.Context(owner_ok=True, repo_reason="merge")),
            ("window", adm.Context(owner_ok=True, in_window=False)),
            ("night_cap", adm.Context(owner_ok=True, night_cap_left=False)),
        ]
        for reason, ctx in rows:
            with self.subTest(reason=reason):
                self.assertEqual(self._decide(ctx).reasons, (reason,))

    def test_daily_cap(self):
        under = adm.Context(owner_ok=True, gpu_seconds_today=4 * 3600 - 1)
        over = adm.Context(owner_ok=True, gpu_seconds_today=4 * 3600)
        self.assertTrue(self._decide(under).admitted)
        self.assertEqual(self._decide(over).reasons, ("daily_cap",))
        # 0 is "No limit": a whole day of GPU time never blocks.
        self.th = adm.Thresholds(daily_cap_hours=0.0)
        self.assertTrue(self._decide(adm.Context(owner_ok=True, gpu_seconds_today=24 * 3600)).admitted)

    def test_offload_model_ram(self):
        ctx = adm.Context(owner_ok=True, offload_ram_bytes=5 * GB)
        self.assertTrue(self._decide(ctx, free_ram_bytes=11 * GB).admitted)
        self.assertEqual(self._decide(ctx, free_ram_bytes=11 * GB - 1).reasons, ("ram",))

    def test_backoff(self):
        until = self.clock.now() + timedelta(minutes=20)
        ctx = adm.Context(owner_ok=True, backoff_until=until)
        self.assertEqual(self._decide(ctx).reasons, ("backoff",))

    def test_unknown_readings_block(self):
        for field, reason in (("free_vram_bytes", "vram"), ("gpu_util_pct", "gpu_busy"),
                              ("free_ram_bytes", "ram"), ("other_cpu_pct", "cpu"), ("on_ac", "power"),
                              ("notification_state", "fullscreen"), ("idle_seconds", "user_input"),
                              ("other_gpu_process_bytes", "gpu_busy"), ("busy_processes", "busy_process")):
            with self.subTest(field=field):
                self.assertIn(reason, self._decide(**{field: None}).reasons)

    def test_fresh_history_is_not_quiet(self):
        fake = sg.FakeSignals(self.clock)
        hist = sg.SignalHistory()
        hist.add(fake.read())
        reasons = adm.decide(hist.last(), hist, self.ctx, self.th).reasons
        self.assertEqual(reasons, ("gpu_busy", "cpu"))

    def test_cpu_block_reports_ollama_share(self):
        """The CPU reason carries Ollama's average; an unknown reading stays None."""
        for ollama in (30.0, None):
            with self.subTest(ollama=ollama):
                decision = self._decide(other_cpu_pct=50.0, ollama_cpu_pct=ollama)
                self.assertEqual(decision.params["cpu"], {"pct": 50.0, "ollama_pct": ollama})
        # Ollama's figure alone blocks nothing.
        self.assertTrue(self._decide(ollama_cpu_pct=99.0).admitted)

    def test_cpu_average_is_weighted_by_time(self):
        """Many close readings must not outweigh a long busy stretch measured by few."""
        fake = sg.FakeSignals(self.clock, other_cpu_pct=90.0)
        hist = sg.SignalHistory()
        hist.add(fake.read())
        # Four busy minutes in 20 s strings.
        for _ in range(12):
            self.clock.advance(20)
            hist.add(fake.read())
        fake.set(other_cpu_pct=5.0)
        # One quiet minute in 600 fast reads.
        for _ in range(600):
            self.clock.advance(0.1)
            hist.add(fake.read())
        self.assertAlmostEqual(hist.cpu_average(300.0), (90.0 * 240 + 5.0 * 60) / 300, places=3)

    def test_single_sample_verdict(self):
        """One reading judges the timed rules as if it had held; a lone history would block them."""
        quiet = sg.FakeSignals(self.clock).read()
        self.assertTrue(adm.decide_single_sample(quiet, self.th).admitted)
        busy = sg.FakeSignals(self.clock, other_cpu_pct=90.0, gpu_util_pct=90.0).read()
        self.assertEqual(adm.decide_single_sample(busy, self.th).reasons, ("gpu_busy", "cpu"))
        # Job rules are never reported, even when a setting would trip one.
        self.assertTrue(adm.decide_single_sample(quiet, adm.Thresholds(daily_cap_hours=0.0)).admitted)

    def test_preemption_order(self):
        everything = dict(notification_state=sg.NOTIFY_D3D_FULLSCREEN, idle_seconds=0.0, free_vram_bytes=0,
                          gpu_util_pct=90.0, free_ram_bytes=0, other_cpu_pct=99.0,
                          busy_processes=("dart test",), on_ac=False)
        ctx = adm.Context(owner_ok=False, repo_reason="rebase", gpu_seconds_today=99_999, in_window=False,
                          night_cap_left=False, backoff_until=self.clock.now() + timedelta(days=1),
                          expired=True)
        decision = self._decide(ctx, **everything)
        # Every admission reason, in REASONS order (engine, signals, gpu_lock and the line's own waits are the
        # service's: retry, line_held and consent, Activity plan 5.5 and 5.7).
        service_reasons = ("engine", "signals", "gpu_lock", "retry", "line_held", "consent")
        self.assertEqual(decision.reasons, tuple(r for r in st.REASONS if r not in service_reasons))
        # Plan 6.5: fullscreen > user input > competing GPU > RAM > busy process > cap or schedule.
        plan = ["fullscreen", "user_input", "gpu_busy", "ram", "busy_process", "daily_cap", "window"]
        self.assertEqual(sorted(plan, key=st.REASONS.index), plan)
        self.assertEqual(decision.reason, "owner_record")
        self.assertEqual(decision.params["busy_process"]["process"], "dart test")


class RunningRuleTests(unittest.TestCase):
    """Rules that change once the job runs: input delta and the model's own GPU use."""

    def setUp(self):
        self.clock = env.fake_clock()
        self.fake = sg.FakeSignals(self.clock)
        self.hist = history_for(self.clock, self.fake)
        self.th = adm.Thresholds()

    def _poll(self, ctx, **values):
        self.clock.advance(2.0)
        self.fake.set(**values)
        self.hist.add(self.fake.read())
        return adm.decide(self.hist.last(), self.hist, ctx, self.th)

    def test_input_since_last_poll_yields(self):
        ctx = adm.Context(owner_ok=True, running=True, model_loaded=True)
        # By default a running job goes on while the person types.
        self.assertTrue(self._poll(ctx, idle_seconds=1.0).admitted)
        self.th = adm.Thresholds(idle_seconds=300.0)
        self.assertTrue(self._poll(ctx, idle_seconds=4000.0).admitted)
        # 1 s of idle after a 2 s poll gap: there was input in between.
        self.assertEqual(self._poll(ctx, idle_seconds=1.0).reasons, ("user_input",))

    def test_model_own_gpu_use_is_expected(self):
        loaded = adm.Context(owner_ok=True, running=True, model_loaded=True)
        decision = self._poll(loaded, idle_seconds=4000.0, gpu_util_pct=99.0, free_vram_bytes=0)
        self.assertTrue(decision.admitted, decision.reasons)
        other = self._poll(loaded, idle_seconds=4000.0, other_gpu_process_bytes={"chrome": int(1.4 * GIB)})
        self.assertEqual(other.reasons, ("gpu_busy",))
        self.assertEqual(other.params["gpu_busy"]["process"], "chrome")

    def test_unknown_process_lists_stop_a_running_job(self):
        """A list that cannot be read mid-run yields, even with our model loaded; empty does not."""
        loaded = adm.Context(owner_ok=True, running=True, model_loaded=True)
        gpu = self._poll(loaded, idle_seconds=4000.0, other_gpu_process_bytes=None)
        self.assertEqual(gpu.reasons, ("gpu_busy",))
        busy = self._poll(loaded, idle_seconds=4000.0, other_gpu_process_bytes={}, busy_processes=None)
        self.assertEqual(busy.reasons, ("busy_process",))
        self.assertIsNone(busy.params["busy_process"]["process"])
        self.assertTrue(self._poll(loaded, idle_seconds=4000.0, busy_processes=()).admitted)

    def test_run_now_exemptions(self):
        ctx = adm.Context(owner_ok=True, run_now=True, in_window=False,
                          backoff_until=self.clock.now() + timedelta(hours=1))
        self.assertTrue(self._poll(ctx, idle_seconds=0.0).admitted)
        # Run now does not override a game or a build.
        blocked = self._poll(ctx, idle_seconds=0.0, notification_state=sg.NOTIFY_D3D_FULLSCREEN)
        self.assertEqual(blocked.reasons, ("fullscreen",))


class BackoffTests(unittest.TestCase):
    """Plan 6.5: 3 yields in 30 minutes, then 10, 20, 40 minutes, capped at 2 hours."""

    def test_sequence(self):
        clock = env.fake_clock()
        backoff = adm.YieldBackoff()
        self.assertIsNone(backoff.record_yield(clock.now()))
        self.assertIsNone(backoff.record_yield(clock.advance(60)))
        waits = []
        for _ in range(6):
            now = clock.advance(60)
            waits.append((backoff.record_yield(now) - now).total_seconds() / 60)
        self.assertEqual(waits, [10, 20, 40, 80, 120, 120])
        self.assertIsNotNone(backoff.active_until(clock.now()))
        self.assertIsNone(backoff.active_until(clock.advance(minutes=121)))

    def test_quiet_half_hour_resets(self):
        clock = env.fake_clock()
        backoff = adm.YieldBackoff()
        for _ in range(4):
            backoff.record_yield(clock.advance(60))
        clock.advance(minutes=31)
        # After a quiet half hour the count starts again: two yields, no wait.
        self.assertIsNone(backoff.record_yield(clock.now()))
        self.assertIsNone(backoff.record_yield(clock.advance(60)))
        now = clock.advance(60)
        self.assertEqual((backoff.record_yield(now) - now).total_seconds() / 60, 10)


class DebounceTests(unittest.TestCase):
    """Plan 6.3 eligibility and order."""

    def setUp(self):
        self.clock = env.fake_clock()
        self.deb = db.Debouncer()

    def test_quiet_timer_per_key(self):
        self.deb.observe("p", "a", "h1", self.clock.now())
        self.deb.observe("p", "b", "h1", self.clock.now())
        self.clock.advance(minutes=119)
        self.assertEqual(self.deb.why_not("p", "a", self.clock.now()), db.NOT_QUIET)
        self.deb.observe("p", "b", "h2", self.clock.now())   # b edited: only b restarts
        self.deb.observe("p", "a", "h1", self.clock.now())   # same hash: no restart
        self.clock.advance(minutes=1)
        self.assertIsNone(self.deb.why_not("p", "a", self.clock.now()))
        self.assertEqual(self.deb.why_not("p", "b", self.clock.now()), db.NOT_QUIET)
        self.clock.advance(minutes=120)
        self.assertIsNone(self.deb.why_not("p", "b", self.clock.now()))
        self.assertEqual(self.deb.why_not("p", "never", self.clock.now()), db.NOT_QUIET)

    def test_blocking_conditions(self):
        self.deb.observe("p", "a", "h", self.clock.now())
        self.clock.advance(minutes=200)
        now = self.clock.now()
        self.assertEqual(self.deb.why_not("p", "a", now, db.SourceState(parses=False)), db.UNPARSED)
        self.assertEqual(self.deb.why_not("p", "a", now, db.SourceState(unsaved=True)), db.UNSAVED)
        self.assertEqual(self.deb.why_not("p", "a", now, db.SourceState(committed=False)), db.UNCOMMITTED)
        self.assertEqual(self.deb.why_not("p", "a", now, repo_reason="rebase"), "rebase")
        lax = db.Debouncer(require_committed=False)
        lax.observe("p", "a", "h", self.clock.now() - timedelta(hours=3))
        self.assertIsNone(lax.why_not("p", "a", now, db.SourceState(committed=False)))
        self.deb.churning.add("p")
        self.assertEqual(self.deb.why_not("p", "a", now), db.CHURNING)

    def test_repo_busy_markers(self):
        root = env.temp_dir(self)
        self.assertIsNone(db.repo_busy(root))
        gdir = root / ".git"
        gdir.mkdir()
        self.assertIsNone(db.repo_busy(root))
        for name, reason in db.GIT_MARKERS:
            path = gdir / name
            path.mkdir() if "rebase" in name else path.write_text("", encoding="utf-8")
            with self.subTest(marker=name):
                self.assertEqual(db.repo_busy(root), reason)
            path.rmdir() if path.is_dir() else path.unlink()
        self.assertEqual(db.repo_busy(root, codegen_running=True), db.CODEGEN)

    def test_worktree_git_file(self):
        base = env.temp_dir(self)
        real = base / "main.git" / "worktrees" / "w"
        real.mkdir(parents=True)
        tree = base / "w"
        tree.mkdir()
        (tree / ".git").write_text(f"gitdir: {real}\n", encoding="utf-8")
        (real / "MERGE_HEAD").write_text("x", encoding="utf-8")
        self.assertEqual(db.repo_busy(tree), "merge")

    def test_candidate_order(self):
        cands = [
            db.Candidate("p", "de", "m1", db.MISSING, 10),
            db.Candidate("p", "de", "s1", db.STALE_VISIBLE, 10),
            db.Candidate("p", "fr", "m2", db.MISSING, 5),
            db.Candidate("q", "fr", "l1", db.LEGACY_UPGRADE, 1),
            db.Candidate("q", "de", "s2", db.STALE_VISIBLE, 3),
        ]
        groups = db.order_candidates(cands)
        self.assertEqual([[c.key for c in g] for g in groups], [["s2"], ["s1", "m1"], ["m2"], ["l1"]])


if __name__ == "__main__":
    unittest.main()
