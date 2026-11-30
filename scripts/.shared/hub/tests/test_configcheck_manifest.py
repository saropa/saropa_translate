"""A VS Code ``package.json`` with literal user-facing strings instead of ``%key%`` references is flagged."""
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

from hub.configcheck import all_rules, rules_manifest, run  # noqa: E402

MANIFEST = {
    "name": "ext",
    "description": "Top level text is not a contribution",
    "engines": {"vscode": "^1.90.0"},
    "contributes": {
        "commands": [{"command": "a.b", "title": "Open Dashboard", "category": "Saropa Lints"},
                     {"command": "a.c", "title": "%cmd.c.title%"}],
        "views": {"explorer": [{"id": "a.view", "name": "My View"}]},
        "configuration": {"title": "%cfg.title%", "properties": {
            "a.mode": {"type": "string", "enum": ["x", "y"], "default": "x",
                       "markdownDescription": "Pick **one**.",
                       "enumDescriptions": ["First mode", "%mode.y%"]},
            "a.obj": {"type": "object", "default": {"title": "data, not UI"}, "description": "%obj%"},
        }},
    },
}


class ManifestLiteralTests(unittest.TestCase):
    """Fixtures are built in a temp folder."""

    def setUp(self):
        """A temp project root."""
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def found(self, manifest, folder="extension"):
        """Findings of the rule on a project whose *folder* holds *manifest*."""
        (self.root / folder).mkdir(parents=True, exist_ok=True)
        (self.root / folder / "package.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return run(self.root, "p", rules=[rules_manifest.LITERAL_STRING])

    def test_literals_are_flagged_with_their_line(self):
        """Titles, view names, descriptions and enum descriptions; not %key%, brands or default data."""
        found = self.found(MANIFEST)
        self.assertEqual(sorted(f.detail.split(":", 1)[0] for f in found), [
            "contributes.commands[0].title",
            "contributes.configuration.properties.a.mode.enumDescriptions[0]",
            "contributes.configuration.properties.a.mode.markdownDescription",
            "contributes.views.explorer[0].name",
        ])
        lines = (self.root / "extension" / "package.json").read_text(encoding="utf-8").splitlines()
        title = next(f for f in found if "commands[0]" in f.detail)
        path, number = title.evidence.rsplit(":", 1)
        self.assertEqual(path, "extension/package.json")
        self.assertIn("Open Dashboard", lines[int(number) - 1])

    def test_non_extension_and_damaged_manifests_are_ignored(self):
        """An npm package without engines.vscode, or invalid JSON, gives no finding."""
        self.assertEqual(self.found({"contributes": MANIFEST["contributes"]}), [])
        (self.root / "extension" / "package.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(run(self.root, "p", rules=[rules_manifest.LITERAL_STRING]), [])

    def test_rule_is_registered(self):
        """doctor and audit run it."""
        self.assertIn(rules_manifest.LITERAL_STRING.rule_id, [r.rule_id for r in all_rules()])


if __name__ == "__main__":
    unittest.main()
