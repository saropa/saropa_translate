"""Key scan config extras: accessor names and dynamic key families (WS23 task 3).

Why these tests: projects use their own accessor names and build some keys
at run time from a known family (``voiceLex*``). Without config those keys
are possibly used and their calls undetermined; the config must move them
to used, and only for the family named, so a typo in a family cannot hide
other keys.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.keyscan import KeyScanError, scan_project  # noqa: E402

FIXTURES = _hub_env.fixture_dir("keyscan")


def scan(project: str, **section):
    """Scan a fixture project with extra key_scan settings on its first resource."""
    res = json.loads((FIXTURES / project / ".saropa/translate" / "config.json").read_text(encoding="utf-8"))["resources"]
    res[0] = {**res[0], "key_scan": {**res[0].get("key_scan", {}), **section}}
    return scan_project(FIXTURES / project, res)


def keys(items) -> list[str]:
    """Keys of result items."""
    return [i.key for i in items]


class AccessorTests(unittest.TestCase):
    """key_scan.accessors adds the project's own accessor names."""

    def test_accessor_moves_key_to_used(self):
        """myLoc.customKey counts as used once myLoc is an accessor.

        Without it the key is not used either, but its name is in the code, so
        the safety net holds it as possibly used instead of unused.
        """
        before = scan("arb")
        self.assertNotIn("customKey", keys(before.unused_in_source))
        self.assertIn("customKey", keys(before.possibly_used))
        after = scan("arb", accessors=["myLoc"])
        self.assertNotIn("customKey", keys(after.unused_in_source) + keys(after.possibly_used))

    def test_call_accessor_form(self):
        """An accessor ending in () matches a call with any arguments."""
        r = scan("arb", accessors=["myLoc()"])
        # "myLoc.customKey" is not a call, so the () form does not match it (only the net holds it).
        self.assertEqual([(p.key, p.reason) for p in r.possibly_used if p.key == "customKey"],
                         [("customKey", "name_in_source")])


class RepoWrapperTests(unittest.TestCase):
    """This repo's own config must count keys looked up through the ``_t`` wrapper.

    Why: the scanner matches whole identifiers, so listing only ``t`` leaves
    every ``_t("key")`` call unread and its key looking unused.
    """

    def test_key_used_only_through_wrapper_is_used(self):
        """Scan a one-file project with each real Python key_scan section of the repo config."""
        config = json.loads((_SHARED.parents[1] / ".saropa/translate/config.yaml").read_text(encoding="utf-8"))
        # Only the sections that look up with t() have the wrapper; web and TypeScript ones are separate.
        sections = [r["key_scan"] for r in config["resources"]
                    if r.get("key_scan", {}).get("sources") == ["scripts/**/*.py"]]
        self.assertTrue(sections)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            (root / "en.json").write_text(json.dumps({"only.wrapper": "Text"}), encoding="utf-8")
            (root / "scripts" / "use.py").write_text('_t("only.wrapper")\n', encoding="utf-8")
            for section in sections:
                resource = {"name": "r", "adapter": "vscode_en_json", "source": "en.json",
                            "pattern": "{file_tag}.json", "key_scan": section}
                result = scan_project(root, [resource])
                # "Possibly used" would mean only the safety net saw the name, not the call.
                self.assertEqual(keys(result.unused_in_source) + keys(result.possibly_used), [])


class FamilyTests(unittest.TestCase):
    """key_scan.dynamic_keys moves a family from undetermined to used."""

    def test_family_moves_from_undetermined_to_used(self):
        """voiceLex* explains 'voiceLex$index' and its keys; status stays undetermined."""
        before = scan("arb")
        self.assertIn("'voiceLex$index'", [u.expression for u in before.undetermined_calls])
        after = scan("arb", dynamic_keys=["voiceLex*"])
        self.assertEqual([u.expression for u in after.undetermined_calls], ["'status' + state"])
        self.assertEqual(keys(p for p in after.possibly_used if p.reason == "dynamic_prefix"),
                         ["statusIdle", "statusBusy"])
        reported = keys(after.unused_in_source) + keys(after.possibly_used)
        self.assertNotIn("voiceLexOne", reported)
        self.assertNotIn("voiceLexTwo", reported)

    def test_family_needs_the_call_prefix_inside_it(self):
        """A family narrower than a call's prefix does not explain the call."""
        r = scan("arb", dynamic_keys=["statusIdle"])
        # statusIdle is used by the family; the call 'status' + state can build others.
        self.assertIn("'status' + state", [u.expression for u in r.undetermined_calls])
        self.assertEqual(keys(p for p in r.possibly_used if p.reason == "dynamic_prefix")[:1], ["statusBusy"])

    def test_family_does_not_hide_missing_literals(self):
        """A literal key absent from the catalog is missing even if it fits a family."""
        r = scan("vscode_en_json", dynamic_keys=["cmd.*"])
        self.assertEqual(keys(r.missing_from_catalog), ["cmd.missing"])

    def test_extra_function_names(self):
        """key_scan.functions adds a lookup helper; its literal and dynamic calls are classified."""
        r = scan("vscode_en_json", functions=["show"])
        # show(l10n(...)) arguments are calls, so show() calls are dynamic, not keys.
        self.assertTrue(any(u.expression.startswith("l10n(") for u in r.undetermined_calls))


class ConfigErrorTests(unittest.TestCase):
    """Bad key_scan values are refused, never ignored."""

    def test_bad_values(self):
        """Strings where lists belong, empty names and non-boolean enabled are refused."""
        for section in ({"dynamic_keys": "voiceLex*"}, {"accessors": [""]}, {"enabled": "false"},
                        {"functions": ["not a name"]}):
            with self.subTest(section=section), self.assertRaises(KeyScanError):
                scan("arb", **section)


if __name__ == "__main__":
    unittest.main()
