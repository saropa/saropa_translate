"""Key scan: accessors derived from the code, and the removal safety net (scanner keyscan.2).

Why these tests: "Remove Unused Text" deletes keys from the scan's unused
list. On jupiter-tablet the Dart scan called 1,378 of 1,380 keys unused
because the code reads them as ``l.sendToFamily`` (``final l =
AppLocalizations.of(context)!``), a name the fixed accessor list lacked.
Pinned here:

* Dart accessors are learned from declarations, types, getters, functions
  and assignments, whatever the variable is called, and a read through one
  of them never reports a non-key member as missing;
* code inside string substitutions (``'${l.key}'``) is read;
* a key whose name is still in the code (or in a test) is possibly used,
  never unused; a run-time key with no known start doubts every key; a scan
  that found too little is not trusted; the catalog's own registry files do
  not count as a mention;
* removal refuses every uncertain key.

Every project is a temp folder built here; nothing outside it is read.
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

from hub.keyscan import RemovalRefused, preview_removal, scan_project  # noqa: E402
from hub.keyscan import _lex  # noqa: E402
from hub.keyscan.model import (  # noqa: E402
    REASON_DYNAMIC_UNKNOWN,
    REASON_NAME_IN_SOURCE,
    REASON_SCAN_UNTRUSTED,
)

ARB_CFG = {"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
           "pattern": "lib/l10n/app_{file_tag}.arb", "locales": ["de"]}
EN_JSON_CFG = {"name": "runtime", "adapter": "vscode_en_json", "source": "src/i18n/locales/en.json",
               "pattern": "src/i18n/locales/{file_tag}.json", "locales": ["de"]}

# A jupiter-tablet-like app: every way the real project reads its texts.
APP_DART = """
import 'package:demo/l10n/app_localizations.dart';

AppLocalizations boardL10n(BuildContext context) => AppLocalizations.of(context) ?? AppLocalizationsEn();
String lateChip([AppLocalizations? x]) => (x ?? AppLocalizationsEn()).viaParens;

extension on BuildContext {
  AppLocalizations get loc => AppLocalizations.of(this)!;
}

Widget build(BuildContext context, List<int> items) {
  final l = AppLocalizations.of(context)!;
  final words = boardL10n(context);
  final talk = lookupAppLocalizations(const Locale('en'));
  final s = Strings.of(context);
  final a = l.viaLocal;
  final b = words.viaHelper;
  final c = context.loc.viaGetter;
  final d = '${l.viaInterpolation} done';
  final e = talk.viaGenerated;
  final f = s.viaOutputClass;
  final g = AppLocalizationsEn().viaConstructor;
  final h = (AppLocalizations l2) => l2.viaParam;
  return Text('$a $b $c $d $e $f $g $h ${items.length}');
}

void other(List<String> l) {
  // Another "l": its members are not keys and not missing.
  print(l.length);
}

const keyList = ['keptByName'];
"""

# The generated file: excluded from uses, read for its declarations.
GENERATED = """
abstract class AppLocalizations {
  String get viaLocal;
  String get unusedKey;
}
AppLocalizations lookupAppLocalizations(Locale locale) => AppLocalizationsEn();
"""

ARB_KEYS = ["viaLocal", "viaHelper", "viaGetter", "viaInterpolation", "viaGenerated", "viaOutputClass",
            "viaConstructor", "viaParam", "viaParens", "keptByName", "onlyInTest", "unusedKey"]


def write(root: Path, rel: str, text: str) -> None:
    """Write *text* to *rel* under *root*, creating folders."""
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def keys(items) -> list[str]:
    """Keys of result items, in result order."""
    return [i.key for i in items]


def reasons(result) -> dict[str, str]:
    """Key -> reason of every possibly used key."""
    return {p.key: p.reason for p in result.possibly_used}


class TempProject(unittest.TestCase):
    """A fresh temp project folder per test."""

    def setUp(self):
        """Empty project root, removed after the test."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "proj"
        self.root.mkdir()

    def arb(self, keys_: list[str]) -> None:
        """English and German ARB files holding *keys_*."""
        write(self.root, "lib/l10n/app_en.arb", json.dumps({"@@locale": "en", **{k: k for k in keys_}}))
        write(self.root, "lib/l10n/app_de.arb", json.dumps({"@@locale": "de", **{k: k for k in keys_}}))


class DartDerivedAccessorTests(TempProject):
    """Accessors learned from the code, whatever their names."""

    def setUp(self):
        """The jupiter-like app, its generated file, l10n.yaml with a custom class, and one test."""
        super().setUp()
        self.arb(ARB_KEYS)
        write(self.root, "lib/app.dart", APP_DART)
        write(self.root, "lib/l10n/app_localizations.dart", GENERATED)
        # The English subclass lives in its own generated file, as gen-l10n writes it.
        write(self.root, "lib/l10n/app_localizations_en.dart",
              "class AppLocalizationsEn extends AppLocalizations {\n  String get viaLocal => 'x';\n}\n")
        write(self.root, "l10n.yaml", "arb-dir: lib/l10n\noutput-class: Strings\n")
        write(self.root, "test/app_test.dart", "void main() { expect(l.onlyInTest, isNotEmpty); }\n")
        self.r = scan_project(self.root, [ARB_CFG])

    def test_every_access_form_is_a_use(self):
        """Local, helper, getter, interpolation, generated lookup, output-class, constructor, param, parens."""
        doubted = keys(self.r.unused_in_source) + keys(self.r.possibly_used)
        for key in ARB_KEYS[:9]:
            with self.subTest(key=key):
                self.assertNotIn(key, doubted)

    def test_non_key_member_not_missing(self):
        """l.length on another variable called l is not a missing key."""
        self.assertEqual(self.r.missing_from_catalog, [])

    def test_only_the_truly_unused_key_is_unused(self):
        """unusedKey is named only in the generated file: unused; nothing else is."""
        self.assertEqual(keys(self.r.unused_in_source), ["unusedKey"])

    def test_name_in_code_or_test_is_uncertain(self):
        """A key in a list literal, or read only by a test, is possibly used, never unused."""
        self.assertEqual(reasons(self.r), {"keptByName": REASON_NAME_IN_SOURCE,
                                           "onlyInTest": REASON_NAME_IN_SOURCE})
        place = next(p for p in self.r.possibly_used if p.key == "onlyInTest")
        self.assertEqual((place.file, place.line), ("test/app_test.dart", 1))

    def test_removal_refuses_uncertain_keys(self):
        """preview_removal refuses a possibly used key; the unused one previews."""
        with self.assertRaises(RemovalRefused) as caught:
            preview_removal(self.root, ARB_CFG, ["keptByName"], self.r)
        self.assertEqual(caught.exception.reason, "not_unused")
        preview = preview_removal(self.root, ARB_CFG, ["unusedKey"], self.r)
        self.assertEqual(len(preview.changes), 2)


class UntrustedScanTests(TempProject):
    """A scan that found too little is not believed: nothing is unused."""

    def test_high_unused_share(self):
        """1 of 25 keys found: the other 24 are scan_untrusted, none unused."""
        names = [f"text{i:02d}" for i in range(25)]
        self.arb(names)
        # A read pattern the scanner does not know (a map of getters by index) and no key names.
        write(self.root, "lib/app.dart", "final a = l10n.text00;\nfinal b = pick(context, 7);\n")
        r = scan_project(self.root, [ARB_CFG])
        self.assertEqual(r.unused_in_source, [])
        self.assertEqual(set(reasons(r).values()), {REASON_SCAN_UNTRUSTED})
        self.assertEqual(len(r.possibly_used), 24)

    def test_no_key_found_in_use(self):
        """Code exists but reads no key: even a small catalog is not trusted."""
        self.arb(["one", "two"])
        write(self.root, "lib/app.dart", "void main() {}\n")
        r = scan_project(self.root, [ARB_CFG])
        self.assertEqual((r.unused_in_source, set(reasons(r).values())), ([], {REASON_SCAN_UNTRUSTED}))

    def test_no_source_file(self):
        """A sources glob that matches nothing never makes keys unused."""
        self.arb(["one"])
        r = scan_project(self.root, [{**ARB_CFG, "key_scan": {"sources": ["nowhere/**/*.dart"]}}])
        self.assertEqual((r.unused_in_source, reasons(r)), ([], {"one": REASON_SCAN_UNTRUSTED}))

    def test_normal_share_is_trusted(self):
        """3 of 25 keys unused (12%): those 3 are unused, nothing doubted."""
        names = [f"text{i:02d}" for i in range(25)]
        self.arb(names)
        write(self.root, "lib/app.dart", "".join(f"final v{i} = l10n.{n};\n" for i, n in enumerate(names[:22])))
        r = scan_project(self.root, [ARB_CFG])
        self.assertEqual(keys(r.unused_in_source), names[22:])
        self.assertEqual(r.possibly_used, [])


class OtherScannerTests(TempProject):
    """The same net for the TypeScript scanners."""

    def en_json(self, keys_: list[str], code: str) -> None:
        """A VS Code en.json catalog and one source file."""
        write(self.root, "src/i18n/locales/en.json", json.dumps({k: k for k in keys_}))
        write(self.root, "src/i18n/locales/de.json", json.dumps({k: k for k in keys_}))
        write(self.root, "src/extension.ts", code)

    def test_member_call_keeps_key(self):
        """this.l10n('cmd.stop') is no plain l10n( call, but it names the key: uncertain."""
        self.en_json(["cmd.run", "cmd.stop", "cmd.gone"],
                     "l10n('cmd.run');\nthis.l10n('cmd.stop');\n")
        r = scan_project(self.root, [EN_JSON_CFG])
        self.assertEqual(keys(r.unused_in_source), ["cmd.gone"])
        self.assertEqual(reasons(r), {"cmd.stop": REASON_NAME_IN_SOURCE})

    def test_unknown_dynamic_call_doubts_every_key(self):
        """l10n(name) can build any key, so no key is unused."""
        self.en_json(["cmd.run", "cmd.gone"], "l10n('cmd.run');\nl10n(name);\n")
        r = scan_project(self.root, [EN_JSON_CFG])
        self.assertEqual((r.unused_in_source, reasons(r)), ([], {"cmd.gone": REASON_DYNAMIC_UNKNOWN}))

    def test_built_key_prefix_keeps_key(self):
        """A literal 'status.' used elsewhere (const p = 'status.'; l10n(p + s)) keeps status.* keys."""
        self.en_json(["cmd.run", "status.idle"], "const p = 'status.';\nl10n('cmd.run');\nshow(p);\n")
        r = scan_project(self.root, [EN_JSON_CFG])
        self.assertEqual(reasons(r), {"status.idle": REASON_NAME_IN_SOURCE})

    def test_comment_mention_does_not_keep_key(self):
        """A key named only in a comment is still unused (comments are not code)."""
        self.en_json(["cmd.run", "cmd.gone"], "l10n('cmd.run');\n// cmd.gone was removed\n")
        r = scan_project(self.root, [EN_JSON_CFG])
        self.assertEqual(keys(r.unused_in_source), ["cmd.gone"])


class LexerSubstitutionTests(unittest.TestCase):
    """Code inside string substitutions is tokenized."""

    def test_dart_interpolation_tokens(self):
        """'${l.key}' yields l, ., key after the literal, at the right line and offsets."""
        src = "x\nText('a ${l.sendToFamily} b');"
        toks = _lex.tokenize(src, _lex.DART)
        idents = [(t.text, t.line) for t in toks if t.kind == _lex.IDENT]
        self.assertIn(("sendToFamily", 2), idents)
        key = next(t for t in toks if t.text == "sendToFamily")
        self.assertEqual(src[key.start:key.end], "sendToFamily")

    def test_ts_template_tokens(self):
        """`${t('a.b')}` yields the nested call's string."""
        toks = _lex.tokenize("const s = `x ${t('a.b')}`;", _lex.TS)
        self.assertIn((_lex.STR, "a.b"), [(t.kind, t.text) for t in toks])


if __name__ == "__main__":
    unittest.main()
