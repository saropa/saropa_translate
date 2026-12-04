"""The faster project check gives exactly the results of the original code paths.

Why these tests: the project check (``health``) was made faster in several
places, and each must change nothing in what it reports:

* the span parser finds each pattern's next match with one search instead of
  matching every pattern at every character (``spans.parser._NextMatch``);
* the unused-text scan scans the code once for resources with equal scan
  options instead of once per resource (``health.unused._source_scan``);
* the settings check builds each ``code_files`` list once per session, and
  ``_check_pattern`` runs its pattern before the comment test;
* the Dart scan lexes each file once, noting the places that could be reads
  through a derived accessor and deciding them at the end
  (``keyscan.dart.DerivedReads``), and globs the sources once;
* the settings walk takes each entry's kind from the folder listing, and one
  session detects the catalog sets once (``configcheck.files``).

Each test runs the new path and a reference that restores the original
behavior (by patching the shortcut away) on the same input, and compares
the full results.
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
from unittest import mock  # noqa: E402

from hub import configcheck  # noqa: E402
from hub.configcheck import files, rules_locales  # noqa: E402
from hub.health import unused  # noqa: E402
from hub.keyscan import _lex, _scanner, dart  # noqa: E402
from hub.keyscan import scan as _scan  # noqa: E402
from hub.keyscan.model import KeyUse  # noqa: E402
from hub.project_config import detect  # noqa: E402
from hub.spans import parser  # noqa: E402
from hub.spans.icu import SpanParseError  # noqa: E402
from hub.spans.profiles import PROFILES  # noqa: E402

# Texts that reach every branch of the single-token table: a URL trimmed to a bare scheme (rejected,
# so the next pattern is tried at the same place), HTML kinds a profile may turn off, printf with its
# look-behind, emails, domains, codicons, markup pairs, ICU nesting, markdown, do-not-translate terms
# and a newline, with tokens at the very start and end of a text.
TEXTS = [
    "", "plain text", "{name}", "Hello {name}, you have {count, number} items.",
    "{count, plural, =0{none} one{# item {name}} other{# items at https://x.io/a(b)c.}}",
    "{g, select, male{He said <b>hi</b>} other{They said %1$s}}",
    "See https: and http://example.com/path?x=1, then ftp://a.b/c.",
    "Mail me at a.b+c@example.co.uk or 50%ige or {pct}% scanned or %d%s",
    "<br/><p class='x'>Text</p><img src=x> &amp; &#169; &#x1F600; &bogus",
    "$(warning) $(sync~spin) ${user} $name $5 $_k",
    "[[b]]bold[[/b]] **strong** [link](https://saropa.com) `code {x}`",
    "command:ext.id?args here, subcommand:x, github.com/saropa and File.Com",
    "Saropa Lints and Saropa Lintsx and VS Code\nnext line\r\nlast",
    "  leading and trailing  ", "'quoted {x}' it''s", "{", "}", "{{x}}", "<", "%", "$", "&",
    "ends with a url http://e.com", "http://e.com starts it", "a@b.co", "<b>",
]


def _reference_parser():
    """Patch the parser back to matching every pattern at every position (the original behavior)."""
    return mock.patch.multiple(
        parser._NextMatch,
        possible=lambda self, pos: True,
        at=lambda self, index, pos: self._patterns[index][1].match(self._source, pos, self._limit))


def _parse_all(texts):
    """repr of every parse (or its error) under every profile, so any difference shows."""
    out = []
    for profile in sorted(PROFILES):
        for text in texts:
            try:
                out.append(repr(parser.parse(text, profile, ("Saropa", "Saropa Lints"))))
            except (SpanParseError, ValueError) as exc:
                # A refused text must be refused the same way by both paths.
                out.append("error " + repr(exc))
    return out


class ParserEqualTests(unittest.TestCase):
    """The search-ahead parser and the per-position parser give identical results."""

    def test_same_items_for_every_profile(self):
        """Every text under every profile parses to the same items, spans and errors."""
        # Long mixed texts too: several tokens per pattern, so kept matches are passed and searched again.
        texts = TEXTS + [" ".join(TEXTS), "\n".join(reversed(TEXTS))]
        new = _parse_all(texts)
        with _reference_parser():
            old = _parse_all(texts)
        self.assertEqual(new, old)

    def test_finder_reports_no_match_before_the_first_token(self):
        """possible() is False before the earliest match and True exactly where one starts."""
        text = "abc {x} def"
        finder = parser._NextMatch(text, len(text), parser.parse.__globals__["_PATTERNS"])
        self.assertFalse(finder.possible(0))
        self.assertTrue(finder.possible(4))
        self.assertFalse(finder.possible(8))


ENGLISH_A = {"@@locale": "en", "hello": "Hello", "bye": "Bye", "unusedA": "Nobody reads me"}
ENGLISH_B = {"@@locale": "en", "title": "Title", "unusedB": "Nobody reads me either"}
DART = """import 'package:flutter/widgets.dart';

String a(BuildContext context) => AppLocalizations.of(context)!.hello;
String b(BuildContext context) => AppLocalizations.of(context)!.bye;
String c(BuildContext context) => AppLocalizations.of(context)!.title;
String d(BuildContext context) => AppLocalizations.of(context)!.hello;
"""


def _project(root: Path) -> list[dict]:
    """A Flutter-shaped project with two ARB resources read by the same code; returns their scan configs."""
    (root / "lib" / "l10n").mkdir(parents=True)
    (root / "other").mkdir()
    (root / "pubspec.yaml").write_text("name: demo\n", encoding="utf-8")
    (root / "lib" / "l10n" / "app_en.arb").write_text(json.dumps(ENGLISH_A), encoding="utf-8")
    (root / "other" / "more_en.arb").write_text(json.dumps(ENGLISH_B), encoding="utf-8")
    (root / "lib" / "main.dart").write_text(DART, encoding="utf-8")
    return [{"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb", "pattern": "lib/l10n/app_{file_tag}.arb"},
            {"name": "more", "adapter": "arb", "source": "other/more_en.arb", "pattern": "other/more_{file_tag}.arb"}]


def _as_plain(found: unused.Unused):
    """Everything the check reads from an unused scan, as comparable plain data."""
    return (found.unused, found.where, found.result.as_dict())


class UnusedScanEqualTests(unittest.TestCase):
    """One code scan for equal options gives the result of one scan per resource."""

    def test_same_result_and_one_scan(self):
        """Two resources with equal options: equal output to scanning each, and the code is scanned once."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfgs = _project(root)
            module = _scan.SCANNERS["arb"]
            real_scan = module.scan
            with mock.patch.object(module, "scan", side_effect=real_scan) as counted:
                new = _as_plain(unused.scan_resources(root, cfgs))
            # Reference: the original loop, one scanner call per resource.
            with mock.patch.object(unused, "_source_scan",
                                   lambda root_, module_, adapter, options, done: module_.scan(root_, options, adapter)):
                old = _as_plain(unused.scan_resources(root, cfgs))
        self.assertEqual(new, old)
        self.assertEqual(counted.call_count, 1)
        # The fixture means something: both catalogs have an unused text, and used texts have places.
        self.assertEqual(sorted(u["key"] for u in new[0] if not u["dynamic"]), ["unusedA", "unusedB"])
        self.assertEqual(len(new[1][("app", "hello")]), 2)

    def test_different_options_scan_again(self):
        """Resources whose options differ are each scanned (no result is shared across options)."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfgs = _project(root)
            cfgs[1]["key_scan"] = {"exclude": ["lib/none/**"]}
            module = _scan.SCANNERS["arb"]
            with mock.patch.object(module, "scan", side_effect=module.scan) as counted:
                unused.scan_resources(root, cfgs)
        self.assertEqual(counted.call_count, 2)


def _original_check_pattern(rule, pattern, detail, root):
    """``rules_locales._check_pattern`` as it was: the comment test before the pattern (the reference)."""
    out = []
    for name, text in rules_locales._text_files(root):
        for number, line in enumerate(text.splitlines(), start=1):
            if not files.is_comment(line) and pattern.search(line):
                out.append(rules_locales.finding(rule, f"{name}:{number}", detail))
    return out


class SettingsCheckEqualTests(unittest.TestCase):
    """The session's code_files list and the reordered pattern test change no finding."""

    def _tree(self, root: Path) -> None:
        """Files that the locale rules report, beside comments, tests and generated files they skip."""
        (root / "lib").mkdir()
        (root / "test").mkdir()
        (root / "lib" / "locales.dart").write_text(
            "// 'zh-TW': 'zh-CN' in a comment\n"
            "const map = {'zh-TW': 'zh-CN', 'zh': Locale('zh', 'CN')};\n"
            "const supported = ['de', 'fr', 'es', 'it', 'pt'];\n"
            "const pt = {'pt': 'Portuguese'};\n", encoding="utf-8")
        (root / "lib" / "other.dart").write_text("const langs = ['de', 'fr', 'es', 'ja'];\n", encoding="utf-8")
        (root / "lib" / "gen.g.dart").write_text("// GENERATED CODE - DO NOT MODIFY\nconst x = {'zh-TW': 'zh-CN'};\n",
                                                 encoding="utf-8")
        (root / "test" / "t_test.dart").write_text("const map = {'zh-TW': 'zh-CN'};\n", encoding="utf-8")
        (root / "tool.py").write_text("LOCALES = ['de', 'fr', 'es', 'it']\n# zh-TW -> zh-CN\n", encoding="utf-8")

    def test_code_files_in_session_equal_disk(self):
        """Inside a session, every call yields what an uncached walk yields, also after an early stop."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._tree(root)
            disk = list(files.code_files(root))
            with files.session():
                # A consumer that stops early must not leave a short list behind.
                next(iter(files.code_files(root)))
                first = list(files.code_files(root))
                second = list(files.code_files(root))
        self.assertEqual(first, disk)
        self.assertEqual(second, disk)
        self.assertEqual(sorted(name for name, _p, _t in disk), ["lib/locales.dart", "lib/other.dart", "tool.py"])

    def test_findings_equal_original(self):
        """Every rule's findings equal those of the original code_files and comment-first pattern test."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._tree(root)

            def run():
                """All rules in one session, as the project check runs them."""
                failures: list = []
                with files.session():
                    found = configcheck.run(root, "demo", failures=failures)
                return [(f.rule_id, f.severity, f.evidence, f.detail) for f in found], failures

            new = run()
            # Reference: no per-session list (the original walk per call) and the comment test first.
            with mock.patch.object(files, "code_files",
                                   lambda root_, suffixes=files.CODE_SUFFIXES: files._code_files_disk(root_, suffixes)), \
                    mock.patch.object(rules_locales, "_check_pattern", _original_check_pattern):
                old = run()
        self.assertEqual(new, old)
        # The fixture means something: the zh mapping on a code line is reported, the comment is not.
        self.assertIn("lib/locales.dart:2", [evidence for _r, _s, evidence, _d in new[0]])
        self.assertNotIn("lib/locales.dart:1", [evidence for _r, _s, evidence, _d in new[0]])


def _original_derived_uses(path, code, types, names):
    """``keyscan.dart.derived_uses`` as it was, run with the final names (the reference)."""
    uses = []
    for i, tok in enumerate(code):
        if tok.text == "(" and tok.kind == _lex.PUNCT:
            end = dart._paren_object_end(code, i, types, names)
            member = dart._member_after(code, end) if end >= 0 else None
            if member is not None:
                uses.append(KeyUse(member[0], path, member[1], inferred=True))
            continue
        if tok.kind != _lex.IDENT:
            continue
        end = dart._type_accessor_end(code, i, types)
        if end < 0 and tok.text in names:
            end = i + 1
            if end < len(code) and code[end].text == "(":
                end = dart._skip_parens(code, end)
        if end < 0:
            continue
        member = dart._member_after(code, end)
        if member is not None:
            uses.append(KeyUse(member[0], path, member[1], inferred=True))
    return uses


# One line per shape of read, and of near-read, the noted-places pass must decide as the original did.
DERIVED_DART = """
String a() => AppLocalizations.of(context)!.alpha;
String b() => AppLocalizationsEn().bravo + S.current.charlie + S.of(c)?.delta;
String c() => l.echo + l!.foxtrot + l?.golf + boardL10n(ctx).hotel + boardL10n(wrap(of(ctx)))!.india;
String d() => (l ?? AppLocalizationsEn()).juliett + (widget.l).kilo + (context.words!).lima;
String e() => (a ?? l ?? boardL10n(f(1, 'x)'))).mike + (loc.AppLocalizations.of(c) ?? l).november;
String f() => (l.title).oscar + (l + w).papa + (other).quebec + other(l).romeo + (S.current).sierra;
String g() => Theme.of(context).textTheme + foo(bar).baz + [l].tango + (l)(1).uniform;
String h() => AppLocalizations.delegate + S.x.victor + AppLocalizations.of.whiskey;
String i() => '${l.xray} and $l.not ${(l ?? S.current).yankee}';
String j() => list.map((x) => x.name).zulu + open(l.alpha2;
// l.commented
"""


class SingleLexTests(unittest.TestCase):
    """One lex per Dart file gives the reads of the two-pass scan."""

    def test_derived_reads_equal_original(self):
        """For several sets of accessor names, the noted-then-decided reads equal the direct ones."""
        code = _scanner.without_comments(_lex.tokenize(DERIVED_DART, _lex.DART))
        types = frozenset({"AppLocalizations", "AppLocalizationsEn", "S"})
        seen = 0
        for names in (set(), {"l"}, {"boardL10n"}, {"l", "boardL10n", "words", "w", "a", "other", "widget", "x"}):
            reads = dart.DerivedReads(types)
            noted = reads.note(code)
            new = reads.uses("a.dart", noted, reads.decide(names))
            self.assertEqual(new, _original_derived_uses("a.dart", code, types, names), names)
            seen = max(seen, len(new))
        # The fixture means something: the widest names find many reads of both kinds.
        self.assertGreater(seen, 15)

    def test_scan_lexes_each_file_once_and_names_cross_files(self):
        """A name declared in a later file still counts in an earlier one, with one lex per file."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "lib").mkdir()
            (root / "lib" / "a.dart").write_text(
                "String t() => words.hello + (words ?? S.current).bye + tr('lookup');\n", encoding="utf-8")
            (root / "lib" / "z.dart").write_text("AppLocalizations words = make();\n", encoding="utf-8")
            (root / "lib" / "app_localizations.dart").write_text("class AppWords {}\n", encoding="utf-8")
            with mock.patch.object(_scanner, "tokens_of", side_effect=_scanner.tokens_of) as lexed:
                found = dart.scan(root, _scanner.ScanOptions(functions=("tr",)))
        self.assertEqual(sorted(call.args[0].path for call in lexed.call_args_list), ["lib/a.dart", "lib/z.dart"])
        # Order per file: configured reads, derived reads, lookup calls (the "where used" order).
        self.assertEqual([(u.key, u.file, u.inferred) for u in found.uses],
                         [("hello", "lib/a.dart", True), ("bye", "lib/a.dart", True), ("lookup", "lib/a.dart", False)])
        self.assertEqual(found.files, 2)


def _original_walk(root):
    """``configcheck.files._walk_disk`` as it was: a Path listing and two disk questions per entry."""
    stack = [root]
    while stack:
        current = stack.pop()
        for child in sorted(current.iterdir(), key=lambda p: p.name, reverse=True):
            if child.is_symlink():
                continue
            if child.is_dir():
                if not files._skipped_dir(child.name):
                    stack.append(child)
                continue
            if not files.is_protected(child.name):
                yield child


class SharedWalkTests(unittest.TestCase):
    """The cheaper walk lists the same files; one session detects the catalog sets once."""

    def test_walk_equals_original(self):
        """Same paths in the same order, with skipped folders, protected names and nesting."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _project(root)
            for rel in ("node_modules/x.js", "out-test/y.js", "a/b/c/Z.py", "a/b/.env", "a/B.txt", ".github/w.yml"):
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text("x", encoding="utf-8")
            new = list(files.walk(root))
            self.assertEqual(new, list(_original_walk(root)))
            self.assertEqual(list(files.walk(root, frozenset({".py"}))), [root / "a" / "b" / "c" / "Z.py"])

    def test_one_detection_per_session(self):
        """Two requests in a session walk once and give what an unshared detection gives."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _project(root)
            plain = detect.detect(root)
            with mock.patch.object(detect, "detect", side_effect=detect.detect) as walked:
                with files.session():
                    first, second = files.detected(root), files.detected(root)
                self.assertEqual(walked.call_count, 1)
                # Outside a session nothing is kept: the disk is read as it is now.
                files.detected(root)
                self.assertEqual(walked.call_count, 2)
        self.assertEqual(first, plain)
        self.assertEqual(second, plain)
        self.assertTrue(plain)


if __name__ == "__main__":
    unittest.main()
