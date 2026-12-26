""""It's Fine" on validator rows, and the read-only (protected) project guard of the write commands.

Why these tests:

* the project check dropped only the dismissed short-label warnings, so an
  "It's Fine" (``set --accept-finding``) on any other row came back at the
  next check, and the Overview and Problems counts disagreed with what the
  owner had just accepted;
* ``set --accept-finding`` and ``catalog_check --init-baseline`` /
  ``--shrink-baseline`` never asked whether the project is read only
  (``target_paths.is_protected``), so they wrote into saropa_lints. An
  acceptance on a read-only project now goes to the tool's data folder (as
  ``findings accept`` does); a value write, a baseline write or any other
  catalog write is refused and the project is left byte for byte as it was.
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
import os  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import cli  # noqa: E402

# "hi" carries a placeholder the German drops: a hard validator finding with an "It's Fine".
ENGLISH = {"@@locale": "en", "hi": "Hello {name}", "@hi": {"placeholders": {"name": {}}}, "bye": "Goodbye"}
GERMAN = {"@@locale": "de", "hi": "Hallo", "bye": "Tschüss"}
DART = """String a(dynamic l10n) => l10n.hi('x') + l10n.bye;
"""
FILE = "lib/l10n/app_de.arb"


def write_json(path: Path, data: dict) -> None:
    """One catalog file, UTF-8."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


class AcceptAndProtectedTests(unittest.TestCase):
    """A throwaway Flutter project and a throwaway tool data folder."""

    def setUp(self):
        """Write the project."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_accept_test_")
        base = Path(self._tmp.name)
        self.hub = base / "hub"
        self.project = base / "my_app"
        self.project.mkdir(parents=True)
        (self.project / "pubspec.yaml").write_text("name: my_app\nflutter:\n  generate: true\n", encoding="utf-8")
        (self.project / "l10n.yaml").write_text(
            "arb-dir: lib/l10n\ntemplate-arb-file: app_en.arb\n", encoding="utf-8")
        write_json(self.project / "lib/l10n/app_en.arb", ENGLISH)
        write_json(self.project / FILE, GERMAN)
        (self.project / "lib/main.dart").write_text(DART, encoding="utf-8")

    def tearDown(self):
        """Remove the temp folders."""
        self._tmp.cleanup()

    def cli(self, *argv: str) -> tuple[int, str]:
        """Run one command in English; returns (exit code, stdout plus stderr)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), *argv])
        return code, out.getvalue() + err.getvalue()

    def check(self) -> dict:
        """The project check document (it also registers the folder, as the screens' first check does)."""
        code, out = self.cli("health", str(self.project), "--json", "--incremental")
        self.assertEqual(code, 0, out)
        return json.loads(out)

    def hi_row(self, doc: dict) -> dict | None:
        """The problem row of "hi", or None when the check no longer lists it."""
        return next((r for r in doc["problems"] if r["key"] == "hi"), None)

    def broken(self, doc: dict) -> tuple[int, int, int]:
        """(totals.broken, the German row's broken, the broken groups' count): Overview and Problems agree."""
        groups = sum(g["count"] for g in doc["groups"] if g["severity"] == "broken")
        return doc["totals"]["broken"], doc["languages"][0]["broken"], groups

    def set_fine(self, check: str, *extra: str, project: str | None = None) -> tuple[int, str]:
        """"It's Fine" on the current German value of "hi", as the Problems screen sends it.

        *project* is the registered name the screen sends for an approved project; by default the
        folder, which only a read-only project accepts (its record goes to the tool's data folder).
        """
        return self.cli("set", "--resource", FILE, *extra, "--", project or str(self.project), "hi", "de", GERMAN["hi"])

    def approve(self) -> str:
        """Record the owner's approval of the registered project (the check registered it); returns its name."""
        from hub.settings import register  # noqa: PLC0415

        register.set_approval(self.hub, "my_app", True)
        return "my_app"

    def snapshot(self) -> dict[str, bytes]:
        """Every file of the project with its bytes, to prove nothing was written."""
        return {p.relative_to(self.project).as_posix(): p.read_bytes()
                for p in sorted(self.project.rglob("*")) if p.is_file()}

    def protected(self):
        """Mark the throwaway project read only, as saropa_lints is."""
        import target_paths  # noqa: PLC0415 - the gate module whose variable marks extra read-only roots

        return mock.patch.dict(os.environ, {target_paths.PROTECTED_ENV: str(self.project)})

    def test_accepted_finding_leaves_the_check(self):
        """An accepted validator finding is not listed or counted again; the undo brings it back."""
        first = self.check()
        row = self.hi_row(first)
        self.assertIsNotNone(row)
        self.assertEqual(self.broken(first), (1, 1, 1))
        check = row["checks"][0]
        # The "It's Fine" record is the project's own file: only an approved project, by name, takes it.
        code, out = self.set_fine(check, "--accept-finding", check, "--reason", "fine")
        self.assertEqual(code, 1, out)
        name = self.approve()
        code, out = self.set_fine(check, "--accept-finding", check, "--reason", "fine", project=name)
        self.assertEqual(code, 0, out)
        after = self.check()
        self.assertIsNone(self.hi_row(after))
        self.assertEqual(self.broken(after), (0, 0, 0))
        code, out = self.cli("set", "--resource", FILE, "--unaccept-finding", check, "--", name, "hi", "de")
        self.assertEqual(code, 0, out)
        self.assertIsNotNone(self.hi_row(self.check()))
        # A changed text is judged again: the acceptance held for the old text only.
        self.cli("set", "--resource", FILE, "--accept-finding", check, "--reason", "fine", "--",
                 name, "hi", "de", GERMAN["hi"])
        write_json(self.project / FILE, dict(GERMAN, hi="Hallo!"))
        self.assertIsNotNone(self.hi_row(self.check()))

    def test_protected_accept_goes_to_the_tool_folder(self):
        """On a read-only project "It's Fine" is kept by the tool, and the project is not written."""
        with self.protected():
            check = self.hi_row(self.check())["checks"][0]
            before = self.snapshot()
            code, out = self.set_fine(check, "--accept-finding", check, "--reason", "fine")
            self.assertEqual(code, 0, out)
            self.assertEqual(self.snapshot(), before)
            self.assertIsNone(self.hi_row(self.check()))
            # The undo works on the same records.
            code, out = self.cli("set", "--resource", FILE, "--unaccept-finding", check, "--",
                                 str(self.project), "hi", "de")
            self.assertEqual(code, 0, out)
            self.assertIsNotNone(self.hi_row(self.check()))
            # A finding the value does not have is still refused.
            code, out = self.set_fine("residue.mask", "--accept-finding", "residue.mask", "--reason", "x")
            self.assertEqual(code, 1, out)
            self.assertEqual(self.snapshot(), before)

    def test_protected_value_write_refused(self):
        """A new value, a removal or a value plus acceptance is never written into a read-only project."""
        with self.protected():
            self.check()
            before = self.snapshot()
            code, out = self.cli("set", "--resource", FILE, "--", str(self.project), "bye", "de", "Auf Wiedersehen")
            self.assertEqual(code, 1, out)
            self.assertIn("read only", out)
            code, out = self.cli("set", "--resource", FILE, "--remove", "--reason", "x", "--",
                                 str(self.project), "bye", "de")
            self.assertEqual(code, 1, out)
            self.assertEqual(self.snapshot(), before)

    def test_protected_baseline_refused(self):
        """The known-problems list is never written or shrunk inside a read-only project."""
        with self.protected():
            self.check()
            before = self.snapshot()
            for flag in ("--init-baseline", "--shrink-baseline"):
                code, out = self.cli("catalog_check", str(self.project), flag)
                self.assertEqual(code, 2, out)
                self.assertIn("read only", out)
            self.assertEqual(self.snapshot(), before)
            # The plain gate still reads it.
            code, out = self.cli("catalog_check", str(self.project))
            self.assertIn(code, (0, 1), out)

    def test_commit_value_refuses_a_protected_root(self):
        """The one catalog write path refuses a read-only project, whatever command calls it."""
        from hub.adapters import get as get_adapter  # noqa: PLC0415
        from hub.cli import _common  # noqa: PLC0415
        from hub.write.commit import ProjectRef, RefusedWrite, commit_value  # noqa: PLC0415
        from hub.cli.set import owner_provenance  # noqa: PLC0415

        with self.protected():
            self.check()
            target = _common.resolve_project(str(self.project), self.hub)
            project = ProjectRef.load(target.root, target.name, Path(self._tmp.name) / "backups",
                                      fallback=target.hub_config)
            res = project.config.resources[0]
            ref = next(r for r in get_adapter(res.adapter).discover(project.root, res.cfg) if r.locale == "de")
            before = self.snapshot()
            with self.assertRaises(RefusedWrite) as caught:
                commit_value(project, ref, "bye", "de", "Auf Wiedersehen", owner_provenance(), run_id="t-protected")
            self.assertIn("protected_folder", caught.exception.reasons)
            self.assertEqual(self.snapshot(), before)

    def test_project_list_states_read_only(self):
        """The screens read `protected` from the project list; an approval on record does not clear it."""
        self.check()
        name = self.approve()
        for folder_protected in (False, True):
            with self.protected() if folder_protected else contextlib.nullcontext():
                code, out = self.cli("projects", "list", "--json")
            self.assertEqual(code, 0, out)
            row = next(p for p in json.loads(out)["projects"] if p["name"] == name)
            self.assertEqual((row["protected"], row["migration_approved"]), (folder_protected, True))

    def test_redo_keep_records_real_entries_and_writes_nothing_in_the_project(self):
        """Keep New on journaled redos records each decision in the tool's folder; the project stays byte for byte."""
        from hub.redo import journal  # noqa: PLC0415

        self.check()
        name = self.approve()
        # The entries a real redo leaves behind, written by the journal's own writer.
        for key, old, new in (("bye", "Tschau", "Tschüss"), ("hi", "Hi {name}", "Hallo")):
            journal.add_redo(self.hub, name, run_id="r1", resource=FILE, key=key, locale="de", english=ENGLISH[key],
                             old_value=old, old_engine="nllb", old_source="provenance", new_value=new, model="m")
        with self.protected():
            before = self.snapshot()
            code, out = self.cli("redo", "keep", name)
            self.assertEqual(code, 0, out)
            self.assertEqual([e.decision for e in journal.entries(self.hub, name)], [journal.KEPT, journal.KEPT])
            self.assertEqual(self.snapshot(), before)

    def test_project_list_states_why_read_only(self):
        """`protected_by` names the rule and the folder; a writable project has none."""
        self.check()
        for folder_protected in (False, True):
            with self.protected() if folder_protected else contextlib.nullcontext():
                code, out = self.cli("projects", "list", "--json")
            self.assertEqual(code, 0, out)
            row = next(p for p in json.loads(out)["projects"] if p["name"] == "my_app")
            self.assertEqual(row["protected_by"],
                             {"rule": "variable", "value": str(self.project)} if folder_protected else None)
        import target_paths  # noqa: PLC0415

        self.assertEqual(target_paths.protected_reason(self.project / "saropa_lints" / "x"),
                         {"rule": "name", "value": "saropa_lints"})
        with mock.patch.object(target_paths.data_paths, "protected_folders", return_value=(str(self.project),)):
            self.assertEqual(target_paths.protected_reason(self.project), {"rule": "folder", "value": str(self.project)})

    def test_levels_commands_refuse_a_protected_project(self):
        """Every level action of the command line is refused for a read-only project, approved on record or not."""
        self.check()
        # The approval on record is the case that once slipped through: protection still wins.
        name = self.approve()
        with self.protected():
            before = self.snapshot()
            for action in ("approve", "block", "unblock", "queue", "reject", "clear"):
                code, out = self.cli("levels", action, name, "--apply")
                self.assertEqual(code, 1, f"{action}: {out}")
                self.assertIn("protected", out, action)
            code, out = self.cli("levels", "undo", name, "--action-id", "ab" * 16)
            self.assertEqual(code, 1, out)
            self.assertIn("protected", out)
            self.assertEqual(self.snapshot(), before)

    def test_redo_keep_is_accepted_on_a_protected_project(self):
        """Keep and Keep New write only the tool's journal, so a read-only project takes them and stays unchanged."""
        with self.protected():
            self.check()
            before = self.snapshot()
            code, out = self.cli("redo", "keep", "my_app")
            self.assertEqual(code, 0, out)
            self.assertEqual(self.snapshot(), before)

    def test_level_and_create_paths_refuse_a_protected_root(self):
        """Level records (approve, lock, ...) and new catalog files are refused in a read-only project."""
        from hub.audit import levels as lvl  # noqa: PLC0415
        from hub.cli import _common  # noqa: PLC0415
        from hub.write.commit import ProjectRef, RefusedWrite  # noqa: PLC0415
        from hub.write.create import create_locale_file  # noqa: PLC0415
        from hub.adapters.base import ResourceRef  # noqa: PLC0415

        with self.protected():
            self.check()
            target = _common.resolve_project(str(self.project), self.hub)
            project = ProjectRef.load(target.root, target.name, Path(self._tmp.name) / "backups",
                                      fallback=target.hub_config)
            before = self.snapshot()
            the_plan = lvl.plan("block", lvl.collect(project.root, project.config), reason="x")
            self.assertTrue(the_plan.changes)
            outcome = lvl.apply(the_plan, project, reason="x")
            self.assertEqual((len(outcome.done), len(outcome.refused)), (0, len(the_plan.changes)))
            ref = next(r for r in lvl._refs(project).values())
            new_ref = ResourceRef(**{**ref.__dict__, "path": "lib/l10n/app_fr.arb", "locale": "fr"})
            with self.assertRaises(RefusedWrite):
                create_locale_file(project, new_ref)
            self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
