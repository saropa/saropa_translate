"""A run tries a refused text again in another way before it is left for the AI export (fake backends, temp projects).

Owner decision (2027-01-02): the export must hold only what the tool cannot do itself. Pinned here: the first try
(same model, another request), the second (another installed model), each made once, and the one count (the plan,
the count of missing texts and the project check's split) before and after.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

from hub.cli import health as health_cli  # noqa: E402
from hub.cli import run as run_cli  # noqa: E402
from hub.engines import settings as es  # noqa: E402
from hub.engines.fake import FakeBackend  # noqa: E402
from hub.engines.ollama import LoadRefused  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.models import model_settings  # noqa: E402
from hub.translate import jobs as jobs_mod  # noqa: E402
from hub.translate import nearby, preview, runner, second_tries  # noqa: E402
from hub.translate.parking import HOLD_REPEAT, ParkingLot, newest_parks, tries_of  # noqa: E402

MAIN, OTHER = "m:1", "n:2"
ENGLISH = {"page.print": "Print the page", "page.save": "Save the page", "other": "Close the window"}
GERMAN = {"page.save": "Seite sichern", "other": "Fenster schliessen"}
# Repeated words: the refusal a run holds back (parking.HOLD_REPEAT).
LOOP, GOOD = "Drucke die Seite Seite", "Drucke die Seite"
KEY = (wp.ref("de").path, "page.print", "de")


class Models(FakeBackend):
    """A backend with a load step whose models answer from *answers*: {(model, is a second try): text}."""

    def __init__(self, answers: dict, installed=(MAIN, OTHER), refuse=()) -> None:
        """*installed* models have a digest; loading one in *refuse* fails."""
        super().__init__([self._answer])
        self.answers, self.installed, self.refuse = answers, set(installed), set(refuse)
        self.prepared: list[str] = []
        self.digests: dict[str, str] = {}

    def _answer(self, call) -> str:
        """The scripted answer; a second try is known by its seed."""
        return self.answers.get((call.model, call.options["seed"] != es.DEFAULTS["seed"]), LOOP)

    def model_digest(self, model: str) -> str | None:
        """A digest for an installed model only."""
        return self.digests.get(model, f"sha256:{model}") if model in self.installed else None

    def prepare(self, model: str, num_ctx: int, keep_alive: str) -> int:
        """Record the load."""
        if model in self.refuse:
            raise LoadRefused(f"{model} did not fit", model=model)
        self.prepared.append(model)
        return num_ctx

    def asked(self, model: str) -> list[bool]:
        """One entry per call to *model*: True for a second try."""
        return [c.options["seed"] != es.DEFAULTS["seed"] for c in self.calls if c.model == model]


class SecondTryTests(unittest.TestCase):
    """German lacks one text; the main model is chosen for every language and another one for German."""

    def setUp(self):
        """A temp project and tool folder; both models named by the settings."""
        configure(locale="en")
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.hub = self.tmp / "hub"
        self.project = wp.make_project(self.tmp, ENGLISH, {"de": GERMAN})
        self.name = wp.approve(self.hub, self.project)
        (self.hub / "models").mkdir(parents=True, exist_ok=True)
        model_settings.save_selection(self.hub / "models", "main", MAIN, None, "2027-01-01", "local")
        self.settings = es.resolve({"step_down": {MAIN: [OTHER]}})
        # The cause lines a screen reads are sent only to a screen (contract C-A).
        screen = mock.patch.dict("os.environ", {"SAROPA_PROGRESS": "json"})
        screen.start()
        self.addCleanup(screen.stop)
        loaded = mock.patch.object(es, "load", return_value=self.settings)
        loaded.start()
        self.addCleanup(loaded.stop)

    def plan(self, **kwargs) -> runner.RunPlan:
        """The plan ``run`` makes, with nearby texts on."""
        plan = runner.plan_run(self.project, locales=["de"], settings=self.settings, model_for=lambda _l: MAIN,
                               nearby=True, **kwargs)
        plan.other_models = lambda loc, model: es.other_models(self.settings, loc, self.hub / "models", model)
        return plan

    def run_it(self, backend, run_id: str = "run-1", plan=None, **kwargs) -> tuple[int, str]:
        """One run over the plan; (exit code, everything it printed)."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = run_cli.run_models(plan or self.plan(), self.settings, backend, run_id, **kwargs)
        return code, out.getvalue()

    def cause(self, want: str, out: str) -> None:
        """A cause line holds *want* (compared without spaces)."""
        self.assertIn(want, out.replace(" ", ""))

    def german(self) -> str | None:
        """The text on disk."""
        return wp.locale_values(self.project, "de").get(KEY[1])

    def park(self) -> dict:
        """The newest record of the refused text."""
        return newest_parks(self.project.root)[KEY]

    def counts(self) -> dict:
        """The project check's split of German, checked against the run's own summary and the missing count."""
        def read(module, *args) -> dict:
            code, out, err = wp.run_cli(module, ["--settings-dir", str(self.hub), str(self.project.root), *args])
            self.assertTrue(out, f"exit {code}: {err}")
            return json.loads(out)
        row = next(r for r in read(health_cli, "--json")["languages"] if r["locale"] == "de")
        summary = read(run_cli, "--dry-run", "--summary", "--json")["by_locale"].get("de", {"missing": 0, "broken": 0})
        self.assertEqual(row["next"]["translate"], summary["missing"] + summary["broken"])
        self.assertEqual(row["left"], sum(row["next"].values()))
        missing = runner.count_missing(self.project, locales=["de"], model_for=lambda _l: MAIN)
        self.assertEqual(missing.get("de", 0), row["next"]["translate"])
        return row["next"]

    def hold(self) -> None:
        """A park of an older run, without the tries field."""
        lot = ParkingLot.for_project(self.project.root)
        from hub.prompts import PROMPT_VERSION  # noqa: PLC0415
        from hub.memory._common import StringId  # noqa: PLC0415
        lot.park(StringId(*KEY), ENGLISH[KEY[1]], "findings", [], attempts=2, model=MAIN,
                 model_digest=f"sha256:{MAIN}", prompt_version=PROMPT_VERSION, run_id="old", answer=LOOP,
                 hold=HOLD_REPEAT)

    def test_closes_on_the_first_try(self):
        """Refused in the main pass, closed by the same model with another request, all in one run and one load."""
        backend = Models({(MAIN, True): GOOD})
        code, out = self.run_it(backend)
        self.assertEqual((code, self.german()), (run_cli.EXIT_OK, GOOD), out)
        self.assertEqual(backend.prepared, [MAIN])
        # One outcome per text: the tally says written, not held back.
        self.cause('"code":"run_tally","locale":"de","written":1,"held":0,"failed":0', out)
        self.cause('"code":"second_tries","closed":1,"tried":1', out)
        self.assertEqual(self.counts(), {"translate": 0, "rules": 0, "by_hand": 0})

    def test_the_first_try_is_a_different_request(self):
        """Another seed, a higher temperature, the named defect and more nearby texts."""
        backend = Models({(MAIN, True): GOOD})
        self.run_it(backend)
        first, last = backend.calls[0], backend.calls[-1]
        self.assertNotEqual(first.options["seed"], last.options["seed"])
        self.assertGreater(last.options["temperature"], first.options["temperature"])
        said = [" ".join(m["content"] for m in call.messages) for call in (first, last)]
        # "other" is on another screen, so only the wider request shows it.
        self.assertNotIn("Fenster schliessen", said[0])
        self.assertIn("Fenster schliessen", said[1])
        from hub.prompts.builder import LOOP_LINE  # noqa: PLC0415
        self.assertNotIn(LOOP_LINE, said[0])
        self.assertIn(LOOP_LINE, said[1])

    def test_closes_on_the_second_model(self):
        """The same model fails twice; the installed other model closes it, each model loaded once."""
        backend = Models({(OTHER, True): GOOD})
        code, out = self.run_it(backend)
        self.assertEqual((code, self.german()), (run_cli.EXIT_OK, GOOD), out)
        self.assertEqual(backend.prepared, [MAIN, OTHER])
        self.cause('"code":"run_tally","locale":"de","written":1,"held":0,"failed":0', out)
        self.assertEqual(backend.asked(OTHER), [True])

    def test_fails_both_and_is_left_by_hand_once(self):
        """Both tries fail: recorded with the text, counted by hand, and a second run sends nothing."""
        self.assertEqual(self.counts(), {"translate": 1, "rules": 0, "by_hand": 0})
        code, out = self.run_it(Models({}))
        self.assertEqual(code, run_cli.EXIT_OK, out)
        self.assertIsNone(self.german())
        park = self.park()
        self.assertEqual([(one["id"], one["model"], one["model_digest"]) for one in park["tries"]],
                         [("context", MAIN, f"sha256:{MAIN}"), ("other_model", OTHER, f"sha256:{OTHER}")])
        # The first refusal stays the text's park: its answer and hold are what Problems offers.
        self.assertEqual((park["model"], park["hold"], park["answer"]), (MAIN, HOLD_REPEAT, LOOP))
        self.assertEqual(self.counts(), {"translate": 0, "rules": 0, "by_hand": 1})
        again = Models({(MAIN, False): GOOD, (MAIN, True): GOOD, (OTHER, True): GOOD})
        self.run_it(again, "run-2")
        self.assertEqual((again.calls, again.prepared), ([], []))

    def test_a_refusal_without_a_hold_code_ends_by_hand_too(self):
        """An English copy is asked again on every run today; once its tries failed it is held like any other."""
        english = ENGLISH[KEY[1]]
        answers = {(m, t): english for m in (MAIN, OTHER) for t in (True, False)}
        self.run_it(Models(answers))
        self.assertIsNone(self.park()["hold"])
        plan = self.plan()
        self.assertEqual((plan.items, [h["why"] for h in plan.held]), ([], [runner.TRIES_USED]))
        self.assertEqual(self.counts()["by_hand"], 1)
        backend = Models({})
        _code, out = self.run_it(backend, "run-2")
        self.assertEqual(backend.calls, [])
        self.cause('"code":"second_tries_held","count":1', out)

    def test_an_older_record_is_not_tried_yet(self):
        """A park from before the field counts for Translate and gets only the second try, not the old request."""
        self.hold()
        self.assertEqual(self.counts(), {"translate": 1, "rules": 0, "by_hand": 0})
        self.assertEqual([i.second_try.id for i in self.plan().items], [second_tries.CONTEXT])
        backend = Models({(MAIN, True): GOOD})
        _code, out = self.run_it(backend)
        self.assertEqual((self.german(), backend.asked(MAIN)), (GOOD, [True]), out)
        self.assertEqual(self.counts()["translate"], 0)

    def test_changed_english_allows_the_tries_again(self):
        """New English: the normal request goes first and the record of the old tries no longer counts."""
        self.run_it(Models({}))
        source = Path(self.project.root) / wp.SOURCE
        source.write_bytes(wp.dump({**ENGLISH, KEY[1]: "Print this page"}))
        plan = self.plan()
        self.assertEqual([(i.key, i.second_try) for i in plan.items], [(KEY[1], None)])
        self.assertEqual(self.counts(), {"translate": 1, "rules": 0, "by_hand": 0})
        backend = Models({(MAIN, True): GOOD})
        self.run_it(backend, "run-2")
        self.assertEqual(self.german(), GOOD)
        self.assertFalse(backend.asked(MAIN)[0])

    def test_no_other_model_is_skipped(self):
        """Not installed: nothing is loaded for it and the try stays open for when it is."""
        backend = Models({}, installed=(MAIN,))
        code, _out = self.run_it(backend)
        self.assertEqual((code, backend.prepared), (run_cli.EXIT_OK, [MAIN]))
        self.assertEqual([one["id"] for one in tries_of(self.park())], ["context"])
        # Planning cannot know what is installed, so the text counts by hand; the run still finds the new model.
        self.assertEqual(self.counts()["by_hand"], 1)
        later = Models({(OTHER, True): GOOD})
        plan = self.plan()
        self.run_it(later, "run-2", plan)
        self.assertEqual((self.german(), later.prepared, plan.held), (GOOD, [OTHER], []))

    def test_an_other_model_that_does_not_load_fails_nothing(self):
        """The run's own work is done: it ends well and keeps the try."""
        code, out = self.run_it(Models({}, refuse=(OTHER,)))
        self.assertEqual(code, run_cli.EXIT_OK, out)
        self.assertEqual([one["id"] for one in tries_of(self.park())], ["context"])

    def test_updated_model_gets_the_normal_request(self):
        """Another build under the same tag has not seen the text: it is asked normally first."""
        self.hold()
        backend = Models({(MAIN, False): GOOD})
        backend.digests[MAIN] = "sha256:new"
        self.run_it(backend)
        self.assertEqual((self.german(), backend.asked(MAIN)), (GOOD, [False]))

    def test_limit_counts_the_tries(self):
        """A planned try takes a place under --limit, and a held text joins for the other model only if one is free."""
        self.hold()
        self.assertEqual(len(self.plan(limit=1).items), 1)
        self.assertEqual(len(self.plan(limit=0).items), 0)
        self.run_it(Models({}, installed=(MAIN,)))
        plan = self.plan(limit=0)
        backend = Models({(OTHER, True): GOOD})
        self.run_it(backend, "run-2", plan)
        self.assertEqual((backend.calls, self.german()), ([], None))

    def test_pause_before_the_tries(self):
        """A pause after the main pass sends no try and records none, so the resumed run makes them."""
        backend = Models({(MAIN, True): GOOD})
        asked = iter([False])
        code, out = self.run_it(backend, should_pause=lambda: next(asked, True))
        self.assertEqual((code, self.german()), (run_cli.EXIT_STOPPED, None), out)
        self.assertEqual(tries_of(self.park()), [])
        self.cause('"code":"run_paused","written":0,"left":1', out)
        self.assertNotIn(True, backend.asked(MAIN))

    def test_preview_records_nothing(self):
        """A preview makes the planned try, shows its answer and leaves the project as it was."""
        self.hold()
        before = {p: p.read_bytes() for p in Path(self.project.root).rglob("*") if p.is_file()}
        kept: list[dict] = []
        self.run_it(Models({}), keep=kept)
        self.assertEqual(len(kept), 1)
        self.assertEqual({p: p.read_bytes() for p in Path(self.project.root).rglob("*") if p.is_file()}, before)
        document = preview.document(self.name, "preview-x", kept, None)
        self.assertEqual(document["counts"]["ok"], 0)

    def test_blocked_and_kept_texts_get_no_try(self):
        """The owner's choices stay: a text a run skips is never planned as a try."""
        self.hold()
        with mock.patch.object(runner, "skip_reason", return_value="blocked"):
            plan = self.plan()
        self.assertEqual((plan.items, plan.held), ([], []))

    def test_a_job_makes_the_first_try(self):
        """A queued job sends the same different request as a run, and records it."""
        self.hold()
        backend = Models({})
        parts = jobs_mod.JobRunner(self.hub, backend_factory=lambda *_a, **_k: backend, backup_root=self.tmp / "b")
        job = {"job_id": "j1", "owner": "owner", "scope": {"project": self.name, "locales": ["de"],
                                                           "levels": ["missing"]}}
        item = mock.Mock(locale="de", key=KEY[1])
        parts.translate(job, item)
        self.assertEqual(set(backend.asked(MAIN)), {True})
        self.assertEqual([one["id"] for one in tries_of(self.park())], ["context"])


class RuleTests(unittest.TestCase):
    """The small rules, without a project."""

    def test_other_models_come_from_the_settings_only(self):
        """Step-down first, then the language's choice and the global one; never the main model itself."""
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.assertEqual(es.other_models(es.resolve({}), "de", folder, MAIN), [])
            model_settings.save_selection(folder, "g", "g:1", None, "2027-01-01", "local")
            settings = es.resolve({"step_down": {MAIN: [OTHER]}})
            self.assertEqual(es.other_models(settings, "de", folder, MAIN), [OTHER, "g:1"])
            self.assertEqual(es.other_models(settings, "de", folder, "g:1"), [])

    def test_only_the_first_installed_model_counts(self):
        """Once it had its try the text is done, whatever else is installed; another build of it is another model."""
        park = {"tries": [{"id": "other_model", "model": OTHER, "model_digest": "a"}]}
        self.assertIsNone(second_tries.other_model(park, [OTHER, "g:1"], lambda _tag: "a"))
        self.assertEqual(second_tries.other_model(park, [OTHER], lambda _tag: "b"), OTHER)
        self.assertEqual(second_tries.other_model({}, [OTHER, "g:1"], {"g:1": "x"}.get), "g:1")

    def test_wider_nearby_texts_stay_bounded(self):
        """The screen's texts first, then the file's nearest, at most WIDE_REFERENCES; the normal request is unchanged."""
        pool = nearby.Pool()
        for n in range(20):
            pool.add_key("r", f"{'page' if n < 3 else 'other'}.k{n}", f"Text {n}")
            pool.offer("r", "de", f"{'page' if n < 3 else 'other'}.k{n}", f"Wort {n}")
        self.assertEqual(len(pool.references("r", "page.k0", "de")), 2)
        wide = pool.references("r", "page.k0", "de", wide=True)
        self.assertEqual([en for en, _de in wide], ["Text 1", "Text 2", "Text 3", "Text 4", "Text 5"])


if __name__ == "__main__":
    unittest.main()
