"""Tests for the non-ICU span kinds of hub/spans/parser.py (WS02 task 2).

Why these tests: every placeholder form in plan 3.2 must be found as one
span with its exact bytes, and look-alikes must stay text. Each kind has at
least one positive and one negative case. Strings are synthetic.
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

from hub.spans import PROFILES, Run, Span, parse, render  # noqa: E402


def spans(text, profile="generic", dnt=()):
    """(kind, text) of every top-level span, after checking the round trip."""
    parsed = parse(text, profile, dnt)
    # Every test doubles as a round-trip check.
    assert render(parsed) == text, (text, render(parsed))
    return [(i.kind, i.text) for i in parsed.items if isinstance(i, Span)]


def kinds(text, profile="generic", dnt=()):
    """Kinds of every top-level span."""
    return [k for k, _ in spans(text, profile, dnt)]


class BraceTests(unittest.TestCase):
    """Named, positional, dotted and spaced braces (plan 3.2 first rows)."""

    def test_forms(self):
        """Each form is one brace span with exact bytes."""
        for token in ("{count}", "{0}", "{a.b}", "{ name }", "{n, number}", "{d, date, short}"):
            with self.subTest(token=token):
                self.assertEqual(spans(f"x {token} y"), [("brace", token)])

    def test_not_braces(self):
        """Empty braces, a hyphenated name and a lone brace stay text."""
        for text in ("{}", "{a-b}", "a { b", "x } y"):
            with self.subTest(text=text):
                self.assertEqual(kinds(text), [])


class DollarTests(unittest.TestCase):
    """Dollar variables."""

    def test_forms(self):
        """``$_keyword``, ``$name`` and ``${x}``."""
        for token in ("$_keyword", "$name", "${x}"):
            with self.subTest(token=token):
                self.assertEqual(spans(f"a {token} b", "arb"), [("dollar", token)])

    def test_money_is_text(self):
        """``$5`` and a lone dollar are not variables."""
        self.assertEqual(kinds("costs $5 or $ more"), [])


class PrintfTests(unittest.TestCase):
    """printf tokens, including the positional form that sentinel masking broke (T10)."""

    def test_forms(self):
        """``%s``, ``%d``, ``%1$s``, ``%.2f``; ``%1$s`` is one span, not printf plus dollar."""
        for token in ("%s", "%d", "%1$s", "%.2f"):
            with self.subTest(token=token):
                self.assertEqual(spans(f"a {token} b"), [("printf", token)])

    def test_not_printf(self):
        """``50%ige`` (plan 3.2) and ``{pct}% scanned`` are not tokens."""
        self.assertEqual(kinds("ein 50%ige Chance"), [])
        self.assertEqual(spans("{pct}% scanned"), [("brace", "{pct}")])


class CodiconTests(unittest.TestCase):
    """VS Code codicons."""

    def test_forms(self):
        """``$(warning)`` and ``$(sync~spin)``."""
        self.assertEqual(spans("$(warning) {count} files", "vscode_l10n"),
                         [("codicon", "$(warning)"), ("brace", "{count}")])
        self.assertEqual(kinds("$(sync~spin) Loading"), ["codicon"])

    def test_not_codicon(self):
        """Upper case or empty parentheses are not codicons."""
        self.assertEqual(kinds("$(Warning) and $()"), [])


class MarkupTests(unittest.TestCase):
    """saropa.com ``[[x]]...[[/x]]`` pairs, on only in the html_tm profile."""

    def test_pairs_linked(self):
        """Open and close link to each other by id, nested pairs too."""
        parsed = parse("[[a]][[/a]] [[b]][[c]]Bug Fixes[[/c]][[/b]]", "html_tm")
        by_text = {}
        for item in parsed.items:
            if isinstance(item, Span):
                by_text.setdefault(item.text, []).append(item)
        for name in "abc":
            opener, closer = by_text[f"[[{name}]]"][0], by_text[f"[[/{name}]]"][0]
            with self.subTest(pair=name):
                self.assertEqual(opener.kind, "markup_open")
                self.assertEqual(closer.kind, "markup_close")
                self.assertEqual(opener.partner, closer.id)
                self.assertEqual(closer.partner, opener.id)

    def test_unpaired_close_has_no_partner(self):
        """A close without an open stays a span with partner None (validators see it)."""
        parsed = parse("text[[/a]]", "html_tm")
        span = [i for i in parsed.items if isinstance(i, Span)][0]
        self.assertEqual((span.kind, span.partner), ("markup_close", None))

    def test_off_outside_html_tm(self):
        """In the generic profile ``[[a]]`` is text."""
        self.assertEqual(kinds("[[a]]x[[/a]]"), [])


class HtmlTests(unittest.TestCase):
    """HTML tags and entities."""

    def test_tags(self):
        """Open, close, self-closing and void tags; open and close are linked."""
        parsed = parse('<b>bold</b> <br/> <br> <a href="https://x.dev">x</a>')
        got = [(i.kind, i.text) for i in parsed.items if isinstance(i, Span)]
        self.assertEqual(got, [("html_open", "<b>"), ("html_close", "</b>"), ("html_self", "<br/>"),
                               ("html_self", "<br>"), ("html_open", '<a href="https://x.dev">'),
                               ("html_close", "</a>")])
        b_open, b_close = parsed.items[0], parsed.items[2]
        self.assertEqual((b_open.partner, b_close.partner), (b_close.id, b_open.id))

    def test_not_tags(self):
        """Comparisons and a bare angle bracket stay text."""
        self.assertEqual(kinds("a < b and c > d, 3<4"), [])

    def test_entities(self):
        """Named, decimal and hex entities; a bare ampersand is text."""
        self.assertEqual(spans("a &amp; b &#39; &#x27; &ndash;"),
                         [("html_entity", "&amp;"), ("html_entity", "&#39;"),
                          ("html_entity", "&#x27;"), ("html_entity", "&ndash;")])
        self.assertEqual(kinds("Q&A and R & D"), [])


class CodeTests(unittest.TestCase):
    """Code spans."""

    def test_code_swallows_inner_tokens(self):
        """A brace inside a code span is part of the code span, not counted twice."""
        self.assertEqual(spans("Delete `{filePath}`?"), [("code", "`{filePath}`")])

    def test_not_code(self):
        """A lone backtick and a backtick pair across a newline stay text."""
        self.assertEqual(kinds("a ` b"), [])
        self.assertEqual(kinds("a `b\nc` d"), ["newline"])


class MarkdownTests(unittest.TestCase):
    """Markdown links and bold (``md_bold`` is the gap the benchmark found)."""

    def test_link(self):
        """``[`` is an md_marker linked to the ``](target)`` span; link text stays a run."""
        parsed = parse("See [the docs](https://pub.dev/packages/x) now")
        got = [(i.kind, i.text) for i in parsed.items if isinstance(i, Span)]
        self.assertEqual(got, [("md_marker", "["), ("md_link_target", "](https://pub.dev/packages/x)")])
        self.assertIn(Run("the docs", 5, 13), parsed.items)
        marker, target = [i for i in parsed.items if isinstance(i, Span)]
        self.assertEqual((marker.partner, target.partner), (target.id, marker.id))

    def test_link_with_command_target(self):
        """A ``command:`` target is part of the link target span."""
        self.assertEqual(spans("[Open](command:saropaLints.open)"),
                         [("md_marker", "["), ("md_link_target", "](command:saropaLints.open)")])

    def test_not_link(self):
        """Brackets without a target stay text."""
        self.assertEqual(kinds("[optional] value"), [])

    def test_bold(self):
        """``**0**`` gives two linked md_bold spans."""
        parsed = parse("**0** = off")
        first, second = [i for i in parsed.items if isinstance(i, Span)]
        self.assertEqual((first.kind, second.kind), ("md_bold", "md_bold"))
        self.assertEqual((first.partner, second.partner), (second.id, first.id))

    def test_not_bold(self):
        """An unclosed or space-padded marker stays text (``2 ** 3``)."""
        self.assertEqual(kinds("2 ** 3"), [])
        self.assertEqual(kinds("** not bold **"), [])


class CommandUrlTests(unittest.TestCase):
    """``command:`` URIs and URLs, which end before trailing punctuation."""

    def test_command(self):
        """A bare command URI is one span; sentence punctuation stays text."""
        self.assertEqual(spans("Run command:saropaLints.open."), [("command_uri", "command:saropaLints.open")])

    def test_not_command(self):
        """``command:`` with nothing after it, or inside a word, is text."""
        self.assertEqual(kinds("the command: run"), [])
        self.assertEqual(kinds("subcommand:x"), [])

    def test_url_trailing(self):
        """Each trailing character the plan names ends the URL before it."""
        for tail in (")", ".", ",", ";", ":", "!", "?", "'", '"', "]"):
            with self.subTest(tail=tail):
                text = f"(see https://x.dev/a{tail}"
                self.assertEqual(spans(text), [("url", "https://x.dev/a")])

    def test_url_balanced_parenthesis(self):
        """A parenthesis the URL opened stays in it."""
        url = "https://en.wikipedia.org/wiki/Dart_(language)"
        self.assertEqual(spans(f"({url})."), [("url", url)])

    def test_not_url(self):
        """A scheme with no address is text."""
        self.assertEqual(kinds("use https:// here"), [])


class EmailDomainTests(unittest.TestCase):
    """E-mail addresses and listed domains."""

    def test_email(self):
        """An address is one span."""
        self.assertEqual(spans("Write to help@example.com."), [("email", "help@example.com")])

    def test_not_email(self):
        """A handle without a domain is text."""
        self.assertEqual(kinds("ping @user or a@b"), [])

    def test_domain(self):
        """A listed TLD makes a domain span, with its path."""
        self.assertEqual(spans("Visit saropa.com."), [("domain", "saropa.com")])
        self.assertEqual(spans("e.g. github.com/saropa or"), [("domain", "github.com/saropa")])

    def test_not_domain(self):
        """File names and abbreviations are not domains."""
        self.assertEqual(kinds("Open config.json, main.dart, e.g. this"), [])


class DntTests(unittest.TestCase):
    """Do-not-translate terms with mark-aware word boundaries."""

    def test_longest_first(self):
        """``Saropa Lints`` wins over ``Saropa``."""
        self.assertEqual(spans("Saropa Lints and Saropa"), [("dnt", "Saropa Lints"), ("dnt", "Saropa")])

    def test_project_additions(self):
        """Terms passed to parse are protected too."""
        self.assertEqual(spans("Open Jupiter now", dnt=("Jupiter",)), [("dnt", "Jupiter")])

    def test_word_boundaries(self):
        """A Latin letter, digit or combining mark next to the term blocks it."""
        for text in ("Saropas", "MySaropa", "Dart2", "Saropä"):
            with self.subTest(text=text):
                self.assertEqual(kinds(text), [])

    def test_other_script_neighbor(self):
        """A Japanese particle right after the term does not block it."""
        self.assertEqual(spans("Saropaの設定"), [("dnt", "Saropa")])

    def test_shorter_term_after_longer_fails(self):
        """When the longer term runs into a letter, the shorter one still matches."""
        self.assertEqual(spans("Saropa Lintsx"), [("dnt", "Saropa")])


class WhitespaceNewlineTests(unittest.TestCase):
    """Edge whitespace and newlines."""

    def test_edges(self):
        """Leading and trailing whitespace are spans with exact bytes."""
        self.assertEqual(spans(" in {0}s "), [("lead_ws", " "), ("brace", "{0}"), ("trail_ws", " ")])
        self.assertEqual(spans(" x\t"), [("lead_ws", " "), ("trail_ws", "\t")])

    def test_whitespace_only(self):
        """A whitespace-only string is one lead_ws span, not two."""
        self.assertEqual(spans("   "), [("lead_ws", "   ")])

    def test_inner_space_is_text(self):
        """Inner spaces are text."""
        self.assertEqual(kinds("a  b"), [])

    def test_newlines(self):
        """LF, CRLF (built in code, plan Windows notes), CR and the escaped form."""
        self.assertEqual(spans("a\nb\r\nc\rd\\ne"),
                         [("newline", "\n"), ("newline", "\r\n"), ("newline", "\r"), ("newline", "\\n")])


class ProfileTests(unittest.TestCase):
    """Profiles switch kinds on and off and never change matching."""

    def test_plan_profiles_exist(self):
        """Every profile the plan names exists."""
        for name in ("generic", "arb", "vscode_l10n", "vscode_json", "nls", "web_json", "html_tm", "static_json"):
            with self.subTest(profile=name):
                self.assertIn(name, PROFILES)

    def test_unknown_profile(self):
        """An unknown profile is an error, not a silent fallback."""
        with self.assertRaises(ValueError):
            parse("x", "nope")

    def test_same_match_where_on(self):
        """A kind that is on in two profiles gives the same spans in both."""
        text = "$(warning) {0} `code` https://x.dev"
        self.assertEqual(spans(text, "generic"), spans(text, "vscode_l10n"))

    def test_ids_in_source_order(self):
        """Ids are 1-based and follow source order."""
        parsed = parse("{a} `b` {c}")
        ids = [i.id for i in parsed.items if isinstance(i, Span)]
        self.assertEqual(ids, [1, 2, 3])


if __name__ == "__main__":
    unittest.main()
