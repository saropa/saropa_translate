"""Placeholder cleanup at the start and the end of every run (owner ruling D5; changelog_missed_duties A5/C1).

Why: an English text that drops a placeholder leaves language files that still say it (in the text, or in the
``@key.placeholders`` entry), and ``flutter pub get`` (gen-l10n) then fails. These tests pin that the run cleans the
files at its start and in a finally-style end, however the run ends (normal, paused, stopped, failed, Ctrl+C); that
one pass makes ONE backup set and Undo restores the files exactly; and that a preview, a count, a project whose
changes are not allowed and a clean project change nothing. Temp folders and fakes only: no model, no engine, no
owner go-ahead variable (the gate is patched).
"""
from __future__ import annotations

import contextlib
import io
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

from hub import causes  # noqa: E402
from hub.cli import restore as restore_cli  # noqa: E402
from hub.cli import run as run_cli  # noqa: E402
from hub.engines.gate import GoAhead  # noqa: E402
from hub.write import placeholder_cleanup as pc  # noqa: E402
from hub.write.commit import ProjectRef  # noqa: E402
from hub.write.duplicate_keys import Policy  # noqa: E402

SOURCE = "lib/l10n/app_en.arb"
PATTERN = "lib/l10n/app_{file_tag}.arb"

# The English template after the release placeholder was dropped from "update" (its @update entry still declares
# nothing about it) and "count" still uses its own.
ENGLISH = {
    "@@locale": "en",
    "update": "A new version is ready",
    "@update": {"description": "Update banner"},
    "count": "{n} items",
    "@count": {"placeholders": {"n": {"type": "int"}}},
    "greet": "Hello",
}
# The German file as an older run left it: "update" still has {releaseName} (text and @ entry), "count" is clean,
# and a plural keeps a name the English never had.
GERMAN = {
    "@@locale": "de",
    "update": "Eine neue Version {releaseName} ist bereit",
    "@update": {"description": "Update banner", "placeholders": {"releaseName": {"type": "String"}}},
    "count": "{n} Elemente",
    "@count": {"placeholders": {"n": {"type": "int"}, "old": {"type": "String"}}},
    "greet": "Hallo",
}


def dump(obj: dict) -> bytes:
    """The ARB bytes as an editor saves them (indent 2, UTF-8, trailing newline)."""
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def make_arb_project(tmp: Path, english: dict, locales: dict, name: str = "arbproj") -> ProjectRef:
    """An ARB project under *tmp* with its settings file and a backup root inside *tmp*."""
    root = Path(tmp) / name
    (root / "lib" / "l10n").mkdir(parents=True)
    (root / SOURCE).write_bytes(dump(english))
    for tag, values in locales.items():
        (root / PATTERN.replace("{file_tag}", tag)).write_bytes(dump(values))
    cfg = {"schema": "project-config.v1", "name": name, "locales": list(locales),
           "resources": [{"name": "app", "adapter": "arb", "source": SOURCE, "pattern": PATTERN}],
           "dnt_terms": [], "parity_exceptions": [], "identical_allowed": []}
    state = root / ".saropa/translate"
    state.mkdir(parents=True)
    (state / "config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return ProjectRef.load(root, name, backup_root=Path(tmp) / "backups")


class Base(unittest.TestCase):
    """An approved temp ARB project in a temp hub."""

    def setUp(self):
        """German and French files, one stale and one clean."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.hub = tmp / "hub"
        self.project = make_arb_project(tmp, ENGLISH, {"de": GERMAN, "fr": {"@@locale": "fr", "greet": "Salut"},
                                                     "es": {"@@locale": "es", "greet": "Hola"}})
        self.name = wp.approve(self.hub, self.project)
        self.root = Path(self.project.root)
        self.german = self.root / "lib/l10n/app_de.arb"
        self.french = self.root / "lib/l10n/app_fr.arb"
        self.german_before = self.german.read_bytes()
        self.french_before = self.french.read_bytes()

    def policy(self, allowed=True, write=True) -> Policy:
        """The cleanup policy of a writing run (or of a count, or of a project whose changes are not allowed)."""
        return Policy(allowed, write, self.project.backup_root)

    def values(self, path: Path) -> dict:
        """A language file as a dict."""
        return json.loads(path.read_text(encoding="utf-8"))


class CleanupTests(Base):
    """The cleanup itself: what it removes, what it keeps, one backup set, one exact Undo."""

    def test_stale_text_and_meta_are_cleaned_and_the_rest_kept(self):
        """The dropped name leaves the text and the @ entry; a name English uses stays; other files stay as they are."""
        result = pc.settle(self.project, self.policy(), pc.START)
        self.assertEqual([f.file for f in result.files], ["lib/l10n/app_de.arb"])
        data = self.values(self.german)
        # The double space the removal left is collapsed (review fix).
        self.assertEqual(data["update"], "Eine neue Version ist bereit")
        # The only entry was stale: the empty block goes with it, the description stays.
        self.assertEqual(data["@update"], {"description": "Update banner"})
        # English declares only n; "old" is stale, n stays.
        self.assertEqual(data["@count"], {"placeholders": {"n": {"type": "int"}}})
        self.assertEqual(data["count"], "{n} Elemente")
        self.assertEqual(data["greet"], "Hallo")
        self.assertEqual(self.french.read_bytes(), self.french_before)

    def test_one_backup_set_and_undo_restores_exactly(self):
        """Every changed file goes under ONE backup run; Undo puts the dropped placeholders back byte for byte."""
        # A second stale file (listed in the settings, clean until now), so one pass really changes two.
        other = self.root / "lib/l10n/app_es.arb"
        other.write_bytes(dump({"@@locale": "es", "update": "Versión {releaseName}"}))
        before_es = other.read_bytes()
        result = pc.settle(self.project, self.policy(), pc.END)
        self.assertEqual(len(result.files), 2)
        runs = [p for p in (self.project.backup_root / self.project.name).iterdir() if p.name.startswith(pc.RUN_PREFIX)]
        self.assertEqual([p.name for p in runs], [result.backup_run])
        code, _out, err = wp.run_cli(restore_cli, ["--settings-dir", str(self.hub), self.name, "--run", result.backup_run,
                                                   "--apply", "--backup-root", str(self.project.backup_root)])
        self.assertEqual(code, 0, err)
        self.assertEqual(self.german.read_bytes(), self.german_before)
        self.assertEqual(other.read_bytes(), before_es)

    def test_a_second_pass_finds_nothing_and_makes_no_backup(self):
        """Clean files: no write, no backup run, no notice."""
        pc.settle(self.project, self.policy(), pc.START)
        sets = sorted((self.project.backup_root / self.project.name).iterdir())
        self.assertIsNone(pc.settle(self.project, self.policy(), pc.END))
        self.assertEqual(sorted((self.project.backup_root / self.project.name).iterdir()), sets)

    def test_a_preview_count_or_unapproved_project_changes_nothing(self):
        """No write policy (a count or a preview) or changes not allowed: nothing is read, written or backed up."""
        self.assertIsNone(pc.settle(self.project, self.policy(write=False), pc.START))
        self.assertIsNone(pc.settle(self.project, self.policy(allowed=False), pc.START))
        self.assertEqual(self.german.read_bytes(), self.german_before)
        self.assertFalse((self.project.backup_root / self.project.name).exists())

    def test_a_file_changed_after_the_plan_is_not_overwritten(self):
        """A save that lands between the plan and the backup stops the pass with nothing written or left behind."""
        real = pc.plan

        def plan_then_save(project, locales=None):
            fixes = real(project, locales)
            self.german.write_bytes(self.german_before + b" ")
            return fixes

        with mock.patch.object(pc, "plan", plan_then_save), self.assertRaises(Exception):
            pc.settle(self.project, self.policy(), pc.START)
        self.assertEqual(self.german.read_bytes(), self.german_before + b" ")
        # The change is seen before the backup, so no backup run was made at all.
        self.assertFalse((self.project.backup_root / self.project.name).exists())


SOURCE_ES = "lib/l10n/app_es.arb"


class ReviewFixTests(Base):
    """Review fixes: guards, the run's languages, provenance, ICU words kept, double spaces."""

    def stale(self, tag: str, text: str = "Versión {releaseName} lista") -> Path:
        """Make *tag*'s file hold a stale placeholder in "update"; returns its path."""
        path = self.root / f"lib/l10n/app_{tag}.arb"
        path.write_bytes(dump({"@@locale": tag, "update": text}))
        return path

    def test_only_the_runs_languages_are_touched(self):
        """A language the run was not asked for keeps its stale placeholder; the run's language is cleaned."""
        es = self.stale("es")
        before = es.read_bytes()
        result = pc.settle(self.project, self.policy(), pc.START, ["de"])
        self.assertEqual([f.locale for f in result.files], ["de"])
        self.assertEqual(es.read_bytes(), before)

    def test_approved_text_is_held_and_reported(self):
        """An approved text is never rewritten by the cleanup; it is listed as held so a person sees it."""
        from hub.memory import levels as lv  # noqa: PLC0415
        from hub.memory._common import StringId  # noqa: PLC0415
        sid = StringId("lib/l10n/app_de.arb", "update", "de")
        store = lv.LevelStore.for_project(self.root)
        rec = store.transition(sid, lv.APPROVE_NATIVE, "owner", "owner", reason="checked",
                               value_before=GERMAN["update"], level_from="translated", dry_run=True)
        store.append(rec)
        result = pc.settle(self.project, self.policy(), pc.START, ["de"])
        self.assertIn("releaseName", self.values(self.german)["update"])
        self.assertEqual([f.held for f in result.left], [("update",)])

    def test_protected_human_text_is_held(self):
        """A protected human value is left as it is and listed as held."""
        from hub.memory._common import StringId  # noqa: PLC0415
        from hub.memory.protected import ProtectedStore  # noqa: PLC0415
        ProtectedStore.for_project(self.root).protect(
            StringId("lib/l10n/app_de.arb", "update", "de"), GERMAN["update"], "manual", "owner")
        result = pc.settle(self.project, self.policy(), pc.START, ["de"])
        self.assertIn("releaseName", self.values(self.german)["update"])
        self.assertEqual([f.held for f in result.left], [("update",)])

    def test_cleaned_text_gets_a_provenance_record(self):
        """Each rewritten text is recorded under the pass's run id, tier rule, actor engine."""
        from hub.memory import provenance as prov  # noqa: PLC0415
        from hub.memory._common import StringId  # noqa: PLC0415
        result = pc.settle(self.project, self.policy(), pc.START, ["de"])
        records = prov.history(self.root, StringId("lib/l10n/app_de.arb", "update", "de"))
        self.assertEqual([(r["run_id"], r["tier"], r["actor"]) for r in records], [(result.backup_run, "rule", "engine")])

    def test_icu_block_with_words_is_left_for_a_person(self):
        """A block on an unknown argument holds translated words: not cut, listed as needing a hand edit."""
        text = "Hallo {who, select, a{Herr} other{Frau}}"
        self.german.write_bytes(dump({"@@locale": "de", "greet": text}))
        result = pc.settle(self.project, self.policy(), pc.START, ["de"])
        self.assertEqual(self.values(self.german)["greet"], text)
        self.assertEqual([f.by_hand for f in result.left], [("greet",)])
        self.assertEqual(result.files, ())

    def test_plain_placeholder_removal_collapses_double_space(self):
        """"a {x} b" loses {x} and keeps one space."""
        self.german.write_bytes(dump({"@@locale": "de", "update": "Eine {releaseName} Version"}))
        pc.settle(self.project, self.policy(), pc.START, ["de"])
        self.assertEqual(self.values(self.german)["update"], "Eine Version")


class RunWiringTests(Base):
    """``cli.run.run`` cleans at the start and in a finally, however the run ends; a preview or count never does."""

    def args(self, **over):
        """The run arguments the wiring reads."""
        base = dict(project=self.name, settings_dir=str(self.hub), backup_root=self.project.backup_root,
                    dry_run=False, preview=False, accept_preview=None, pause_file=None, locale=[])
        base.update(over)
        return mock.Mock(**base)

    def run_with(self, body, **over):
        """Run ``cli.run.run`` with the planned run replaced by *body* (what the run does between start and end).

        The go-ahead gate and the held-text recovery are faked; the real wiring around them is what is tested.
        """
        recovery = mock.Mock(run_id="run-x", written=0)
        err, out = io.StringIO(), io.StringIO()
        outcome = None
        with mock.patch.object(GoAhead, "owner_run", return_value=object()), \
                mock.patch.object(run_cli, "recover_waiting", return_value=recovery), \
                mock.patch.object(run_cli, "_planned_run", side_effect=body), \
                mock.patch.dict(os.environ, {causes.PROGRESS_ENV: causes.PROGRESS_MODE}), \
                contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            try:
                outcome = run_cli.run(self.args(**over))
            except BaseException as exc:  # noqa: BLE001 - the tests need what escaped, Ctrl+C included
                outcome = exc
        notices = [json.loads(x[len(causes.CAUSE_PREFIX):]) for x in err.getvalue().splitlines()
                   if x.startswith(causes.CAUSE_PREFIX)]
        return outcome, out.getvalue(), [n for n in notices if n["code"] == "placeholders_cleaned"]

    def stale_after_run(self):
        """A run that leaves a stale placeholder behind (the state a stopped run left in contacts)."""
        def body(*_a, **_k):
            self.german.write_bytes(self.german_before)
            return 1
        return body

    def test_start_cleaning_is_said_with_its_undo_run(self):
        """A normal run: the file is clean before the plan reads it, and the notice carries the one backup run."""
        seen = {}

        def body(*_a, **_k):
            # What the plan would read: already clean.
            seen["text"] = self.values(self.german)["update"]
            return 0

        outcome, out, notices = self.run_with(body)
        self.assertEqual(outcome, 0)
        self.assertNotIn("releaseName", seen["text"])
        self.assertEqual(len(notices), 1)
        self.assertEqual((notices[0]["phase"], notices[0]["files"], notices[0]["locale"]), ("start", 1, "de"))
        self.assertIn(f"restore {self.name} --run {notices[0]['run']} --apply", out)

    def test_end_cleaning_covers_every_way_a_run_ends(self):
        """Stopped (exit 1), paused (exit 0 after a pause), failed (exception) and Ctrl+C: the file is clean at the end."""
        for label, ending in (("stopped", lambda: 1), ("paused", lambda: 0), ("failed", RuntimeError("boom")),
                              ("ctrl+c", KeyboardInterrupt())):
            with self.subTest(label):
                self.german.write_bytes(self.german_before)

                def body(*_a, **_k):
                    # Whatever the run wrote or left, it ends with the dropped placeholder present again.
                    self.german.write_bytes(self.german_before)
                    if isinstance(ending, BaseException):
                        raise ending
                    return ending()

                outcome, _out, notices = self.run_with(body)
                # The run's own outcome is never replaced by the cleanup.
                if isinstance(ending, BaseException):
                    self.assertIs(outcome, ending)
                else:
                    self.assertEqual(outcome, ending())
                self.assertNotIn("releaseName", self.german.read_text(encoding="utf-8"))
                self.assertEqual([n["phase"] for n in notices], ["start", "end"])
                # Two passes, two sets: each notice names its own backup run.
                self.assertEqual(len({n["run"] for n in notices}), 2)

    def test_end_undo_brings_back_the_dropped_placeholder_file_exactly(self):
        """The end pass's Undo restores the file as the run left it, dropped placeholder included."""
        outcome, _out, notices = self.run_with(self.stale_after_run())
        self.assertEqual(outcome, 1)
        end = notices[-1]
        code, _o, err = wp.run_cli(restore_cli, ["--settings-dir", str(self.hub), self.name, "--run", end["run"], "--apply",
                                                 "--backup-root", str(self.project.backup_root)])
        self.assertEqual(code, 0, err)
        self.assertEqual(self.german.read_bytes(), self.german_before)

    def test_preview_and_count_change_nothing(self):
        """--preview and --dry-run never reach the cleanup: no file, no backup, no notice."""
        for over in ({"preview": True}, {"dry_run": True}):
            with self.subTest(over):
                outcome, out, notices = self.run_with(lambda *_a, **_k: 0, **over)
                self.assertEqual(outcome, 0)
                self.assertEqual(notices, [])
                self.assertNotIn("placeholder", out.lower())
                self.assertEqual(self.german.read_bytes(), self.german_before)
        self.assertFalse((self.project.backup_root / self.project.name).exists())

    def test_clean_project_says_nothing_extra(self):
        """No stale placeholder: no line, no notice and no backup."""
        self.german.write_bytes(dump(ENGLISH | {"@@locale": "de"}))
        outcome, out, notices = self.run_with(lambda *_a, **_k: 0)
        self.assertEqual((outcome, notices), (0, []))
        self.assertNotIn("Before the run", out)
        self.assertFalse((self.project.backup_root / self.project.name).exists())


if __name__ == "__main__":
    unittest.main()
