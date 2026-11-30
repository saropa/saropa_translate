"""``_common.resolve_project`` and ``ProjectRef.load`` for a project kept only in the tool's data folder.

``health`` registers the open folder and keeps its settings in
``<data>/project_configs/<name>.json``; the project gets no
``.saropa-translate/`` of its own. The screens then pass that folder to
commands such as ``redo attention``, which used to refuse it.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.cli import _common  # noqa: E402
from hub.settings import paths  # noqa: E402
from hub.write.commit import ProjectRef  # noqa: E402


class ResolveRegisteredFolderTests(unittest.TestCase):
    """A registered folder without its own settings folder is that registered project."""

    def setUp(self):
        """A hub with one registered project whose settings live only in the hub."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_resolve_test_")
        base = Path(self._tmp.name)
        self.hub = base / "hub"
        self.folder = base / "proj"
        (self.folder / "lib" / "l10n").mkdir(parents=True)
        (self.folder / "lib" / "l10n" / "app_en.arb").write_text('{"hello": "Hello"}', encoding="utf-8")
        (self.folder / "lib" / "l10n" / "app_de.arb").write_text('{"hello": "Hallo"}', encoding="utf-8")
        self.hub.mkdir()
        registry_doc = {"schema": "registry.v1", "projects": {"proj": {"path": str(self.folder), "active": True}}}
        (self.hub / "registry.yaml").write_text(json.dumps(registry_doc), encoding="utf-8")
        copy = paths.hub_config_file(self.hub, "proj")
        copy.parent.mkdir(parents=True)
        copy.write_text(json.dumps({"schema": "project-config.v1", "name": "proj", "locales": ["de"], "resources": [
            {"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
             "pattern": "lib/l10n/app_{file_tag}.arb"}]}), encoding="utf-8")

    def tearDown(self):
        """Remove the temp folders."""
        self._tmp.cleanup()

    def test_folder_resolves_to_the_registered_project(self):
        """The folder path finds the registry entry and its hub-side settings copy."""
        target = _common.resolve_project(str(self.folder), self.hub)
        self.assertEqual(target.name, "proj")
        # Given by path, it never counts as registered for writes (D30 safety rule).
        self.assertFalse(target.registered)
        self.assertEqual(target.hub_config, paths.hub_config_file(self.hub, "proj"))

    def test_settings_load_from_the_hub_copy(self):
        """ProjectRef.load reads the hub copy when the project has no file of its own."""
        target = _common.resolve_project(str(self.folder), self.hub)
        project = ProjectRef.load(target.root, target.name, fallback=target.hub_config)
        self.assertEqual(project.config.name, "proj")

    def test_unknown_folder_still_refused(self):
        """A folder that is neither registered nor set up is still refused."""
        other = Path(self._tmp.name) / "other"
        other.mkdir()
        with self.assertRaises(LookupError):
            _common.resolve_project(str(other), self.hub)


if __name__ == "__main__":
    unittest.main()
