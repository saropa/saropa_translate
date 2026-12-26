"""``redo`` (find, check, preview, run, review, keep, restore) and ``projects approve|revoke``.

Every project is the WS09 synthetic bundle in a temp folder, with an old
cache written next to it the way the old generators wrote theirs. No model
runs: real runs use the scripted fake backend, and the go-ahead is replaced
for those tests only (the real gate is exercised in the refusal test).
``_hub_env`` makes any socket or subprocess fail. Old caches and the
project are snapshotted to prove the read-only commands change nothing.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402
from hub.cli import projects as projects_cli  # noqa: E402
from hub.cli import redo as redo_cli  # noqa: E402
from hub.engines.fake import FakeBackend  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.redo import find as redo_find  # noqa: E402
from hub.redo import generator, journal, oldcache  # noqa: E402
from hub.settings import register, registry  # noqa: E402
from hub.memory.provenance import Provenance  # noqa: E402
from hub.validate import VALIDATOR_VERSION  # noqa: E402
from hub.write.commit import commit_value, end_run  # noqa: E402

ENGLISH = {"a": "Open {0}", "b": "Save", "c": "Close the window", "d": "Delete {0} now", "e": "Help"}
# Shipped German: b from old NLLB, c from old Qwen, d changed after caching, e by the hub (below).
SHIPPED = {"b": "Speichern", "c": "Fenster schließen", "d": "{0} jetzt löschen"}


def tree(root: Path) -> dict[str, bytes]:
    """Every file under *root* with its bytes."""
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def write_old_cache(folder: Path, entries: list[tuple[str, str, str, str, str | None]]) -> None:
    """An old generator cache: (locale, english, keyspace, value, provenance or None) per entry."""
    folder.mkdir(parents=True, exist_ok=True)
    strings, prov = {}, {}
    for locale, english, keyspace, value, provenance in entries:
        key = oldcache.cache_key(locale, english, keyspace)
        strings[key] = value
        # No provenance stands for entries written before the sidecar existed.
        if provenance is not None:
            prov[key] = provenance
    (folder / oldcache.STRINGS_FILE).write_text(json.dumps(strings), encoding="utf-8")
    (folder / oldcache.PROVENANCE_FILE).write_text(json.dumps(prov), encoding="utf-8")


class _Case(unittest.TestCase):
    """A temp project with de values from three sources, an old cache and a temp hub."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """Project, old cache inside it, hub folder with the project registered (not approved)."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.project = wp.make_project(self.tmp, ENGLISH, {"de": dict(SHIPPED)})
        self.cache_dir = self.project.root / "scripts" / "i18n" / ".cache"
        write_old_cache(self.cache_dir, [
            ("de", "Save", "nllb", "Speichern", "nllb"),
            ("de", "Close the window", "qwen", "Fenster schließen", "qwen"),
            ("de", "Delete {0} now", "google", "{0} sofort löschen", "google"),
        ])
        # e was written by the hub's own engine through the one write path.
        commit_value(self.project, wp.ref("de"), "e", "de", "Hilfe", wp.engine(), run_id="seed-1")
        end_run("seed-1")
        self.hub = self.tmp / "hub"
        self.hub.mkdir()
        register.add(self.hub, self.project.root, self.project.name)
        self.backups = self.tmp / "backups"

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def cli(self, module, *args):
        """Run a hub subcommand module with the temp hub; returns (code, stdout, stderr)."""
        return wp.run_cli(module, ["--settings-dir", str(self.hub), *args])

    def approve(self):
        """Record the owner's approval directly (the approve command has its own tests)."""
        register.set_approval(self.hub, self.project.name, True)


class OldCacheTests(_Case):
    """The old cache reader."""

    def test_key_matches_mt_fallback(self):
        """The hub's copy of the cache key rule equals mt_fallback's in every keyspace."""
        sys.path.insert(0, str(_SHARED / "i18n"))
        import mt_fallback  # noqa: PLC0415 - the i18n module, loaded under cache isolation

        for keyspace in oldcache.KEYSPACES:
            self.assertEqual(oldcache.cache_key("de", "Save", keyspace), mt_fallback._cache_key("de", "Save", keyspace))

    def test_discover_and_engine_words(self):
        """The cache inside the project is found; keyspace and provenance map to engine families."""
        self.assertEqual(oldcache.discover(self.project.root), [self.cache_dir])
        self.assertEqual(oldcache.engine_of("qwen3", "qwen"), "qwen")
        self.assertEqual(oldcache.engine_of(None, "nllb"), "nllb")
        self.assertEqual(oldcache.engine_of(None, "google"), "unknown")
        self.assertEqual(oldcache.engine_of("legacy", "google"), "unknown")

    def test_damaged_cache_is_an_error(self):
        """A cache that is not a JSON object is damage, never an empty cache."""
        (self.cache_dir / oldcache.STRINGS_FILE).write_text("[1]", encoding="utf-8")
        with self.assertRaises(oldcache.OldCacheError):
            oldcache.OldCache.load(self.cache_dir)


class FindTests(_Case):
    """Which engine made each shipped value."""

    def found(self):
        """The classified rows by key."""
        from hub.audit import levels as audit_levels  # noqa: PLC0415
        rows = audit_levels.collect(self.project.root, self.project.config)
        caches = oldcache.load_all(oldcache.discover(self.project.root))
        return {f.row.key: f for f in redo_find.classify(rows, self.project.root, caches)}

    def test_sources_in_order(self):
        """Hub record first; an old cache only when its value equals the shipped one; else none."""
        f = self.found()
        self.assertEqual(sorted(f), ["b", "c", "d", "e"])  # a is missing: no engine to find
        self.assertEqual((f["e"].source, f["e"].engine, f["e"].model), ("hub", "hub", "fake-model"))
        self.assertEqual((f["b"].source, f["b"].engine), ("old_cache", "nllb"))
        self.assertEqual((f["c"].source, f["c"].engine), ("old_cache", "qwen"))
        self.assertIn(oldcache.QWEN_VERSION_UNKNOWN, f["c"].notes)
        # d's cached value differs from the shipped one: not a match, and noted.
        self.assertEqual((f["d"].source, f["d"].engine, f["d"].notes), ("none", "unknown", ("cache_differs",)))

    def test_cli_find_reads_only(self):
        """find changes no byte of the project or the old cache; the Qwen note is said plainly."""
        before = tree(self.project.root)
        code, out, err = self.cli(redo_cli, "find", self.project.name)
        self.assertEqual(code, 0, err)
        self.assertIn("cannot tell qwen2.5 from qwen3", out)
        self.assertIn("NLLB: 1", out)
        self.assertEqual(tree(self.project.root), before)

    def test_cli_find_json_filters(self):
        """--engine narrows the rows; the summary counts what passed."""
        code, out, _ = self.cli(redo_cli, "find", self.project.name, "--engine", "nllb", "--format", "json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["schema"], "redo-find.v1")
        self.assertEqual([r["key"] for r in data["rows"]], ["b"])
        self.assertEqual(data["summary"]["by_engine"]["nllb"], 1)

    def test_explicit_old_cache_folder(self):
        """--old-cache reads the folder given (a cache outside the project, read only)."""
        outside = self.tmp / "other_project" / ".cache"
        write_old_cache(outside, [("de", "Save", "google", "Speichern", "google")])
        code, out, _ = self.cli(redo_cli, "find", self.project.name, "--old-cache", str(outside), "--format", "json")
        self.assertEqual(code, 0)
        rows = {r["key"]: r for r in json.loads(out)["rows"]}
        self.assertEqual(rows["b"]["engine"], "google")


class CheckTests(_Case):
    """The old generator check."""

    def test_generator_found_by_reading_code(self):
        """A script that names the cache file and writes files is reported; plain scripts are not."""
        scripts = self.project.root / "scripts"
        (scripts / "generate_locales.py").write_text(
            'CACHE = "mt_strings.json"\nPath(out).write_text(data)\n', encoding="utf-8")
        (scripts / "other.py").write_text('print("mt_strings.json")\n', encoding="utf-8")
        report = generator.scan(self.project.root)
        self.assertEqual(report.files, ["scripts/generate_locales.py"])
        self.assertTrue(report.would_overwrite)
        code, out, _ = self.cli(redo_cli, "check", self.project.name)
        self.assertEqual(code, 0)
        self.assertIn("scripts/generate_locales.py", out)
        self.assertIn("nothing was run", out)

    def test_no_generator(self):
        """Without such a script the check says so."""
        self.assertFalse(generator.scan(self.project.root).would_overwrite)


class PreviewTests(_Case):
    """The preview runs no model and writes nothing."""

    def test_preview_counts_and_changes_nothing(self):
        """Count, model, rows, the approval notice and the page facts; no file anywhere changes."""
        (self.project.root / "scripts" / "gen.py").write_text('"mt_strings.json"; json.dump(x, f)\n', encoding="utf-8")
        before = tree(self.tmp)
        code, out, err = self.cli(redo_cli, "preview", self.project.name, "--engine", "nllb", "--engine", "qwen",
                                  "--model", "fake-model:9b", "--page-facts")
        self.assertEqual(code, 0, err)
        self.assertIn("2 strings would be translated again", out)
        self.assertIn("de: 2 strings with fake-model:9b", out)
        self.assertIn("The old generator would put its saved value back here.", out)
        self.assertIn("not approved for changes", out)
        facts = json.loads(out.strip().splitlines()[-1][len(redo_cli.PAGE_FACTS):])
        self.assertEqual(facts, {"project": self.project.name, "count": 2, "models": ["fake-model:9b"],
                                 "approved": False, "at_risk": 2})
        self.assertEqual(tree(self.tmp), before)

    def test_engine_is_required(self):
        """preview without --engine is a usage error (nothing is redone by accident)."""
        with self.assertRaises(SystemExit):
            self.cli(redo_cli, "preview", self.project.name)


class RunTests(_Case):
    """The real run, with the fake backend."""

    def run_redo(self, script, *extra):
        """A redo run with the go-ahead and backend replaced (tests only)."""
        with mock.patch.object(redo_cli, "_go_ahead", return_value=object()), \
                mock.patch.object(redo_cli, "_backend", return_value=FakeBackend(list(script))):
            return self.cli(redo_cli, "run", self.project.name, "--engine", "nllb", "--model", "fake-model:9b",
                            "--backup-root", str(self.backups), *extra)

    def test_refused_without_approval(self):
        """An unapproved project is never written, before any model is considered."""
        before = tree(self.project.root)
        code, _out, err = self.run_redo(["ok"])
        self.assertEqual(code, 2)
        self.assertIn("projects approve", err)
        self.assertEqual(tree(self.project.root), before)

    def test_refused_without_go_ahead(self):
        """The real gate refuses: this process has no owner go-ahead (or is an agent session)."""
        self.approve()
        before = tree(self.project.root)
        code, _out, err = self.cli(redo_cli, "run", self.project.name, "--engine", "nllb", "--model", "fake-model:9b")
        self.assertEqual(code, 2)
        # NoGoAhead names either the missing owner variable or the agent variables found.
        self.assertTrue("SAROPA_TRANSLATE_OWNER_GO" in err or "agent environment variables" in err, err)
        self.assertEqual(tree(self.project.root), before)

    def test_new_value_written_and_journaled(self):
        """The NLLB value is replaced in place; the journal keeps old and new."""
        self.approve()
        code, out, err = self.run_redo(["ok"])
        self.assertEqual(code, 0, err)
        self.assertEqual(wp.locale_values(self.project, "de")["b"], "Saveë")
        entries = journal.entries(self.hub, self.project.name)
        self.assertEqual([(e.record["key"], e.record["old_value"], e.record["new_value"], e.record["old_engine"],
                           e.decision) for e in entries], [("b", "Speichern", "Saveë", "nllb", "pending")])
        self.assertIn("1 changed strings recorded", out)
        # The old cache is never touched.
        self.assertEqual(json.loads((self.cache_dir / oldcache.STRINGS_FILE).read_text(encoding="utf-8"))
                         [oldcache.cache_key("de", "Save", "nllb")], "Speichern")

    def test_pause_file_pauses_the_redo(self):
        """W5: an existing pause file stops the redo before any model; exit 1, nothing written or journaled."""
        self.approve()
        pause = self.tmp / "pause.flag"
        pause.write_text("pause\n", encoding="utf-8")
        code, out, err = self.run_redo(["ok"], "--pause-file", str(pause))
        self.assertEqual(code, 1, err)
        # The same paused line as `translate.py run`, which tells the person to run the command again.
        self.assertIn("Run the same command again to resume.", out + err)
        self.assertEqual(wp.locale_values(self.project, "de")["b"], "Speichern")
        self.assertEqual(journal.entries(self.hub, self.project.name), [])

    def test_resume_leaves_out_what_the_redo_already_redid(self):
        """W5: --started-at skips hub values written since the redo started; older hub values are still redone."""
        self.approve()
        # e was written by the hub's engine in setUp, before this redo starts; b is redone by the first part.
        started = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        code, _out, err = self.run_redo(["ok"], "--started-at", started)
        self.assertEqual(code, 0, err)
        self.assertEqual(wp.locale_values(self.project, "de")["b"], "Saveë")
        # The "resume": the same command, now also asking for the hub's own values (as Review's redo does).
        with mock.patch.object(redo_cli, "_go_ahead", return_value=object()), \
                mock.patch.object(redo_cli, "_backend", return_value=FakeBackend(["ok"])):
            code, _out, err = self.cli(redo_cli, "run", self.project.name, "--engine", "nllb", "--engine", "hub",
                                       "--model", "fake-model:9b", "--backup-root", str(self.backups),
                                       "--started-at", started)
        self.assertEqual(code, 0, err)
        # Only e (written before the start) was redone; b keeps its first new value and has one journal entry.
        self.assertEqual(sorted(e.record["key"] for e in journal.entries(self.hub, self.project.name)), ["b", "e"])
        self.assertEqual(wp.locale_values(self.project, "de")["e"], "Helpë")

    def test_started_at_must_be_a_time(self):
        """A --started-at that is no ISO time is a usage error, before anything is written."""
        self.approve()
        before = tree(self.project.root)
        code, _out, err = self.run_redo(["ok"], "--started-at", "yesterday")
        self.assertEqual(code, 2)
        self.assertIn("--started-at must be an ISO time", err)
        self.assertEqual(tree(self.project.root), before)

    def test_full_run_leaves_no_pending_record(self):
        """W7: a redo that ends on its own journals its changes and removes its pending record."""
        self.approve()
        code, _out, err = self.run_redo(["ok"])
        self.assertEqual(code, 0, err)
        self.assertEqual(journal.pending_runs(self.hub, self.project.name), [])
        self.assertEqual(len(journal.entries(self.hub, self.project.name)), 1)

    def cut_off(self) -> str:
        """A redo ended from outside after writing b (as Stop or a closing editor ends it); returns its run id."""
        self.approve()
        seen: dict[str, str] = {}

        def write_then_die(plan, _settings, _backend, run_id, *_args, **_kw):
            """Write every planned value through the one write path, then end like a killed process."""
            seen["run"] = run_id
            for item in plan.items:
                commit_value(plan.project, item.ref, item.key, item.locale, "Saveë", wp.engine(), run_id=run_id)
            end_run(run_id)
            raise KeyboardInterrupt

        with mock.patch.object(redo_cli.run_cli, "run_models", side_effect=write_then_die), \
                self.assertRaises(KeyboardInterrupt):
            self.run_redo(["ok"])
        return seen["run"]

    def test_cut_off_redo_is_journaled_by_the_next_command(self):
        """W7: the part a cut-off redo wrote is journaled under its run id by the next redo command, then undone."""
        run_id = self.cut_off()
        # Nothing was journaled by the cut-off process itself; its plan waits in the pending record.
        self.assertEqual(journal.entries(self.hub, self.project.name), [])
        self.assertEqual(len(journal.pending_runs(self.hub, self.project.name)), 1)
        # The owning process (this test) still runs: a command now must not settle a run that may be going.
        self.assertEqual(self.cli(redo_cli, "review", self.project.name)[0], 0)
        self.assertEqual(journal.entries(self.hub, self.project.name), [])
        # Once that process is gone, the next command journals the written part and drops the record.
        with mock.patch.object(redo_cli.blobs, "pid_alive", return_value=False):
            code, out, err = self.cli(redo_cli, "review", self.project.name)
        self.assertEqual(code, 0, err)
        self.assertIn("New (fake-model:9b): Saveë", out)
        self.assertEqual([(e.record["run_id"], e.record["key"], e.record["old_value"]) for e in
                          journal.entries(self.hub, self.project.name)], [(run_id, "b", "Speichern")])
        self.assertEqual(journal.pending_runs(self.hub, self.project.name), [])
        # Undo This Run of that part: restore by its run id puts the old value back.
        code, _out, err = self.cli(redo_cli, "restore", self.project.name, "--run", run_id, "--backup-root", str(self.backups))
        self.assertEqual(code, 0, err)
        self.assertEqual(wp.locale_values(self.project, "de")["b"], "Speichern")

    def test_settle_skips_values_changed_after_the_cut_off(self):
        """Finish review: a value changed after the redo was cut off (by hand, or by a later run) is not journaled.

        Before the fix the settle compared the file with the plan's old value only, so a later change was journaled
        under the redo's run id, and Undo This Run (restore --run) then overwrote that later change.
        """
        # A later writer (another run id) comes last: the file holds its value, not the redo's.
        self.cut_off()
        commit_value(self.project, wp.ref("de"), "b", "de", "Sichern", wp.owner(), run_id="later-run")
        end_run("later-run")
        with mock.patch.object(redo_cli.blobs, "pid_alive", return_value=False):
            code, _out, err = self.cli(redo_cli, "review", self.project.name)
        self.assertEqual(code, 0, err)
        self.assertEqual(journal.entries(self.hub, self.project.name), [])
        # The pending record has done its job either way: it is dropped, so it is not read again.
        self.assertEqual(journal.pending_runs(self.hub, self.project.name), [])

    def test_settle_skips_a_hand_edit_after_the_cut_off(self):
        """Finish review: a hand edit (no provenance record) of a string the redo wrote is not journaled as the redo's."""
        self.cut_off()
        path = Path(self.project.root) / wp.PATTERN.replace("{file_tag}", "de")
        values = wp.locale_values(self.project, "de")
        values["b"] = "Speichern!"
        path.write_bytes(wp.dump(values))
        with mock.patch.object(redo_cli.blobs, "pid_alive", return_value=False):
            code, _out, err = self.cli(redo_cli, "review", self.project.name)
        self.assertEqual(code, 0, err)
        self.assertEqual(journal.entries(self.hub, self.project.name), [])
        self.assertEqual(wp.locale_values(self.project, "de")["b"], "Speichern!")

    def test_damaged_pending_record_is_dropped(self):
        """A pending record that is not the hub's document cannot be settled and is removed."""
        folder = journal.pending_folder(self.hub, self.project.name)
        folder.mkdir(parents=True)
        (folder / "x.json").write_text("[1]", encoding="utf-8")
        self.assertEqual(journal.pending_runs(self.hub, self.project.name), [])
        self.assertFalse((folder / "x.json").exists())

    def test_old_value_stays_when_new_fails(self):
        """A new value that fails validation is parked; the old value is never cleared."""
        self.approve()
        # The English of b has no element to drop, so make a value fail with an English copy.
        code, _out, _err = self.run_redo(["echo"])
        self.assertEqual(code, 0)
        self.assertEqual(wp.locale_values(self.project, "de")["b"], "Speichern")
        self.assertEqual(journal.entries(self.hub, self.project.name), [])


class ReviewTests(_Case):
    """Review, keep and restore after a run."""

    def setUp(self):
        """One redo run of b on the fake backend."""
        super().setUp()
        self.approve()
        with mock.patch.object(redo_cli, "_go_ahead", return_value=object()), \
                mock.patch.object(redo_cli, "_backend", return_value=FakeBackend(["ok"])):
            code, _o, err = self.cli(redo_cli, "run", self.project.name, "--engine", "nllb", "--model", "fake-model:9b",
                                     "--backup-root", str(self.backups))
        self.assertEqual(code, 0, err)

    def test_review_side_by_side(self):
        """Old and new with their engine and model."""
        code, out, _ = self.cli(redo_cli, "review", self.project.name)
        self.assertEqual(code, 0)
        self.assertIn("Old (NLLB): Speichern", out)
        self.assertIn("New (fake-model:9b): Saveë", out)
        self.assertIn("(not decided)", out)

    def test_keep(self):
        """keep records the decision and changes no project file."""
        before = tree(self.project.root)
        code, _o, _e = self.cli(redo_cli, "keep", self.project.name)
        self.assertEqual(code, 0)
        self.assertEqual([e.decision for e in journal.entries(self.hub, self.project.name)], ["kept"])
        self.assertEqual(tree(self.project.root), before)

    def test_restore_preview_then_restore(self):
        """The preview writes nothing; restore puts the old value back as an imported value."""
        before = tree(self.project.root)
        code, out, _ = self.cli(redo_cli, "restore", self.project.name, "--preview")
        self.assertEqual(code, 0)
        self.assertIn("Saveë -> Speichern", out)
        self.assertEqual(tree(self.project.root), before)
        code, out, err = self.cli(redo_cli, "restore", self.project.name, "--backup-root", str(self.backups))
        self.assertEqual(code, 0, err)
        self.assertEqual(wp.locale_values(self.project, "de")["b"], "Speichern")
        self.assertEqual([e.decision for e in journal.entries(self.hub, self.project.name)], ["restored"])

    def test_restore_refuses_a_value_changed_since(self):
        """A value changed after the redo is not overwritten."""
        commit_value(self.project, wp.ref("de"), "b", "de", "Sichern", wp.owner(), run_id="owner-x")
        end_run("owner-x")
        code, _o, err = self.cli(redo_cli, "restore", self.project.name, "--backup-root", str(self.backups))
        self.assertEqual(code, 1)
        self.assertIn("changed again", err)
        self.assertEqual(wp.locale_values(self.project, "de")["b"], "Sichern")


class AttentionTests(_Case):
    """The Review page's list, Keep (dismiss) and the --select file."""

    def attention(self):
        """The list as data, by key."""
        code, out, err = self.cli(redo_cli, "attention", self.project.name, "--format", "json")
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["schema"], "redo-attention.v1")
        return {i["key"]: i for i in data["items"]}

    def select_file(self, *keys):
        """A --select file naming the de strings *keys*."""
        path = self.tmp / "chosen.json"
        path.write_text(json.dumps([{"resource": wp.ref("de").path, "key": k, "locale": "de"} for k in keys]),
                        encoding="utf-8")
        return str(path)

    def test_listed_with_reasons(self):
        """Old engines are listed; the hub's own and unknown values are not."""
        items = self.attention()
        self.assertEqual(sorted(items), ["b", "c"])
        self.assertEqual(items["b"]["reasons"], ["nllb"])
        # A clean value names no check (the Review list groups held texts by these ids).
        self.assertEqual(items["b"]["findings"], [])
        self.assertEqual(items["c"]["reasons"], ["qwen"])

    def test_dismiss_until_the_value_changes(self):
        """Keep hides a string; a new value brings it back."""
        before = tree(self.project.root)
        code, _o, err = self.cli(redo_cli, "dismiss", self.project.name, "--select", self.select_file("b"))
        self.assertEqual(code, 0, err)
        self.assertEqual(sorted(self.attention()), ["c"])
        self.assertEqual(tree(self.project.root), before)
        # Another NLLB value brought in under b (an import naming its engine): listed again.
        nllb_import = Provenance("legacy", "nllb", None, None, None, VALIDATOR_VERSION, "import")
        commit_value(self.project, wp.ref("de"), "b", "de", "Sichern", nllb_import, run_id="imp-1")
        end_run("imp-1")
        self.assertIn("b", self.attention())

    def test_redone_listed_until_decided(self):
        """A redo not decided yet is listed with its entry number and old value; keep removes it."""
        self.approve()
        with mock.patch.object(redo_cli, "_go_ahead", return_value=object()), \
                mock.patch.object(redo_cli, "_backend", return_value=FakeBackend(["ok"])):
            self.cli(redo_cli, "run", self.project.name, "--engine", "nllb", "--model", "fake-model:9b",
                     "--select", self.select_file("b"), "--backup-root", str(self.backups))
        items = self.attention()
        self.assertEqual((items["b"]["reasons"], items["b"]["entry"], items["b"]["old_value"]),
                         (["redone"], 1, "Speichern"))
        self.cli(redo_cli, "keep", self.project.name, "--number", "1")
        self.assertNotIn("b", self.attention())

    def test_select_narrows_preview(self):
        """--select limits a preview to the chosen strings."""
        code, out, _ = self.cli(redo_cli, "preview", self.project.name, "--engine", "nllb", "--engine", "qwen",
                                "--model", "m:1", "--select", self.select_file("c"))
        self.assertEqual(code, 0)
        self.assertIn("1 strings would be translated again", out)


class ApproveTests(_Case):
    """projects approve and revoke (D30)."""

    def approved(self) -> bool:
        """The registry's current approval of the project."""
        return registry.find(registry.load(self.hub), self.project.name).migration_approved

    def test_agent_session_refused(self):
        """With agent variables present the approval is refused whatever flags are passed."""
        with mock.patch.object(projects_cli, "agent_variables", return_value=["CLAUDECODE"]):
            code, _o, err = self.cli(projects_cli, "approve", self.project.name, "--yes")
        self.assertEqual(code, 2)
        self.assertIn("agent session", err)
        self.assertFalse(self.approved())

    def test_needs_yes_without_console(self):
        """No --yes and no console: nothing is approved."""
        # Fix: the "no console" case was taken from the real stdin. Run from a console (the
        # publish's test step inherited the owner's), isatty() was True and the command waited
        # on input() forever, hanging the whole publish. The test now states its own stdin.
        no_console = mock.Mock()
        no_console.isatty.return_value = False
        with mock.patch.object(projects_cli, "agent_variables", return_value=[]), \
                mock.patch.object(projects_cli.sys, "stdin", no_console):
            code, _o, _e = self.cli(projects_cli, "approve", self.project.name)
        self.assertEqual(code, 1)
        self.assertFalse(self.approved())

    def test_approve_and_revoke(self):
        """--yes approves (the page's confirmed click); revoke takes it back; other fields stay."""
        with mock.patch.object(projects_cli, "agent_variables", return_value=[]):
            code, out, _e = self.cli(projects_cli, "approve", self.project.name, "--yes")
        self.assertEqual(code, 0)
        self.assertIn("Approved", out)
        self.assertTrue(self.approved())
        code, _o, _e = self.cli(projects_cli, "revoke", self.project.name)
        self.assertEqual(code, 0)
        self.assertFalse(self.approved())
        entry = registry.find(registry.load(self.hub), self.project.name)
        # Still excluded from background runs, as registered: approving never includes a project.
        self.assertFalse(entry.active)

    def test_protected_project_refused(self):
        """A project inside a saropa_lints folder is never approved."""
        lints = wp.make_project(self.tmp / "saropa_lints", ENGLISH, {"de": {}}, name="lintsdemo")
        register.add(self.hub, lints.root, "lintsdemo")
        with mock.patch.object(projects_cli, "agent_variables", return_value=[]):
            code, _o, err = self.cli(projects_cli, "approve", "lintsdemo", "--yes")
        self.assertEqual(code, 2)
        self.assertIn("protected", err)

    def test_unknown_project(self):
        """An unregistered name is a usage error."""
        code, _o, _e = self.cli(projects_cli, "approve", "nope", "--yes")
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
