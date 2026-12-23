"""``translate`` (the plan's ``run``, WS10 task 6) and the daemon run parts: estimate first, dry run opens nothing, writes only through C6.

The project is the WS09 synthetic bundle in a temp folder. The dry-run
test snapshots every file before and after and asserts no byte changed and
no file appeared; ``_hub_env`` makes any socket or subprocess fail. Real
runs use the scripted fake backend through the ladder and ``commit_value``.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from unittest import mock
from datetime import datetime, timezone
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402
from daemon import schema, worker  # noqa: E402
from hub.cli import run as run_cli  # noqa: E402
from hub.engines import settings as es  # noqa: E402
from hub.engines.fake import FakeBackend  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.memory import provenance as prov  # noqa: E402
from hub.memory._common import StringId  # noqa: E402
from hub.memory.protected import ProtectedStore  # noqa: E402
from hub.settings import register  # noqa: E402
from hub.translate import jobs, runner  # noqa: E402
from hub.translate.ladder import LadderEngine  # noqa: E402
from hub.translate.parking import ParkingLot  # noqa: E402

ENGLISH = {"a": "Open {0}", "b": "Save", "c": "Close the window", "d": "Delete {0} now"}
NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)


def tree(root: Path) -> dict[str, bytes]:
    """Every file under *root* with its bytes."""
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


class _ProjectCase(unittest.TestCase):
    """A temp project with de and fr, de holding one value."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """The project, a hub folder and a backup folder in a temp dir."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.project = wp.make_project(self.tmp, ENGLISH, {"de": {"b": "Speichern"}, "fr": None})
        self.hub = self.tmp / "hub"
        self.backups = self.tmp / "backups"

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def plan(self, **kw):
        """A run plan with a fixed model."""
        kw.setdefault("locales", ["de"])
        return runner.plan_run(self.project, settings=es.resolve({}), model_for=lambda _l: "fake-model:9b", **kw)

    def cli(self, *args, project: str | None = None):
        """Run ``run`` on the project (its folder unless *project* names it); returns (exit code, stdout, stderr)."""
        return wp.run_cli(run_cli, ["--settings-dir", str(self.hub), project or str(self.project.root),
                                    "--backup-root", str(self.backups), *args])


class PlanTests(_ProjectCase):
    """What a run picks."""

    def test_levels_and_locales(self):
        """Default levels: missing (and failed, outdated); the translated de value is left out."""
        plan = self.plan()
        self.assertEqual(sorted(i.key for i in plan.items), ["a", "c", "d"])
        self.assertEqual(plan.skipped, {"level:translated": 1})
        self.assertEqual(plan.estimate()["locales"]["de"]["strings"], 3)

    def test_keys_and_limit(self):
        """Key patterns narrow; the limit counts what it left out."""
        self.assertEqual([i.key for i in self.plan(keys=["a"]).items], ["a"])
        plan = self.plan(limit=1)
        self.assertEqual(len(plan.items), 1)
        self.assertEqual(plan.skipped["limit"], 2)

    def test_per_language_caps_each_language_on_its_own(self):
        """One limit would go to the first language; per_language gives each its own, and counts what it left out."""
        plan = self.plan(locales=["de", "fr"], per_language=2)
        self.assertEqual({lc: n["strings"] for lc, n in plan.estimate()["locales"].items()}, {"de": 2, "fr": 2})
        self.assertGreater(plan.skipped["limit"], 0)

    def test_the_command_line_takes_one_cap_or_the_other(self):
        """``--per-language`` reaches the plan, and cannot be combined with ``--limit``."""
        code, out, err = self.cli("--model", "m:1", "--per-language", "1", "--dry-run", "--json")
        self.assertEqual(code, 0, err)
        with self.assertRaises(SystemExit):
            self.cli("--per-language", "1", "--limit", "1", "--dry-run")

    def test_released_held_texts_stay_under_the_per_language_cap(self):
        """Held texts sent after all never take a language past --per-language; a language with room still does."""
        held = self.plan(locales=["de", "fr"]).items
        plan = self.plan(locales=["de"], per_language=1)
        # Every text of both languages is put on hold, as a park of another build of the model would.
        plan.held = [{"key": work.key, "locale": work.locale} for work in held]
        plan.held_work = [(work, "sha256:old") for work in held]
        released = runner.release_held(plan, "fake-model:9b", "fake-model:9b", "sha256:new")
        # German has its one planned text already; French had none and gets exactly one.
        self.assertEqual([work.locale for work in released], ["fr"])
        self.assertEqual(len(plan.held), len(held) - 1)
        # A second release (another model load) finds no room left either.
        self.assertEqual(runner.release_held(plan, "fake-model:9b", "fake-model:9b", "sha256:new"), [])

    def test_rule_locales_skipped(self):
        """English variants made by rules never reach a model."""
        plan = self.plan(locales=["de"], skip_locales=["de"])
        self.assertEqual(plan.items, [])

    def test_no_model_refuses(self):
        """D7 is configuration: with no model chosen the run refuses instead of guessing."""
        with self.assertRaises(runner.RunRefused):
            runner.plan_run(self.project, locales=["de"], settings=es.resolve({}), model_for=lambda _l: None)

    def test_requests_carry_settings(self):
        """Each request has num_ctx, the model's adapter and the configured modes."""
        req = self.plan().items[0].request
        self.assertEqual((req.options["num_ctx"], req.adapter, req.mode), (2048, "default", "tag"))
        self.assertEqual(req.kind_modes["brace"], "raw")
        self.assertEqual(req.validate.profile, "vscode_l10n")

    def test_glossary_terms_in_context(self):
        """Only glossary terms in the string, with this locale's translation (plan 4.2)."""
        glossary = [{"term": "window", "translations": {"de": "Fenster"}}, {"term": "audit", "translations": {"de": "Prüfung"}}]
        req = next(i for i in self.plan(glossary=glossary).items if i.key == "c").request
        self.assertEqual(req.context["glossary"], "window = Fenster")


class DryRunTests(_ProjectCase):
    """Estimate first; a dry run opens nothing."""

    def test_dry_run_prints_requests_and_changes_nothing(self):
        """Estimate and every request printed; no file changed or created anywhere."""
        before = tree(self.tmp)
        code, out, err = self.cli("--locale", "de", "--model", "fake-model:9b", "--dry-run")
        self.assertEqual(code, run_cli.EXIT_OK, err)
        self.assertIn("Run estimate: 3 strings in 1 languages.", out)
        self.assertIn("de: 3 strings with fake-model:9b", out)
        self.assertIn("Time per string is not measured yet", out)
        for key in ("a", "c", "d"):
            self.assertIn(f" {key} [de] model fake-model:9b", out)
        self.assertIn("Dry run: nothing was contacted and nothing was written.", out)
        self.assertEqual(tree(self.tmp), before)

    def test_dry_run_json(self):
        """--json gives the estimate and the request list as data."""
        code, out, _ = self.cli("--locale", "de", "--model", "m:1", "--dry-run", "--json")
        self.assertEqual(code, run_cli.EXIT_OK)
        data = json.loads(out)
        self.assertEqual(data["schema"], "run-dry.v1")
        self.assertEqual([r["key"] for r in data["requests"]], ["a", "c", "d"])
        self.assertEqual(data["requests"][0]["num_ctx"], 2048)
        # Without --summary the document has none of the summary fields (W1: output unchanged).
        self.assertNotIn("by_locale", data)
        self.assertNotIn("requests_total", data)

    def test_summary_counts_per_language_and_changes_nothing(self):
        """W1: --summary keeps run-dry.v1, adds by_locale and the totals; no file is changed."""
        before = tree(self.tmp)
        code, out, err = self.cli("--model", "m:1", "--dry-run", "--json", "--summary")
        self.assertEqual(code, run_cli.EXIT_OK, err)
        data = json.loads(out)
        self.assertEqual(data["schema"], "run-dry.v1")
        # de has three missing texts (b is translated); fr has all four missing.
        self.assertEqual(data["by_locale"], {"de": {"missing": 3, "changed": 0, "broken": 0, "model": "m:1"},
                                             "fr": {"missing": 4, "changed": 0, "broken": 0, "model": "m:1"}})
        self.assertEqual(data["requests_total"], 7)
        self.assertEqual(len(data["requests"]), 7)
        self.assertEqual((data["held"], data["held_total"]), ([], 0))
        self.assertEqual(tree(self.tmp), before)

    def test_summary_document_cuts_each_language_and_held(self):
        """W1: only the first SUMMARY_ROWS rows of each language and of held are kept; counts take every row."""
        cap = run_cli.SUMMARY_ROWS
        levels = ["missing", "outdated", "failed"]
        requests = [{"resource": "r", "key": f"k{i}", "locale": loc, "level": levels[i % 3], "model": "m:1"}
                    for loc in ("de", "fr") for i in range(cap + 10)]
        # A no_model language: its rows count, and its model stays null.
        requests += [{"resource": "r", "key": "x", "locale": "ja", "level": "missing", "model": None}]
        held = [{"resource": "r", "key": f"h{i}", "locale": "de"} for i in range(cap + 3)]
        document = {"schema": "run-dry.v1", "project": "p", "estimate": {}, "requests": requests,
                    "would_create": [], "held": held, "no_model": ["ja"]}
        data = run_cli.summary_document(document)
        self.assertEqual(data["requests_total"], 2 * (cap + 10) + 1)
        self.assertEqual(len(data["requests"]), 2 * cap + 1)
        # Each language keeps its own first rows, so a preview of any ticked language has texts.
        self.assertEqual([r["key"] for r in data["requests"] if r["locale"] == "fr"], [f"k{i}" for i in range(cap)])
        self.assertEqual(sum(data["by_locale"]["de"][k] for k in ("missing", "changed", "broken")), cap + 10)
        self.assertEqual(data["by_locale"]["de"]["changed"], len([i for i in range(cap + 10) if i % 3 == 1]))
        self.assertEqual(data["by_locale"]["ja"], {"missing": 1, "changed": 0, "broken": 0, "model": None})
        self.assertEqual((len(data["held"]), data["held_total"]), (cap, cap + 3))
        # The fields a summary does not touch pass through as they are.
        self.assertEqual((data["no_model"], data["would_create"]), (["ja"], []))
        # W10: --all-held keeps every held row (Problems lists them all); the request list stays cut.
        every = run_cli.summary_document(document, all_held=True)
        self.assertEqual((len(every["held"]), every["held_total"]), (cap + 3, cap + 3))
        self.assertEqual(len(every["requests"]), 2 * cap + 1)

    def test_summary_all_held_flag_is_accepted(self):
        """W10: the CLI takes --all-held with --summary and prints the same document (nothing held here)."""
        code, out, err = self.cli("--model", "m:1", "--dry-run", "--json", "--summary", "--all-held")
        self.assertEqual(code, run_cli.EXIT_OK, err)
        data = json.loads(out)
        self.assertEqual((data["held"], data["held_total"]), ([], 0))

    def test_model_from_settings(self):
        """engine.model in the C15 settings is used when --model is not given."""
        self.hub.mkdir()
        from hub.settings import store  # noqa: PLC0415
        result = store.apply_change({"scope": "shared", "path": "shared.engine.model", "value": "set-model:2b",
                                     "reason": "test"}, self.hub)
        self.assertEqual(result.status, store.APPLIED, result)
        code, out, err = self.cli("--locale", "de", "--dry-run")
        self.assertEqual(code, run_cli.EXIT_OK, err)
        self.assertIn("with set-model:2b", out)

    def test_no_model_is_a_usage_error(self):
        """No model anywhere: exit 2 with the reason, naming the command that exists."""
        code, _out, err = self.cli("--locale", "de", "--dry-run")
        self.assertEqual(code, run_cli.EXIT_USAGE)
        self.assertIn("no model chosen", err)
        # Fix: the message named "models select", which is not a command.
        self.assertIn("translate.py models choose", err)
        self.assertNotIn("models select", err)

    def test_no_model_json_dry_run_counts_and_names_the_locale(self):
        """Fix: the screens' count failed on a fresh setup; it now lists the strings with model null."""
        before = tree(self.tmp)
        code, out, err = self.cli("--locale", "de", "--dry-run", "--json")
        self.assertEqual(code, run_cli.EXIT_OK, err)
        data = json.loads(out)
        self.assertEqual(data["no_model"], ["de"])
        self.assertEqual(sorted(r["key"] for r in data["requests"]), ["a", "c", "d"])
        self.assertTrue(all(r["model"] is None and r["level"] for r in data["requests"]))
        # The estimate counts only strings that have a model.
        self.assertEqual(data["estimate"]["strings"], 0)
        self.assertEqual(tree(self.tmp), before)

    def test_count_unassigned_respects_the_limit(self):
        """Counted strings without a model use up the limit like planned ones."""
        plan = runner.plan_run(self.project, locales=["de"], settings=es.resolve({}), model_for=lambda _l: None,
                               count_unassigned=True, limit=2)
        self.assertEqual((len(plan.items), len(plan.unassigned), plan.skipped["limit"]), (0, 2, 1))
        self.assertEqual(plan.no_model_locales(), ["de"])

    def test_real_run_refused_without_go_ahead(self):
        """Without the owner's go-ahead the run stops before any client exists; nothing is written."""
        # Approved and named by its name, so the go-ahead is the only thing missing.
        name = wp.approve(self.hub, self.project)
        before = tree(self.tmp)
        code, out, err = self.cli("--locale", "de", "--model", "m:1", project=name)
        self.assertEqual(code, run_cli.EXIT_USAGE)
        self.assertIn("Run estimate", out)
        self.assertIn("Run refused", err)
        self.assertEqual(tree(self.tmp), before)

    def test_real_run_refused_for_the_missing_go_ahead_alone(self):
        """No agent variable to hide behind: the missing go-ahead refuses before a backend or client exists."""
        name = wp.approve(self.hub, self.project)
        before = tree(self.tmp)
        contacted = AssertionError("model backend contacted")
        with _hub_env.only_go_ahead_missing(), \
                mock.patch.object(run_cli, "build_backend", side_effect=contacted) as backend:
            code, _out, err = self.cli("--locale", "de", "--model", "m:1", project=name)
        backend.assert_not_called()
        self.assertEqual(code, run_cli.EXIT_USAGE)
        self.assertIn("SAROPA_TRANSLATE_OWNER_GO", err)
        self.assertEqual(tree(self.tmp), before)

    def test_real_run_refused_without_approval(self):
        """Fix: a real run wrote into any registered project; unapproved or named by folder, it stops first."""
        name = wp.approve(self.hub, self.project, approved=False)
        before = tree(self.tmp)
        for project, words in ((name, "not approved yet"), (str(self.project.root), "named by its folder")):
            # Fix: the refusal came only after the slow plan was built; the plan builder must never run now.
            with mock.patch.object(run_cli, "build_plan", side_effect=AssertionError("plan built")) as built:
                code, _out, err = self.cli("--locale", "de", "--model", "m:1", project=project)
            built.assert_not_called()
            self.assertEqual(code, run_cli.EXIT_USAGE)
            self.assertIn(words, err)
            # Refused before the go-ahead: no model client is ever asked for.
            self.assertNotIn("Run refused", err)
        self.assertEqual(tree(self.tmp), before)


class ExecuteTests(_ProjectCase):
    """Real runs on the fake backend: C6 writes, parks, transient stop."""

    def execute(self, script, **kw):
        """Plan and execute with a scripted fake."""
        plan = self.plan(**kw)
        engine = LadderEngine(FakeBackend(list(script)))
        return plan, runner.execute(plan, engine, run_id="run-test-1")

    def test_ok_values_written_through_commit_value(self):
        """Every ok value is in the locale file with engine provenance; machine values are not protected."""
        _plan, report = self.execute(["ok"])
        self.assertEqual(report.counts(), {runner.WRITTEN: 3})
        values = wp.locale_values(self.project, "de")
        self.assertEqual(values["a"], "Openë {0}")
        self.assertEqual(values["b"], "Speichern")
        records = prov.history(self.project.root, StringId(wp.ref("de").path, "a", "de"))
        self.assertEqual([(r["actor"], r["tier"], r["model"], r["model_digest"]) for r in records],
                         [("engine", "local_model", "fake-model:9b", "sha256:fake")])
        self.assertTrue(records[0]["prompt_version"])
        sid = StringId(wp.ref("de").path, "a", "de")
        self.assertIsNone(ProtectedStore.for_project(self.project.root).protection(sid))
        self.assertTrue(any(self.backups.rglob("bundle.l10n.de.json")))

    def test_failures_parked_not_written(self):
        """A string that never passes is parked for review and not written."""
        _plan, report = self.execute(["drop"], keys=["a"])
        self.assertEqual(report.counts(), {runner.PARKED: 1})
        self.assertNotIn("a", wp.locale_values(self.project, "de"))
        parks = ParkingLot.for_project(self.project.root).open_parks()
        self.assertEqual([(p["key"], p["reason"]) for p in parks], [("a", "findings")])

    def test_transient_stops_the_run(self):
        """Server down: the run stops, the rest is not sent, nothing is counted as an attempt."""
        _plan, report = self.execute(["timeout"])
        self.assertEqual(report.stopped, "timeout")
        self.assertEqual(report.counts(), {runner.NOT_SENT: 3})
        self.assertEqual(wp.locale_values(self.project, "de"), {"b": "Speichern"})

    def test_protected_value_refused_by_write_path(self):
        """The write path stays the last judge: a protected human value is not overwritten."""
        from hub.write.commit import commit_value, end_run  # noqa: PLC0415
        commit_value(self.project, wp.ref("de"), "a", "de", "{0} öffnen", wp.owner(), run_id="owner-1")
        end_run("owner-1")
        plan = self.plan(levels=["missing", "translated"], keys=["a"])
        report = runner.execute(plan, LadderEngine(FakeBackend(["ok"])), run_id="run-test-2")
        self.assertEqual(report.counts(), {runner.REFUSED: 1})
        self.assertEqual(wp.locale_values(self.project, "de")["a"], "{0} öffnen")


class DaemonPartsTests(_ProjectCase):
    """The WS11 run parts: an owner-queued job translates and commits through C6."""

    def setUp(self):
        """Register the project with the temp hub."""
        super().setUp()
        self.hub.mkdir()
        register.add(self.hub, self.project.root, self.project.name)
        es_store = __import__("hub.settings.store", fromlist=["apply_change"])
        es_store.apply_change({"scope": "shared", "path": "shared.engine.model", "value": "fake-model:9b",
                               "reason": "test"}, self.hub)

    def job(self, **owner_kw) -> dict:
        """A job the owner queued on the dashboard for de."""
        owner = schema.owner_record("dashboard", NOW, session_verified=True, **owner_kw)
        return schema.new_job(owner, self.project.name, ["de"], NOW)

    def test_items_translate_commit(self):
        """items, translate and commit work end to end on the fake backend."""
        backend = FakeBackend(["ok"])
        parts, runner_ = jobs.make_run_parts(self.hub, backend_factory=lambda job, s: backend,
                                             backup_root=self.backups)
        job = self.job()
        items = parts.items(job)
        self.assertEqual(sorted(i.key for i in items), ["a", "c", "d"])
        outcome = parts.translate(job, items[0])
        self.assertEqual(outcome.kind, worker.OUT_OK)
        refused = parts.commit(job, "de", {items[0].key: outcome.value})
        self.assertEqual(refused, {})
        self.assertEqual(wp.locale_values(self.project, "de")[items[0].key], outcome.value)
        runner_.end(job["job_id"])

    def test_parked_and_transient_outcomes(self):
        """A park is recorded and maps to park-and-continue; a timeout stays transient."""
        job = self.job()
        parts, _ = jobs.make_run_parts(self.hub, backend_factory=lambda j, s: FakeBackend(["drop"]),
                                       backup_root=self.backups)
        item = next(i for i in parts.items(job) if i.key == "a")
        outcome = parts.translate(job, item)
        self.assertEqual((outcome.kind, outcome.finding), (worker.OUT_STALLED, "parked:findings"))
        self.assertEqual(len(ParkingLot.for_project(self.project.root).open_parks()), 1)
        parts2, _ = jobs.make_run_parts(self.hub, backend_factory=lambda j, s: FakeBackend(["timeout"]),
                                        backup_root=self.backups)
        self.assertEqual(parts2.translate(job, item).kind, worker.OUT_TRANSIENT)

    def test_default_backend_refuses_in_agent_or_bad_owner(self):
        """The real factory checks the owner record first: a token-less dashboard job is refused."""
        from hub.engines.gate import NoGoAhead  # noqa: PLC0415
        bad = self.job()
        bad["owner"] = dict(bad["owner"], session_verified=False)
        with self.assertRaises(NoGoAhead):
            jobs.ollama_backend(bad, es.resolve({}))


class VarietySkipTests(unittest.TestCase):
    """WS27 task 9: base-covered region tags never reach a model; the bare tag's prompt names the base."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """pt, pt-BR (same as the base), pt-PT (made from it) and de; every file empty; base pt-BR explicit."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        raw = wp.make_project(self.tmp, ENGLISH, {"pt": {}, "pt-BR": {}, "pt-PT": {}, "de": {}})
        self.project = self.with_varieties(raw, {"pt": {"base": "pt-BR"}},
                                           language_names={"pt": "European Portuguese"})
        self.hub = self.tmp / "hub"
        self.backups = self.tmp / "backups"

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    @staticmethod
    def with_varieties(project, block, **extra):
        """*project* reloaded with ``varieties`` *block* (None removes it) and *extra* config keys."""
        from hub.write.commit import ProjectRef  # noqa: PLC0415
        path = Path(project.root) / ".saropa/translate" / "config.json"
        cfg = json.loads(path.read_text(encoding="utf-8"))
        cfg.pop("varieties", None)
        if block is not None:
            cfg["varieties"] = block
        cfg.update(extra)
        path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        return ProjectRef.load(project.root, project.name, project.backup_root)

    def plan(self, project=None):
        """A run plan over every locale with the run command's own skip list."""
        project = project or self.project
        return runner.plan_run(project, locales=project.config.locales, settings=es.resolve({}),
                               model_for=lambda _l: "fake-model:9b", skip_locales=run_cli._rule_locales(project))

    def test_base_covered_pairs_skipped(self):
        """pt-PT and pt-BR are skipped as base_covered; pt and de are planned; the missing count agrees."""
        plan = self.plan()
        self.assertEqual(sorted({i.locale for i in plan.items}), ["de", "pt"])
        self.assertEqual(plan.skipped["base_covered"], 2 * len(ENGLISH))
        counts = runner.count_missing(self.project, locales=self.project.config.locales,
                                      skip_locales=run_cli._rule_locales(self.project))
        self.assertEqual(sorted(counts), ["de", "pt"])

    def test_without_explicit_base_nothing_skipped(self):
        """No varieties block: every region tag is translated exactly as before."""
        project = self.with_varieties(self.project, None)
        self.assertEqual(sorted({i.locale for i in self.plan(project).items}), ["de", "pt", "pt-BR", "pt-PT"])

    def test_prompt_names_the_base(self):
        """The bare pt request asks for the base variety; a hand-written bare-tag name is ignored."""
        req = next(i for i in self.plan().items if i.locale == "pt").request
        self.assertEqual(req.context["language"], "Brazilian Portuguese")
        project = self.with_varieties(self.project, None)
        req = next(i for i in self.plan(project).items if i.locale == "pt").request
        self.assertEqual(req.context["language"], "European Portuguese")

    def test_doctor_names_skipped_tags(self):
        """doctor names each skipped tag with its base; nothing without an explicit base."""
        from hub.cli import doctor  # noqa: PLC0415
        lines = doctor._variety_lines(self.project.config)
        self.assertEqual(len(lines), 2)
        self.assertTrue(all("pt-BR" in line and "skip" in line for line in lines))
        self.assertEqual(doctor._variety_lines(self.with_varieties(self.project, None).config), [])

    def test_daemon_skips_base_covered(self):
        """A queued job over pt-PT and de lists only de; the plan never holds pt-PT."""
        self.hub.mkdir()
        register.add(self.hub, self.project.root, self.project.name)
        store = __import__("hub.settings.store", fromlist=["apply_change"])
        store.apply_change({"scope": "shared", "path": "shared.engine.model", "value": "fake-model:9b",
                            "reason": "test"}, self.hub)
        owner = schema.owner_record("dashboard", NOW, session_verified=True)
        job = schema.new_job(owner, self.project.name, ["pt-PT", "de"], NOW)
        parts, runner_ = jobs.make_run_parts(self.hub, backend_factory=lambda j, s: FakeBackend(["ok"]),
                                             backup_root=self.backups)
        items = parts.items(job)
        self.assertEqual({i.locale for i in items}, {"de"})
        outcome = parts.translate(job, items[0])
        self.assertEqual(outcome.kind, worker.OUT_OK)
        self.assertNotIn("pt-PT", {loc for loc, _k in runner_._jobs[job["job_id"]].plan})
        runner_.end(job["job_id"])


if __name__ == "__main__":
    unittest.main()
