"""``run --preview`` and ``run --accept-preview`` (UI plan 4.8; owner ruling: the small batch is preview only).

A preview runs the model on the planned texts and keeps the answers in the
tool's data folder: the project's files, levels, provenance and park records
stay byte for byte as they were. Accepting writes the kept answers through
``commit_value`` with a backup, so ``restore --run`` (the screens' shared
Undo) takes them back. Every model call is the scripted fake backend; the
owner go-ahead is mocked for the CLI tests only, never set in the environment.
"""
from __future__ import annotations

import json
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
from hub.cli import restore as restore_cli  # noqa: E402
from hub.cli import run as run_cli  # noqa: E402
from hub.engines import settings as es  # noqa: E402
from hub.engines.fake import FakeBackend  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.translate import holding, preview, runner  # noqa: E402
from hub.translate.ladder import LadderEngine  # noqa: E402
from hub.translate.parking import ParkingLot  # noqa: E402

ENGLISH = {"a": "Open {0}", "b": "Save", "c": "Close the window", "d": "Delete {0} now"}
MODEL = "fake-model:9b"


def tree(root: Path) -> dict[str, bytes]:
    """Every file under *root* with its bytes."""
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(Path(root).rglob("*")) if p.is_file()}


class LoadingBackend(FakeBackend):
    """The fake with the load and unload steps a CLI run calls (it loads each model before its texts)."""

    def prepare(self, model, num_ctx, keep_alive):
        """Every load works; the context size asked is the one given."""
        return num_ctx

    def finish(self):
        """Nothing to unload."""


class _Case(unittest.TestCase):
    """A temp project with de (one value) and fr (no file yet), a hub folder and a backup folder."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """The temp folders."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.project = wp.make_project(self.tmp, ENGLISH, {"de": {"b": "Speichern"}, "fr": None})
        self.hub = self.tmp / "hub"
        self.backups = self.tmp / "backups"

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def plan(self, **kw):
        """A de plan with the fake model."""
        kw.setdefault("locales", ["de"])
        return runner.plan_run(self.project, settings=es.resolve({}), model_for=lambda _l: MODEL, **kw)

    def keep(self, script, **kw) -> tuple[runner.RunReport, list[dict]]:
        """Execute a plan as a preview; returns the report and the kept rows."""
        kept: list[dict] = []
        report = runner.execute(self.plan(**kw), LadderEngine(FakeBackend(list(script))), run_id="run-preview-1",
                                keep=kept)
        return report, kept

    def cli(self, *args, project: str | None = None):
        """Run ``run`` on the project; returns (exit code, stdout, stderr)."""
        return wp.run_cli(run_cli, ["--settings-dir", str(self.hub), project or self.project.name,
                                    "--backup-root", str(self.backups), *args])

    def preview_cli(self, *args, project: str | None = None):
        """``run --preview`` with the go-ahead mocked and the fake backend in place of Ollama."""
        def dispatch(plan, settings, _go, _root=None, _pause=None, keep=None):
            """The real per-model loop over the fake backend (run._dispatch builds the Ollama one)."""
            return run_cli.run_models(plan, settings, LoadingBackend(["ok"]), "run-preview-cli", keep=keep)
        with mock.patch.object(run_cli.GoAhead, "owner_run", return_value=object()), \
                mock.patch.object(run_cli, "_dispatch", side_effect=dispatch):
            return self.cli("--preview", "--model", MODEL, *args, project=project)


class ExecuteKeepTests(_Case):
    """``runner.execute(keep=...)``: answers kept, nothing written or parked."""

    def test_answers_kept_and_project_unchanged(self):
        """Every passing answer is a row with its value; no byte of the project changes."""
        before = tree(self.project.root)
        report, kept = self.keep(["ok"])
        self.assertEqual(report.counts(), {runner.KEPT: 3})
        self.assertEqual(tree(self.project.root), before)
        self.assertEqual([(r["key"], r["value"], r["status"]) for r in kept],
                         [("a", "Openë {0}", "ok"), ("c", "Closeë theë windowë", "ok"), ("d", "Deleteë {0} nowë", "ok")])
        # What accepting needs: the text the preview saw and the English it translated.
        self.assertIsNone(kept[0]["previous"])
        self.assertEqual(kept[0]["model"], MODEL)
        self.assertFalse(any(self.backups.rglob("*")) if self.backups.exists() else False)

    def test_failed_answer_held_not_parked(self):
        """A text that never passes is a held row; no park record is written into the project."""
        before = tree(self.project.root)
        report, kept = self.keep(["drop"], keys=["a"])
        self.assertEqual(report.counts(), {runner.PARKED: 1})
        self.assertEqual([(r["key"], r["status"], r["value"]) for r in kept], [("a", "held", None)])
        self.assertEqual(ParkingLot.for_project(self.project.root).open_parks(), [])
        self.assertEqual(tree(self.project.root), before)


class AcceptTests(_Case):
    """``preview.accept``: writes with a backup, skips what changed since the preview."""

    def doc(self, kept):
        """A kept preview document of *kept*."""
        return preview.document(self.project.name, "preview-test-1", kept, None)

    def test_accept_writes_and_names_the_backup_run(self):
        """The ok answers land in the file; the document names the run Undo restores."""
        _report, kept = self.keep(["ok"])
        result = preview.accept(self.project, self.doc(kept), "run-accept-1")
        self.assertEqual(len(result.written), 3)
        self.assertEqual(wp.locale_values(self.project, "de")["a"], "Openë {0}")
        self.assertEqual(result.as_json(self.project.name, "preview-test-1")["backup_run"], "run-accept-1")

    def test_text_changed_since_preview_is_stale(self):
        """A text written on disk after the preview is never overwritten by it."""
        _report, kept = self.keep(["ok"], keys=["a"])
        path = Path(self.project.root) / wp.ref("de").path
        values = wp.locale_values(self.project, "de")
        values["a"] = "{0} öffnen"
        path.write_bytes(wp.dump(values))
        result = preview.accept(self.project, self.doc(kept), "run-accept-2")
        self.assertEqual([r["why"] for r in result.stale], ["text_changed"])
        self.assertEqual(wp.locale_values(self.project, "de")["a"], "{0} öffnen")
        self.assertIsNone(result.as_json(self.project.name, "preview-test-1")["backup_run"])

    def test_english_changed_since_preview_is_stale(self):
        """An answer made for older English is skipped, not written against the new English."""
        _report, kept = self.keep(["ok"], keys=["a"])
        source = Path(self.project.root) / wp.SOURCE
        self.assertTrue(source.is_file())
        source.write_bytes(wp.dump({**ENGLISH, "a": "Open {0} again"}))
        result = preview.accept(self.project, self.doc(kept), "run-accept-3")
        self.assertEqual([r["why"] for r in result.stale], ["english_changed"])
        self.assertNotIn("a", wp.locale_values(self.project, "de"))

    def test_held_rows_never_written(self):
        """Only rows shown as passing are written."""
        _report, kept = self.keep(["drop"], keys=["a"])
        result = preview.accept(self.project, self.doc(kept), "run-accept-4")
        self.assertEqual((result.written, result.stale, result.refused), ([], [], []))

    def test_damaged_rows_and_unknown_keywords_are_refused(self):
        """Fix: a hand-edited preview could pass any keyword (accept_finding) or crash accept part-way."""
        _report, kept = self.keep(["ok"], keys=["a", "c"])
        kept[0]["extra"] = {"accept_finding": ["x", "why"]}
        kept[1]["resource"] = ["not", "a", "path"]
        result = preview.accept(self.project, self.doc(kept), "run-accept-5")
        self.assertEqual([r["why"] for r in result.refused], ["damaged_preview", "damaged_preview"])
        self.assertEqual(result.written, [])
        self.assertNotIn("a", wp.locale_values(self.project, "de"))

    def test_failure_part_way_ends_the_run_and_keeps_what_was_written(self):
        """Fix: an OSError part-way left the run open and lost the run id that undoes the written texts."""
        from hub.write import commit  # noqa: PLC0415

        _report, kept = self.keep(["ok"], keys=["a", "c"])
        real = holding.commit_value

        def failing(project, ref, key, *args, **kwargs):
            """The second text cannot be written (a locked file)."""
            if key == "c":
                raise OSError("locked")
            return real(project, ref, key, *args, **kwargs)

        with mock.patch.object(holding, "commit_value", failing):
            with self.assertRaises(preview.AcceptInterrupted) as caught:
                preview.accept(self.project, self.doc(kept), "run-accept-6")
        self.assertEqual([r["key"] for r in caught.exception.result.written], ["a"])
        # Only this run: other test files of the same process may have left runs of their own open.
        self.assertNotIn("run-accept-6", commit.open_runs())


class CliTests(_Case):
    """The two flags end to end, with the approval and go-ahead gates."""

    def test_preview_refused_without_go_ahead(self):
        """The model runs, so the owner's go-ahead is needed; nothing is kept or written without it."""
        wp.approve(self.hub, self.project)
        before = tree(self.tmp)
        code, _out, err = self.cli("--preview", "--model", MODEL, "--locale", "de")
        self.assertEqual(code, run_cli.EXIT_USAGE)
        self.assertIn("Run refused", err)
        self.assertEqual(tree(self.tmp), before)

    def test_preview_per_language_refused_for_the_missing_go_ahead_alone(self):
        """``run --preview --per-language N``: refused before a backend or client exists; nothing kept or written."""
        wp.approve(self.hub, self.project)
        before = tree(self.tmp)
        contacted = AssertionError("model backend contacted")
        with _hub_env.only_go_ahead_missing(), \
                mock.patch.object(run_cli, "build_backend", side_effect=contacted) as backend:
            code, _out, err = self.cli("--preview", "--model", MODEL, "--per-language", "2")
        backend.assert_not_called()
        self.assertEqual(code, run_cli.EXIT_USAGE)
        self.assertIn("SAROPA_TRANSLATE_OWNER_GO", err)
        self.assertEqual(tree(self.tmp), before)

    def test_preview_json_then_accept_then_undo(self):
        """Preview keeps the answers outside the project; accept writes them; restore --run takes them back."""
        wp.approve(self.hub, self.project)
        before = tree(self.project.root)
        code, out, _err = self.preview_cli("--locale", "de", "--limit", "2", "--json")
        self.assertEqual(code, run_cli.EXIT_OK)
        doc = json.loads(out)
        self.assertEqual((doc["schema"], doc["counts"]), ("run-preview.v1", {"ok": 2, "held": 0}))
        self.assertTrue(doc["preview"].startswith("preview-"))
        # Kept in the tool's data folder; the project is exactly as it was.
        self.assertTrue(preview.path_for(self.hub, self.project.name, MODEL).is_file())
        self.assertEqual(tree(self.project.root), before)
        # Another id is refused: a screen never accepts a preview it did not show.
        code, _out, err = self.cli("--accept-preview", "preview-other", "--json")
        self.assertEqual(code, run_cli.EXIT_USAGE)
        self.assertIn("Nothing to accept", err)
        code, out, _err = self.cli("--accept-preview", doc["preview"], "--json")
        self.assertEqual(code, run_cli.EXIT_OK)
        accepted = json.loads(out)
        self.assertEqual(accepted["counts"]["written"], 2)
        self.assertEqual(wp.locale_values(self.project, "de")["a"], "Openë {0}")
        # Accepted once: the kept preview is gone, so the same answers cannot be written twice.
        self.assertFalse(preview.path_for(self.hub, self.project.name, MODEL).exists())
        code, _out, _err = wp.run_cli(restore_cli, ["--settings-dir", str(self.hub), self.project.name, "--run",
                                                    accepted["backup_run"], "--apply", "--backup-root",
                                                    str(self.backups)])
        self.assertEqual(code, 0)
        self.assertEqual(wp.locale_values(self.project, "de"), {"b": "Speichern"})

    def test_one_preview_per_model_each_can_be_accepted(self):
        """Fix: one file per project meant comparing two models left only the second one's answers acceptable."""
        wp.approve(self.hub, self.project)
        _report, kept = self.keep(["ok"], keys=["a"])
        preview.save(self.hub, preview.document(self.project.name, "preview-first", kept, None), "model-a:1b")
        preview.save(self.hub, preview.document(self.project.name, "preview-second", kept, None), "hf.co/x/model-b:Q4")
        self.assertEqual(preview.load(self.hub, self.project.name, "preview-first")["slot"], "model-a:1b")
        code, _out, _err = self.cli("--accept-preview", "preview-first", "--json")
        self.assertEqual(code, run_cli.EXIT_OK)
        # Only the accepted one is gone; the other model's answers are still kept.
        self.assertFalse(preview.path_for(self.hub, self.project.name, "model-a:1b").exists())
        self.assertTrue(preview.path_for(self.hub, self.project.name, "hf.co/x/model-b:Q4").is_file())
        # A newer preview of the same model replaces its older one.
        preview.save(self.hub, preview.document(self.project.name, "preview-third", kept, None), "hf.co/x/model-b:Q4")
        with self.assertRaises(preview.PreviewError):
            preview.load(self.hub, self.project.name, "preview-second")

    def test_accept_that_writes_nothing_keeps_the_preview(self):
        """Fix: accepting a second model's answers for the same texts wrote nothing and still removed them."""
        wp.approve(self.hub, self.project)
        _report, kept = self.keep(["ok"], keys=["a"])
        preview.save(self.hub, preview.document(self.project.name, "preview-first", kept, None), "model-a:1b")
        preview.save(self.hub, preview.document(self.project.name, "preview-second", kept, None), "model-b:1b")
        self.assertEqual(self.cli("--accept-preview", "preview-first", "--json")[0], run_cli.EXIT_OK)
        before = tree(self.project.root)
        # The first accept changed the text the second preview was made against, so every row of it is stale.
        code, out, _err = self.cli("--accept-preview", "preview-second", "--json")
        self.assertEqual(code, run_cli.EXIT_OK)
        counts = json.loads(out)["counts"]
        self.assertEqual((counts["written"], counts["stale"]), (0, 1))
        self.assertEqual(tree(self.project.root), before)
        self.assertEqual(preview.load(self.hub, self.project.name, "preview-second")["slot"], "model-b:1b")

    def test_accept_refused_without_approval(self):
        """Accepting writes into the project, so it needs the approval every write needs."""
        wp.approve(self.hub, self.project, approved=False)
        _report, kept = self.keep(["ok"], keys=["a"])
        preview.save(self.hub, preview.document(self.project.name, "preview-test-2", kept, None))
        before = tree(self.project.root)
        code, _out, err = self.cli("--accept-preview", "preview-test-2")
        self.assertEqual(code, run_cli.EXIT_USAGE)
        self.assertIn("not approved yet", err)
        self.assertEqual(tree(self.project.root), before)

    def test_accept_stopped_part_way_names_the_undo_run(self):
        """Fix: a failure after some writes said only "no backup, nothing written"; it now names the Undo run."""
        wp.approve(self.hub, self.project)
        _report, kept = self.keep(["ok"], keys=["a"])
        preview.save(self.hub, preview.document(self.project.name, "preview-test-3", kept, None))
        partial = preview.AcceptResult("run-x", written=[kept[0]])
        with mock.patch.object(preview, "accept", side_effect=preview.AcceptInterrupted(OSError("locked"), partial)):
            code, _out, err = self.cli("--accept-preview", "preview-test-3")
        self.assertEqual(code, run_cli.EXIT_USAGE)
        self.assertIn("stopped part-way after 1", err)
        self.assertIn("restore", err)
        # Kept, so it can be accepted again once the cause is fixed.
        self.assertTrue(preview.path_for(self.hub, self.project.name).is_file())

    def test_preview_and_accept_exclude_each_other(self):
        """One run is either a preview or an accept."""
        with self.assertRaises(SystemExit):
            self.cli("--preview", "--accept-preview", "preview-x")


if __name__ == "__main__":
    unittest.main()
