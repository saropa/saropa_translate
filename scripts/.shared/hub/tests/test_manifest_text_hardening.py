"""``projconf manifest-text``: a write always names the previewed plan, and long lines show only their changes.

Why: two guards on the one-click literal-text fix. (1) ``--apply`` without ``--expect DIGEST`` is refused
whatever else is true, so no path (the card, a script, a typo) can write a plan nobody previewed. (2) A
minified manifest is one huge line; the preview then carries only the changed fragments, cut by one rule
(``manifest_text.LONG_LINE_LIMIT``), while a normal multi-line manifest keeps whole-line diffs.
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

from hub import cli  # noqa: E402
from hub.project_config import manifest_text  # noqa: E402
from hub.settings import register  # noqa: E402

HEAD = '{\n  "name": "demo",\n  "engines": { "vscode": "^1.90.0" },\n  "contributes": {\n'


class _Case(unittest.TestCase):
    """A temporary data folder and an approved project whose manifest each test writes."""

    def setUp(self):
        """Create both and approve the project, so only the digest rules decide a write."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_manifest_hardening_test_")
        base = Path(self._tmp.name).resolve()
        self.hub, self.project = base / "hub", base / "ext"
        self.project.mkdir()
        self.manifest = self.project / "package.json"
        register.set_approval(self.hub, register.add(self.hub, self.project, "ext", hub_config=True).name, True)

    def tearDown(self):
        """Remove them."""
        self._tmp.cleanup()

    def write(self, body: str) -> None:
        """Write a manifest whose contributes block is *body*."""
        self.manifest.write_text(HEAD + body + "\n  }\n}\n", encoding="utf-8")

    def run_cli(self, *tail: str) -> tuple[int, dict]:
        """``(exit code, document)`` of ``projconf manifest-text`` with *tail* after it."""
        out = io.StringIO()
        line = ["--ui-locale", "en", "--settings-dir", str(self.hub), "projconf", str(self.project),
                "manifest-text", *tail, "--json"]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(line)
        return code, json.loads(out.getvalue())


class DigestRequiredTests(_Case):
    """--apply with no digest never writes."""

    def setUp(self):
        """A manifest with one literal text."""
        super().setUp()
        self.write('    "commands": [\n      { "command": "d.a", "title": "A one" }\n    ]')

    def test_apply_without_a_digest_is_refused_and_writes_nothing(self):
        """No --expect: exit 1, the no-digest reason, the manifest untouched, the nls file not created."""
        before = self.manifest.read_bytes()
        code, doc = self.run_cli("--apply")
        self.assertEqual((code, doc["written"], [r["reason_key"] for r in doc["refused"]]),
                         (1, [], ["projconf.refused.no_digest"]))
        self.assertEqual(self.manifest.read_bytes(), before)
        self.assertFalse((self.project / "package.nls.json").exists())

    def test_an_empty_digest_is_a_missing_digest(self):
        """``--expect ""`` is no better than none."""
        code, doc = self.run_cli("--apply", "--expect", "")
        self.assertEqual((code, doc["written"], [r["reason_key"] for r in doc["refused"]]),
                         (1, [], ["projconf.refused.no_digest"]))

    def test_the_rule_has_no_exception_for_a_plan_with_nothing_to_write(self):
        """A fully fixed manifest still refuses a digest-less apply, so the rule is one sentence."""
        _code, preview = self.run_cli("--preview")
        self.assertEqual(self.run_cli("--apply", "--expect", preview["digest"])[0], 0)
        code, doc = self.run_cli("--apply")
        self.assertEqual((code, [r["reason_key"] for r in doc["refused"]]), (1, ["projconf.refused.no_digest"]))

    def test_the_previewed_digest_writes_and_a_wrong_one_does_not(self):
        """The shown plan's digest writes; any other digest is the changed-files refusal."""
        _code, preview = self.run_cli("--preview")
        code, doc = self.run_cli("--apply", "--expect", "0" * 16)
        self.assertEqual((code, [r["reason_key"] for r in doc["refused"]]), (1, ["projconf.refused.changed"]))
        code, doc = self.run_cli("--apply", "--expect", preview["digest"])
        self.assertEqual((code, doc["written"]), (0, ["package.nls.json", "package.json"]))

    def test_a_preview_needs_no_digest(self):
        """Reading is free: a preview exits 0 and reports nothing refused."""
        code, doc = self.run_cli("--preview")
        self.assertEqual((code, doc["refused"]), (0, []))


class FragmentTests(unittest.TestCase):
    """The pure cut of one changed line."""

    def test_a_short_line_is_returned_whole(self):
        """Within the limit nothing is cut."""
        a, b = '"title": "Open"', '"title": "%command.open%"'
        self.assertEqual(manifest_text.fragment_pair(a, b), (a, b))

    def test_a_long_line_is_cut_to_the_change_with_context(self):
        """A text in the middle of a minified line keeps context on both sides and an ellipsis at both cuts."""
        pad = '{"command":"d.x","icon":"x"},' * 20
        before = '{"commands":[' + pad + '{"command":"d.a","title":"Open the demo"},' + pad + "]}"
        after = before.replace('"Open the demo"', '"%command.a%"')
        shown_before, shown_after = manifest_text.fragment_pair(before, after)
        e = manifest_text.ELLIPSIS
        self.assertTrue(shown_before.startswith(e) and shown_before.endswith(e))
        self.assertIn('"Open the demo"', shown_before)
        self.assertIn('"%command.a%"', shown_after)
        context = manifest_text.FRAGMENT_CONTEXT
        self.assertLessEqual(len(shown_before), len('"Open the demo"') + 2 * context + 2)
        # The same context frames both sides.
        self.assertEqual(shown_before.replace('"Open the demo"', "X"), shown_after.replace('"%command.a%"', "X"))

    def test_two_far_apart_changes_are_two_fragments_and_close_ones_share_one(self):
        """Fragments are joined by an ellipsis; texts closer than two contexts are one fragment."""
        gap = "," + ' "x":1,' * 60
        before = '{"a":"One"' + gap + '"b":"Two"}'
        after = before.replace('"One"', '"%a%"').replace('"Two"', '"%b%"')
        shown_before, _shown_after = manifest_text.fragment_pair(before, after)
        e = manifest_text.ELLIPSIS
        self.assertEqual(shown_before.count(f" {e} "), 1)
        close = '{"a":"One","b":"Two"}' + " " * (manifest_text.LONG_LINE_LIMIT + 5)
        shown, _ = manifest_text.fragment_pair(close, close.replace('"One"', '"%a%"').replace('"Two"', '"%b%"'))
        self.assertNotIn(f" {e} ", shown)

    def test_a_huge_changed_text_is_clipped(self):
        """No fragment is longer than the limit plus its ellipses."""
        before = '{"title":"' + "w" * 1000 + '"}'
        shown_before, _after = manifest_text.fragment_pair(before, '{"title":"%k%"}')
        self.assertLessEqual(len(shown_before), manifest_text.LONG_LINE_LIMIT + 2)


class PlanLineTests(_Case):
    """The plan's ``changes`` carry the cut lines."""

    def test_a_minified_manifest_shows_fragments_and_applies_in_full(self):
        """One-line commands array: the diff holds fragments, the written file holds every change."""
        items = ",".join('{"command":"d.c%d","title":"Command number %d with a long enough title"}' % (i, i)
                         for i in range(8))
        self.write(f'    "commands": [{items}]')
        doc = manifest_text.plan(self.project)
        rows = [c for c in doc["changes"] if c["file"] == "package.json"]
        self.assertEqual(len(rows), 1)
        limit = manifest_text.LONG_LINE_LIMIT
        self.assertTrue(len(rows[0]["before"]) < limit * 2 and len(rows[0]["after"]) < limit * 2)
        self.assertIn(manifest_text.ELLIPSIS, rows[0]["before"])
        self.assertEqual(len(doc["keys"]), 8)
        code, _written = self.run_cli("--apply", "--expect", doc["digest"])
        self.assertEqual(code, 0)
        text = self.manifest.read_text(encoding="utf-8")
        self.assertEqual(text.count("%command."), 8)

    def test_a_normal_manifest_keeps_whole_line_diffs(self):
        """Multi-line manifest: ``before`` is the whole line, no ellipsis anywhere."""
        self.write('    "commands": [\n      { "command": "d.a", "title": "A one" }\n    ]')
        changes = manifest_text.plan(self.project)["changes"]
        for change in changes:
            self.assertNotIn(manifest_text.ELLIPSIS, change["before"] + change["after"])
        row = next(c for c in changes if c["file"] == "package.json")
        self.assertEqual(row["before"], '{ "command": "d.a", "title": "A one" }')


class FragmentFallbackTests(unittest.TestCase):
    """The prefix/suffix cut used when the string tokens of the two lines do not pair up one to one."""

    LIMIT = manifest_text.LONG_LINE_LIMIT
    CONTEXT = manifest_text.FRAGMENT_CONTEXT
    E = manifest_text.ELLIPSIS

    def pad(self, n: int = 30) -> str:
        """A run of unchanged keys, long enough that a line holding two of them passes the limit."""
        return '"k":"v",' * n

    def test_differing_token_counts_cut_around_the_common_start_and_end(self):
        """The fix swapped one string for two (a different token count): only the changed middle, with context, is shown."""
        before = "{" + self.pad() + '"title":"Open",' + self.pad() + "}"
        after = "{" + self.pad() + '"title":"%a%","extra":"%b%",' + self.pad() + "}"
        shown_before, shown_after = manifest_text.fragment_pair(before, after)
        self.assertIn('Open', shown_before)
        self.assertIn('"extra":"%b%"', shown_after)
        self.assertTrue(shown_before.startswith(self.E) and shown_before.endswith(self.E))
        self.assertLess(len(shown_before), self.LIMIT)

    def test_equal_token_count_but_a_change_outside_the_strings_uses_the_fallback(self):
        """Every string is the same, a number differs: no token pairs differ, so the prefix/suffix cut finds the number."""
        before = "{" + self.pad() + '"n":1,' + self.pad() + "}"
        after = before.replace('"n":1', '"n":2')
        shown_before, shown_after = manifest_text.fragment_pair(before, after)
        self.assertIn('"n":1', shown_before)
        self.assertIn('"n":2', shown_after)
        self.assertLess(len(shown_before), self.LIMIT)

    def test_an_empty_side_shows_the_other_side_clipped_and_nothing_for_itself(self):
        """A long line against an empty one: the empty side stays empty, the long side is clipped to the limit."""
        long = "{" + self.pad(60) + "}"
        shown_before, shown_after = manifest_text.fragment_pair(long, "")
        self.assertEqual(shown_after, "")
        self.assertLessEqual(len(shown_before), self.LIMIT + 1)
        self.assertEqual(manifest_text.fragment_pair("", long)[0], "")
        # Both empty is a short pair: returned whole.
        self.assertEqual(manifest_text.fragment_pair("", ""), ("", ""))

    def test_identical_long_lines_do_not_crash_and_stay_within_the_limit(self):
        """No difference at all: a bounded fragment comes back for each side, never an exception or the whole line."""
        long = "{" + self.pad(60) + "}"
        shown_before, shown_after = manifest_text.fragment_pair(long, long)
        self.assertEqual(shown_before, shown_after)
        self.assertLessEqual(len(shown_before), self.LIMIT + 2)

    def test_a_clipped_fragment_has_one_ellipsis_at_each_cut_not_two(self):
        """A very long changed text is clipped and the line goes on after it: one trailing ellipsis, not a doubled one."""
        before = '{"a":1,"title":"' + "w" * 2000 + '","tail":2}'
        after = '{"a":1,"title":"%k%","tail":2}'
        shown_before, _after = manifest_text.fragment_pair(before, after)
        self.assertTrue(shown_before.endswith(self.E))
        self.assertFalse(shown_before.endswith(self.E + self.E))
        self.assertLessEqual(len(shown_before), self.LIMIT + 1)

    def test_a_very_long_pair_with_changes_at_both_ends_stays_bounded(self):
        """Edits at the first and last character of a very long line give two bounded fragments."""
        mid = "," + '"x":1,' * 500
        before = '{"a":"One"' + mid + '"b":"Two"}'
        after = before.replace('"One"', '"%a%"').replace('"Two"', '"%b%"')
        shown_before, shown_after = manifest_text.fragment_pair(before, after)
        self.assertLess(len(shown_before), 2 * self.LIMIT + 5)
        self.assertLess(len(shown_after), 2 * self.LIMIT + 5)
        self.assertIn('"One"', shown_before)
        self.assertIn('"Two"', shown_before)

    def test_the_unclipped_cut_keeps_the_complete_changed_text(self):
        """clip=False is the same cut with nothing lost from the changed text itself."""
        text = "w" * 1000
        before = '{"a":1,"title":"' + text + '","tail":2}'
        after = '{"a":1,"title":"%k%","tail":2}'
        full_before, full_after = manifest_text.fragment_pair(before, after, clip=False)
        self.assertIn(text, full_before)
        self.assertIn('"%k%"', full_after)
        # Context still bounds it: the line's own start and end are cut off.
        self.assertTrue(full_before.startswith(self.E) or full_before.startswith('{"a"'))


class FullTextTests(_Case):
    """The plan carries the complete text of every cut change, for the card's Show full text."""

    def test_a_clipped_nls_line_and_a_cut_manifest_line_carry_full_text(self):
        """A 1000 character text: the shown nls line is clipped, the full one holds all of it; the manifest line too."""
        text = "Long text " + "w" * 1000
        self.write('    "commands": [{"command":"d.a","title":"' + text + '"}]')
        doc = manifest_text.plan(self.project)
        by_file = {c["file"]: c for c in doc["changes"]}
        nls = by_file["package.nls.json"]
        self.assertLessEqual(len(nls["after"]), manifest_text.LONG_LINE_LIMIT)
        self.assertIn(text, nls["full_after"])
        self.assertEqual(nls["full_before"], "")
        pkg = by_file["package.json"]
        self.assertIn(text, pkg["full_before"])
        self.assertIn("%command.a%", pkg["full_after"])
        self.assertNotEqual(pkg["full_before"], pkg["before"])

    def test_a_change_with_nothing_cut_carries_no_full_keys(self):
        """Short texts: the entry is exactly the old four keys, so nothing is carried twice."""
        self.write('    "commands": [{ "command": "d.a", "title": "A one" }]')
        for change in manifest_text.plan(self.project)["changes"]:
            self.assertEqual(sorted(change), ["after", "before", "file", "line"])

    def test_the_digest_does_not_depend_on_the_full_text_fields(self):
        """The digest names keys and texts only; adding the full fields cannot make an old digest stale."""
        self.write('    "commands": [{"command":"d.a","title":"' + "w" * 400 + '"}]')
        first = manifest_text.plan(self.project)["digest"]
        self.assertEqual(manifest_text.plan(self.project)["digest"], first)
        code, doc = self.run_cli("--apply", "--expect", first)
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
