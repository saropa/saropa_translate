"""Key scan driver and per-format scanners (WS23 tasks 1 and 2, contract C17).

Why these tests: the scan feeds a "remove unused key" action, so a key
wrongly reported unused can lose a translation. Pinned per format, on tiny
synthetic projects under ``fixtures/keyscan/<format>/``: one key used, one
missing, one unused, keys possibly used through a literal prefix, and the
undetermined calls (R31: dynamic keys are listed, never called unused).
Also pinned: calls in comments, strings and regex literals are not uses,
literals joined with ``+`` or written side by side are one key, and
generated Dart files are excluded.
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
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.keyscan import (  # noqa: E402
    C17_KEY,
    KINDS,
    SCANNER_VERSION,
    KeyScanError,
    scan_project,
)

FIXTURES = _hub_env.fixture_dir("keyscan")


def resources(project: str) -> list[dict]:
    """The fixture project's resource list from its own config file."""
    path = FIXTURES / project / ".saropa-translate" / "config.json"
    return json.loads(path.read_text(encoding="utf-8"))["resources"]


def scan(project: str, **overrides):
    """Scan a fixture project; *overrides* replace keys of its first resource's key_scan section."""
    res = resources(project)
    # Task 3 tests change only the key_scan section of the first resource.
    if overrides:
        res[0] = {**res[0], "key_scan": {**res[0].get("key_scan", {}), **overrides}}
    return scan_project(FIXTURES / project, res)


def keys(items) -> list[str]:
    """Keys of result items, in result order."""
    return [i.key for i in items]


def exprs(result) -> list[str]:
    """Expressions of the undetermined calls."""
    return [u.expression for u in result.undetermined_calls]


class ArbTests(unittest.TestCase):
    """Flutter getters: AppLocalizations.of(context), l10n, context.l10n; configured lookup()."""

    def setUp(self):
        """Scan the ARB fixture once per test."""
        self.r = scan("arb")

    def test_used_keys_not_reported(self):
        """greeting (of(context)), farewell (l10n method) and plainKey (adjacent literals) are used."""
        reported = keys(self.r.unused_in_source) + keys(self.r.possibly_used)
        for key in ("greeting", "farewell", "plainKey"):
            self.assertNotIn(key, reported)

    def test_missing(self):
        """context.l10n.missingKey is not in the ARB: missing, with file and line."""
        self.assertEqual([(m.key, m.file, m.line) for m in self.r.missing_from_catalog],
                         [("missingKey", "lib/src/home.dart", 9)])

    def test_unused_and_generated_file_excluded(self):
        """unusedKey appears only in the generated class and is unused.

        customKey is read through myLoc, an accessor nothing declares: its name
        is still in the code, so the removal safety net keeps it uncertain.
        """
        self.assertEqual(keys(self.r.unused_in_source), ["unusedKey"])
        self.assertIn(("customKey", "name_in_source"), [(p.key, p.reason) for p in self.r.possibly_used])

    def test_possibly_used_and_undetermined(self):
        """'status' + state and 'voiceLex$index' make their families possibly used."""
        dynamic = [p for p in self.r.possibly_used if p.reason == "dynamic_prefix"]
        self.assertEqual(keys(dynamic), ["statusIdle", "statusBusy", "voiceLexOne", "voiceLexTwo"])
        self.assertEqual({p.pattern for p in dynamic}, {"status*", "voiceLex*"})
        self.assertEqual(exprs(self.r), ["'status' + state", "'voiceLex$index'"])

    def test_comments_raw_strings_and_non_keys_ignored(self):
        """Comment text, raw strings and localeName are never keys."""
        reported = keys(self.r.missing_from_catalog)
        for key in ("commentedOut", "alsoCommented", "notAKey", "localeName"):
            self.assertNotIn(key, reported)


class VscodeEnJsonTests(unittest.TestCase):
    """l10n('<key>') calls with the passthrough marker."""

    def setUp(self):
        """Scan the en.json fixture."""
        self.r = scan("vscode_en_json")

    def test_kinds(self):
        """One of each kind; cmd.stop is a literal split over two lines with +.

        old.gone is no l10n() use (comment, regex, string), but the string
        still names it, so the safety net lists it as possibly used, not unused.
        """
        self.assertEqual(keys(self.r.missing_from_catalog), ["cmd.missing"])
        self.assertEqual(keys(self.r.unused_in_source), [])
        self.assertEqual([(p.key, p.reason) for p in self.r.possibly_used],
                         [("status.idle", "dynamic_prefix"), ("status.busy", "dynamic_prefix"),
                          ("old.gone", "name_in_source")])
        self.assertEqual(exprs(self.r), ["`status.${state}`", "other"])

    def test_passthrough_comment_regex_and_declaration(self):
        """The marked call, the commented call, the regex, the string and the declaration are not reported."""
        self.assertNotIn("picked", exprs(self.r))
        self.assertNotIn("key", exprs(self.r))
        self.assertNotIn("old.gone", keys(self.r.missing_from_catalog))


class NlsTests(unittest.TestCase):
    """%key% references in package.json (no dynamic form exists)."""

    def test_kinds(self):
        """Used, missing and unused; "50% faster %not a key%" is not a reference."""
        r = scan("vscode_nls")
        self.assertEqual(keys(r.missing_from_catalog), ["cmd.missing.title"])
        self.assertEqual(keys(r.unused_in_source), ["cfg.unused.description"])
        self.assertEqual((r.possibly_used, r.undetermined_calls), ([], []))


class L10nBundleTests(unittest.TestCase):
    """vscode.l10n.t with the English text as key, object form, + chains."""

    def setUp(self):
        """Scan the bundle fixture."""
        self.r = scan("vscode_l10n_bundle")

    def test_kinds(self):
        """Object form and joined literals are used; the rest one of each kind.

        vscode.l10n.t(msg) can be any text, so "Never used text" is uncertain
        (dynamic_unknown), never offered for removal.
        """
        self.assertEqual(keys(self.r.missing_from_catalog), ["Missing text"])
        self.assertEqual(keys(self.r.unused_in_source), [])
        self.assertEqual([(p.key, p.reason) for p in self.r.possibly_used],
                         [("Error: disk full", "dynamic_prefix"), ("Never used text", "dynamic_unknown")])
        self.assertEqual(exprs(self.r), ["'Error: ' + code", "msg"])

    def test_registry_names_off_for_plain_bundles(self):
        """t('...') is not a lookup in a project without a registry."""
        self.assertNotIn("not.a.registry.key", keys(self.r.missing_from_catalog))


class TsRegistryTests(unittest.TestCase):
    """Registry keys through t()/vt(), English through vscode.l10n.t mapped by file key."""

    def test_kinds(self):
        """vscode.l10n.t('On') uses panel.state.on; a multi-line registry value is one key."""
        r = scan("ts_registry")
        self.assertEqual(keys(r.missing_from_catalog), ["panel.missing"])
        self.assertEqual(keys(r.unused_in_source), ["panel.unused"])
        self.assertEqual(keys(r.possibly_used), ["panel.mode.dark"])
        self.assertEqual(exprs(r), ["`panel.mode.${mode}`"])
        self.assertEqual(r.scanned_files, 2)


class WebJsonTests(unittest.TestCase):
    """The configured web lookup name replaces the default."""

    def test_kinds(self):
        """tr() is the lookup; t('btn.cancel') is not a lookup, but it still names btn.cancel.

        So btn.cancel is possibly used (name_in_source), not unused: t could be
        an alias of tr, and removal must not guess.
        """
        r = scan("web_json")
        self.assertEqual(keys(r.missing_from_catalog), ["btn.nope"])
        self.assertEqual(keys(r.unused_in_source), [])
        self.assertEqual([(p.key, p.reason) for p in r.possibly_used],
                         [("btn.cancel", "name_in_source"), ("tab.a", "dynamic_prefix")])
        self.assertEqual(exprs(r), ["'tab.' + id", "key"])


class HtmlTmTests(unittest.TestCase):
    """Hash keys recomputed from page text with the configured hash."""

    def test_kinds(self):
        """Text nodes and alt are hashed; script and style are not; a stale catalog entry is unused."""
        r = scan("html_tm")
        catalog = json.loads((FIXTURES / "html_tm/i18n_data/catalog/pages.json").read_text(encoding="utf-8"))
        unused = [catalog[k] for k in keys(r.unused_in_source)]
        self.assertEqual(unused, ["Old removed text"])
        # "Brand new paragraph" is on the page but not extracted yet.
        self.assertEqual([m.line for m in r.missing_from_catalog], [8])
        self.assertEqual((r.possibly_used, r.undetermined_calls), ([], []))

    def test_hash_must_be_configured(self):
        """Without the site's hash definition the scan stops instead of guessing."""
        res = resources("html_tm")
        res[0] = {**res[0], "key_scan": {"sources": ["pages/**/*.html"]}}
        with self.assertRaises(KeyScanError):
            scan_project(FIXTURES / "html_tm", res)


class DriverTests(unittest.TestCase):
    """C17 shape, skipped formats, and loud failures."""

    def test_c17_shape(self):
        """The fragment has every C17 field and only relative paths."""
        d = scan("arb").as_c5_fragment()
        self.assertEqual(set(d[C17_KEY]), set(KINDS) | {"skipped_resources", "scanned_files", "scanner_version"})
        self.assertEqual(d[C17_KEY]["scanner_version"], SCANNER_VERSION)
        text = json.dumps(d)
        self.assertNotIn(str(FIXTURES), text)
        self.assertEqual(set(d[C17_KEY]["missing_from_catalog"][0]), {"key", "file", "line", "resource"})
        self.assertEqual(set(d[C17_KEY]["unused_in_source"][0]), {"key", "resource"})

    def test_format_without_scanner_is_listed(self):
        """static_json has no scanner: skipped with a reason, not silently clean."""
        r = scan_project(FIXTURES / "arb", [{"adapter": "static_json", "source": "x.json", "pattern": "x.{file_tag}.json"}])
        self.assertEqual([(s.adapter, s.reason) for s in r.skipped_resources], [("static_json", "no_scanner")])

    def test_disabled_is_listed(self):
        """key_scan.enabled false skips the resource visibly."""
        r = scan("arb", enabled=False)
        self.assertEqual([s.reason for s in r.skipped_resources], ["disabled"])
        self.assertEqual(r.unused_in_source, [])

    def test_unreadable_catalog_stops(self):
        """A missing English catalog raises; it never reads as an empty catalog."""
        res = resources("arb")
        res[0] = {**res[0], "source": "lib/l10n/nope_en.arb"}
        with self.assertRaises(KeyScanError):
            scan_project(FIXTURES / "arb", res)

    def test_undecodable_source_stops(self):
        """A source file that is not UTF-8 stops the scan instead of being skipped."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "p"
            shutil.copytree(FIXTURES / "vscode_en_json", root)
            (root / "src" / "bad.ts").write_bytes(b"l10n('\xff\xfe')")
            with self.assertRaises(KeyScanError):
                scan_project(root, resources("vscode_en_json"))

    def test_unclosed_string_stops(self):
        """A source the lexer cannot read stops the scan, naming the file."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "p"
            shutil.copytree(FIXTURES / "vscode_en_json", root)
            (root / "src" / "cut.ts").write_text("l10n('cmd.run", encoding="utf-8")
            with self.assertRaisesRegex(KeyScanError, "src/cut.ts"):
                scan_project(root, resources("vscode_en_json"))

    def test_missing_root_stops(self):
        """A project root that does not exist is an error, not "every key unused"."""
        with self.assertRaises(KeyScanError):
            scan_project(FIXTURES / "no_such_project", resources("arb"))

    def test_source_glob_outside_root_refused(self):
        """key_scan.sources may not leave the project root."""
        with self.assertRaises(KeyScanError):
            scan("arb", sources=["../**/*.dart"])

    def test_scan_writes_nothing(self):
        """Every fixture file is byte-identical after a scan of every fixture project."""
        before = {p: p.read_bytes() for p in FIXTURES.rglob("*") if p.is_file()}
        for project in ("arb", "vscode_en_json", "vscode_nls", "vscode_l10n_bundle", "ts_registry",
                        "web_json", "html_tm"):
            scan(project)
        after = {p: p.read_bytes() for p in FIXTURES.rglob("*") if p.is_file()}
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
