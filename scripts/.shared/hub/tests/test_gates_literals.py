"""``hub.gates.literals``: the hardcoded-text ratchet, on small Dart trees built in temporary folders."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule).
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401

sys.path.insert(0, str(_SHARED))

from hub.gates import literals  # noqa: E402
from hub.project_config import ConfigError, parse  # noqa: E402

# Lines in the shapes contacts' Dart files use.
SCREEN = """\
class A extends StatelessWidget {
  Widget build(BuildContext context) {
    return Column(children: [
      Text('Save contact'),
      Text("Delete"),
      TextField(decoration: InputDecoration(hintText: 'Search', labelText: l10n.name)),
      Tooltip(message: 'x', child: Icon(Icons.add)),
      AppBar(title: 'Contacts', subtitle: "All"),
      AutoSizeText('not counted'),
      SuggestionText('not counted'),
      Text(l10n.saved),
      Foo(textValueSubtitle: 'not counted'),
    ]);
  }
}
"""
# Text x2, hintText:, title:, subtitle: = 5 counted; the l10n ones and look-alikes are not.
SCREEN_COUNT = 5
BASE = {"schema": "project-config.v1", "locales": ["de"],
        "resources": [{"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
                       "pattern": "lib/l10n/app_{file_tag}.arb"}]}


class _Tree(unittest.TestCase):
    """A temporary project folder."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa gates ", ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()

    def put(self, rel: str, text: str) -> None:
        """Write a project file."""
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def settings(self, gates: dict) -> None:
        """Write the project's settings with a ``gates`` block."""
        self.put(".saropa/translate/config.json", json.dumps({**BASE, "gates": gates}))


class HeldSettingsTests(_Tree):
    """A project whose settings are kept in the tool's folder is checked with them, not with the defaults."""

    def test_the_tool_folder_copy_is_read(self):
        with tempfile.TemporaryDirectory(prefix="saropa gates hub ", ignore_cleanup_errors=True) as tmp:
            hub = Path(tmp)
            # Registered under a name of its own: the copy is found by folder and keyed by that name.
            (hub / "registry.json").write_text(json.dumps(
                {"schema": "registry.v1", "projects": {"demo": {"path": str(self.root)}}}), encoding="utf-8")
            (hub / "project_configs").mkdir()
            (hub / "project_configs" / "demo.json").write_text(
                json.dumps({**BASE, "gates": {"literals": {"include": ["ui/*.dart"]}}}), encoding="utf-8")
            self.put("ui/a.dart", SCREEN)
            self.put("lib/b.dart", SCREEN)
            self.assertEqual(literals.scan(self.root, hub), {"ui/a.dart": SCREEN_COUNT})
            # The project's own file still wins over the copy.
            self.settings({})
            self.assertEqual(literals.scan(self.root, hub), {"lib/b.dart": SCREEN_COUNT})


class DetectorTests(_Tree):
    """What counts as a literal, and what never does."""

    def test_counts_the_contacts_patterns_only(self):
        self.assertEqual(literals.count_text(SCREEN), SCREEN_COUNT)

    def test_scan_excludes_dev_only_and_generated_paths(self):
        self.put("lib/screens/a.dart", SCREEN)
        for rel in ("lib/features/contacts_developer/x.dart", "lib/designer_tools/_designer/x.dart",
                    "lib/screens/debug/x.dart", "lib/foo_dev/x.dart", "lib/a.g.dart", "lib/a.freezed.dart",
                    "lib/generated/x.dart", "lib/l10n/app_localizations_de.dart"):
            self.put(rel, SCREEN)
        # Outside the default include: not scanned at all.
        self.put("test/a_test.dart", SCREEN)
        self.assertEqual(literals.scan(self.root), {"lib/screens/a.dart": SCREEN_COUNT})

    def test_files_without_literals_are_not_listed(self):
        self.put("lib/a.dart", "void main() { Text(l10n.x); }\n")
        self.assertEqual(literals.scan(self.root), {})

    def test_undecodable_file_is_skipped(self):
        (self.root / "lib").mkdir()
        (self.root / "lib/bad.dart").write_bytes(b"\xff\xfe\x00Text('x')")
        self.put("lib/a.dart", SCREEN)
        self.assertEqual(list(literals.scan(self.root)), ["lib/a.dart"])


class ConfigTests(_Tree):
    """The project's own include and exclude lists."""

    def test_include_and_exclude_come_from_the_settings(self):
        self.put("lib/a.dart", SCREEN)
        self.put("lib/data/b.dart", SCREEN)
        self.put("app/c.dart", SCREEN)
        self.put("lib/generated_not/d.dart", SCREEN)
        self.settings({"literals": {"include": ["lib/**/*.dart", "app/*.dart"], "exclude": ["lib/data/", "app/c*"]}})
        self.assertEqual(sorted(literals.scan(self.root)), ["lib/a.dart", "lib/generated_not/d.dart"])

    def test_project_exclusions_add_to_the_defaults(self):
        self.put("lib/a.dart", SCREEN)
        self.put("lib/a.g.dart", SCREEN)
        self.settings({"literals": {"exclude": ["nothing/"]}})
        self.assertEqual(list(literals.scan(self.root)), ["lib/a.dart"])

    def test_invalid_settings_fall_back_to_the_defaults(self):
        self.put("lib/a.dart", SCREEN)
        self.put(".saropa/translate/config.json", json.dumps({**BASE, "gates": {"literals": {"includes": []}}}))
        self.assertEqual(list(literals.scan(self.root)), ["lib/a.dart"])

    def test_schema_validation(self):
        parse({**BASE, "gates": {"literals": {"include": ["lib/**/*.dart"]}, "cdn_urls": {"patterns": ["a+"]}}}, "p")
        bad = [{"nope": {}}, {"literals": {"includes": []}}, {"literals": {"include": ["../x/*.dart"]}},
               {"literals": {"include": ["/abs/*.dart"]}}, {"cdn_urls": {"patterns": ["("]}},
               {"literals": []}, {"literals": {"exclude": [""]}}]
        for gates in bad:
            with self.subTest(gates=gates), self.assertRaises(ConfigError):
                parse({**BASE, "gates": gates}, "p")
        self.assertEqual(parse(BASE, "p").gates, {})


class RatchetTests(_Tree):
    """Baseline, regressions, accept."""

    def test_no_literals_and_no_baseline_passes(self):
        self.put("lib/a.dart", "void main() {}\n")
        result = literals.run(self.root)
        self.assertEqual((result["status"], result["fix"]), ("ok", None))

    def test_no_baseline_fails_with_its_fix_and_accept_clears_it(self):
        self.put("lib/a.dart", SCREEN)
        failed = literals.run(self.root)
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["fix"]["action"], "accept_baseline")
        self.assertEqual(failed["fix"]["label"], "Accept Current Counts")
        self.assertEqual([i["path"] for i in failed["items"]], ["lib/a.dart"])
        saved = literals.accept(self.root)
        self.assertEqual(saved, {"lib/a.dart": SCREEN_COUNT})
        path = self.root / ".saropa/translate/literal_baseline.json"
        self.assertEqual(path, literals.baseline_path(self.root))
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual((payload["schema"], payload["total"], payload["files"]),
                         ("literal-baseline.v1", SCREEN_COUNT, 1))
        # Atomic write: no temporary file is left beside it.
        self.assertEqual([p.name for p in path.parent.iterdir() if p.name != "literal_baseline.json"], [])
        self.assertEqual(literals.run(self.root)["status"], "ok")

    def test_only_an_increase_or_a_new_file_fails(self):
        self.put("lib/a.dart", SCREEN)
        self.put("lib/b.dart", "Text('one')\n")
        literals.accept(self.root)
        # Fewer literals: fine.
        self.put("lib/a.dart", "Text('one')\n")
        self.assertEqual(literals.run(self.root)["status"], "ok")
        # More in a.dart, and a new file with literals.
        self.put("lib/a.dart", SCREEN + SCREEN)
        self.put("lib/c.dart", "Text('x')\nText('y')\n")
        result = literals.run(self.root)
        self.assertEqual(result["status"], "failed")
        by_path = {i["path"]: i for i in result["items"]}
        self.assertEqual(set(by_path), {"lib/a.dart", "lib/c.dart"})
        self.assertEqual((by_path["lib/a.dart"]["was"], by_path["lib/a.dart"]["now"]), (SCREEN_COUNT, SCREEN_COUNT * 2))
        self.assertEqual((by_path["lib/c.dart"]["was"], by_path["lib/c.dart"]["now"]), (0, 2))
        # The worst offender first.
        self.assertEqual(result["items"][0]["path"], "lib/a.dart")
        self.assertEqual(result["fix"]["action"], "accept_baseline")
        literals.accept(self.root)
        self.assertEqual(literals.run(self.root)["status"], "ok")

    def test_unreadable_baseline_fails_with_the_same_fix(self):
        self.put("lib/a.dart", SCREEN)
        self.put(".saropa/translate/literal_baseline.json", "{not json")
        result = literals.run(self.root)
        self.assertEqual((result["status"], result["fix"]["action"]), ("failed", "accept_baseline"))
        literals.accept(self.root)
        self.assertEqual(literals.run(self.root)["status"], "ok")

    def test_ranking_lists_files_by_count(self):
        self.put("lib/a.dart", "Text('1')\n")
        self.put("lib/b.dart", SCREEN)
        self.put("lib/c.dart", "Text('1')\nText('2')\n")
        result = literals.run(self.root)
        ranking = result["data"]["ranking"]
        self.assertEqual([r["path"] for r in ranking], ["lib/b.dart", "lib/c.dart", "lib/a.dart"])
        self.assertEqual(ranking[0], {"path": "lib/b.dart", "count": SCREEN_COUNT, "baseline": 0})
        self.assertEqual((result["data"]["total"], result["data"]["files"]), (SCREEN_COUNT + 3, 3))


if __name__ == "__main__":
    unittest.main()
