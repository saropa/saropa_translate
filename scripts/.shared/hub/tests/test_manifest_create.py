"""The VS Code manifest without translations: detection keeps it, and a translation run creates its files.

Why: an extension that declares ten languages but ships only
``package.nls.json`` fails its build, and the hub missed it twice over:
detection dropped a manifest with no (or some) locale files, and a run
refused every value for a file that did not exist (``missing_file``).

Part 1 pins detection: the manifest set is kept with every project language,
in a subfolder extension too; saved settings that leave it out surface it
(view, health note) and are never rewritten; ``add-resource`` adds it to the
tool's copy only.

Part 2 pins creation: only a run passing ``create_missing`` creates a file,
only with a value that passed every check (never an English copy), never in
a protected project, recorded as absent in the backup so a restore removes
it; the dry run lists the files and writes nothing. Every run uses the
scripted fake backend; no model is contacted.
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

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402
from hub import adapters, cli, project_config  # noqa: E402
from hub.audit import run as audit_run  # noqa: E402
from hub.cli import run as run_cli  # noqa: E402
from hub.engines import settings as es  # noqa: E402
from hub.engines.fake import FakeBackend  # noqa: E402
from hub.health import check as health_check  # noqa: E402
from hub.health import project as health_project  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.project_config import detect  # noqa: E402
from hub.settings import paths  # noqa: E402
from hub.translate import runner  # noqa: E402
from hub.translate.ladder import LadderEngine  # noqa: E402
from hub.write import commit  # noqa: E402

MANIFEST = {"cmd.open": "Open the panel", "cmd.save": "Save the report"}
BUNDLE = {"Hello": "Hello"}
ENGLISH = {"a": "Open {0}", "b": "Save", "c": "Close the window", "d": "Delete {0} now"}
MODEL = "fake-model:9b"


def _write(path: Path, data: object) -> None:
    """A JSON file, parents created."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _tree(root: Path) -> dict[str, bytes]:
    """Every file under *root* with its bytes, to prove what was (not) written."""
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def _extension(root: Path, *, nls: tuple[str, ...] = ()) -> Path:
    """An extension: package.json, the manifest (with *nls* translations) and a de + pt-br bundle."""
    _write(root / "package.json", {"name": "x", "engines": {"vscode": "^1.90.0"}, "l10n": "./l10n"})
    _write(root / "package.nls.json", MANIFEST)
    for tag in nls:
        _write(root / f"package.nls.{tag}.json", {"cmd.open": f"Open [{tag}]"})
    _write(root / "l10n/bundle.l10n.json", BUNDLE)
    _write(root / "l10n/bundle.l10n.de.json", {"Hello": "Hallo"})
    _write(root / "l10n/bundle.l10n.pt-br.json", {"Hello": "Olá"})
    return root


class _Temp(unittest.TestCase):
    """A temporary folder, English messages."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """The temp folder."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_manifest_test_")
        self.tmp = Path(self._tmp.name).resolve()

    def tearDown(self):
        """Remove it."""
        self._tmp.cleanup()


# ---- Part 1: detection --------------------------------------------------------------------


class DetectTests(_Temp):
    """The manifest set is kept and targets every project language."""

    def manifest(self, data: dict) -> dict:
        """The manifest resource of a built config."""
        return next(r for r in data["resources"] if r["adapter"] == "vscode_nls")

    def test_manifest_without_translations_is_kept(self):
        """Zero package.nls.<tag>.json: still configured, every language, VS Code's lower-case file names."""
        root = _extension(self.tmp / "ext")
        data = detect.build_config("ext", detect.detect(root))
        entry = self.manifest(data)
        self.assertEqual(data["locales"], ["de", "pt-BR"])
        # No own list: the resource takes every project language.
        self.assertNotIn("locales", entry)
        self.assertEqual(entry["file_tags"], {"pt-BR": "pt-br"})
        cfg = project_config.parse(data, "ext")
        refs = adapters.get("vscode_nls").discover(root, next(r for r in cfg.resources if r.adapter == "vscode_nls").cfg)
        self.assertEqual(sorted(r.path for r in refs if not r.is_source),
                         ["package.nls.de.json", "package.nls.pt-br.json"])

    def test_missing_files_reach_the_audit(self):
        """With the manifest configured, each missing file is the audit's locale_file_missing finding."""
        root = _extension(self.tmp / "ext")
        cfg = project_config.parse(detect.build_config("ext", detect.detect(root)), "ext")
        found = audit_run.audit_project(root, cfg)["config_findings"]
        missing = sorted(f["evidence"] for f in found if f["rule_id"] == audit_run.MISSING_FILE_RULE)
        self.assertEqual(missing, ["package.nls.de.json", "package.nls.pt-br.json"])

    def test_partial_manifest_is_not_narrowed(self):
        """One manifest translation: the set still targets pt-BR (the bundle's other language)."""
        root = _extension(self.tmp / "ext", nls=("de",))
        entry = self.manifest(detect.build_config("ext", detect.detect(root)))
        self.assertNotIn("locales", entry)
        self.assertEqual(entry["file_tags"], {"pt-BR": "pt-br"})

    def test_other_sets_still_narrow(self):
        """Only the manifest is widened: a bundle with fewer languages keeps its own list."""
        root = _extension(self.tmp / "ext", nls=("de", "fr"))
        data = detect.build_config("ext", detect.detect(root))
        bundle = next(r for r in data["resources"] if r["adapter"] == "vscode_l10n_bundle")
        self.assertEqual(bundle["locales"], ["de", "pt-BR"])
        self.assertNotIn("locales", self.manifest(data))

    def test_manifest_in_an_extension_subfolder(self):
        """A repository with the extension in extension/: the manifest is found there."""
        _extension(self.tmp / "repo" / "extension")
        found = {d.adapter: d for d in detect.detect(self.tmp / "repo")}
        self.assertEqual(found["vscode_nls"].source, "extension/package.nls.json")
        self.assertEqual(found["vscode_nls"].pattern, "extension/package.nls.{file_tag}.json")

    def test_stray_manifest_in_a_subfolder_is_ignored(self):
        """A package.nls.json in a folder that is no extension (no VS Code package.json) is not one."""
        _write(self.tmp / "p/docs/package.nls.json", MANIFEST)
        _write(self.tmp / "p/docs/package.nls.de.json", MANIFEST)
        self.assertEqual(detect.detect(self.tmp / "p"), [])

    def test_english_only_manifest_gives_no_config(self):
        """No second language anywhere: nothing tells which files are missing, so no config."""
        _write(self.tmp / "e/package.json", {"engines": {"vscode": "^1.90.0"}})
        _write(self.tmp / "e/package.nls.json", MANIFEST)
        self.assertIsNone(detect.build_config("e", detect.detect(self.tmp / "e")))


class SavedSettingsTests(_Temp):
    """Saved settings without the manifest: shown and explained, never rewritten."""

    def setUp(self):
        """An extension whose saved settings list only the bundle."""
        super().setUp()
        self.hub = self.tmp / "hub"
        self.root = _extension(self.tmp / "ext")
        _write(self.root / ".saropa/translate/config.yaml",
               {"schema": "project-config.v1", "name": "ext", "locales": ["de", "pt-BR"],
                "resources": [{"name": "bundle", "adapter": "vscode_l10n_bundle", "source": "l10n/bundle.l10n.json",
                               "pattern": "l10n/bundle.l10n.{file_tag}.json", "file_tags": {"pt-BR": "pt-br"}}]})

    def cli(self, *argv: str) -> tuple[int, dict | None]:
        """``(exit code, document)`` of one projconf command line."""
        out = io.StringIO()
        line = ["--ui-locale", "en", "--settings-dir", str(self.hub), "projconf", str(self.root), *argv]
        # add-resource keeps a backup for its Undo (plan 9.8): always in the temp folder, never %LOCALAPPDATA%.
        if argv and argv[0] == "change":
            line += ["--backup-root", str(self.tmp / "backups")]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(line)
        return code, json.loads(out.getvalue()) if out.getvalue() else None

    def test_view_lists_the_manifest_with_the_next_step(self):
        """show names the left-out manifest and the command that adds it; nothing is written."""
        before = _tree(self.tmp)
        code, doc = self.cli("show", "--json")
        self.assertEqual(code, 0)
        unlisted = doc["detected"]["unlisted"]
        self.assertEqual([u["file"] for u in unlisted], ["package.nls.json"])
        self.assertIn("--op add-resource --value package.nls.json", unlisted[0]["next"])
        # The manifest is a companion, never offered as "the English file" instead of the bundle.
        self.assertEqual(doc["detected"]["candidates"], [])
        self.assertEqual(_tree(self.tmp), before)

    def test_health_note_says_what_to_do(self):
        """The settings check (health --doctor) carries a red note with the next step."""
        found = health_project.find(self.hub, self.root)
        notes = health_check._manifest_notes(found)  # noqa: SLF001 - the note builder itself
        self.assertEqual([(n["rule_id"], n["severity"], n["evidence"]) for n in notes],
                         [(health_check.MANIFEST_NOT_LISTED, "high", "package.nls.json")])
        self.assertIn("Add to Settings", notes[0]["detail"])

    def test_add_resource_changes_only_the_tool_copy(self):
        """add-resource puts the manifest into the tool's copy with every language; the project is untouched."""
        project_before = _tree(self.root)
        code, doc = self.cli("change", "--op", "add-resource", "--value", "package.nls.json", "--json")
        self.assertEqual(code, 0, doc)
        self.assertTrue(doc["applied"])
        self.assertEqual(doc["view"]["detected"]["unlisted"], [])
        held = json.loads(paths.hub_config_file(self.hub, "ext").read_text(encoding="utf-8"))
        entry = next(r for r in held["resources"] if r["adapter"] == "vscode_nls")
        self.assertEqual((entry["source"], entry["file_tags"]), ("package.nls.json", {"pt-BR": "pt-br"}))
        self.assertNotIn("locales", entry)
        self.assertEqual(_tree(self.root), project_before)
        # The project has its own settings file, which the check reads first: a save is still needed.
        self.assertTrue(doc["needs_save"])
        # A second add is "already so", not a duplicate resource.
        _code, again = self.cli("change", "--op", "add-resource", "--value", "package.nls.json", "--json")
        self.assertFalse(again["applied"])
        self.assertEqual(again["refused"], [])
        # Still only in the tool's copy, so still not done.
        self.assertTrue(again["needs_save"])

    def test_add_resources_is_one_change_with_one_undo(self):
        """Plan 9.8: add-resources adds several files in one change, names its run, and Undo removes them again."""
        _write(self.root / "sub/package.json", {"engines": {"vscode": "^1.90.0"}})
        _write(self.root / "sub/package.nls.json", MANIFEST)
        _write(self.root / "sub/package.nls.de.json", MANIFEST)
        files = [u["file"] for u in self.cli("show", "--json")[1]["detected"]["unlisted"]]
        self.assertGreaterEqual(len(files), 1)
        copy = paths.hub_config_file(self.hub, "ext")
        self.assertFalse(copy.exists())
        code, doc = self.cli("change", "--op", "add-resources", "--value", "\n".join(files), "--json")
        self.assertEqual((code, doc["applied"]), (0, True), doc)
        self.assertTrue(doc["backup_run"].startswith("projconf-change-"))
        self.assertEqual(doc["view"]["detected"]["unlisted"], [])
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "restore", "ext", "--run",
                             doc["backup_run"], "--apply", "--json", "--backup-root", str(self.tmp / "backups")])
        self.assertEqual((code, json.loads(out.getvalue())["refused_reason"]), (0, None))
        # The copy did not exist before the change, so Undo removes it: every file is left out again.
        self.assertFalse(copy.exists())
        self.assertEqual([u["file"] for u in self.cli("show", "--json")[1]["detected"]["unlisted"]], files)

    def test_add_resources_refuses_the_whole_list_for_one_bad_file(self):
        """One file the tool did not report refuses the change: nothing is added, no backup run is named."""
        code, doc = self.cli("change", "--op", "add-resources", "--value", "package.nls.json\nl10n/missing.json", "--json")
        self.assertEqual((code, doc["applied"], doc.get("backup_run")), (1, False, None))
        self.assertFalse(paths.hub_config_file(self.hub, "ext").exists())

    def test_add_resource_refuses_other_files(self):
        """Only a left-out manifest can be added; any other path is refused and nothing is kept."""
        code, doc = self.cli("change", "--op", "add-resource", "--value", "l10n/missing.json", "--json")
        self.assertEqual(code, 1)
        self.assertEqual(doc["refused"][0]["reason_key"], "projconf.refused.invalid_value")
        self.assertFalse(paths.hub_config_file(self.hub, "ext").exists())


# ---- Part 2: creating locale files in a translation run -----------------------------------


class _RunCase(_Temp):
    """The WS09 synthetic bundle with de (one value) and fr (no file yet)."""

    def setUp(self):
        """The project, a hub folder and a backup folder in the temp dir."""
        super().setUp()
        self.project = wp.make_project(self.tmp, ENGLISH, {"de": {"b": "Speichern"}, "fr": None})
        self.hub = self.tmp / "hub"
        self.backups = self.tmp / "backups"
        self.fr = Path(self.project.root) / wp.ref("fr").path

    def plan(self):
        """A plan of the fr strings with a fixed model."""
        return runner.plan_run(self.project, locales=["fr"], settings=es.resolve({}), model_for=lambda _l: MODEL)

    def cli(self, *args, project: str | None = None):
        """Run ``run`` on the project; returns (exit code, stdout, stderr)."""
        return wp.run_cli(run_cli, ["--settings-dir", str(self.hub), project or str(self.project.root),
                                    "--backup-root", str(self.backups), *args])


class CommitCreateTests(_RunCase):
    """commit_value creates a file only when asked, only with a checked value."""

    def test_without_create_missing_the_file_is_refused(self):
        """Every other writer (set, import) still refuses a missing file."""
        with self.assertRaises(commit.RefusedWrite) as caught:
            commit.commit_value(self.project, wp.ref("fr"), "b", "fr", "Enregistrer", wp.engine(), run_id="r-off")
        self.assertEqual(caught.exception.reasons, [commit.MISSING_FILE])
        self.assertFalse(self.fr.exists())
        # The refusal still opened the run; left open it shows up in later tests of the same process.
        commit.end_run("r-off")

    def test_first_checked_value_creates_the_file(self):
        """The file is born holding the value; the backup records it as absent; run end verifies it."""
        done = commit.commit_value(self.project, wp.ref("fr"), "b", "fr", "Enregistrer", wp.engine(),
                                   run_id="r-new", create_missing=True)
        self.assertTrue(done.changed)
        self.assertEqual(wp.locale_values(self.project, "fr"), {"b": "Enregistrer"})
        manifest = json.loads(next(self.backups.rglob("manifest.json")).read_text(encoding="utf-8"))
        self.assertEqual(manifest["absent"], [wp.ref("fr").path])
        self.assertTrue(commit.end_run("r-new").ok)

    def test_english_copy_creates_nothing(self):
        """An English copy is refused before any byte is written: no stand-in file."""
        with self.assertRaises(commit.RefusedWrite) as caught:
            commit.commit_value(self.project, wp.ref("fr"), "b", "fr", "Save", wp.engine(), run_id="r-copy",
                                create_missing=True)
        self.assertIn(commit.ENGLISH_COPY, caught.exception.reasons)
        self.assertFalse(self.fr.exists())
        commit.end_run("r-copy")

    def test_protected_project_is_refused(self):
        """A protected project is refused first, create_missing or not; nothing appears."""
        with mock.patch.dict(os.environ, {"SAROPA_TRANSLATE_PROTECTED": str(self.project.root)}):
            with self.assertRaises(commit.RefusedWrite) as caught:
                commit.commit_value(self.project, wp.ref("fr"), "b", "fr", "Enregistrer", wp.engine(),
                                    run_id="r-prot", create_missing=True)
        self.assertEqual(caught.exception.reasons, [commit.PROTECTED_FOLDER])
        self.assertFalse(self.fr.exists())

    def test_restore_removes_a_created_file(self):
        """A created file that no longer reads at run end is removed (its pre-run state)."""
        commit.commit_value(self.project, wp.ref("fr"), "b", "fr", "Enregistrer", wp.engine(),
                            run_id="r-undo", create_missing=True)
        self.fr.write_text("{ not json", encoding="utf-8")
        report = commit.end_run("r-undo")
        self.assertFalse(report.ok)
        self.assertFalse(self.fr.exists())


class _LoadingBackend(FakeBackend):
    """The fake backend with the load and unload steps run_models calls (no model, no socket)."""

    def __init__(self, script=("ok",)):
        """Scripted answers."""
        super().__init__(list(script))

    def prepare(self, model, num_ctx, keep_alive):
        """Every load succeeds at the asked context size."""
        return num_ctx

    def finish(self):
        """Nothing to unload."""


class RunCreateTests(_RunCase):
    """The run path: execute and run_models on the fake; the dry run writes nothing."""

    def test_execute_without_create_missing_refuses(self):
        """The old behavior stays the default of execute: every fr value is refused, no file."""
        report = runner.execute(self.plan(), LadderEngine(FakeBackend(["ok"])), run_id="run-off")
        self.assertEqual(report.counts(), {runner.REFUSED: 4})
        self.assertFalse(self.fr.exists())

    def test_run_models_creates_and_fills_the_file(self):
        """run (run_models) creates fr and writes every translation into it."""
        with contextlib.redirect_stdout(io.StringIO()):
            code = run_cli.run_models(self.plan(), es.resolve({}), _LoadingBackend(), "run-create-1")
        self.assertEqual(code, run_cli.EXIT_OK)
        values = wp.locale_values(self.project, "fr")
        self.assertEqual(sorted(values), ["a", "b", "c", "d"])
        # Real (fake-engine) translations, never the English text.
        self.assertTrue(all(values[k] != ENGLISH[k] for k in values))

    def test_parked_strings_create_no_file(self):
        """Every string fails its checks: nothing passed, so no file is created."""
        # An empty answer: an English copy of a short string is accepted after two asks, so "echo" would pass.
        with contextlib.redirect_stdout(io.StringIO()):
            run_cli.run_models(self.plan(), es.resolve({}), _LoadingBackend(["empty"]), "run-create-2")
        self.assertFalse(self.fr.exists())

    def test_dry_run_lists_files_and_writes_nothing(self):
        """The dry run (text and JSON) names the file a real run would create; no byte changes."""
        before = _tree(self.tmp)
        code, out, err = self.cli("--locale", "fr", "--model", MODEL, "--dry-run")
        self.assertEqual(code, run_cli.EXIT_OK, err)
        self.assertIn("new file l10n/bundle.l10n.fr.json [fr]", out)
        self.assertIn("locale files to create: 1", out)
        code, out, _err = self.cli("--locale", "fr", "--model", MODEL, "--dry-run", "--json")
        self.assertEqual(json.loads(out)["would_create"], [{"path": "l10n/bundle.l10n.fr.json", "locale": "fr"}])
        self.assertEqual(_tree(self.tmp), before)

    def test_real_run_needs_approval_and_go_ahead(self):
        """Unapproved, then approved without the owner's go-ahead: refused both times, no file."""
        before = _tree(self.tmp)
        name = wp.approve(self.hub, self.project, approved=False)
        code, _out, err = self.cli("--locale", "fr", "--model", MODEL, project=name)
        self.assertEqual(code, run_cli.EXIT_USAGE)
        self.assertIn("not approved yet", err)
        name = wp.approve(self.hub, self.project)
        code, _out, err = self.cli("--locale", "fr", "--model", MODEL, project=name)
        self.assertEqual(code, run_cli.EXIT_USAGE)
        self.assertIn("Run refused", err)
        self.assertFalse(self.fr.exists())
        # Only the tool's own data folder (the registration) changed.
        self.assertEqual({k: v for k, v in _tree(self.tmp).items() if not k.startswith("hub/")}, before)


if __name__ == "__main__":
    unittest.main()
