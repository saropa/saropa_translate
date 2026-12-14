"""The brand layers are stored and read under ONE name, even when a project's registry name differs from its config name.

Why these tests: ``brands accept`` once wrote under the registry name while the parser, the checks and the translate
run read under the config's ``name``, so an accepted word was stored where no reader looked. Here a fake project is
registered under a name that differs from the ``name`` in its own config, and every writer and reader is driven
against it. Also: two names that open the same override file on a case-insensitive disk must not share a list.
Temp hub and temp project only; the developer's real hub folder is never read or written.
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
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub import cli, project_config  # noqa: E402
from hub.cli import brands  # noqa: E402
from hub.settings import register, registry  # noqa: E402
from hub.spans import brand_list, parse  # noqa: E402
from hub.write.commit import ProjectRef  # noqa: E402

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

REGISTRY_NAME = "reg_app"
CONFIG_NAME = "cfg_app"


class MismatchedNameTests(unittest.TestCase):
    """A project registered as ``reg_app`` whose config says ``cfg_app``."""

    def setUp(self) -> None:
        """Own hub folder, own project (config name differs from the registry name), env pointed at the hub."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_brand_layer_name_")
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.hub = base / "hub"
        self.hub.mkdir()
        english = {f"k{i}": f"Open Zorblax {i} in GitHub" for i in range(4)}
        # make_project names the folder and the config alike; the registry gets the different name below.
        self.ref = wp.make_project(base, english, {"de": {k: "x" for k in english}}, name=CONFIG_NAME)
        added = register.add(self.hub, self.ref.root, REGISTRY_NAME)
        self.assertEqual(added.status, register.ADDED)
        # The parser reads the hub folder from the environment, the commands from --settings-dir: same folder.
        patcher = mock.patch.dict(os.environ, {"SAROPA_TRANSLATE_SETTINGS_DIR": str(self.hub)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def cli(self, *argv: str) -> tuple[int, str, str]:
        """``(exit code, stdout, stderr)`` of one brands command line on the temp hub, in English."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "brands", *argv])
            except SystemExit as exc:  # argparse exits on usage errors
                code = int(exc.code or 0)
        return code, out.getvalue(), err.getvalue()

    def doc(self, *argv: str) -> dict:
        """The JSON document of a command that must have succeeded."""
        code, out, err = self.cli(*argv)
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def test_names_really_differ(self) -> None:
        """The fixture is what the other tests claim: registered as one name, configured as another."""
        entry = registry.find(registry.load(self.hub), REGISTRY_NAME)
        self.assertIsNotNone(entry)
        self.assertEqual(project_config.load(entry.path, REGISTRY_NAME).name, CONFIG_NAME)
        target = brands._common.resolve_project(REGISTRY_NAME, self.hub)
        self.assertEqual(target.name, REGISTRY_NAME)
        self.assertEqual(brands.layer_name(target), CONFIG_NAME)

    def test_writers_and_readers_use_one_name(self) -> None:
        """accept, reject, switch-off, list and suggest all use the config name; the registry name is never a key."""
        self.assertTrue(self.doc("accept", REGISTRY_NAME, "Zorblax", "--json")["results"][0]["changed"])
        self.doc("reject", REGISTRY_NAME, "Other", "--json")
        self.doc("switch-off", REGISTRY_NAME, "GitHub", "--json")
        stored = brand_list.state(self.hub)
        self.assertEqual(stored["accepted"], {CONFIG_NAME: ["Zorblax"]})
        self.assertEqual(stored["rejected"], {CONFIG_NAME: ["Other"]})
        self.assertEqual(stored["switched_off"], {CONFIG_NAME: ["GitHub"]})
        # The change document and the list name the same project the layers were stored under.
        again = self.doc("accept", REGISTRY_NAME, "Zorblax", "--json")
        self.assertEqual((again["project"], again["results"][0]["changed"]), (CONFIG_NAME, False))
        listed = self.doc("list", REGISTRY_NAME, "--json")
        self.assertEqual(listed["project"], CONFIG_NAME)
        self.assertEqual(listed["accepted"], ["Zorblax"])
        self.assertEqual(listed["rejected"], ["Other"])
        self.assertIn("Zorblax", listed["effective"])
        self.assertNotIn("GitHub", listed["effective"])
        # suggest excludes the accepted word (a listed term) and reports the config name.
        suggested = self.doc("suggest", REGISTRY_NAME, "--json", "--min-count", "1")
        self.assertEqual(suggested["project"], CONFIG_NAME)
        self.assertNotIn("Zorblax", [s["term"] for s in suggested["suggestions"]])
        # forget (the Undo) removes it under the same name.
        self.doc("forget", REGISTRY_NAME, "Zorblax", "Other", "--json")
        self.assertEqual(brand_list.state(self.hub)["accepted"], {})

    def test_parser_and_runner_lookup_see_the_accepted_term(self) -> None:
        """The runner parses with ``project.config.name``; an accepted word is a dnt span there, a switched-off one is not."""
        self.doc("accept", REGISTRY_NAME, "Zorblax", "--json")
        self.doc("switch-off", REGISTRY_NAME, "GitHub", "--json")
        # The same construction the translate run uses (hub/translate/runner.py _item): ProjectRef.load, then
        # parse(english, profile, config.dnt_terms, project=project.config.name).
        entry = registry.find(registry.load(self.hub), REGISTRY_NAME)
        project = ProjectRef.load(entry.path, REGISTRY_NAME)
        self.assertEqual(project.config.name, CONFIG_NAME)
        parsed = parse("Open Zorblax in GitHub", "generic", project.config.dnt_terms, project=project.config.name)
        dnt = [s.text for s in parsed.items if getattr(s, "kind", "") == "dnt"]
        self.assertEqual(dnt, ["Zorblax"])
        # Reading under the registry name finds nothing: this is the mismatch the writers used to produce.
        wrong = parse("Open Zorblax in GitHub", "generic", project.config.dnt_terms, project=REGISTRY_NAME)
        self.assertEqual([s.text for s in wrong.items if getattr(s, "kind", "") == "dnt"], ["GitHub"])

    def test_unreadable_config_falls_back_to_the_registry_name(self) -> None:
        """A config that cannot be read must not stop a change: the registry name is the config's own default."""
        (self.ref.root / ".saropa" / "translate" / "config.json").write_text("{not json", encoding="utf-8")
        target = brands._common.resolve_project(REGISTRY_NAME, self.hub)
        self.assertEqual(brands.layer_name(target), REGISTRY_NAME)


class StemCollisionTests(unittest.TestCase):
    """Names that map to the same override file stem."""

    def setUp(self) -> None:
        """Own hub folder."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_brand_stem_")
        self.addCleanup(self._tmp.cleanup)
        self.hub = Path(self._tmp.name)

    def test_unsafe_names_share_one_stem_that_has_no_file(self) -> None:
        """Every name safe_name refuses maps to one stem no file carries, so they all read as no override."""
        stems = {brand_list._file_stem(n) for n in ("a/b", "..", "", "x y", "a\nb", "-bad")}
        self.assertEqual(stems, {"-invalid-project-name"})
        folder = self.hub / "settings" / "projects"
        folder.mkdir(parents=True)
        for name in ("a/b", "x y"):
            self.assertEqual(brand_list.effective(brand_list.SCOPE_PARSER, project=name, root=self.hub),
                             brand_list.shipped(brand_list.SCOPE_PARSER))

    def test_safe_names_map_to_themselves(self) -> None:
        """A safe name is its own stem, so two different safe names never share one by mapping."""
        for name in ("saropa.com", "saropa-log-capture", "a_b", "Foo", "foo"):
            self.assertEqual(brand_list._file_stem(name), name)

    def test_case_variant_does_not_read_the_other_projects_file(self) -> None:
        """"Foo" and "foo" are two registry names; on a case-insensitive disk they open one file, which only "foo" owns."""
        folder = self.hub / "settings" / "projects"
        folder.mkdir(parents=True)
        (folder / "foo.json").write_text(json.dumps({"settings": {"do_not_translate": ["Zorblax"]}}), encoding="utf-8")
        parser = brand_list.SCOPE_PARSER
        self.assertIn("Zorblax", brand_list.effective(parser, project="foo", root=self.hub))
        self.assertNotIn("Zorblax", brand_list.effective(parser, project="Foo", root=self.hub))
        # And the other way round, so which name came first on disk does not matter.
        (folder / "foo.json").rename(folder / "tmp.json")
        (folder / "Bar.json").write_text(json.dumps({"settings": {"do_not_translate": ["Quux"]}}), encoding="utf-8")
        self.assertIn("Quux", brand_list.effective(parser, project="Bar", root=self.hub))
        self.assertNotIn("Quux", brand_list.effective(parser, project="bar", root=self.hub))

    def test_decisions_of_case_variants_stay_apart(self) -> None:
        """The stored decisions are keyed by the exact name, so "Foo" and "foo" never share accepted words."""
        brand_list.accept("Foo", "Alpha", root=self.hub)
        brand_list.accept("foo", "Beta", root=self.hub)
        stored = brand_list.state(self.hub)["accepted"]
        self.assertEqual((stored["Foo"], stored["foo"]), (["Alpha"], ["Beta"]))


if __name__ == "__main__":
    unittest.main()
