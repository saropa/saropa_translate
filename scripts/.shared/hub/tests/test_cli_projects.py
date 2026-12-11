"""``projects add|list``: project registration (registry plus a first hub config).

Why these tests: registration is the first thing the owner runs on the PC,
so its rules are pinned on temp folders: catalogs are found from file names
alone (ARB, package.nls, l10n bundles, locale JSON folders) with file tags
mapped to hub tags; the written config passes the schema and the audit
reads it; a project is never approved for migration by registering; an
existing config and other registry entries are never overwritten; a
damaged registry stops the command instead of being replaced; build and
dependency folders are not searched.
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

from hub import cli, project_config  # noqa: E402
from hub.project_config import detect  # noqa: E402
from hub.settings import register, registry  # noqa: E402


def _write(path: Path, data: object) -> None:
    """A JSON file, parents created."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


class _Folders(unittest.TestCase):
    """A temp hub root and a temp project with ARB, nls and bundle catalogs."""

    def setUp(self):
        """Project ``app``: ARB de and pt_BR, package.nls zh-cn, bundle fr; a VS Code package.json."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_projects_test_")
        base = Path(self._tmp.name)
        self.root = base / "hub"
        self.project = base / "app"
        _write(self.project / "lib/l10n/app_en.arb", {"@@locale": "en", "hello": "Hello"})
        _write(self.project / "lib/l10n/app_de.arb", {"@@locale": "de", "hello": "Hallo"})
        _write(self.project / "lib/l10n/app_pt_BR.arb", {"@@locale": "pt_BR", "hello": "Olá"})
        _write(self.project / "package.nls.json", {"cmd.title": "Run"})
        _write(self.project / "package.nls.zh-cn.json", {"cmd.title": "运行"})
        _write(self.project / "l10n/bundle.l10n.json", {"Open": "Open"})
        _write(self.project / "l10n/bundle.l10n.fr.json", {"Open": "Ouvrir"})
        _write(self.project / "package.json", {"engines": {"vscode": "^1.90.0"}})

    def tearDown(self):
        """Remove the temp folders."""
        self._tmp.cleanup()

    def cli(self, *argv: str) -> tuple[int, str, str]:
        """Run the CLI in English against this hub root."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.root), *argv])
            except SystemExit as exc:
                code = int(exc.code or 0)
        return code, out.getvalue(), err.getvalue()

    def config(self) -> dict:
        """The written project config."""
        return json.loads((self.project / ".saropa/translate/config.yaml").read_text(encoding="utf-8"))


class DetectTests(_Folders):
    """Catalog detection from file names."""

    def test_hub_tags(self):
        """File tags become hub tags: language lower, script title, region upper."""
        self.assertEqual(detect.hub_tag("pt_BR"), "pt-BR")
        self.assertEqual(detect.hub_tag("zh-cn"), "zh-CN")
        self.assertEqual(detect.hub_tag("zh_hant_tw"), "zh-Hant-TW")
        self.assertEqual(detect.hub_tag("es-419"), "es-419")
        self.assertEqual(detect.hub_tag("de"), "de")

    def test_layouts_found(self):
        """ARB, package.nls and the l10n bundle, each with its locales and file tags."""
        found = {d.adapter: d for d in detect.detect(self.project)}
        self.assertEqual(set(found), {"arb", "vscode_nls", "vscode_l10n_bundle"})
        self.assertEqual(found["arb"].pattern, "lib/l10n/app_{file_tag}.arb")
        self.assertEqual(found["arb"].locales, {"de": "de", "pt-BR": "pt_BR"})
        self.assertEqual(found["vscode_nls"].locales, {"zh-CN": "zh-cn"})
        self.assertEqual(found["vscode_l10n_bundle"].source, "l10n/bundle.l10n.json")

    def test_locale_json_folder(self):
        """en.json with locale siblings: vscode_en_json in an extension, web_json elsewhere."""
        _write(self.project / "src/i18n/locales/en.json", {"a": "A"})
        _write(self.project / "src/i18n/locales/ja.json", {"a": "エー"})
        found = {d.adapter: d for d in detect.detect(self.project)}
        self.assertEqual(found["vscode_en_json"].pattern, "src/i18n/locales/{file_tag}.json")
        (self.project / "package.json").unlink()
        self.assertIn("web_json", {d.adapter for d in detect.detect(self.project)})

    def test_lone_en_json_ignored(self):
        """An en.json with no locale file beside it is not taken for a catalog folder."""
        _write(self.project / "data/en.json", {"a": "A"})
        self.assertNotIn("web_json", {d.adapter for d in detect.detect(self.project)})

    def test_build_and_dependency_folders_skipped(self):
        """Catalog copies under node_modules or build are not the project's catalogs."""
        _write(self.project / "node_modules/pkg/lib/x_en.arb", {})
        _write(self.project / "node_modules/pkg/lib/x_de.arb", {})
        _write(self.project / "build/lib/y_en.arb", {})
        _write(self.project / "build/lib/y_de.arb", {})
        sources = [d.source for d in detect.detect(self.project)]
        self.assertFalse([s for s in sources if s.startswith(("node_modules", "build"))])

    def test_config_valid(self):
        """The built config passes the schema; resources narrow the project locales."""
        data = detect.build_config("app", detect.detect(self.project))
        cfg = project_config.parse(data, "app")
        self.assertEqual(cfg.locales, ("de", "fr", "pt-BR", "zh-CN"))
        by_name = {r.name: r for r in cfg.resources}
        self.assertEqual(by_name["app"].locales, ("de", "pt-BR"))
        self.assertEqual(by_name["app"].cfg["file_tags"], {"pt-BR": "pt_BR"})

    def test_no_locale_files_no_config(self):
        """English with no locale file gives no config (a resource needs a target)."""
        bare = Path(self._tmp.name) / "bare"
        _write(bare / "lib/l10n/app_en.arb", {})
        self.assertIsNone(detect.build_config("bare", detect.detect(bare)))


class AddTests(_Folders):
    """Registry and config writes."""

    def test_add_writes_registry_and_config(self):
        """A new project: registry entry not approved and not in background runs, config written, the audit reads it."""
        result = register.add(self.root, self.project)
        self.assertEqual((result.status, result.config), (register.ADDED, register.CONFIG_WRITTEN))
        [entry] = registry.load(self.root)
        self.assertEqual((entry.name, entry.active, entry.migration_approved), ("app", False, False))
        self.assertEqual(entry.path, self.project.resolve())
        self.assertTrue((self.root / "registry.yaml").is_file())
        loaded = project_config.load(self.project, "app")
        self.assertEqual({r.adapter for r in loaded.resources}, {"arb", "vscode_nls", "vscode_l10n_bundle"})
        code, out, _ = self.cli("audit", "app", "--stdout")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["projects"][0]["name"], "app")

    def test_hub_config_writes_nothing_into_the_project(self):
        """--hub-config: the audit works, the project is byte for byte unchanged; a later add saves."""
        before = {p: p.read_bytes() for p in self.project.rglob("*") if p.is_file()}
        code, _, _ = self.cli("projects", "add", str(self.project), "--hub-config")
        self.assertEqual(code, 0)
        self.assertTrue((self.root / "project_configs" / "app.json").is_file())
        code, out, _ = self.cli("audit", "app", "--stdout")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["projects"][0]["name"], "app")
        self.assertEqual({p: p.read_bytes() for p in self.project.rglob("*") if p.is_file()}, before)
        # Fix: the plain add wrote the project's own config file, though a project is never approved
        # when registered. It now writes nothing into the project either; projconf save --apply saves.
        self.assertEqual(self.cli("projects", "add", str(self.project))[0], 0)
        self.assertEqual({p: p.read_bytes() for p in self.project.rglob("*") if p.is_file()}, before)
        self.assertFalse((self.project / ".saropa/translate").exists())

    def test_catalogs_untouched(self):
        """Registering changes no catalog byte."""
        before = {p: p.read_bytes() for p in self.project.rglob("*.*")}
        register.add(self.root, self.project)
        self.assertEqual({p: p.read_bytes() for p in before}, before)

    def test_second_add_is_unchanged(self):
        """The same folder again: already registered, registry and config unchanged."""
        register.add(self.root, self.project)
        reg = (self.root / "registry.yaml").read_bytes()
        cfg = (self.project / ".saropa/translate/config.yaml").read_bytes()
        result = register.add(self.root, self.project, "other_name")
        self.assertEqual((result.status, result.name, result.config), (register.ALREADY, "app", register.CONFIG_KEPT))
        self.assertEqual((self.root / "registry.yaml").read_bytes(), reg)
        self.assertEqual((self.project / ".saropa/translate/config.yaml").read_bytes(), cfg)

    def test_existing_config_kept(self):
        """A hand-written config is never overwritten; its problems are reported."""
        path = self.project / ".saropa/translate/config.yaml"
        _write(path, {"schema": "project-config.v1", "resources": []})
        before = path.read_bytes()
        result = register.add(self.root, self.project)
        self.assertEqual((result.status, result.config), (register.ADDED, register.CONFIG_INVALID))
        self.assertTrue(any("resources" in p for p in result.problems))
        self.assertEqual(path.read_bytes(), before)

    def test_other_entries_kept(self):
        """Existing entries and fields of the registry survive an add, approvals included."""
        _write(self.root / "registry.json", {"schema": "registry.v1", "schedule": {"window": "overnight"},
                                             "projects": {"old": {"path": str(self.root), "migration_approved": True}}})
        register.add(self.root, self.project)
        data = json.loads((self.root / "registry.json").read_text(encoding="utf-8"))
        self.assertEqual(data["schedule"], {"window": "overnight"})
        self.assertTrue(data["projects"]["old"]["migration_approved"])
        self.assertIn("app", data["projects"])
        self.assertFalse((self.root / "registry.yaml").exists())

    def test_name_clash_refused(self):
        """A name registered for another folder is refused, nothing written."""
        _write(self.root / "registry.json", {"schema": "registry.v1",
                                             "projects": {"app": {"path": str(self.root)}}})
        result = register.add(self.root, self.project)
        self.assertEqual(result.status, register.REFUSED)
        self.assertFalse((self.project / ".saropa/translate").exists())

    def test_damaged_registry_stops(self):
        """A registry that is not JSON raises and is left as it is."""
        (self.root).mkdir(parents=True)
        (self.root / "registry.yaml").write_text("projects: [", encoding="utf-8")
        with self.assertRaises(registry.RegistryError):
            register.add(self.root, self.project)
        self.assertEqual((self.root / "registry.yaml").read_text(encoding="utf-8"), "projects: [")


class CliTests(_Folders):
    """``projects add|list`` on the command line."""

    def test_add_then_list(self):
        """add prints each catalog set; list shows the project as not approved."""
        code, out, err = self.cli("projects", "add", str(self.project))
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Registered app", out)
        self.assertIn("app: arb, locales de, pt-BR", out)
        code, out, _ = self.cli("projects", "list")
        self.assertEqual(code, 0)
        self.assertIn("app: ", out)
        self.assertIn("migration not approved", out)

    def test_several_folders_and_failures(self):
        """Several folders in one run; a missing folder or one with no catalogs gives exit 1."""
        empty = Path(self._tmp.name) / "empty"
        empty.mkdir()
        code, out, err = self.cli("projects", "add", str(self.project), str(empty),
                                  str(Path(self._tmp.name) / "missing"))
        self.assertEqual(code, 1)
        self.assertIn("Registered app", out)
        self.assertIn("Registered empty", out)
        self.assertIn("written by hand", out)
        self.assertIn("not a folder", err)

    def test_name_with_several_folders_refused(self):
        """--name names one project; with two folders it is a usage error."""
        code, _, err = self.cli("projects", "add", str(self.project), str(self.project), "--name", "x")
        self.assertEqual(code, 2)
        self.assertIn("--name", err)

    def test_list_empty(self):
        """No registry: a hint how to add one."""
        code, out, _ = self.cli("projects", "list")
        self.assertEqual(code, 0)
        self.assertIn("projects add", out)


class RegistryFieldTests(_Folders):
    """Settings UI plan step 8: ``projects set-active`` and ``set-locales`` (rows E1 and E3).

    Why: both write only the tool's own registry (never the project and never the approval), and a tag that
    is not a target language is refused rather than saved as a limit that matches nothing.
    """

    def setUp(self):
        """Register the project first."""
        super().setUp()
        self.assertEqual(self.cli("projects", "add", str(self.project))[0], 0)

    def entry(self) -> dict:
        """The project's row of ``projects list --json``."""
        code, out, _ = self.cli("projects", "list", "--json")
        self.assertEqual(code, 0)
        return json.loads(out)["projects"][0]

    def test_active_and_locales_round_trip(self):
        """Off, then on; a limit, then every language; the approval never changes."""
        before = sorted(p.as_posix() for p in self.project.rglob("*"))
        self.assertEqual(self.cli("projects", "set-active", "app", "off")[0], 0)
        self.assertFalse(self.entry()["active"])
        self.assertEqual(self.cli("projects", "set-active", "app", "on")[0], 0)
        self.assertTrue(self.entry()["active"])
        self.assertEqual(self.cli("projects", "set-locales", "app", "de", "pt-BR")[0], 0)
        self.assertEqual(self.entry()["locales"], ["de", "pt-BR"])
        code, out, _ = self.cli("projects", "set-locales", "app")
        self.assertEqual((code, self.entry()["locales"]), (0, []))
        self.assertIn("every language", out)
        self.assertFalse(self.entry()["migration_approved"])
        self.assertEqual(sorted(p.as_posix() for p in self.project.rglob("*")), before)

    def test_refusals(self):
        """An unknown project is a usage error; English or a non-tag is refused with nothing written."""
        self.assertEqual(self.cli("projects", "set-active", "nope", "on")[0], 2)
        code, _, err = self.cli("projects", "set-locales", "app", "en", "x y")
        self.assertEqual(code, 1)
        self.assertIn("en, x y", err)
        self.assertEqual(self.entry()["locales"], [])


class OrderTests(_Folders):
    """Owner ruling (central Setup > Projects page): ``projects move`` sets the priority order.

    Why: background and idle jobs are queued in this order, so ``registry.load`` and ``projects list`` must
    return it, a move must keep every other field, and an end of the list or an unknown name changes nothing.
    """

    def setUp(self):
        """Register three folders: app, beta and gamma (by name before any move)."""
        super().setUp()
        for name in ("beta", "gamma"):
            folder = self.project.parent / name
            _write(folder / "lib/l10n/app_en.arb", {"@@locale": "en", "hello": "Hello"})
            _write(folder / "lib/l10n/app_de.arb", {"@@locale": "de", "hello": "Hallo"})
            self.assertEqual(self.cli("projects", "add", str(folder))[0], 0)
        self.assertEqual(self.cli("projects", "add", str(self.project))[0], 0)

    def names(self) -> list[str]:
        """Names and ranks of ``projects list --json``, in list order."""
        code, out, _ = self.cli("projects", "list", "--json")
        self.assertEqual(code, 0)
        rows = json.loads(out)["projects"]
        # The rank is the list position, 1 first: the screen shows it without counting itself.
        self.assertEqual([r["rank"] for r in rows], list(range(1, len(rows) + 1)))
        return [r["name"] for r in rows]

    def test_name_order_until_moved(self):
        """No order yet: by name. Moving gamma up twice puts it first; the registry keeps the order."""
        self.assertEqual(self.names(), ["app", "beta", "gamma"])
        self.assertEqual(self.cli("projects", "move", "gamma", "up")[0], 0)
        code, out, _ = self.cli("projects", "move", "gamma", "up")
        self.assertEqual(code, 0)
        self.assertIn("gamma, app, beta", out)
        self.assertEqual([p.name for p in registry.load(self.root)], ["gamma", "app", "beta"])
        # A move never touches the other fields.
        self.assertEqual([p.active for p in registry.load(self.root)], [False, False, False])

    def test_ends_and_unknown_names(self):
        """Up from the top and down from the bottom change nothing; an unknown name is a usage error."""
        self.assertEqual(self.cli("projects", "move", "app", "up")[0], 0)
        self.assertEqual(self.cli("projects", "move", "gamma", "down")[0], 0)
        self.assertEqual(self.names(), ["app", "beta", "gamma"])
        self.assertEqual(self.cli("projects", "move", "nope", "up")[0], 2)

    def test_stale_and_new_names(self):
        """A listed name no longer registered is skipped; a project added later goes after the listed ones."""
        self.cli("projects", "move", "gamma", "up")
        target = self.root / "registry.yaml"
        data = json.loads(target.read_text(encoding="utf-8"))
        data["order"] = ["gone", "gamma", "beta"]
        target.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.names(), ["gamma", "beta", "app"])


if __name__ == "__main__":
    unittest.main()
