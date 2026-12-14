"""Hard-coded UI text check over ``hub/``, ``dashboard/`` and ``extension/`` (WS21 task 4, ruling R29).

Every user-facing string goes through a catalog: ``t("area.key")`` in
Python, the WS08 string catalog in the pages, ``vscode.l10n.t`` in the
extension. This module finds text that skips the catalog, at the places
where text reaches a person:

Python (``.py``, parsed with ``ast``)
    Literal text passed to ``print``, ``err``/``warn`` helpers,
    ``sys.stdout.write``/``sys.stderr.write``, ``parser.error``/``exit``,
    ``sys.exit``, ``SystemExit``, and the ``help``, ``description``,
    ``epilog`` and ``usage`` keywords of argparse calls.
HTML (``.html``, parsed with ``html.parser``)
    Text between tags and the ``title``, ``placeholder``, ``alt`` and
    ``aria-label`` attributes, outside ``<script>`` and ``<style>``. An
    element with a ``data-l10n`` attribute is filled from the catalog, so
    its own text (a fallback) and its children are not flagged.
JavaScript and TypeScript (``.js``, ``.ts``, line based)
    A quoted literal as the first argument of ``show*Message``, ``alert``
    or ``confirm``, or assigned to ``textContent``, ``innerText`` or
    ``innerHTML``.

"Text" means a literal with a run of two letters; ``"-" * 40`` and
``f"{a}: {b}"`` are not text, and neither is a literal made only of the
repository's do-not-translate terms (``dnt_terms`` of
``.saropa/translate/config.yaml``, such as the product name in a page
title), because a catalog would hold the same text in every language. Raised exceptions are not checked: their
messages are details that a catalog template wraps (open item in the WS21
plan). A line may opt out with ``l10n-ignore: <reason>`` in a comment
(machine output such as JSON); the reason is required.

Strings that predate the catalog are listed in ``hardcoded_baseline.json``
so the check fails only on new text; each entry is a debt for the owning
workstream to move into its area file.
"""
from __future__ import annotations

import ast
import json
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

from hub.project_folder import project_folder
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# Folders scanned, relative to the repository root (WS21 task 4).
SCAN_ROOTS = ("scripts/.shared/hub", "dashboard", "extension")
# Folders never scanned: tests name raw text on purpose; build output and
# dependencies are not ours.
SKIP_DIRS = frozenset({"tests", "test", "__pycache__", "node_modules", "out", "dist", "fixtures"})
BASELINE = Path(__file__).with_name("hardcoded_baseline.json")
BASELINE_SCHEMA = "l10n-hardcoded-baseline.v1"
# Two letters in a row: the smallest piece of a word in any Latin-script UI text.
_WORD = re.compile(r"[A-Za-z]{2}")
# Opt-out marker; the reason after the colon is required.
_IGNORE = re.compile(r"l10n-ignore:\s*\S")

# Python call names whose arguments reach a person directly.
_PY_ALL_ARGS = frozenset({"print", "err", "warn", "SystemExit"})
# Attribute calls that print their first argument: sys.stdout.write, parser.error, sys.exit.
_PY_STREAMS = frozenset({"stdout", "stderr"})
_PY_FIRST_ARG_ATTRS = frozenset({"error", "exit"})
# argparse keywords shown in --help.
_PY_KEYWORDS = frozenset({"help", "description", "epilog", "usage"})

_HTML_ATTRS = frozenset({"title", "placeholder", "alt", "aria-label"})
_HTML_SKIP = frozenset({"script", "style"})
# HTML elements that never have a closing tag; they must not open a scope.
_HTML_VOID = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
                        "source", "track", "wbr"})
_JS_LITERAL = r"""(?P<q>["'`])(?P<text>(?:\\.|(?!(?P=q)).)*)(?P=q)"""
_JS_SINKS = (
    re.compile(r"\b(?:show(?:Information|Warning|Error)Message|alert|confirm)\s*\(\s*" + _JS_LITERAL),
    re.compile(r"\.(?:textContent|innerText|innerHTML)\s*=\s*" + _JS_LITERAL),
)


@dataclass(frozen=True)
class Finding:
    """One piece of UI text outside the catalog.

    ``path`` is relative to the repository root with forward slashes;
    ``text`` is the literal with each interpolated value shown as ``{}``.
    """

    path: str
    line: int
    sink: str
    text: str

    def key(self) -> tuple[str, str, str]:
        """Baseline identity: line numbers move, path, sink and text do not."""
        return (self.path, self.sink, self.text)


def is_text(value: str | None) -> bool:
    """True when *value* has words in it (see module docstring)."""
    return bool(value) and bool(_WORD.search(value))


# ---------------------------------------------------------------- Python


def _literal(node: ast.AST) -> str | None:
    """The literal text of *node*, or None when it is not built from literals.

    Handles plain strings, f-strings (values shown as ``{}``), ``+`` and
    ``%`` of literals, and ``"...".format(...)``.
    """
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        parts = [_literal(node.left), _literal(node.right) if isinstance(node.op, ast.Add) else None]
        # Either side may be a variable; the literal side still counts.
        found = [p for p in parts if p]
        return "".join(found) if found else None
    # "text {}".format(x): the template is the literal.
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format":
        return _literal(node.func.value)
    return None


def _call_args(call: ast.Call) -> tuple[str, list[ast.AST]]:
    """``(sink name, arguments that reach a person)`` of one call; empty when none do."""
    func = call.func
    name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
    args: list[ast.AST] = []
    if name in _PY_ALL_ARGS:
        args = list(call.args)
    elif isinstance(func, ast.Attribute) and name == "write" and isinstance(func.value, ast.Attribute) \
            and func.value.attr in _PY_STREAMS:
        # sys.stdout.write / sys.stderr.write; other .write() calls go to files.
        args = list(call.args[:1])
        name = f"{func.value.attr}.write"
    elif isinstance(func, ast.Attribute) and name in _PY_FIRST_ARG_ATTRS:
        # parser.error(msg), parser.exit(status, msg), sys.exit(msg): any string argument.
        args = list(call.args)
    keywords = [k for k in call.keywords if k.arg in _PY_KEYWORDS]
    # argparse help text is shown to the person running the command.
    if keywords:
        args += [k.value for k in keywords]
        name = name or "argparse"
    return name, args


def scan_python(source: str, path: str) -> list[Finding]:
    """Findings in one Python module (*path* is used only to label them)."""
    tree = ast.parse(source)
    lines = source.splitlines()
    out: list[Finding] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name, args = _call_args(node)
        for arg in args:
            text = _literal(arg)
            if not is_text(text):
                continue
            # The opt-out marker may sit on any line of a multi-line call.
            span = lines[node.lineno - 1:(node.end_lineno or node.lineno)]
            if any(_IGNORE.search(line) for line in span):
                continue
            out.append(Finding(path, getattr(arg, "lineno", node.lineno), name, text))
    return sorted(out, key=lambda f: (f.line, f.text))


# ---------------------------------------------------------------- HTML


class _HtmlScan(HTMLParser):
    """Collects text nodes and text attributes outside catalog-filled elements."""

    def __init__(self, path: str) -> None:
        """Start with no open elements."""
        super().__init__(convert_charrefs=True)
        self.path = path
        self.found: list[Finding] = []
        # One flag per open element: True when its text must not be flagged.
        self._quiet: list[bool] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Flag text attributes; open a quiet scope for script, style and data-l10n."""
        names = {k for k, _ in attrs}
        quiet = (self._quiet[-1] if self._quiet else False) or tag in _HTML_SKIP or "data-l10n" in names
        if not quiet:
            for key, value in attrs:
                # A data-l10n-<attr> attribute fills that attribute from the catalog.
                if key in _HTML_ATTRS and f"data-l10n-{key}" not in names and is_text(value):
                    self.found.append(Finding(self.path, self.getpos()[0], f"html@{key}", value or ""))
        # Void elements have no content and no end tag.
        if tag not in _HTML_VOID:
            self._quiet.append(quiet)

    def handle_endtag(self, tag: str) -> None:
        """Close the innermost scope (the parser does not balance tags for us)."""
        if tag not in _HTML_VOID and self._quiet:
            self._quiet.pop()

    def handle_data(self, data: str) -> None:
        """Text between tags."""
        if self._quiet and self._quiet[-1]:
            return
        text = " ".join(data.split())
        if is_text(text):
            self.found.append(Finding(self.path, self.getpos()[0], "html", text))


def scan_html(source: str, path: str) -> list[Finding]:
    """Findings in one HTML page or template."""
    parser = _HtmlScan(path)
    parser.feed(source)
    parser.close()
    lines = source.splitlines()
    # The opt-out marker works in an HTML comment on the same line.
    return [f for f in parser.found if not _IGNORE.search(lines[f.line - 1] if f.line <= len(lines) else "")]


# ---------------------------------------------------------------- JS / TS


def scan_script(source: str, path: str) -> list[Finding]:
    """Findings in one JavaScript or TypeScript file (line based)."""
    out: list[Finding] = []
    for number, line in enumerate(source.splitlines(), start=1):
        stripped = line.lstrip()
        # Comment lines describe code; they are not shown to anyone.
        if stripped.startswith(("//", "*", "/*")) or _IGNORE.search(line):
            continue
        for pattern in _JS_SINKS:
            for match in pattern.finditer(line):
                text = match.group("text")
                # Template literal values (${x}) are shown as {} like Python's.
                text = re.sub(r"\$\{[^}]*\}", "{}", text)
                if is_text(text):
                    out.append(Finding(path, number, "script", text))
    return out


# ---------------------------------------------------------------- tree


_SCANNERS = {".py": scan_python, ".html": scan_html, ".htm": scan_html, ".js": scan_script, ".ts": scan_script}


def _files(repo: Path, roots: Iterable[str]) -> list[Path]:
    """Every scannable file under *roots*, skipping ``SKIP_DIRS``; missing roots are skipped."""
    found: list[Path] = []
    for rel in roots:
        base = repo / rel
        # dashboard/ and extension/ do not exist until WS08 and WS13 add them.
        if not base.is_dir():
            continue
        for path in base.rglob("*"):
            parts = set(path.relative_to(base).parts[:-1])
            if path.is_file() and path.suffix in _SCANNERS and not parts & SKIP_DIRS \
                    and not path.name.endswith((".test.ts", ".test.js", ".d.ts")):
                found.append(path)
    return sorted(found)


def dnt_terms(repo: Path) -> tuple[str, ...]:
    """The ``dnt_terms`` of the repository's project config; empty without one."""
    for name in ("config.yaml", "config.json"):
        path = project_folder(repo) / name
        # Same lookup order as hub.project_config; the first file wins.
        if path.is_file():
            terms = safe_read.read_json(path, "hardcoded.dnt_terms", encoding="utf-8").get("dnt_terms", [])
            return tuple(t for t in terms if isinstance(t, str) and t.strip())
    return ()


def _only_terms(text: str, terms: Iterable[str]) -> bool:
    """True when *text* has no words left once every do-not-translate term is removed."""
    rest = text
    # Longest first, so "Saropa Translate" goes before "Saropa".
    for term in sorted(terms, key=len, reverse=True):
        rest = rest.replace(term, " ")
    return not is_text(rest)


def scan_tree(repo: Path, roots: Iterable[str] = SCAN_ROOTS,
              terms: Iterable[str] | None = None) -> list[Finding]:
    """Every finding under *roots* of the repository at *repo*.

    *terms* are the do-not-translate terms (default: the repository's
    config); text made only of them is not a finding.
    """
    keep = tuple(dnt_terms(repo) if terms is None else terms)
    out: list[Finding] = []
    for path in _files(Path(repo), roots):
        rel = path.relative_to(repo).as_posix()
        found = _SCANNERS[path.suffix](safe_read.read_text(path, "hardcoded.scan_tree", encoding="utf-8"), rel)
        out.extend(f for f in found if not _only_terms(f.text, keep))
    return out


def load_baseline(path: Path = BASELINE) -> Counter:
    """Accepted findings as a multiset of ``(path, sink, text)``; a missing file is empty."""
    if not path.is_file():
        return Counter()
    data = safe_read.read_json(path, "hardcoded.load_baseline", encoding="utf-8")
    # A different schema may mean different fields; refuse to guess.
    if data.get("schema") != BASELINE_SCHEMA:
        raise ValueError(f"{path.name}: schema must be {BASELINE_SCHEMA!r}")
    return Counter((e["path"], e["sink"], e["text"]) for e in data.get("entries", []))


def baseline_document(findings: Iterable[Finding]) -> dict:
    """The baseline file content for *findings* (used once per debt cleanup, by hand)."""
    entries = [{"path": f.path, "sink": f.sink, "text": f.text}
               for f in sorted(findings, key=lambda f: (f.path, f.line, f.text))]
    return {"schema": BASELINE_SCHEMA, "entries": entries}


def check(repo: Path, roots: Iterable[str] = SCAN_ROOTS,
          baseline: Counter | None = None) -> tuple[list[Finding], list[tuple[str, str, str]]]:
    """``(new findings, stale baseline entries)`` for the repository at *repo*.

    A finding is new when the baseline holds fewer copies of its key than
    the tree. A stale entry is one the tree no longer has (the text moved
    into a catalog): it should be deleted from the baseline.
    """
    accepted = load_baseline() if baseline is None else Counter(baseline)
    new: list[Finding] = []
    for finding in scan_tree(repo, roots):
        # Each accepted copy covers one finding with the same key.
        if accepted[finding.key()] > 0:
            accepted[finding.key()] -= 1
        else:
            new.append(finding)
    stale = sorted(k for k, n in accepted.items() for _ in range(n))
    return new, stale
