"""Small tokenizer for the source languages the key scan reads: TypeScript, JavaScript, JSON and Dart.

The scanners need four things from a source file: string literals (decoded,
so ``'it\\'s'`` matches the catalog key ``it's``), whether a literal has a
substitution (``${x}`` in TS templates, ``$x`` or ``${x}`` in Dart), the
identifiers and punctuation around a call, and comments (for markers such as
``// l10n:passthrough``). A regular expression over raw text gets all four
wrong in edge cases: a call inside a comment, a quote inside a string, a
call split over lines. So this is a real, if small, lexer.

Why not ``hub.adapters.ts_registry.tokenize``: it drops comments (markers
live there), has no Dart rules (raw strings, triple quotes, ``$name``
interpolation, nested block comments) and raises adapter errors. The escape
rules are the same ECMAScript ones.

Limits, chosen and documented instead of guessed:

* TS regular-expression literals are recognized by the usual rule (a ``/``
  where an expression can start); a regex in an unusual position may be
  read as division. Strings inside a misread regex can then shift; the scan
  of that file stops with :class:`LexError` rather than reading garbage.
* Template substitutions are found by brace counting, with nested strings
  and templates handled; the literal text before the first substitution is
  kept as the token's prefix. The code inside each ``${...}`` (and a Dart
  ``$name``) is tokenized too and its tokens follow the literal's token:
  ``'${l.sendToFamily}'`` reads a catalog key, and skipping substitution
  bodies hid such reads from every scanner, which then called the key unused.

Python note: written for 3.11 or newer; nothing here needs a newer feature.
"""
from __future__ import annotations

import ast
import bisect
import io
import re
import tokenize as pytokenize
from typing import NamedTuple

# Token kinds, in one place.
STR = "str"          # constant string literal; text is the decoded value
TMPL = "tmpl"        # literal with a substitution; text is the decoded prefix before it
IDENT = "ident"
PUNCT = "punct"
COMMENT = "comment"  # text is the comment body without its markers
# Languages; JSON uses the TS rules (its strings are a subset).
TS = "ts"
DART = "dart"
# Python sources (the hub's own ``t("key")`` lookups); tokenized by the standard library, see _python_tokens.
PY = "py"

_SIMPLE_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f", "v": "\v", "0": "\0"}
_IDENT_EXTRA = "_$"
# Runs the lexer takes in one step instead of one Python iteration per character (fix for a slow
# project check: contacts has 166 MB of Dart). In a text pattern "\s" is str.isspace and "\w" is
# str.isalnum or "_", the tests made per character (test_health_speed checks every code point).
_SPACE_RUN = re.compile(r"\s+")
_WORD_RUN = re.compile(r"[\w$]+")
_NEWLINE_CHAR = re.compile(r"\n")
# The only characters a string body has to stop at: a closing quote, an escape, a line end or a
# substitution. Everything between two of them is plain text.
_STRING_SPECIAL = re.compile(r"""[\\\n$'"`]""")
# Punctuation or keywords after which a "/" starts a regular expression in TS.
_REGEX_AFTER_PUNCT = set("(,=:[!&|?{};+-*%<>~^")
_REGEX_AFTER_WORDS = {"return", "typeof", "case", "do", "else", "in", "of", "new", "delete", "void",
                      "throw", "yield", "await"}


class LexError(ValueError):
    """The file cannot be tokenized (unclosed string or comment, bad escape)."""


class Token(NamedTuple):
    """One token: kind, text, 1-based line and source offsets [start, end).

    A named tuple, not a frozen dataclass: tens of millions are built per
    project check, and a frozen dataclass sets each field through a call.
    """

    kind: str
    text: str
    line: int
    start: int
    end: int


class _Lexer:
    """One pass over one file; see :func:`tokenize`."""

    def __init__(self, source: str, lang: str) -> None:
        """Keep the text and the newline offsets used for line numbers."""
        self.src = source
        self.lang = lang
        self.n = len(source)
        self._newlines = [found.start() for found in _NEWLINE_CHAR.finditer(source)]
        # Substitution bodies [start, end) of the literal _string read last; run()
        # tokenizes them so code inside "${...}" is visible to the scanners.
        self._last_subst: list[tuple[int, int]] = []

    def line(self, pos: int) -> int:
        """1-based line of offset *pos*."""
        return bisect.bisect_right(self._newlines, pos - 1) + 1

    def fail(self, what: str, pos: int) -> LexError:
        """Uniform error naming the line."""
        return LexError(f"{what} at line {self.line(pos)}")

    # ----- main loop ---------------------------------------------------

    def run(self) -> list[Token]:
        """All tokens of the file, in order.

        Whitespace, identifiers and punctuation are nearly all of a file, so
        they are built without helper calls. A first character of an
        identifier cannot start a comment or a string, so testing it early
        decides nothing differently.
        """
        src, n = self.src, self.n
        out: list[Token] = []
        append = out.append
        # Looked up once: each is used for millions of tokens.
        newlines, line_of, make = self._newlines, bisect.bisect_right, tuple.__new__
        space_run, word_run = _SPACE_RUN.match, _WORD_RUN.match
        dart, ts = self.lang == DART, self.lang == TS
        i = 0
        while i < n:
            ch = src[i]
            # Whitespace only separates tokens.
            if ch.isspace():
                i = space_run(src, i).end()
            elif ch.isalnum() or ch in _IDENT_EXTRA:
                # Dart raw strings: r'...', r"...", r'''...'''.
                if dart and ch in "rR" and i + 1 < n and src[i + 1] in "'\"" and not self._ident_char_before(i):
                    tok, i = self._string(i + 1, raw=True, token_start=i)
                    append(tok)
                    continue
                end = word_run(src, i).end()
                append(make(Token, (IDENT, src[i:end], line_of(newlines, i - 1) + 1, i, end)))
                i = end
            elif ch == "/" and src.startswith("//", i):
                end = src.find("\n", i)
                end = n if end < 0 else end
                append(Token(COMMENT, src[i + 2:end].strip(), self.line(i), i, end))
                i = end
            elif ch == "/" and src.startswith("/*", i):
                end = self._block_comment_end(i)
                append(Token(COMMENT, src[i + 2:end - 2].strip(), self.line(i), i, end))
                i = end
            elif ch in "'\"" or (ch == "`" and ts):
                tok, i = self._string(i, raw=False, token_start=i)
                append(tok)
                # Code inside the literal's substitutions follows the literal's token.
                out.extend(self._substitution_tokens(self._last_subst))
            elif ch == "/" and ts and self._regex_allowed(out):
                i = self._skip_regex(i)
            else:
                # "?." is one token so optional chaining reads like ".".
                end = i + 2 if ch == "?" and src.startswith("?.", i) else i + 1
                append(make(Token, (PUNCT, src[i:end], line_of(newlines, i - 1) + 1, i, end)))
                i = end
        return out

    def _substitution_tokens(self, spans: list[tuple[int, int]]) -> list[Token]:
        """Tokens of the code in each substitution body, with offsets and lines of this file.

        Each body is lexed on its own (it is a complete expression), so a
        nested literal with its own substitutions is handled by the same rule.
        """
        out: list[Token] = []
        for start, end in spans:
            for tok in _Lexer(self.src[start:end], self.lang).run():
                # Offsets and lines are relative to the body; shift them back into the file.
                out.append(Token(tok.kind, tok.text, self.line(tok.start + start),
                                 tok.start + start, tok.end + start))
        return out

    def _ident_char_before(self, i: int) -> bool:
        """True when *i* continues an identifier (``bar'x'`` is not a raw string prefix)."""
        return i > 0 and (self.src[i - 1].isalnum() or self.src[i - 1] in _IDENT_EXTRA)

    def _block_comment_end(self, i: int) -> int:
        """Offset after the block comment starting at *i*; Dart block comments nest."""
        depth, j = 0, i
        while j < self.n:
            # Dart allows /* /* */ */; TS ends at the first */.
            if self.src.startswith("/*", j) and (depth == 0 or self.lang == DART):
                depth += 1
                j += 2
            elif self.src.startswith("*/", j):
                depth -= 1
                j += 2
                # Outermost comment closed.
                if depth == 0:
                    return j
            else:
                j += 1
        raise self.fail("unclosed comment", i)

    # ----- strings -----------------------------------------------------

    def _string(self, i: int, *, raw: bool, token_start: int) -> tuple[Token, int]:
        """Read the literal whose opening quote is at *i*."""
        src = self.src
        quote = src[i]
        triple = self.lang == DART and src.startswith(quote * 3, i)
        closer = quote * 3 if triple else quote
        j = i + len(closer)
        parts: list[str] = []
        has_subst = False
        # Bodies of this literal's substitutions, kept for run() (see _substitution_tokens).
        spans: list[tuple[int, int]] = []
        while True:
            # Plain text up to the next character that can mean something is taken whole.
            found = _STRING_SPECIAL.search(src, j)
            stop = self.n if found is None else found.start()
            # Text after a substitution is not part of the prefix.
            if stop > j and not has_subst:
                parts.append(src[j:stop])
            j = stop
            # End of file inside a literal: never read half a value.
            if j >= self.n:
                raise self.fail("unclosed string", token_start)
            ch = src[j]
            if src.startswith(closer, j):
                j += len(closer)
                break
            # Escapes: none in raw Dart strings.
            if ch == "\\" and not raw:
                text, j = self._escape(j)
                # Text after a substitution is not part of the prefix.
                if not has_subst:
                    parts.append(text)
                continue
            # Only templates and Dart triple-quoted strings may span lines.
            if ch == "\n" and not triple and quote != "`":
                raise self.fail("newline in string", j)
            # TS template substitution.
            if quote == "`" and src.startswith("${", j):
                has_subst = True
                body = j + 2
                j = self._skip_braced(body)
                # The body ends before the closing "}".
                spans.append((body, j - 1))
                continue
            # Dart interpolation: ${expr} or $identifier (not in raw strings).
            if self.lang == DART and ch == "$" and not raw:
                if src.startswith("${", j):
                    has_subst = True
                    body = j + 2
                    j = self._skip_braced(body)
                    spans.append((body, j - 1))
                    continue
                nxt = src[j + 1:j + 2]
                if nxt and (nxt.isalpha() or nxt == "_"):
                    has_subst = True
                    j += 1
                    body = j
                    while j < self.n and (src[j].isalnum() or src[j] == "_"):
                        j += 1
                    # "$name" is an identifier read; kept so a name reference is seen.
                    spans.append((body, j))
                    continue
            # Characters after a substitution are not part of the prefix.
            if not has_subst:
                parts.append(ch)
            j += 1
        kind = TMPL if has_subst else STR
        # Set last: nested literals read by _skip_braced overwrite it while this one is read.
        self._last_subst = spans
        return Token(kind, "".join(parts), self.line(token_start), token_start, j), j

    def _escape(self, j: int) -> tuple[str, int]:
        """Decode the escape whose backslash is at *j*; return (text, next offset)."""
        src = self.src
        # A backslash as the last character cannot escape anything.
        if j + 1 >= self.n:
            raise self.fail("bad escape", j)
        ch = src[j + 1]
        # Line continuation contributes nothing.
        if ch == "\n":
            return "", j + 2
        if ch == "\r":
            return "", j + 3 if src[j + 2:j + 3] == "\n" else j + 2
        if ch in _SIMPLE_ESCAPES:
            return _SIMPLE_ESCAPES[ch], j + 2
        try:
            # \xHH
            if ch == "x":
                return chr(int(src[j + 2:j + 4], 16)), j + 4
            if ch == "u":
                # \u{X...} code point form (TS and Dart).
                if src[j + 2:j + 3] == "{":
                    close = src.index("}", j + 3)
                    return chr(int(src[j + 3:close], 16)), close + 1
                return chr(int(src[j + 2:j + 6], 16)), j + 6
        except ValueError as exc:  # malformed hex digits or no closing brace
            raise self.fail("bad escape", j) from exc
        # Any other escaped character stands for itself (\' \" \\ \` \$).
        return ch, j + 2

    def _skip_braced(self, j: int) -> int:
        """Offset after the ``}`` closing a substitution whose body starts at *j*."""
        depth = 1
        # Last non-space character read: tells a regex literal ("replace(/'/g, x)") from a division.
        prev = ""
        while j < self.n:
            ch = self.src[j]
            # Fix: a regex literal inside a substitution ("${s.replace(/'/g, '')}") was read as a string
            # starting at its quote, which ended the scan of the whole file with "newline in string".
            # Same rule as the main loop: "/" starts a regex only where a value cannot precede it.
            if ch == "/" and self.lang == TS and prev in _REGEX_AFTER_PUNCT and self.src[j + 1:j + 2] not in ("/", "*"):
                j = self._skip_regex(j)
                prev = "/"
                continue
            # Strings inside the substitution may contain braces.
            if ch in "'\"" or (ch == "`" and self.lang == TS):
                _tok, j = self._string(j, raw=False, token_start=j)
                prev = ch
                continue
            if not ch.isspace():
                prev = ch
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                # The substitution's own closing brace.
                if depth == 0:
                    return j + 1
            j += 1
        raise self.fail("unclosed substitution", j)

    # ----- TS regular expressions --------------------------------------

    def _regex_allowed(self, out: list[Token]) -> bool:
        """True when a "/" here starts a regular expression (no value before it)."""
        prev = next((t for t in reversed(out) if t.kind != COMMENT), None)
        # Start of file: an expression may start.
        if prev is None:
            return True
        if prev.kind == PUNCT:
            return prev.text in _REGEX_AFTER_PUNCT
        return prev.kind == IDENT and prev.text in _REGEX_AFTER_WORDS

    def _skip_regex(self, i: int) -> int:
        """Offset after the regular expression literal starting at *i*, flags included."""
        src = self.src
        j = i + 1
        in_class = False
        while j < self.n:
            ch = src[j]
            # A regex cannot span lines; this was not a regex after all.
            if ch == "\n":
                raise self.fail("unclosed regular expression", i)
            if ch == "\\":
                j += 2
                continue
            # "/" inside [...] does not end the literal.
            if ch == "[":
                in_class = True
            elif ch == "]":
                in_class = False
            elif ch == "/" and not in_class:
                j += 1
                # Flags.
                while j < self.n and src[j].isalpha():
                    j += 1
                return j
            j += 1
        raise self.fail("unclosed regular expression", i)


def _line_starts(source: str) -> list[int]:
    """Offset of the first character of every line (index 0 is line 1), for (row, col) -> offset."""
    starts = [0]
    for i, ch in enumerate(source):
        if ch == chr(10):
            starts.append(i + 1)
    return starts


def _py_literal(text: str) -> tuple[str, bool]:
    """``(decoded value, has substitution)`` of one Python string token's source text.

    A plain literal is decoded by ``ast.literal_eval`` (escapes, prefixes). An
    f-string is not evaluable, so its value is the text before the first
    ``{`` field (``{{`` is a literal brace): the same "known prefix" the
    scanners use for a TS template, so ``f"status.{name}"`` is a dynamic call
    that starts with ``status.``.
    """
    head = text.lstrip("rRbBuUfF")
    prefix = text[:len(text) - len(head)].lower()
    if "f" in prefix:
        quote = head[:3] if head[:3] in ('"""', "'''") else head[:1]
        body = head[len(quote):len(head) - len(quote)]
        out, i = [], 0
        while i < len(body):
            if body.startswith("{{", i):
                out.append("{")
                i += 2
            elif body[i] == "{":
                return "".join(out), True
            else:
                out.append(body[i])
                i += 1
        return "".join(out), False
    try:
        value = ast.literal_eval(text)
    except (ValueError, SyntaxError):
        # Undecodable escape: keep the raw body so the scan goes on; a wrong key only makes a text look "missing".
        quote = head[:3] if head[:3] in ('"""', "'''") else head[:1]
        return head[len(quote):len(head) - len(quote)], False
    return (value if isinstance(value, str) else ""), False


def _python_tokens(source: str) -> list[Token]:
    """Tokens of Python *source* in the scanners' common shape (strings decoded, comments kept).

    The standard ``tokenize`` module is the lexer: it knows triple quotes,
    prefixes and line continuations, which a hand-written copy of the TS rules
    would get wrong (``#`` comments hold apostrophes). On Python 3.12+ an
    f-string arrives as FSTRING_START..FSTRING_END pieces; they are folded
    back into one literal token so every version gives the same tokens.
    """
    starts = _line_starts(source)

    def offset(pos: tuple[int, int]) -> int:
        """Absolute offset of a tokenize (row, col) position."""
        return starts[min(pos[0], len(starts)) - 1] + pos[1]

    out: list[Token] = []
    fstart = getattr(pytokenize, "FSTRING_START", None)
    fmiddle = getattr(pytokenize, "FSTRING_MIDDLE", None)
    fend = getattr(pytokenize, "FSTRING_END", None)
    # Open f-string (3.12+): depth, first token position, literal text before the first field, field seen.
    depth, begin, prefix, has_sub = 0, None, [], False
    try:
        for tok in pytokenize.generate_tokens(io.StringIO(source).readline):
            if fstart is not None and tok.type == fstart:
                if depth == 0:
                    begin, prefix, has_sub = tok, [], False
                depth += 1
                continue
            if depth:
                if tok.type == fend:
                    depth -= 1
                    if depth == 0:
                        kind = TMPL if has_sub else STR
                        out.append(Token(kind, "".join(prefix), begin.start[0], offset(begin.start), offset(tok.end)))
                elif depth == 1 and tok.type == fmiddle and not has_sub:
                    prefix.append(tok.string)
                elif depth == 1 and tok.type == pytokenize.OP and tok.string == "{":
                    # The first field ends the known text; later literal pieces are not part of the prefix.
                    has_sub = True
                continue
            if tok.type == pytokenize.STRING:
                value, sub = _py_literal(tok.string)
                out.append(Token(TMPL if sub else STR, value, tok.start[0], offset(tok.start), offset(tok.end)))
            elif tok.type == pytokenize.NAME:
                out.append(Token(IDENT, tok.string, tok.start[0], offset(tok.start), offset(tok.end)))
            elif tok.type == pytokenize.NUMBER:
                # Numbers lex as identifiers in the other languages too (the reference net skips them).
                out.append(Token(IDENT, tok.string, tok.start[0], offset(tok.start), offset(tok.end)))
            elif tok.type == pytokenize.OP:
                out.append(Token(PUNCT, tok.string, tok.start[0], offset(tok.start), offset(tok.end)))
            elif tok.type == pytokenize.COMMENT:
                out.append(Token(COMMENT, tok.string.lstrip("#").strip(), tok.start[0], offset(tok.start), offset(tok.end)))
    except (pytokenize.TokenError, IndentationError, SyntaxError) as exc:
        # Same contract as the other lexers: the caller names the file.
        raise LexError(str(exc)) from exc
    return out


def tokenize(source: str, lang: str) -> list[Token]:
    """Tokens of *source* in language *lang* (:data:`TS`, :data:`DART` or :data:`PY`); raises LexError."""
    # Unknown languages would silently use the wrong string rules.
    if lang not in (TS, DART, PY):
        raise ValueError(f"unknown source language {lang!r}")
    if lang == PY:
        return _python_tokens(source)
    return _Lexer(source, lang).run()
