"""``levels preview`` (plans/history/2026.12/2026.12.13/stricter_check_preview.md) and ``levels --all-projects`` (C12 point 10).

Why these tests: the preview exists so the owner sees which stored strings
a stricter check fails before the gate does. So it must agree with the
gate, name each effect correctly, never read damage as "no findings", and
write nothing. Running over all projects must never write into a project
whose migration is not approved, and must not act on a partial reading.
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
import csv  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub import cli, project_config  # noqa: E402
from hub.audit import levels as lvl  # noqa: E402
from hub.memory import LevelStore  # noqa: E402
from hub.memory._common import StringId  # noqa: E402
from hub.memory.known_bad import KnownBadStore  # noqa: E402
from hub.memory.protected import ProtectedStore  # noqa: E402
from hub.validate import HARD_CHECK_VERSIONS, HARD_IDS, VALIDATOR_VERSION  # noqa: E402
from hub.write import baseline as bl  # noqa: E402
from hub.write.commit import ProjectRef  # noqa: E402

SEEDED = _hub_env.fixture_dir("audit") / "seeded"
DE = "lib/l10n/app_de.arb"
FR = "lib/l10n/app_fr.arb"
# The two seeded defects: (key, locale) -> check id.
SEEDED_CHECKS = ("--check", "parity.count", "residue.qmark")


class _Base(unittest.TestCase):
    """Writable copies of the seeded fixture, registered in a temp hub folder."""

    # name -> migration approved; the first is the one single-project tests use.
    projects = {"seeded_app": True}

    def setUp(self):
        """Copy the fixture once per project and write the registry."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_preview_test_")
        self.tmp = Path(self._tmp.name)
        self.hub = self.tmp / "hub"
        self.hub.mkdir()
        self.roots = {}
        for name in self.projects:
            self.roots[name] = self.tmp / name
            shutil.copytree(SEEDED, self.roots[name])
        self.root = self.roots[next(iter(self.projects))]
        self.register()

    def tearDown(self):
        """Remove the temp folders."""
        self._tmp.cleanup()

    def register(self, **extra):
        """Write the registry; *extra* maps a name to fields overriding its entry."""
        # Included explicitly: a registry entry without "active" is out of every-project runs.
        entries = {name: {"path": str(self.roots[name]), "active": True, "migration_approved": ok, **extra.get(name, {})}
                   for name, ok in self.projects.items()}
        (self.hub / "registry.json").write_text(json.dumps({"schema": "registry.v1", "projects": entries}),
                                                encoding="utf-8")

    def cli(self, *argv: str) -> tuple[int, str, str]:
        """``levels ...`` in English."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "levels", *argv])
            except SystemExit as exc:
                code = int(exc.code or 0)
        return code, out.getvalue(), err.getvalue()

    def preview(self, *argv: str) -> dict:
        """Preview rows of ``seeded_app`` for the two seeded checks, keyed by (key, locale)."""
        code, out, err = self.cli("preview", "seeded_app", *SEEDED_CHECKS, "--format", "json", *argv)
        self.assertIn(code, (0, 1), err)
        return {(r["key"], r["locale"]): r for r in json.loads(out)["rows"]}

    def value(self, key: str) -> str:
        """The stored German value of *key*."""
        return json.loads((self.root / DE).read_text(encoding="utf-8"))[key]


def gate_items(root: Path) -> list[bl.Item]:
    """The gate's findings over the locale files that exist (the fixture lacks one, which the gate refuses)."""
    return bl.scan(ProjectRef.load(root, "seeded_app"), only=lambda ref, sources: (root / ref.path).is_file())


class VersionTableTests(unittest.TestCase):
    """Task 1: every hard check names the version that added or tightened it."""

    def test_every_hard_id_has_a_known_version(self):
        """A new hard check without an entry fails here."""
        self.assertEqual(set(HARD_CHECK_VERSIONS), set(HARD_IDS))
        for check, version in HARD_CHECK_VERSIONS.items():
            with self.subTest(check=check):
                self.assertIn(int(version), range(1, int(VALIDATOR_VERSION) + 1))

    def test_check_selection(self):
        """--since picks newer checks, named checks are added, the default is one below current."""
        newer = {c for c, v in HARD_CHECK_VERSIONS.items() if int(v) > 2}
        self.assertEqual(set(lvl.preview_checks("2")), newer)
        self.assertEqual(set(lvl.preview_checks("2", ["empty"])), newer | {"empty"})
        self.assertEqual(lvl.preview_checks(None, ["empty"]), ("empty",))
        previous = str(int(VALIDATOR_VERSION) - 1)
        self.assertEqual(lvl.preview_checks(), lvl.preview_checks(previous))


class EffectTests(_Base):
    """Task 2: one test per effect."""

    def test_gate_and_level(self):
        """No baseline and no history: the gate would fail and levels already shows failed."""
        rows = self.preview()
        self.assertEqual(sorted(rows), [("greeting", "de"), ("title", "fr")])
        row = rows["greeting", "de"]
        self.assertEqual((row["effects"], row["level"], row["recorded"], row["tier"], row["checks"]),
                         (["gate", "level"], "failed", False, None, ["parity.count"]))

    def test_baselined(self):
        """A finding the baseline holds is baselined, not gate."""
        bl.init(bl.baseline_path(self.root), gate_items(self.root))
        self.assertEqual(self.preview()["greeting", "de"]["effects"], ["baselined", "level"])

    def test_kept(self):
        """A recorded level stays as it is."""
        LevelStore.for_project(self.root).transition(
            StringId(DE, "greeting", "de"), "approve_native", "owner", "test", initial="translated")
        row = self.preview()["greeting", "de"]
        self.assertEqual((row["effects"], row["level"], row["recorded"]), (["gate", "kept"], "native_approved", True))

    def test_protected(self):
        """A manual value is the owner's to decide."""
        ProtectedStore.for_project(self.root).protect(
            StringId(DE, "greeting", "de"), self.value("greeting"), "manual", "owner")
        row = self.preview()["greeting", "de"]
        self.assertEqual((row["effects"], row["tier"]), (["gate", "level", "protected"], "manual"))

    def test_accepted_finding_is_left_out(self):
        """An owner-accepted finding is not reported, as in the gate."""
        ProtectedStore.for_project(self.root).accept_finding(
            StringId(DE, "greeting", "de"), self.value("greeting"), "parity.count", "fine", "owner")
        self.assertEqual(sorted(self.preview()), [("title", "fr")])

    def test_agrees_with_the_gate(self):
        """Over every hard check the preview reports exactly the gate's findings, known_bad included."""
        KnownBadStore.for_project(self.root).reject(
            StringId(DE, "title", "de"), self.value("title"), "wrong", "owner")
        config = project_config.load(self.root)
        rows, files = lvl.preview(self.root, config, HARD_IDS)
        gate = gate_items(self.root)
        self.assertEqual({(r.resource, r.key, r.locale, c) for r in rows for c in r.checks},
                         {(i.resource, i.key, i.locale, i.finding.check_id) for i in gate})
        self.assertIn("known_bad", {c for r in rows for c in r.checks})
        self.assertGreater(files, 0)


class CommandTests(_Base):
    """Task 3: formats, exit codes and usage errors."""

    def test_markdown_totals_come_first(self):
        """Totals table, then rows, then the count; exit 1 because strings would fail."""
        code, out, _ = self.cli("preview", "seeded_app", *SEEDED_CHECKS)
        self.assertEqual(code, 1)
        self.assertLess(out.index("| Total by |"), out.index("| Project |"))
        self.assertIn("| check | parity.count | 1 |", out)
        self.assertIn("| locale | fr | 1 |", out)
        self.assertIn("| effect | gate | 2 |", out)
        self.assertIn("2 string(s) would fail.", out)

    def test_csv(self):
        """Two CSV blocks: totals, an empty line, rows."""
        code, out, _ = self.cli("preview", "seeded_app", *SEEDED_CHECKS, "--format", "csv")
        self.assertEqual(code, 1)
        totals, rows = out.split("\n\n", 1)
        self.assertEqual(totals.splitlines()[0], "total,name,strings")
        parsed = list(csv.DictReader(io.StringIO(rows)))
        self.assertEqual([(r["key"], r["locale"], r["effects"]) for r in parsed],
                         [("greeting", "de", "gate level"), ("title", "fr", "gate level")])

    def test_json_totals_and_filters(self):
        """JSON carries totals; --locale and --resource narrow."""
        code, out, _ = self.cli("preview", "seeded_app", *SEEDED_CHECKS, "--locale", "de", "--resource", DE,
                                "--format", "json")
        data = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(data["totals"]["check"], {"parity.count": 1, "residue.qmark": 0})
        self.assertEqual(data["totals"]["locale"], {"de": 1})
        self.assertEqual([r["resource"] for r in data["rows"]], [DE])
        # The row carries its texts, so a reader needs no whole level list to show it.
        self.assertTrue(data["rows"][0]["english"])
        self.assertTrue(data["rows"][0]["value"])

    def test_nothing_fails_is_exit_0(self):
        """A check no value fails: exit 0 and a sentence, not an empty table."""
        code, out, _ = self.cli("preview", "seeded_app", "--check", "leak.think_token")
        self.assertEqual((code, out), (0, "No stored translation fails the previewed checks.\n"))

    def test_no_check_selected_is_said(self):
        """A version with no newer hard check says so on stderr and keeps JSON clean."""
        code, out, err = self.cli("preview", "seeded_app", "--since", VALIDATOR_VERSION, "--format", "json")
        self.assertEqual((code, json.loads(out)["checks"]), (0, []))
        self.assertIn("No hard check was added or tightened", err)

    def test_usage_errors(self):
        """Soft or unknown check, unknown version, unknown project, filters matching nothing: exit 2."""
        cases = (("seeded_app", "--check", "length.ratio"), ("seeded_app", "--check", "nope"),
                 ("seeded_app", "--since", "99"), ("seeded_app", "--since", "abc"), ("nope",), (),
                 ("seeded_app", "--all-projects"), ("seeded_app", "--locale", "xx"),
                 ("seeded_app", "--resource", "nope"), ("seeded_app", "--format", "xml"))
        for argv in cases:
            with self.subTest(argv=argv):
                code, out, err = self.cli("preview", *argv)
                self.assertEqual((code, out), (2, ""))
                self.assertTrue(err)

    def test_unreadable_input_is_exit_2(self):
        """A damaged catalog, store, baseline or config stops the command with no output."""
        state = self.root / ".saropa/translate"
        state.mkdir(parents=True, exist_ok=True)
        # (file, what to break it with); each case restores the project afterwards.
        cases = (self.root / DE, state / "levels.jsonl", state / "protected.jsonl", state / "known_bad.jsonl",
                 state / "provenance" / "de.jsonl", state / "baseline.json")
        for path in cases:
            with self.subTest(path=path.name):
                before = path.read_bytes() if path.exists() else None
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("{broken\n", encoding="utf-8")
                code, out, err = self.cli("preview", "seeded_app", "--check", "leak.think_token")
                self.assertEqual((code, out), (2, ""), err)
                if before is None:
                    path.unlink()
                else:
                    path.write_bytes(before)

    def test_missing_folder_is_exit_2(self):
        """A registered folder that is gone never reads as clean."""
        self.register(seeded_app={"path": str(self.tmp / "gone")})
        code, out, _ = self.cli("preview", "seeded_app")
        self.assertEqual((code, out), (2, ""))


class ReadOnlyTests(_Base):
    """Task 4: nothing is written, and an unapproved project is allowed."""

    projects = {"seeded_app": False}

    def snapshot(self) -> dict:
        """Every file and folder under the temp folder (project and hub), with file bytes."""
        return {p.relative_to(self.tmp).as_posix(): p.read_bytes() if p.is_file() else None
                for p in sorted(self.tmp.rglob("*"))}

    def test_tree_is_byte_identical(self):
        """Every format over a project and over all projects leaves both trees as they were."""
        before = self.snapshot()
        for fmt in ("md", "csv", "json"):
            self.assertEqual(self.cli("preview", "seeded_app", *SEEDED_CHECKS, "--format", fmt)[0], 1)
        self.assertEqual(self.cli("preview", "--all-projects", "--since", "1")[0], 0)
        self.assertEqual(self.cli("preview", str(self.root), *SEEDED_CHECKS)[0], 1)
        self.assertEqual(self.snapshot(), before)


class AllProjectsTests(_Base):
    """C12 point 10: every active registered project in one command."""

    projects = {"alpha": True, "beta": False}

    def levels_file(self, name: str) -> Path:
        """The level history of one project."""
        return self.roots[name] / ".saropa/translate" / "levels.jsonl"

    def test_list_names_each_project(self):
        """Rows of every project, with a project column; one project keeps the old columns."""
        code, out, _ = self.cli("list", "--all-projects", "--check", "residue.qmark", "--format", "csv")
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), ["project,resource,key,locale,level,recorded,findings",
                                            f"alpha,{FR},title,fr,failed,no,residue.qmark",
                                            f"beta,{FR},title,fr,failed,no,residue.qmark"])
        _, out, _ = self.cli("list", "alpha", "--format", "json")
        self.assertNotIn("project", json.loads(out)["strings"][0])

    def test_preview_all(self):
        """The preview rows carry their project."""
        code, out, _ = self.cli("preview", "--all-projects", *SEEDED_CHECKS, "--format", "json")
        self.assertEqual(code, 1)
        self.assertEqual(sorted({r["project"] for r in json.loads(out)["rows"]}), ["alpha", "beta"])

    def test_apply_writes_approved_projects_only(self):
        """The total count first; --apply writes alpha, refuses beta and exits 1."""
        argv = ("block", "--all-projects", "--key", "title", "--locale", "de", "--reason", "r")
        code, out, _ = self.cli(*argv)
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("block: 2 string(s) would change, 0 skipped."), out)
        self.assertFalse(self.levels_file("alpha").exists())
        code, out, err = self.cli(*argv, "--apply")
        self.assertEqual(code, 1)
        self.assertIn("migration of beta is not approved", err)
        self.assertIn("Applied to 1 string(s)", out)
        self.assertTrue(self.levels_file("alpha").exists())
        self.assertFalse(self.levels_file("beta").exists())

    def test_one_action_id_over_projects(self):
        """Two approved projects share one action id."""
        self.projects = {"alpha": True, "beta": True}
        self.register()
        self.assertEqual(self.cli("block", "--all-projects", "--key", "title", "--locale", "de",
                                  "--reason", "r", "--apply")[0], 0)
        ids = {rec["action_id"] for name in self.roots
               for rec in LevelStore.for_project(self.roots[name]).records()}
        self.assertEqual(len(ids), 1)

    def test_detect_all(self):
        """Detection adds up both projects."""
        code, out, _ = self.cli("detect", "--all-projects")
        self.assertEqual(code, 0)
        self.assertIn("0 string(s) have a changed English source", out)

    def test_unreadable_project_stops_before_any_write(self):
        """beta is damaged: alpha is not written either."""
        # The English file, not a language file: since the skip-one-language fix (contacts duplicate key), a
        # damaged language file only drops that language's rows and is reported, so beta stayed readable and alpha
        # was written. The English file is still fatal (no language can be read without it), so this keeps
        # testing a project that cannot be read at all.
        (self.roots["beta"] / "lib" / "l10n" / "app_en.arb").write_text("{broken", encoding="utf-8")
        code, _, err = self.cli("block", "--all-projects", "--key", "title", "--reason", "r", "--apply")
        self.assertEqual(code, 1)
        self.assertIn("beta", err)
        self.assertFalse(self.levels_file("alpha").exists())

    def test_inactive_skipped_and_usage(self):
        """Inactive projects are left out; --select, neither and both are usage errors."""
        self.register(beta={"active": False})
        _, out, _ = self.cli("list", "--all-projects", "--format", "json")
        self.assertEqual({s["project"] for s in json.loads(out)["strings"]}, {"alpha"})
        for argv in (("list",), ("list", "alpha", "--all-projects"), ("detect",),
                     ("list", "--all-projects", "--select", "x.json")):
            with self.subTest(argv=argv):
                self.assertEqual(self.cli(*argv)[0], 2)
        self.register(alpha={"active": False}, beta={"active": False})
        code, _, err = self.cli("list", "--all-projects")
        self.assertEqual(code, 2)
        self.assertIn("No active project", err)


class ApproveAcceptsTests(_Base):
    """Review's Approve on a "Fails a newer check" text clears it from the preview, and its Undo puts it back.

    Fix (code review): approve recorded no finding acceptance (and refused a text with a hard finding), so the
    text stayed in the newer-check list and the Translate home kept counting it after the owner approved it.
    """

    ACTION = "0123456789abcdef0123456789abcdef"

    def select(self, accept: bool | list[str], key: str = "greeting") -> str:
        """A selection file naming one German text (the greeting holds the seeded parity.count failure).

        *accept* True names the check its row shows (parity.count), as Review sends it; a list names those ids.
        """
        ids = ["parity.count"] if accept is True else (accept or [])
        item = {"resource": DE, "key": key, "locale": "de", **({"accept_findings": ids} if ids else {})}
        path = self.tmp / "select.json"
        path.write_text(json.dumps([item]), encoding="utf-8")
        return str(path)

    def approve(self, accept: bool | list[str] = True, key: str = "greeting", *extra: str) -> tuple[int, str, str]:
        """Approve one text as Review does (selection, reason, named action); *extra* adds options (--json)."""
        return self.cli("approve", "seeded_app", "--select", self.select(accept, key), "--reason", "Review screen",
                        "--action-id", self.ACTION, "--apply", *extra)

    def undo(self) -> tuple[int, str, str]:
        """Review's Undo of the approval above."""
        return self.cli("undo", "seeded_app", "--action-id", self.ACTION, "--reason", "Review screen", "--json")

    def queue_greeting(self) -> tuple[int, str, str]:
        """Mark the German greeting for a redo, as Review's Redo does with translation runs off."""
        return self.cli("queue", "seeded_app", "--select", self.select(False), "--reason", "Review screen", "--apply")

    def test_approve_json_reports_what_was_written_and_skipped(self):
        """--json counts only real writes and names a skipped text with its code (fix: Review claimed them all).

        An outdated level has no approve row in C12, so approve skips it and still exits 0; Review used to say
        "Approved 1 text." and offer Undo for it.
        """
        LevelStore.for_project(self.root).transition(StringId(DE, "title", "de"), "outdate", "scan", "test",
                                                     source_hash_before="a", source_hash_after="b",
                                                     initial="translated")
        code, out, err = self.approve(False, "title", "--json")
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertEqual((doc["ok"], doc["applied"], doc["written"], doc["levels"]), (True, True, 0, 0))
        self.assertEqual([(s["key"], s["code"]) for s in doc["skipped"]], [("title", "outdated")])
        # The console lines moved to stderr, so stdout is the one document.
        self.assertIn("title", err)
        code, out, _ = self.approve(True, "greeting", "--json")
        doc = json.loads(out)
        self.assertEqual((code, doc["written"], doc["levels"], doc["skipped"]), (0, 1, 1, []))

    def test_approve_accepts_only_the_checks_the_row_showed(self):
        """A text with another hard finding stays failing; nothing of it is written (fix: all were accepted)."""
        de = json.loads((self.root / DE).read_text(encoding="utf-8"))
        de["greeting"] = "Hallo ⁇"
        (self.root / DE).write_text(json.dumps(de, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(set(self.preview()["greeting", "de"]["checks"]), {"parity.count", "residue.qmark"})
        code, out, err = self.approve(["parity.count"], "greeting", "--json")
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertEqual(doc["written"], 0)
        self.assertEqual([(s["code"], s["checks"]) for s in doc["skipped"]], [("findings", ["residue.qmark"])])
        sid = StringId(DE, "greeting", "de")
        self.assertEqual(ProtectedStore.for_project(self.root).accepted_findings(sid, "Hallo ⁇"), frozenset())
        self.assertEqual(self.preview()["greeting", "de"]["level"], "failed")
        # Naming both checks (both rows' worth of problems shown) approves it.
        code, out, _ = self.approve(["parity.count", "residue.qmark"], "greeting", "--json")
        self.assertEqual((code, json.loads(out)["written"]), (0, 1))
        self.assertNotIn(("greeting", "de"), self.preview())

    def test_undo_returns_the_store_to_unrecorded(self):
        """After Approve and Undo the store reads the original state, so a redo can be queued (fix: refused)."""
        self.assertEqual(self.approve()[0], 0)
        self.assertEqual(self.undo()[0], 0)
        sid = StringId(DE, "greeting", "de")
        # The store gives back the caller's derived level, as before any record, not the lifted "translated".
        self.assertEqual(LevelStore.for_project(self.root).level(sid, "failed"), "failed")
        code, out, err = self.queue_greeting()
        self.assertEqual(code, 0, out + err)
        self.assertEqual(LevelStore.for_project(self.root).history(sid)[-1]["action"], "queue")

    def test_approve_and_undo_twice_reads_failed(self):
        """Any number of approve-and-undo pairs leaves the text unrecorded (fix: only one pair was matched)."""
        for _ in range(2):
            self.assertEqual(self.approve()[0], 0)
            self.assertEqual(self.undo()[0], 0)
        self.assertEqual(self.preview()["greeting", "de"]["level"], "failed")
        self.assertEqual(self.preview()["greeting", "de"]["recorded"], False)
        self.assertEqual(self.queue_greeting()[0], 0)

    def test_approve_removes_it_from_preview_and_undo_restores_it(self):
        """Approve accepts the finding (the text leaves the preview); levels undo takes both changes back."""
        self.assertIn(("greeting", "de"), self.preview())
        code, out, err = self.approve()
        self.assertEqual(code, 0, out + err)
        self.assertNotIn(("greeting", "de"), self.preview())
        self.assertIn(("title", "fr"), self.preview())
        # Approved under the named action, and no protection was added (an approval is not a human value).
        sid = StringId(DE, "greeting", "de")
        self.assertEqual(LevelStore.for_project(self.root).level(sid), "native_approved")
        self.assertIsNone(ProtectedStore.for_project(self.root).protection(sid))
        code, out, err = self.cli("undo", "seeded_app", "--action-id", self.ACTION, "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out), {"ok": True, "levels": 1, "findings": 1})
        self.assertIn(("greeting", "de"), self.preview())
        self.assertEqual(self.preview()["greeting", "de"]["level"], "failed")
        # A second Undo is refused for good with its code, so the screen drops the button.
        code, out, _ = self.cli("undo", "seeded_app", "--action-id", self.ACTION, "--json")
        self.assertEqual((code, json.loads(out)["ok"], json.loads(out)["refused_reason"]), (1, False, "already"))

    def test_without_the_flag_approve_still_refuses_a_failing_text(self):
        """Not marked for acceptance: approve skips a text with a hard finding, as before."""
        code, out, _ = self.approve(accept=False)
        self.assertEqual(code, 0)
        self.assertIn("cannot be approved", out)
        self.assertIn(("greeting", "de"), self.preview())

    def test_undo_refuses_after_a_later_change(self):
        """A later level change of the text refuses the whole Undo; nothing is taken back."""
        self.assertEqual(self.approve()[0], 0)
        LevelStore.for_project(self.root).transition(StringId(DE, "greeting", "de"), "block", "owner", "test",
                                                     reason="later")
        code, out, _ = self.cli("undo", "seeded_app", "--action-id", self.ACTION, "--json")
        self.assertEqual((code, json.loads(out)["refused_reason"]), (1, "changed"))
        self.assertNotIn(("greeting", "de"), self.preview())

    def test_queue_takes_an_action_id_and_undo_takes_back_exactly_that_marking(self):
        """The editor quick fix names its Queue action; levels undo then removes that one marking (and reports it).

        Why: the quick fix marks one text for the next run and offers Undo. Queue used to refuse --action-id
        (only approve took it), so there was no way to take back exactly one marking.
        """
        sid = StringId(DE, "greeting", "de")
        code, out, err = self.cli("queue", "seeded_app", "--select", self.select(False), "--reason", "Review screen",
                                  "--action-id", self.ACTION, "--apply", "--json")
        self.assertEqual(code, 0, out + err)
        doc = json.loads(out)
        self.assertEqual((doc["action"], doc["action_id"], doc["written"]), ("queue", self.ACTION, 1))
        self.assertEqual(LevelStore.for_project(self.root).history(sid)[-1]["action_id"], self.ACTION)
        code, out, err = self.undo()
        self.assertEqual((code, json.loads(out)), (0, {"ok": True, "levels": 1, "findings": 0}), err)
        # Undone: the store reads as before the marking, so the text is no longer queued.
        self.assertEqual(LevelStore.for_project(self.root).level(sid, "failed"), "failed")

    def test_bad_action_id_is_usage(self):
        """A malformed id never reaches the history files."""
        code, _, err = self.cli("approve", "seeded_app", "--select", self.select(True), "--action-id", "x", "--apply")
        self.assertEqual(code, 2)
        self.assertIn("32 hexadecimal", err)


if __name__ == "__main__":
    unittest.main()
