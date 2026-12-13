"""The tool's copy of Flutter's plural rules (``cldr_plurals.FLUTTER_RULE``) against the installed intl.

Why: ``icu.exact_form_shared``, the plural preview, the request plan and the
Doubled plural forms fix all decide what a Flutter app shows from a hand
copy of ``package:intl``'s ``lib/src/plural_rules.dart``. A later intl that
changes a rule (as CLDR 49 did for Vietnamese) would make all of them wrong
without a single failing test. This test reads the installed
``plural_rules.dart`` (read only; nothing is downloaded or run), evaluates
each target locale's rule for whole numbers and compares it with the copy,
over a much wider set of counts than the tool samples at run time.

Where the file is found:

* ``SAROPA_TRANSLATE_INTL_PLURAL_RULES``: the ``plural_rules.dart`` file or
  an intl package folder. Set but not found is a failure, not a skip (a typo
  must not silence the check).
* Otherwise the pub cache (``PUB_CACHE``, else ``%LOCALAPPDATA%\\Pub\\Cache``
  on Windows, ``~/.pub-cache`` elsewhere): the newest
  ``hosted/*/intl-*/lib/src/plural_rules.dart``.
* Neither: the comparison is skipped with the reason; the self-checks of the
  copy still run.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import ast  # noqa: E402
import os  # noqa: E402
import random  # noqa: E402
import re  # noqa: E402
import unittest  # noqa: E402
from collections.abc import Callable  # noqa: E402

from hub.validate import cldr_plurals  # noqa: E402

# The variable that names the file (or package folder) to compare with.
ENV = "SAROPA_TRANSLATE_INTL_PLURAL_RULES"
# Where the rules sit inside an intl package.
_RULES_IN_PACKAGE = Path("lib") / "src" / "plural_rules.dart"

# Counts compared: every count to 2,000 (each rule repeats every 100 or 1,000), round and near-round
# large numbers (the "million" rules of es, fr, it, pt), and a fixed pseudo-random spread up to a
# trillion, so a rule that differs only far from 0-120 (where the tool samples) is caught too.
WIDE_SAMPLES: tuple[int, ...] = tuple(sorted({
    *range(0, 2001),
    *(m * k + d for m in (10_000, 100_000, 1_000_000, 10_000_000, 1_000_000_000)
      for k in (1, 2, 3, 7, 10, 21) for d in (-1, 0, 1, 2, 11, 21)),
    *random.Random(20261203).sample(range(2001, 10**12), 3000),
}))

# Row categories intl never gives a whole count, known and documented at cldr_plurals.FLUTTER_RULE: intl
# gives Vietnamese no "one" (its default rule), while CLDR 49 has one = 0, 1.
INTL_LACKS: dict[str, set[str]] = {"vi": {"one"}}

# Dart's PluralCase names to the CLDR category names the tool uses.
_CASES = {"ZERO": "zero", "ONE": "one", "TWO": "two", "FEW": "few", "MANY": "many", "OTHER": "other"}

# One rule function: "PluralCase _ru_rule() {" up to the "}" that closes it at column 0, or the arrow form.
_FUNC = re.compile(r"^PluralCase (_\w+_rule)\(\)\s*(?:=>\s*(\w+);|\{(.*?)^\})", re.S | re.M)
# "if (COND) { return CASE; }" inside a rule body, and the closing "return CASE;".
_IF = re.compile(r"if\s*\((.*?)\)\s*\{\s*return\s+(\w+);\s*\}", re.S)
_LAST = re.compile(r"return\s+(\w+);\s*$", re.S)
# "'ru': _ru_rule," in the pluralRules map.
_MAP_ENTRY = re.compile(r"'([\w-]+)':\s*(_\w+_rule)")

# The AST nodes a translated condition may hold: arithmetic, comparisons, and/or/not, the CLDR operand
# names, integer literals and lists, and range(). Anything else means the file has a shape this reader does
# not know, and the test fails rather than guess (and nothing outside this set is ever evaluated).
_ALLOWED = (ast.Expression, ast.BoolOp, ast.And, ast.Or, ast.UnaryOp, ast.Not, ast.USub, ast.BinOp, ast.Mod,
            ast.Add, ast.Sub, ast.Compare, ast.Eq, ast.NotEq, ast.In, ast.Lt, ast.LtE, ast.Gt, ast.GtE,
            ast.Name, ast.Load, ast.Constant, ast.List, ast.Tuple, ast.Call)
_OPERANDS = frozenset({"n", "i", "v", "f", "t", "e", "range"})


def pub_cache() -> Path:
    """The pub cache folder: PUB_CACHE, else the platform default (dart pub's own choice)."""
    configured = os.environ.get("PUB_CACHE")
    # An explicit PUB_CACHE wins, as it does for dart pub itself.
    if configured:
        return Path(configured)
    # Windows keeps it under local app data; other systems in the home folder.
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "Pub" / "Cache"
    return Path.home() / ".pub-cache"


def _version(folder: Path) -> tuple[int, ...]:
    """The numeric version of an ``intl-X.Y.Z`` folder name, for picking the newest (a suffix is ignored)."""
    return tuple(int(part) for part in re.findall(r"\d+", folder.name.partition("-")[2].split("-")[0]))


def find_rules() -> tuple[Path | None, str]:
    """``(path, "")`` of the plural_rules.dart to compare with, or ``(None, reason)`` when none is installed.

    Raises FileNotFoundError when ENV is set to a place without the file: an explicit setting that
    points nowhere is a mistake to report, not a reason to skip.
    """
    configured = os.environ.get(ENV, "").strip()
    if configured:
        place = Path(configured)
        # A package folder is accepted as well as the file itself.
        candidate = place / _RULES_IN_PACKAGE if place.is_dir() else place
        if not candidate.is_file():
            raise FileNotFoundError(f"{ENV}={configured} names no plural_rules.dart")
        return candidate, ""
    cache = pub_cache()
    found = sorted((p for p in cache.glob("hosted/*/intl-*") if (p / _RULES_IN_PACKAGE).is_file()), key=_version)
    # Not installed: nothing to compare with on this PC, and nothing is downloaded.
    if not found:
        return None, (f"package:intl is not in the pub cache ({cache}); set {ENV} to its plural_rules.dart "
                      "or run flutter pub get in a Flutter project to compare the plural rules")
    return found[-1] / _RULES_IN_PACKAGE, ""


def _condition(dart: str) -> Callable[[int], bool]:
    """A Dart rule condition as a function of a whole number (v, f and t are 0 for whole numbers)."""
    text = " ".join(dart.split())
    # List.generate(89, (i) => i + 11).contains(X) is the range 11..99.
    text = re.sub(r"List\.generate\((\d+),\s*\(i\)\s*=>\s*i\s*\+\s*(\d+)\)\.contains\(([^()]*)\)",
                  lambda m: f"(({m[3]}) in range({m[2]}, {int(m[2]) + int(m[1])}))", text)
    # [a, b, c].contains(X) is membership.
    text = re.sub(r"(\[[^\]]*\])\.contains\(([^()]*)\)", r"((\2) in \1)", text)
    text = text.replace("&&", " and ").replace("||", " or ")
    # Dart "!(x)" is "not (x)"; "!=" stays a comparison.
    text = re.sub(r"!(?!=)", " not ", text)
    # _n, _i, _v, _f, _t (and _e, the compact exponent some intl versions use) are CLDR's operands.
    text = re.sub(r"\b_([nivfte])\b", r"\1", text)
    # A leading "not" leaves a space at the start, which ast reads as an indent.
    tree = ast.parse(text.strip(), mode="eval")
    for node in ast.walk(tree):
        # Only the shapes listed in _ALLOWED: an unknown construct fails the test instead of being guessed.
        if not isinstance(node, _ALLOWED) or (isinstance(node, ast.Name) and node.id not in _OPERANDS) \
                or (isinstance(node, ast.Call) and not (isinstance(node.func, ast.Name) and node.func.id == "range")):
            raise ValueError(f"unknown construct in a plural rule: {dart.strip()!r}")
    code = compile(tree, "<plural_rules.dart>", "eval")
    # Whole numbers only: n == i, no visible fraction digits, and no compact exponent (e is 0).
    return lambda count: bool(eval(code, {"__builtins__": {}, "range": range},  # noqa: S307 (checked AST above)
                                   {"n": count, "i": count, "v": 0, "f": 0, "t": 0, "e": 0}))


def read_rules(source: str) -> tuple[dict[str, Callable[[int], str]], dict[str, str]]:
    """``(rules by function name, function name by intl locale)`` read from plural_rules.dart's text."""
    rules: dict[str, Callable[[int], str]] = {}
    for match in _FUNC.finditer(source):
        name, arrow, body = match[1], match[2], match[3]
        # "PluralCase _default_rule() => OTHER;"
        if arrow:
            case = _CASES[arrow]
            rules[name] = lambda _n, _case=case: _case
            continue
        steps = [(_condition(cond), _CASES[case]) for cond, case in _IF.findall(body)]
        last = _LAST.search(body)
        # Every rule ends with a plain "return CASE;"; another shape is not understood.
        if last is None:
            raise ValueError(f"{name}: no final return")
        rules[name] = lambda n, _steps=tuple(steps), _last=_CASES[last[1]]: next(
            (case for cond, case in _steps if cond(n)), _last)
    start = source.index("final pluralRules")
    table = dict(_MAP_ENTRY.findall(source[start:]))
    return rules, table


def intl_category(rules, table, tag: str, n: int) -> str:
    """The category intl gives *n* in *tag*: exact locale ("pt_PT"), then the language, then the default.

    The same order as intl's ``verifiedLocale`` for a canonical locale, which gen-l10n passes.
    """
    locale = tag.replace("-", "_")
    name = table.get(locale) or table.get(locale.split("_")[0].lower()) or table["default"]
    return rules[name](n)


class CopySelfTests(unittest.TestCase):
    """Checks of the copy that need no intl on the PC."""

    def test_every_target_language_has_a_flutter_rule(self):
        """A language with CLDR categories but no Flutter rule would get no exact-form check at all."""
        self.assertEqual(set(cldr_plurals.FLUTTER_RULE), set(cldr_plurals.CARDINAL))

    def test_cldr_versions_cover_every_row(self):
        """Each cardinal row names the CLDR release it came from: 47 for exactly the 19 later targets, else 49."""
        self.assertEqual(set(cldr_plurals.CLDR_VERSIONS), set(cldr_plurals.CARDINAL))
        # A misspelled tag in LATER_TARGETS would silently mark a row 49.
        self.assertLessEqual(cldr_plurals.LATER_TARGETS, set(cldr_plurals.CARDINAL))
        self.assertEqual(len(cldr_plurals.LATER_TARGETS), 19)
        self.assertEqual(cldr_plurals.cldr_version("lv"), "47")
        self.assertEqual(cldr_plurals.cldr_version("pt-BR"), "49")
        self.assertIsNone(cldr_plurals.cldr_version("xx"))

    def test_runtime_samples_reach_every_category(self):
        """Every category a locale's rule gives some count also turns up among FLUTTER_SAMPLES.

        The run-time checks (``flutter_exact_spread``, ``flutter_twin_is_exact``) only look at those counts,
        so a category reached only beyond them would go unseen there.
        """
        for tag in cldr_plurals.FLUTTER_RULE:
            wide = {cldr_plurals.flutter_category(tag, n) for n in WIDE_SAMPLES}
            sampled = {cldr_plurals.flutter_category(tag, n) for n in cldr_plurals.FLUTTER_SAMPLES}
            self.assertEqual(sampled, wide, tag)

    def test_rules_repeat_where_the_samples_assume(self):
        """Away from the "million" rules, each count's category is that of its last two digits (100-199).

        FLUTTER_SAMPLES (0-120 and a million) is enough only while this holds; a rule that broke it (a
        category for, say, 1,000-1,999 only) would make the run-time spread miss counts.
        """
        for tag in cldr_plurals.FLUTTER_RULE:
            for n in WIDE_SAMPLES:
                # 0-199 are sampled directly; a whole million is the "many" rule of es, fr, it and pt.
                if n < 200 or n % 1_000_000 == 0:
                    continue
                self.assertEqual(cldr_plurals.flutter_category(tag, n), cldr_plurals.flutter_category(tag, 100 + n % 100),
                                 (tag, n))


class InstalledIntlTests(unittest.TestCase):
    """The copy against the installed intl ``plural_rules.dart`` (skipped when none is installed)."""

    @classmethod
    def setUpClass(cls):
        """Read the installed rules once; note the reason when intl is not on this PC."""
        path, cls.skip_reason = find_rules()
        if path is None:
            return
        cls.path = path
        cls.rules, cls.table = read_rules(path.read_text(encoding="utf-8"))

    def setUp(self):
        """Skip each test with the reason when intl is not installed.

        Fix: the class-level SkipTest raised in setUpClass reported no result
        per test, so the parallel runner counted fewer results than it
        discovered and called the file INCOMPLETE on any PC without intl.
        """
        # No intl in the pub cache and no setting: nothing to compare with, said plainly.
        if self.skip_reason:
            self.skipTest(self.skip_reason)

    def test_reader_understands_known_rules(self):
        """The reader itself, on rules whose answers are certain: Russian 21 is one, English 0 is other."""
        cat = lambda tag, n: intl_category(self.rules, self.table, tag, n)  # noqa: E731
        self.assertEqual([cat("ru", n) for n in (1, 2, 5, 11, 21, 111)], ["one", "few", "many", "many", "one", "many"])
        self.assertEqual([cat("en", n) for n in (0, 1, 2)], ["other", "one", "other"])
        self.assertEqual(cat("xx", 1), "other")

    def test_every_entry_matches_installed_intl(self):
        """Each FLUTTER_RULE locale gives every sampled count the category the installed intl gives it."""
        for tag in cldr_plurals.FLUTTER_RULE:
            with self.subTest(locale=tag, file=str(self.path)):
                wrong = [(n, cldr_plurals.flutter_category(tag, n), intl_category(self.rules, self.table, tag, n))
                         for n in WIDE_SAMPLES
                         if cldr_plurals.flutter_category(tag, n) != intl_category(self.rules, self.table, tag, n)]
                # The first few differences say which counts to look at in plural_rules.dart.
                self.assertEqual(wrong[:5], [], f"{tag}: (count, tool copy, intl) differ in {len(wrong)} counts; "
                                                f"update cldr_plurals.FLUTTER_RULE / flutter_category from {self.path}")

    def test_cardinal_rows_match_installed_intl(self):
        """Each offered locale's CARDINAL row (CLDR 47 or 49) against the categories the installed intl gives.

        The test above compares the Flutter rule copy; nothing compared the category rows the validator and
        the prompts require, which were read from another CLDR release than intl's. A category intl gives
        a whole count must be in the row, and every required row category must be one intl reaches, except
        the fraction- and million-only ones (OPTIONAL_CARDINAL) and INTL_LACKS. A failure names the row's
        CLDR release (cldr_plurals.CLDR_VERSIONS), so the person knows which data to re-read.
        """
        for tag, row in cldr_plurals.CARDINAL.items():
            with self.subTest(locale=tag, cldr=cldr_plurals.cldr_version(tag), file=str(self.path)):
                intl = {intl_category(self.rules, self.table, tag, n) for n in WIDE_SAMPLES}
                optional = cldr_plurals.OPTIONAL_CARDINAL.get(tag, frozenset())
                where = f"{tag}: CLDR {cldr_plurals.cldr_version(tag)} row {sorted(row)}, intl {sorted(intl)}"
                self.assertLessEqual(intl, set(row), where)
                # "other" is in every row because ICU requires it, though whole counts never reach it in
                # Polish, Russian and Ukrainian (fractions only), so it is not compared.
                self.assertEqual(set(row) - optional - intl - {"other"}, INTL_LACKS.get(tag, set()), where)

    def test_installed_rules_keep_to_the_sampled_counts(self):
        """The installed intl's own categories are all reached among FLUTTER_SAMPLES, per locale."""
        for tag in cldr_plurals.FLUTTER_RULE:
            wide = {intl_category(self.rules, self.table, tag, n) for n in WIDE_SAMPLES}
            sampled = {intl_category(self.rules, self.table, tag, n) for n in cldr_plurals.FLUTTER_SAMPLES}
            self.assertEqual(sampled, wide, tag)


class ReaderTests(unittest.TestCase):
    """The Dart rule reader on a written sample, so it is tested on PCs without intl too."""

    SAMPLE = """
PluralCase _default_rule() => OTHER;

PluralCase _x_rule() {
  if (_n == 1) {
    return ONE;
  }
  if ([3, 4].contains(_n % 100) || List.generate(2, (i) => i + 7).contains(_n % 100)) {
    return FEW;
  }
  if (!(_i == 0) && (_i % 1000000 == 0) && (_v == 0) || !(0 <= _e && _e <= 5)) {
    return MANY;
  }
  return OTHER;
}

final pluralRules = {
  'xx': _x_rule,
  'xx_YY': _default_rule,
  'default': _default_rule,
};
"""

    def test_sample(self):
        """Lists, generated ranges, not, the exponent operand and the locale fallback order."""
        rules, table = read_rules(self.SAMPLE)
        cat = lambda tag, n: intl_category(rules, table, tag, n)  # noqa: E731
        self.assertEqual([cat("xx", n) for n in (1, 3, 7, 8, 9, 2_000_000, 5)], ["one", "few", "few", "few", "other", "many", "other"])
        self.assertEqual(cat("xx-YY", 1), "other")
        self.assertEqual(cat("xx-ZZ", 1), "one")

    def test_unknown_construct_fails(self):
        """A shape the reader does not know is an error, never a guess (and never evaluated)."""
        with self.assertRaises(ValueError):
            read_rules("PluralCase _y_rule() {\n  if (print(_n)) {\n    return ONE;\n  }\n  return OTHER;\n}\n"
                       "final pluralRules = {'default': _y_rule};\n")


class FindRulesTests(unittest.TestCase):
    """Where the file is looked for; temp folders only."""

    def setUp(self):
        """Each case sets its own variables; the originals come back after it."""
        self.saved = {k: os.environ.get(k) for k in (ENV, "PUB_CACHE")}
        self.addCleanup(self._restore)

    def _restore(self):
        """Put the variables back as they were."""
        for key, value in self.saved.items():
            # A variable that was not set is removed again.
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_newest_in_the_pub_cache_and_the_setting(self):
        """The newest intl wins; ENV names a file or a package folder; ENV pointing nowhere fails."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for version in ("0.9.0", "0.20.3", "0.20.10"):
                rules = root / "hosted" / "pub.dev" / f"intl-{version}" / _RULES_IN_PACKAGE
                rules.parent.mkdir(parents=True)
                rules.write_text("", encoding="utf-8")
            os.environ.pop(ENV, None)
            os.environ["PUB_CACHE"] = str(root)
            self.assertEqual(find_rules()[0].parts[-4], "intl-0.20.10")
            os.environ[ENV] = str(root / "hosted" / "pub.dev" / "intl-0.9.0")
            self.assertEqual(find_rules()[0].parts[-4], "intl-0.9.0")
            os.environ[ENV] = str(root / "nowhere.dart")
            with self.assertRaises(FileNotFoundError):
                find_rules()
            os.environ.pop(ENV)
            os.environ["PUB_CACHE"] = str(root / "empty")
            path, reason = find_rules()
            self.assertIsNone(path)
            self.assertIn(ENV, reason)


if __name__ == "__main__":
    unittest.main()
