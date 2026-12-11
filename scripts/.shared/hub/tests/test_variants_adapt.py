"""The model "adapt to variety" pass (WS27 task 10; Design 4, 5, 6).

A synthetic pt + pt-PT project (WS09's ``write_project`` builder) with
``varieties.pt`` set to base pt-BR and ``adapt: true``. The model is the
scripted ``FakeBackend``: no model, no socket, no network. The go-ahead is
an owner-job ``GoAhead`` checked against an empty environment (as the
engine tests build one); the process environment is never given the owner
variable. Regional text expected from the rules comes from
``fixtures/variants/variety_cases.json``.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

from unittest import mock  # noqa: E402

from daemon import schema  # noqa: E402
from hub.cli import variants as variants_cli  # noqa: E402
from hub.engines.fake import FakeBackend  # noqa: E402
from hub.engines.gate import GoAhead, NoGoAhead  # noqa: E402
from hub.memory._common import StringId, value_hash  # noqa: E402
from hub.memory.levels import LevelStore  # noqa: E402
from hub.memory.provenance import TIERS, history  # noqa: E402
from hub.prompts import adapt as adapt_prompt  # noqa: E402
from hub.validate import adapt as adapt_checks  # noqa: E402
from hub.variants import adapt, generate  # noqa: E402
from hub.l10n import configure as configure_l10n  # noqa: E402
from hub.write.commit import ProjectRef, commit_value, end_run, open_runs  # noqa: E402

_CASES = json.loads((_hub_env.fixture_dir("variants") / "variety_cases.json").read_text(encoding="utf-8"))["cases"]
PT = next(c for c in _CASES if (c["base"], c["target"]) == ("pt-BR", "pt-PT") and c.get("profile") is None)
ENGLISH = {"a": "Open the file of the user", "b": "Open"}
NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
MODEL = "fake-model:1b"
OPTIONS = {"num_ctx": 2048, "temperature": 0.1, "seed": 1}


def go_ahead() -> GoAhead:
    """A valid owner-job go-ahead checked against an empty environment (no process variable is set)."""
    job = {"job_id": "j-adapt", "owner": schema.owner_record("dashboard", NOW, session_verified=True),
           "scope": {"project": "p", "locales": ["pt-PT"], "levels": ["missing"], "keys": []}}
    return GoAhead.owner_job(job, environ={})


def configure(project: ProjectRef, *, adapt_on: bool = True, fallback: str | None = None) -> ProjectRef:
    """*project* reloaded with ``varieties.pt`` (explicit base pt-BR, adapt as given) and the resource fallback."""
    path = Path(project.root) / ".saropa/translate" / "config.json"
    cfg = json.loads(path.read_text(encoding="utf-8"))
    cfg["varieties"] = {"pt": {"base": "pt-BR", "adapt": adapt_on}}
    # Only when asked: absent means the adapter's default (full files).
    if fallback is not None:
        cfg["resources"][0]["variety_fallback"] = fallback
    path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return ProjectRef.load(project.root, project.name, project.backup_root)


class AdaptTests(unittest.TestCase):
    """run_adapt over candidates planned after the rule layer."""

    def setUp(self):
        """Bare pt holds a rule-bearing text and a one-word text; pt-PT is empty; adapt on."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        raw = wp.make_project(self.tmp, ENGLISH, {"pt": {"a": PT["text"], "b": "Abrir"}, "pt-PT": {}})
        self.project = configure(raw)
        self.n = 0

    def tearDown(self):
        """Close open runs and remove the temp folder."""
        for run_id in open_runs():
            end_run(run_id)
        self._tmp.cleanup()

    def rules(self, project=None, **kw):
        """Apply the rule layer once (no model); returns the plan."""
        project = project or self.project
        self.n += 1
        plan = generate.plan_varieties(project, **kw)
        generate.apply_varieties(project, plan, f"rules-{self.n}")
        self.assertTrue(end_run(f"rules-{self.n}").ok)
        return plan

    def adapt(self, answers, project=None, glossary=(), only=None):
        """Plan after the rules and run the adapt pass with a fake backend; returns (report, backend)."""
        project = project or self.project
        cands = generate.plan_varieties(project, glossary=glossary).adapt_candidates
        if only is not None:
            cands = [c for c in cands if c.key in only]
        backend = FakeBackend([lambda call: answers[call.unit_text]] if isinstance(answers, dict) else answers)
        self.n += 1
        report = adapt.run_adapt(project, cands, backend, go=go_ahead(), model=MODEL, run_id=f"adapt-{self.n}",
                                 options=OPTIONS)
        end_run(f"adapt-{self.n}")
        return report, backend

    def sid(self, key):
        """String id of *key* in pt-PT."""
        return StringId(wp.ref("pt-PT").path, key, "pt-PT")

    def newest(self, key):
        """Newest provenance record of *key* in pt-PT."""
        return history(self.project.root, self.sid(key))[-1]

    def test_tier_between_rule_and_llm_api(self):
        """Design 5: the new tier sits between rule and llm_api."""
        self.assertEqual(TIERS.index("adapted"), TIERS.index("rule") + 1)
        self.assertEqual(TIERS.index("llm_api"), TIERS.index("adapted") + 1)

    def test_refused_without_owner_go(self):
        """No go-ahead object, or one that does not hold: refused before any model call, nothing written."""
        self.rules()
        before = (Path(self.project.root) / wp.ref("pt-PT").path).read_bytes()
        cands = generate.plan_varieties(self.project).adapt_candidates
        self.assertTrue(cands)
        backend = FakeBackend(["ok"])
        with self.assertRaises(adapt.AdaptRefused):
            adapt.run_adapt(self.project, cands, backend, go=None, model=MODEL, run_id="x", options=OPTIONS)
        # An owner run without the owner's variable (the empty environment holds none).
        with self.assertRaises(NoGoAhead):
            GoAhead.owner_run(environ={})
        with self.assertRaises(NoGoAhead):
            adapt.run_adapt(self.project, cands, backend, go=GoAhead("owner_run", None, {}), model=MODEL,
                            run_id="x", options=OPTIONS)
        # An agent session is refused even with the owner's variable in that mapping.
        with self.assertRaises(NoGoAhead):
            adapt.run_adapt(self.project, cands, backend,
                            go=GoAhead("owner_run", None, {"CLAUDECODE": "1"}), model=MODEL, run_id="x",
                            options=OPTIONS)
        self.assertEqual(backend.calls, [])
        self.assertEqual((Path(self.project.root) / wp.ref("pt-PT").path).read_bytes(), before)

    def test_adapt_off_plans_and_sends_nothing(self):
        """adapt false: no candidates; candidates made while it was on are refused once it is off."""
        project = configure(self.project, adapt_on=False)
        self.rules(project)
        self.assertEqual(generate.plan_varieties(project).adapt_candidates, [])
        cands = generate.plan_varieties(configure(project)).adapt_candidates
        project = configure(project, adapt_on=False)
        backend = FakeBackend(["ok"])
        report = adapt.run_adapt(project, cands, backend, go=go_ahead(), model=MODEL, run_id="off", options=OPTIONS)
        end_run("off")
        self.assertEqual(backend.calls, [])
        self.assertEqual({r[3] for r in report.refused}, {adapt.REASON_ADAPT_OFF})

    def test_written_with_tier_adapted_then_skipped(self):
        """An accepted answer is written as tier adapted with its base stamp; the next plan asks nothing."""
        self.rules()
        answer_a = PT["expected"] + " agora"
        report, backend = self.adapt({PT["expected"]: answer_a, "Abrir": "Abra"})
        self.assertEqual((report.written, report.refused), (2, []))
        self.assertEqual(wp.locale_values(self.project, "pt-PT"), {"a": answer_a, "b": "Abra"})
        rec = self.newest("a")
        self.assertEqual((rec["tier"], rec["engine"], rec["model"], rec["prompt_version"]),
                         ("adapted", adapt.ENGINE_NAME, MODEL, adapt_prompt.ADAPT_PROMPT_VERSION))
        self.assertEqual(rec["base_hash"], value_hash(PT["text"]))
        # The prompt named both varieties and carried the base text and the draft.
        prompt = backend.calls[0].messages[1]["content"]
        for part in ("Brazilian Portuguese", "European Portuguese", PT["text"], PT["expected"]):
            self.assertIn(part, prompt)
        again = generate.plan_varieties(self.project)
        self.assertEqual((again.adapt_candidates, again.items), ([], []))
        # A rules-only run keeps the adapted values.
        self.rules()
        self.assertEqual(wp.locale_values(self.project, "pt-PT")["b"], "Abra")

    def test_retranslation_floor(self):
        """An answer that keeps too few of the base's words is refused; the rule value stays."""
        self.rules()
        report, _ = self.adapt({PT["expected"]: "Inicie agora uma nova sessao completa"}, only={"a"})
        self.assertEqual(report.written, 0)
        self.assertIn(adapt_checks.RETRANSLATION, report.refused[0][3])
        self.assertEqual(wp.locale_values(self.project, "pt-PT")["a"], PT["expected"])
        self.assertLess(adapt_checks.word_overlap(PT["text"], "Inicie agora uma nova sessao completa"),
                        adapt_checks.OVERLAP_FLOOR)

    def test_glossary_term_required(self):
        """A variety glossary term for an English term of the text must be in the answer."""
        glossary = [{"term": "file", "translations": {"pt": "arquivo", "pt-PT": "ficheiro"}}]
        self.rules(glossary=glossary)
        cands = [c for c in generate.plan_varieties(self.project, glossary=glossary).adapt_candidates if c.key == "a"]
        self.assertEqual(cands[0].required_terms, ("ficheiro",))
        self.assertIn("ficheiro", adapt_prompt.messages(
            english="x", base_text="y", draft="z", base_name="B", target_name="T",
            required_terms=cands[0].required_terms)[1]["content"])
        report, _ = self.adapt({PT["expected"]: "Abra o documento do utilizador"}, glossary=glossary, only={"a"})
        self.assertIn(adapt_checks.GLOSSARY, report.refused[0][3])
        self.assertEqual(wp.locale_values(self.project, "pt-PT")["a"], PT["expected"])

    def test_rules_dropped_refused(self):
        """An answer equal to the base while the rules changed the text is refused (no ping-pong with rules)."""
        self.rules()
        report, _ = self.adapt({PT["expected"]: PT["text"]}, only={"a"})
        self.assertIn(adapt_checks.RULES_DROPPED, report.refused[0][3])
        self.assertEqual(wp.locale_values(self.project, "pt-PT")["a"], PT["expected"])

    def test_equal_to_base_prunes_stored_value(self):
        """Only differences: an answer equal to the base removes the stored machine copy (variety_prune)."""
        self.rules()
        project = configure(self.project, fallback="base")
        report, _ = self.adapt({"Abrir": "Abrir"}, project=project, only={"b"})
        self.assertEqual((report.removed, report.refused), (1, []))
        self.assertNotIn("b", wp.locale_values(project, "pt-PT"))
        self.assertEqual(LevelStore.for_project(project.root).history(self.sid("b"))[-1]["action"], "variety_prune")
        rec = self.newest("b")
        self.assertEqual((rec["tier"], rec["removed"]), ("adapted", True))
        # The model already answered for this base: not asked again, and the rules plan no copy.
        again = generate.plan_varieties(project)
        self.assertEqual([c.key for c in again.adapt_candidates], ["a"])
        self.assertNotIn("b", [i.key for i in again.items])

    def test_equal_to_stored_revalidated(self):
        """An answer equal to the stored text writes no bytes and records tier adapted (revalidated)."""
        self.rules()
        path = Path(self.project.root) / wp.ref("pt-PT").path
        before = path.read_bytes()
        report, _ = self.adapt({PT["expected"]: PT["expected"]}, only={"a"})
        self.assertEqual((report.revalidated, report.refused), (1, []))
        self.assertEqual(path.read_bytes(), before)
        rec = self.newest("a")
        self.assertEqual((rec["tier"], rec.get("revalidated")), ("adapted", True))

    def test_human_value_never_adapted(self):
        """An owner value is never a candidate; one written after the plan is refused by the write path."""
        self.rules()
        cands = generate.plan_varieties(self.project).adapt_candidates
        commit_value(self.project, wp.ref("pt-PT"), "b", "pt-PT", "Abrir isto", wp.owner(), run_id="own")
        end_run("own")
        self.assertNotIn("b", [c.key for c in generate.plan_varieties(self.project).adapt_candidates])
        backend = FakeBackend([lambda call: "Abra"])
        report = adapt.run_adapt(self.project, [c for c in cands if c.key == "b"], backend, go=go_ahead(),
                                 model=MODEL, run_id="h", options=OPTIONS)
        end_run("h")
        self.assertEqual(report.written, 0)
        self.assertEqual(wp.locale_values(self.project, "pt-PT")["b"], "Abrir isto")

    def test_transient_stops_the_pass(self):
        """A model that cannot answer now: nothing written, the rest not sent."""
        self.rules()
        report, backend = self.adapt(["timeout"])
        self.assertEqual((report.stopped, report.written, report.sent, len(backend.calls)), ("timeout", 0, 0, 1))

    def test_unreadable_answer_refused(self):
        """A plain-text answer (not the asked JSON) is refused, never guessed at."""
        self.rules()
        report, _ = self.adapt(["bad_json"], only={"a"})
        self.assertEqual(report.refused[0][3], adapt.REASON_FORMAT)

    def test_stale_adapted_value_is_candidate(self):
        """The base moved under an adapted value: the rules outdate it, the adapt pass is asked again."""
        self.rules()
        self.adapt({PT["expected"]: PT["expected"] + " agora", "Abrir": "Abra"})
        commit_value(self.project, wp.ref("pt"), "b", "pt", "Abrir agora", wp.engine(), run_id="base")
        end_run("base")
        plan = self.rules()
        self.assertEqual([(i.key, i.action) for i in plan.items], [("b", "outdate_base")])
        self.assertEqual(wp.locale_values(self.project, "pt-PT")["b"], "Abra")
        cands = generate.plan_varieties(self.project).adapt_candidates
        self.assertEqual([(c.key, c.base_text, c.previous) for c in cands], [("b", "Abrir agora", "Abra")])


class CliTests(unittest.TestCase):
    """``variants`` flags of task 11 and the ``--adapt`` gate; the model is always the fake."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure_l10n(locale="en")

    def setUp(self):
        """An approved pt + pt-PT project with adapt on."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        raw = wp.make_project(self.tmp, ENGLISH, {"pt": {"a": PT["text"], "b": "Abrir"}, "pt-PT": {}})
        self.project = configure(raw)
        self.hub = self.tmp / "hub"
        self.name = wp.approve(self.hub, self.project)
        self.region = Path(self.project.root) / wp.ref("pt-PT").path

    def tearDown(self):
        """Close open runs and remove the temp folder."""
        for run_id in open_runs():
            end_run(run_id)
        self._tmp.cleanup()

    def cli(self, *args):
        """Run ``variants`` on the project by name; returns (exit code, stdout + stderr)."""
        code, out, err = wp.run_cli(variants_cli, ["--settings-dir", str(self.hub), self.name, *args,
                                                   "--backup-root", str(self.tmp / "bk")])
        return code, out + err

    def test_flag_rules(self):
        """Each refused combination exits 2 and writes nothing."""
        before = self.region.read_bytes()
        # --json alone is no longer refused: since plan 9.8 a real run with --json writes on an approved project
        # and prints variants-run.v1 naming its Undo run (covered in test_cli_json_flags.VariantsTests).
        for args in (("--adopt-unknown",), ("--remake-adapted",), ("--adapt", "--remake-adapted", "--language", "pt"),
                     ("--language", "xx"), ("--language", "en")):
            code, out = self.cli(*args)
            self.assertEqual(code, variants_cli.EXIT_USAGE, (args, out))
        self.assertEqual(self.region.read_bytes(), before)

    def test_adapt_refused_without_go_ahead(self):
        """--adapt with no owner go-ahead in the environment: exit 2 before the rules write anything."""
        before = self.region.read_bytes()
        backend = mock.Mock(side_effect=AssertionError("no backend without a go-ahead"))
        with mock.patch.object(variants_cli, "_model_for", return_value=MODEL), \
                mock.patch.object(variants_cli, "_adapt_backend", backend):
            code, out = self.cli("--adapt")
        self.assertEqual(code, variants_cli.EXIT_USAGE, out)
        self.assertIn("Run refused", out)
        self.assertEqual(self.region.read_bytes(), before)
        backend.assert_not_called()

    def test_adapt_refused_when_off_or_no_model(self):
        """adapt off in the settings, or no model chosen: exit 2 with the fix, nothing written."""
        before = self.region.read_bytes()
        with mock.patch.object(variants_cli, "_model_for", return_value=None):
            code, out = self.cli("--adapt")
        self.assertEqual(code, variants_cli.EXIT_USAGE, out)
        self.assertIn("models choose", out)
        configure(self.project, adapt_on=False)
        code, out = self.cli("--adapt")
        self.assertEqual(code, variants_cli.EXIT_USAGE, out)
        self.assertIn("set-variety-adapt", out)
        self.assertEqual(self.region.read_bytes(), before)

    def test_adapt_dry_run_counts_only(self):
        """--adapt --dry-run counts the texts and contacts nothing."""
        backend = mock.Mock(side_effect=AssertionError("a preview never builds a backend"))
        with mock.patch.object(variants_cli, "_adapt_backend", backend):
            code, out = self.cli("--adapt", "--dry-run")
        self.assertEqual(code, variants_cli.EXIT_OK, out)
        self.assertIn("2 texts would be sent", out)
        backend.assert_not_called()

    def test_adapt_run_with_fake_model(self):
        """Rules first, then the fake model's answers written as tier adapted."""
        answers = {PT["expected"]: PT["expected"] + " agora", "Abrir": "Abra"}
        fake = FakeBackend([lambda call: answers[call.unit_text]])
        with mock.patch.object(variants_cli, "_go_ahead", side_effect=go_ahead), \
                mock.patch.object(variants_cli, "_model_for", return_value=MODEL), \
                mock.patch.object(variants_cli, "_adapt_backend", return_value=fake):
            code, out = self.cli("--adapt")
        self.assertEqual(code, variants_cli.EXIT_OK, out)
        self.assertIn("Model adapt pass: 2 texts sent, 2 written", out)
        self.assertEqual(wp.locale_values(self.project, "pt-PT"), {"a": answers[PT["expected"]], "b": "Abra"})
        rec = history(self.project.root, StringId(wp.ref("pt-PT").path, "b", "pt-PT"))[-1]
        self.assertEqual(rec["tier"], "adapted")

    def test_remake_adapted_needs_no_model(self):
        """--remake-adapted --language pt: the rules replace the adapted texts; no model, no go-ahead."""
        # "a" keeps its rule text (rechecked), "b" gets a model edit.
        fake = FakeBackend([lambda call: "Abra" if call.unit_text == "Abrir" else call.unit_text])
        with mock.patch.object(variants_cli, "_go_ahead", side_effect=go_ahead), \
                mock.patch.object(variants_cli, "_model_for", return_value=MODEL), \
                mock.patch.object(variants_cli, "_adapt_backend", return_value=fake):
            self.assertEqual(self.cli("--adapt", "--locale", "pt-PT")[0], variants_cli.EXIT_OK)
        self.assertEqual(wp.locale_values(self.project, "pt-PT")["b"], "Abra")
        code, out = self.cli("--language", "pt")
        self.assertEqual(wp.locale_values(self.project, "pt-PT")["b"], "Abra")
        code, out = self.cli("--remake-adapted", "--language", "pt")
        self.assertEqual(code, variants_cli.EXIT_OK, out)
        self.assertEqual(wp.locale_values(self.project, "pt-PT")["b"], "Abrir")

    def test_dry_run_document_varieties_block(self):
        """variants-dry.v1 gains the varieties block: per tag, per resource and per language."""
        code, out, _ = wp.run_cli(variants_cli, ["--settings-dir", str(self.hub), self.name, "--dry-run", "--json"])
        self.assertEqual(code, variants_cli.EXIT_OK)
        block = json.loads(out)["varieties"]
        row = block["locales"][0]
        self.assertEqual((row["locale"], row["base"], row["adapt"]), ("pt-PT", "pt-BR", True))
        self.assertEqual(row["waiting_for_base"], {})
        self.assertEqual((row["writes"], row["copies"], row["adapt_candidates"]), (1, 1, 2))
        self.assertEqual(block["resources"], [{"resource": self.project.config.resources[0].name,
                                               "locale": "pt-PT", "fallback": "full"}])
        lang = block["languages"]["pt"]
        self.assertEqual((lang["base"], lang["written_in"]["value"], lang["written_in"]["result"]),
                         ("pt-BR", "pt-BR", "match"))
        # A key without a base value is counted under its cause.
        path = Path(self.project.root) / wp.ref("pt").path
        path.write_bytes(wp.dump({"a": PT["text"]}))
        _, out, _ = wp.run_cli(variants_cli, ["--settings-dir", str(self.hub), self.name, "--dry-run", "--json"])
        self.assertEqual(json.loads(out)["varieties"]["locales"][0]["waiting_for_base"], {"base_not_translated": 1})


if __name__ == "__main__":
    unittest.main()
