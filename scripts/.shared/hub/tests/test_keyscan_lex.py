"""Tokenizer of the key scan (WS23 task 2 support).

Why these tests: a lexer slip turns a string into code or code into a
string, and then a key is invented or lost. Pinned: escapes are decoded,
substitutions keep only the literal prefix, Dart raw and triple-quoted
strings and nested comments, TS regex literals, and loud failure on a cut
file.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import unittest  # noqa: E402

from hub.keyscan import _lex  # noqa: E402
from hub.keyscan._lex import (  # noqa: E402
    COMMENT,
    DART,
    STR,
    TMPL,
    TS,
    LexError,
    tokenize,
)


def strings(source: str, lang: str) -> list[tuple[str, str]]:
    """(kind, text) of the string tokens."""
    return [(t.kind, t.text) for t in tokenize(source, lang) if t.kind in (STR, TMPL)]


class TsTests(unittest.TestCase):
    """TypeScript and JSON rules."""

    def test_escapes_decoded(self):
        """\\' \\n \\u0041 and \\u{1F600} decode to their characters."""
        self.assertEqual(strings(r"x('it\'s\nA\u{1F600}')", TS), [(STR, "it's\nA\U0001F600")])

    def test_template_prefix(self):
        """A template with ${...} keeps the text before the first substitution.

        The substitution body is tokenized too (its tokens follow the
        template's), so the nested template appears after the outer one.
        """
        self.assertEqual(strings("`a.${b + `c${d}`}.e`", TS), [(TMPL, "a."), (TMPL, "c")])

    def test_template_without_substitution_is_constant(self):
        """A template with no ${} is a plain string."""
        self.assertEqual(strings("`plain`", TS), [(STR, "plain")])

    def test_regex_literal_skipped(self):
        """Quotes inside a regex literal are not strings; division is not a regex."""
        self.assertEqual(strings("const r = /'[/]\"/g; const q = a / b / 'x';", TS), [(STR, "x")])

    def test_comments_kept_with_lines(self):
        """Line and block comments become comment tokens with their line."""
        toks = [t for t in tokenize("a\n// l10n:passthrough\n/* b */", TS) if t.kind == COMMENT]
        self.assertEqual([(t.text, t.line) for t in toks], [("l10n:passthrough", 2), ("b", 3)])

    def test_optional_chaining_token(self):
        """?. is one token."""
        self.assertIn("?.", [t.text for t in tokenize("a?.b", TS)])

    def test_errors(self):
        """Unclosed string, comment and newline in a quote raise LexError."""
        for source in ("'abc", "/* x", "'a\nb'", "`a${b`"):
            with self.subTest(source=source), self.assertRaises(LexError):
                tokenize(source, TS)

    def test_unknown_language(self):
        """Only the two known languages are accepted."""
        with self.assertRaises(ValueError):
            tokenize("x", "python")


class DartTests(unittest.TestCase):
    """Dart rules."""

    def test_interpolation_prefix(self):
        """$name and ${expr} are substitutions; \\$ is a literal dollar."""
        self.assertEqual(strings(r"f('a$b', 'c${d}e', 'cost \$5')", DART),
                         [(TMPL, "a"), (TMPL, "c"), (STR, "cost $5")])

    def test_raw_and_triple(self):
        """r'...' has no escapes or interpolation; triple quotes span lines."""
        self.assertEqual(strings("f(r'a\\n$b', '''x\ny''')", DART), [(STR, "a\\n$b"), (STR, "x\ny")])

    def test_identifier_ending_in_r_is_not_raw(self):
        """bar'x' is an identifier then a string, not a raw string."""
        toks = tokenize("bar'x'", DART)
        self.assertEqual([(t.kind, t.text) for t in toks], [(_lex.IDENT, "bar"), (STR, "x")])

    def test_nested_block_comment(self):
        """Dart block comments nest."""
        self.assertEqual(strings("/* a /* b */ 'c' */ 'd'", DART), [(STR, "d")])


if __name__ == "__main__":
    unittest.main()
