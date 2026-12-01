"""Key scan of Python sources, plural lookups, literal choices and sibling catalogs.

Why these tests: the hub's own check marked all 4,660 texts "maybe still used"
because its code (Python ``t("key")`` calls, the dashboard's ``tp`` plural
lookup) was never scanned. Each case here is one way a real use must be seen,
and one way a doubt must stay a doubt (R31: never call a text unused when a
run-time name could still read it).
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

from hub.keyscan import _lex, scan_project  # noqa: E402


def make(root: Path, files: dict[str, str]) -> None:
    """Write *files* (relative path -> text) under *root*."""
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def catalog(*keys: str) -> str:
    """A flat English catalog JSON text with each key mapped to itself."""
    return json.dumps({k: k for k in keys})


class PythonLexerTests(unittest.TestCase):
    """The Python tokenizer gives the scanners the same token shapes as the TS one."""

    def test_strings_fstrings_and_comments(self) -> None:
        """A comment's apostrophe is not a string; an f-string keeps its literal start as a template."""
        tokens = _lex.tokenize("# it's here\nx = t('a.b')\ny = t(f'pre.{n}.x')\nz = t('p' 'q')\n", _lex.PY)
        kinds = [(tok.kind, tok.text) for tok in tokens if tok.kind in (_lex.STR, _lex.TMPL, _lex.COMMENT)]
        self.assertEqual(kinds, [(_lex.COMMENT, "it's here"), (_lex.STR, "a.b"), (_lex.TMPL, "pre."),
                                 (_lex.STR, "p"), (_lex.STR, "q")])

    def test_line_numbers(self) -> None:
        """Lines are 1-based and follow the source, also after a multi-line string."""
        tokens = _lex.tokenize('"""a\nb"""\nt("k")\n', _lex.PY)
        self.assertEqual([tok.line for tok in tokens if tok.text == "k"], [3])


class ScanTests(unittest.TestCase):
    """Whole-project scans on tiny synthetic projects."""

    def run_scan(self, files: dict[str, str], resources: list[dict]):
        """Scan a temp project built from *files*."""
        with tempfile.TemporaryDirectory() as tmp:
            make(Path(tmp), files)
            return scan_project(Path(tmp), resources)

    def test_python_lookup_used_and_unused(self) -> None:
        """A key read by t() is used; an unreferenced key in a trusted scan is unused; a choice reads both."""
        result = self.run_scan(
            {"en.json": catalog("a.one", "a.two", "a.three", "a.dead"),
             "code.py": 'from x import t\nt("a.one")\nt("a.two" if c else "a.three")\n'},
            [{"name": "hub", "adapter": "vscode_en_json", "source": "en.json", "pattern": "{file_tag}.json",
              "key_scan": {"sources": ["*.py"], "functions": ["t"]}}])
        self.assertEqual([u.key for u in result.unused_in_source], ["a.dead"])
        self.assertEqual(result.possibly_used, [])

    def test_python_fstring_prefix_is_a_pattern_not_unused(self) -> None:
        """f"status.{x}" can build any status.* key: those are possibly used with the pattern, others unused."""
        result = self.run_scan(
            {"en.json": catalog("status.idle", "other.a", "other.b", "keep.me"),
             "code.py": 't(f"status.{x}")\nt("other.a")\nt("keep.me")\nt("other.b")\n'},
            [{"name": "hub", "adapter": "vscode_en_json", "source": "en.json", "pattern": "{file_tag}.json",
              "key_scan": {"sources": ["*.py"], "functions": ["t"]}}])
        self.assertEqual([(p.key, p.pattern, p.reason) for p in result.possibly_used],
                         [("status.idle", "status.*", "dynamic_prefix")])
        self.assertEqual(result.unused_in_source, [])

    def test_plural_lookup_reads_every_form(self) -> None:
        """tp("base") uses base.one and base.other, and a form the catalog lacks is not "missing"."""
        result = self.run_scan(
            {"en.json": catalog("n.one", "n.other", "t.x", "t.y", "t.z"),
             "app.js": 'tp("n", 3);\nt("t.x");\nt("t.y");\nt("t.z");\n'},
            [{"name": "dash", "adapter": "web_json", "source": "en.json", "pattern": "{file_tag}.json",
              "key_scan": {"sources": ["*.js"], "functions": ["t"], "plural_functions": ["tp"]}}])
        self.assertEqual(result.unused_in_source, [])
        self.assertEqual(result.missing_from_catalog, [])

    def test_sibling_catalogs_are_not_missing_from_each_other(self) -> None:
        """One lookup function over two catalogs: a key of the other file is not a typo here."""
        section = {"sources": ["*.js"], "functions": ["t"]}
        result = self.run_scan(
            {"a.en.json": catalog("a.k"), "b.en.json": catalog("b.k"), "app.js": 't("a.k"); t("b.k"); t("c.k");\n'},
            [{"name": "A", "adapter": "web_json", "source": "a.en.json", "pattern": "a.{file_tag}.json", "key_scan": section},
             {"name": "B", "adapter": "web_json", "source": "b.en.json", "pattern": "b.{file_tag}.json", "key_scan": section}])
        # Only the key neither catalog has is missing (once per catalog that reads it).
        self.assertEqual({m.key for m in result.missing_from_catalog}, {"c.k"})

    def test_scan_that_reads_no_code_trusts_nothing(self) -> None:
        """Sources that match no file leave every text uncertain, never unused (the 4,660-row case)."""
        result = self.run_scan(
            {"en.json": catalog("a", "b", "c")},
            [{"name": "hub", "adapter": "vscode_en_json", "source": "en.json", "pattern": "{file_tag}.json",
              "key_scan": {"sources": ["nothing/**/*.py"], "functions": ["t"]}}])
        self.assertEqual(result.unused_in_source, [])
        self.assertEqual({p.reason for p in result.possibly_used}, {"scan_untrusted"})

    def test_regex_in_template_substitution(self) -> None:
        """A regex literal with a quote inside "${...}" no longer stops the scan of the file."""
        tokens = _lex.tokenize("const a = `x='${s.replace(/'/g, \"q\")}'`;\n", _lex.TS)
        self.assertTrue(any(tok.text == "replace" for tok in tokens))


if __name__ == "__main__":
    unittest.main()
