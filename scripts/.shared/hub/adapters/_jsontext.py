"""Position-aware JSON for the adapters: parse with offsets, edit without reformatting.

Why not ``json.loads`` plus ``json.dumps``: dumping rebuilds the whole file,
which changes indentation, key order, escapes and line endings of every key
(hub plan 11.1, invariant 6, incidents 2 and 17). This module keeps the
original text and turns each change into a replacement of the exact
character range of one value, one member or one insertion point, so every
byte outside those ranges is untouched.

The text is decoded as UTF-8 (a leading BOM is kept aside and written back),
and UTF-8 decode then encode is the identity on valid input, so unchanged
regions are byte-identical after rendering.
"""
from __future__ import annotations

import bisect
import json
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from hub.adapters.base import (AdapterReadError, AdapterRenderError, ConflictMarkersError, DuplicateKeysError,
                               InvalidJsonError)
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

BOM = "﻿"
# Default indentation step when a file shows none (an empty or one-line file).
DEFAULT_INDENT = "  "
_WS = " \t\r\n"
# One line break as an editor counts it: CRLF, LF or a lone CR.
_LINE_BREAK = re.compile(r"\r\n|\r|\n")
# A run of JSON whitespace (possibly empty); one match skips a whole gap in C instead of a loop per character.
_WS_RUN = re.compile(r"[ \t\r\n]*")
# The json module's string-literal decoder (its C version when built): the same decoding json.loads applies.
_scanstring = json.decoder.scanstring


@dataclass
class Node:
    """One JSON value: kind, character range in the text, and its children."""

    kind: str                 # "object", "array", "string", "number", "literal"
    start: int                # offset of the first character of the value
    end: int                  # offset one past the last character
    value: object = None      # decoded value for scalars
    members: list[Member] = field(default_factory=list)   # objects
    items: list[Node] = field(default_factory=list)       # arrays


@dataclass
class Member:
    """One ``"key": value`` pair of an object."""

    key: str
    key_start: int            # offset of the key's opening quote
    key_end: int              # offset one past the key's closing quote
    node: Node


class _Parser:
    """Recursive-descent JSON parser that records offsets.

    Only run on text ``json.loads`` already accepted, so it reports
    structure, not grammar errors.
    """

    def __init__(self, text: str):
        """Hold the text and the read position."""
        self.text = text
        self.pos = 0

    def skip_ws(self) -> None:
        """Advance past JSON whitespace.

        Fix (owner report 2026-12-10, Review still minutes on contacts): a Python loop per character spent
        about 4 s of every read of contacts' language files; one regex match per gap runs in C.
        """
        self.pos = _WS_RUN.match(self.text, self.pos).end()

    def value(self) -> Node:
        """Parse the value at the current position."""
        self.skip_ws()
        ch = self.text[self.pos]
        # Dispatch on the first character, as the JSON grammar does.
        if ch == "{":
            return self.obj()
        if ch == "[":
            return self.arr()
        if ch == '"':
            start = self.pos
            text_value = self.string()
            return Node("string", start, self.pos, text_value)
        return self.scalar()

    def string(self) -> str:
        """Parse a string literal and return its decoded text.

        Fix (owner report 2026-12-10, Review still minutes on contacts): the literal was found by a Python
        loop per character and then decoded by a whole ``json.loads`` call, 1.6 million times per read of
        contacts (about 16 s of each of three Review commands). ``scanstring`` is the json module's own
        string decoder (C when available): it starts after the opening quote and returns the text and the
        offset past the closing quote, exactly what the loop and ``json.loads`` gave, in one call.
        """
        value, self.pos = _scanstring(self.text, self.pos + 1, True)
        return value

    def scalar(self) -> Node:
        """Parse a number, true, false or null."""
        start = self.pos
        while self.pos < len(self.text) and self.text[self.pos] not in _WS + ",]}":
            self.pos += 1
        raw = self.text[start:self.pos]
        # Numbers start with a digit or minus; the rest are literals.
        kind = "number" if raw[0] in "-0123456789" else "literal"
        return Node(kind, start, self.pos, safe_read.loads(raw, "_jsontext.scalar"))

    def obj(self) -> Node:
        """Parse an object, recording each member's key and value ranges."""
        node = Node("object", self.pos, self.pos)
        self.pos += 1
        self.skip_ws()
        # Empty object: no members to read.
        if self.text[self.pos] == "}":
            self.pos += 1
            node.end = self.pos
            return node
        while True:
            self.skip_ws()
            key_start = self.pos
            key = self.string()
            key_end = self.pos
            self.skip_ws()
            self.pos += 1  # the colon
            child = self.value()
            node.members.append(Member(key, key_start, key_end, child))
            self.skip_ws()
            ch = self.text[self.pos]
            self.pos += 1
            # A closing brace ends the object; otherwise it was a comma.
            if ch == "}":
                break
        node.end = self.pos
        return node

    def arr(self) -> Node:
        """Parse an array, recording each item's range."""
        node = Node("array", self.pos, self.pos)
        self.pos += 1
        self.skip_ws()
        # Empty array: nothing to read.
        if self.text[self.pos] == "]":
            self.pos += 1
            node.end = self.pos
            return node
        while True:
            node.items.append(self.value())
            self.skip_ws()
            ch = self.text[self.pos]
            self.pos += 1
            # A closing bracket ends the array; otherwise it was a comma.
            if ch == "]":
                break
        node.end = self.pos
        return node


class _DuplicateKey(ValueError):
    """A duplicate key found while decoding; a ValueError so ``json.loads`` passes it through unchanged."""

    def __init__(self, key: str):
        """Word it as before ("duplicate key 'x'") and keep the key for DuplicateKeysError."""
        super().__init__(f"duplicate key {key!r}")
        self.key = key


def _refuse_duplicates(pairs: list[tuple[str, object]]) -> dict:
    """``object_pairs_hook`` that refuses duplicate keys.

    ``json.loads`` keeps the last duplicate silently, so two values for one
    key would read as one and a render would edit only one of them.
    """
    seen: dict = {}
    for key, value in pairs:
        # Ambiguous file: stop rather than pick one value.
        if key in seen:
            raise _DuplicateKey(key)
        seen[key] = value
    return seen


def _duplicates_by_depth(text: str) -> tuple[list[str], list[str]]:
    """The duplicated keys of *text*'s top-level object, and those of any object nested inside it, in order.

    ``object_pairs_hook`` runs for each object innermost first, so the top-level object is the last call; a file
    whose root is not an object has only nested objects. Read only after a duplicate was found, so a clean file
    pays nothing.
    """
    calls: list[list[str]] = []

    def record(pairs: list[tuple[str, object]]) -> dict:
        counts = Counter(key for key, _ in pairs)
        calls.append([key for key in counts if counts[key] > 1])
        return dict(pairs)

    json.loads(text, object_pairs_hook=record)
    # The root is an object exactly when the text's first non-space character opens one.
    if calls and text.lstrip().startswith("{"):
        return calls[-1], [key for found in calls[:-1] for key in found]
    return [], [key for found in calls for key in found]


# A git conflict marker: seven of "<", "=" or ">" at a line start, then a space and a label or the end of the line.
_MARKER = re.compile(r"^(<{7}|={7}|>{7})(?: .*)?$", re.MULTILINE)


def conflict_marker_lines(text: str) -> list[tuple[int, str]]:
    """``(1-based line, "<" | "=" | ">")`` of every conflict marker line of *text*, in file order.

    Only a full line counts, so a text that merely contains "=======" is not taken for a marker. The scan
    follows the editor's line count (CRLF, LF or a lone CR each end a line), so a line number matches the one
    the editor shows for the same position.
    """
    # Normalized once: every offset below counts LF only, so the line of a match is its LF count plus one.
    flat = text.replace("\r\n", "\n").replace("\r", "\n")
    return [(flat.count("\n", 0, m.start()) + 1, m.group(1)[0]) for m in _MARKER.finditer(flat)]


@dataclass
class JsonDoc:
    """A parsed JSON file that renders changes as minimal text edits."""

    bom: str
    text: str
    root: Node

    @classmethod
    def parse(cls, data: bytes, label: str) -> JsonDoc:
        """Decode and parse *data*; any failure raises AdapterReadError naming *label*."""
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:  # not UTF-8: cannot be a catalog we write
            raise AdapterReadError(f"{label}: not valid UTF-8: {exc}") from exc
        bom = ""
        # A BOM is kept aside and written back unchanged (Windows editors add it).
        if text.startswith(BOM):
            bom, text = BOM, text[1:]
        try:
            json.loads(text, object_pairs_hook=_refuse_duplicates)
        except _DuplicateKey as exc:
            # Fix (owner bug report, contacts): a duplicate key was one more "invalid JSON", so the screens could only
            # say "correct that file" and the whole run stopped. Its own error class lets the run fix that file (or
            # skip just this language) and the screen offer Remove Duplicate Texts. The message is unchanged.
            # Fix (review): only a duplicate among the top-level texts is one the fix can remove. A duplicate nested in
            # a value ("@key" metadata, placeholders) made the screens promise a fix that always refused, so it stays
            # a plain unreadable file (Open File), named by its first nested duplicate.
            top, nested = _duplicates_by_depth(text)
            if nested or not top:
                raise AdapterReadError(f"{label}: invalid JSON: duplicate key {(nested or [exc.key])[0]!r}") from exc
            raise DuplicateKeysError(f"{label}: invalid JSON: {exc}", key=exc.key) from exc
        except ValueError as exc:  # JSONDecodeError (grammar errors)
            # Fix (owner bug report, contacts): a file left with git conflict markers was one more "invalid JSON" with
            # no way out. A raw line break cannot sit inside a JSON string, so a marker line at a line start is
            # outside any string: the file is a half-finished merge, and its own error class lets the screens offer
            # Resolve Conflict. Looked at only after the grammar failed, so a valid file never pays for the scan.
            markers = conflict_marker_lines(text)
            if markers:
                raise ConflictMarkersError(
                    f"{label}: invalid JSON: git merge conflict markers at line {markers[0][0]}",
                    line=markers[0][0], blocks=sum(1 for _, kind in markers if kind == "<")) from exc
            # Any other grammar error keeps the reader's own words and now also its position, for the card.
            raise InvalidJsonError(f"{label}: invalid JSON: {exc}", line=getattr(exc, "lineno", 0),
                                   column=getattr(exc, "colno", 0)) from exc
        parser = _Parser(text)
        return cls(bom, text, parser.value())

    # ----- reading -----------------------------------------------------

    def _index(self, node: Node) -> dict[str, Node]:
        """``key -> node`` of one object, built once.

        Fix: a linear scan per lookup made reading a 26,000-key ARB quadratic (the
        adapter looks up "@key" metadata for every key), 33 s per read. Parsed
        nodes never change (render works on the text), and duplicate keys are
        refused at parse, so the index cannot go stale or pick the wrong member.
        """
        # Stored on the node itself, so it lives exactly as long as the parsed file.
        cached = node.__dict__.get("_by_key")
        if cached is None:
            cached = node.__dict__["_by_key"] = {m.key: m.node for m in node.members}
        return cached

    def find(self, path: Sequence[str | int]) -> Node | None:
        """Node at *path* (object keys and array indexes), or None."""
        node = self.root
        for step in path:
            # Object step: look the member key up in the node's index.
            if node.kind == "object" and isinstance(step, str):
                node = self._index(node).get(step)
            # Array step: index in range.
            elif node.kind == "array" and isinstance(step, int) and 0 <= step < len(node.items):
                node = node.items[step]
            else:
                return None
            if node is None:
                return None
        return node

    # ----- lines --------------------------------------------------------

    def line_of(self, offset: int) -> int:
        """1-based line of *offset* in the file as an editor shows it.

        Used to point a finding at its key (project-check.v1 ``line``). The line
        starts are found once per parsed file and kept on it, so a file with
        thousands of findings costs one pass, not one count per finding. CRLF,
        LF and a lone CR each end a line (JSON allows all three as whitespace,
        and VS Code breaks lines on each). The BOM is not in ``text``, and it
        never starts a line of its own, so it cannot shift the count.
        """
        starts = self.__dict__.get("_line_starts")
        # First lookup in this file: record where every line starts.
        if starts is None:
            # The regex tries CRLF first, so the pair is one break, not two.
            starts = [0] + [m.end() for m in _LINE_BREAK.finditer(self.text)]
            self.__dict__["_line_starts"] = starts
        # The line is the count of line starts at or before the offset.
        return bisect.bisect_right(starts, offset)

    # ----- style detection --------------------------------------------

    @property
    def newline(self) -> str:
        """Line ending of the file: CRLF when any line uses it, else LF."""
        return "\r\n" if "\r\n" in self.text else "\n"

    @property
    def ascii_escapes(self) -> bool:
        """True when the file writes non-ASCII as ``\\uXXXX`` and holds no raw non-ASCII.

        New values follow the file's convention ("Unicode escapes as found").
        """
        has_raw = any(ord(ch) > 127 for ch in self.text)
        return not has_raw and "\\u" in self.text

    def line_indent(self, offset: int) -> str:
        """Leading whitespace of the line containing *offset*."""
        line_start = self.text.rfind("\n", 0, offset) + 1
        end = line_start
        while end < len(self.text) and self.text[end] in " \t":
            end += 1
        return self.text[line_start:end]

    def indent_unit(self) -> str:
        """Indentation step of the file, from the first indented member."""
        for node in _walk(self.root):
            # The first member on its own line shows the step relative to its parent.
            if node.kind == "object" and node.members and self._multiline(node):
                inner = self.line_indent(node.members[0].key_start)
                outer = self.line_indent(node.start)
                # Only a strict extension of the parent's indent is a step.
                if inner.startswith(outer) and len(inner) > len(outer):
                    return inner[len(outer):]
        return DEFAULT_INDENT

    def _multiline(self, node: Node) -> bool:
        """True when the object or array spans more than one line."""
        return "\n" in self.text[node.start:node.end]

    def encode_string(self, value: str) -> str:
        """JSON literal for *value* in the file's escape style."""
        return json.dumps(value, ensure_ascii=self.ascii_escapes)

    # ----- rendering ---------------------------------------------------

    def render(self, sets: Mapping[tuple, str], removes: Sequence[tuple]) -> bytes:
        """Apply string sets and member removals; return the full new bytes.

        *sets* maps a path to the new string. An existing string value is
        replaced in place; a missing member is inserted at the end of the
        nearest existing ancestor object (with any missing intermediate
        objects). *removes* lists member paths to delete; a missing one is
        ignored (the key is already absent). Array items can be replaced but
        not inserted or removed, because that would renumber later items.
        """
        edits: list[tuple[int, int, str]] = []
        removed: dict[int, set[int]] = {}       # id(object node) -> member indexes
        inserts: dict[int, list[tuple[str, object]]] = {}  # id(object node) -> new members
        objects: dict[int, Node] = {}
        for path in removes:
            parent, index = self._member_of(path)
            # Nothing to remove: the key is not in the file.
            if parent is None:
                continue
            removed.setdefault(id(parent), set()).add(index)
            objects[id(parent)] = parent
        for path, value in sets.items():
            node = self.find(path)
            # Existing value: replace its range only.
            if node is not None:
                if node.kind != "string":
                    raise AdapterRenderError(f"value at {list(path)} is a {node.kind}, not a string")
                edits.append((node.start, node.end, self.encode_string(value)))
                continue
            anchor, rest = self._deepest_object(path)
            # Inside an array, or a scalar in the way: cannot insert.
            if anchor is None:
                raise AdapterRenderError(f"cannot insert {list(path)}: parent is not an object")
            nested = _nest(rest, value)
            bucket = inserts.setdefault(id(anchor), [])
            # Two new keys under one new parent: merge into one new object.
            existing = next((pair for pair in bucket if pair[0] == rest[0]), None)
            if existing is not None and isinstance(existing[1], dict) and isinstance(nested, dict):
                _merge(existing[1], nested)
            else:
                bucket.append((rest[0], nested))
            objects[id(anchor)] = anchor
        for key, node in objects.items():
            edits.extend(self._object_edits(node, removed.get(key, set()), inserts.get(key, [])))
        return (self.bom + _apply(self.text, edits)).encode("utf-8")

    def _member_of(self, path: Sequence) -> tuple[Node | None, int]:
        """The object holding the member at *path* and the member's index."""
        parent = self.find(path[:-1])
        # Only object members can be removed.
        if parent is None or parent.kind != "object":
            return None, -1
        for index, member in enumerate(parent.members):
            if member.key == path[-1]:
                return parent, index
        return None, -1

    def _deepest_object(self, path: Sequence) -> tuple[Node | None, list]:
        """Deepest existing object on *path* and the remaining (missing) steps."""
        node = self.root
        for depth, step in enumerate(path):
            child = self.find(path[:depth + 1])
            # First missing step: insert here if the holder is an object.
            if child is None:
                ok = node.kind == "object" and all(isinstance(s, str) for s in path[depth:])
                return (node, list(path[depth:])) if ok else (None, [])
            node = child
        return None, []

    def _object_edits(self, node: Node, removed: set[int], inserts: list) -> list[tuple[int, int, str]]:
        """Edits that remove *removed* members of *node* and append *inserts*."""
        kept = [i for i in range(len(node.members)) if i not in removed]
        multiline = self._multiline(node)
        outer = self.line_indent(node.start)
        unit = self.indent_unit()
        indent = self.line_indent(node.members[0].key_start) if (node.members and multiline) else outer + unit
        colon = self._colon(node)
        texts = [self._member_text(k, v, indent, unit, colon, multiline) for k, v in inserts]
        # No member survives: rewrite the interior as the new members only.
        if not kept:
            if not texts:
                return [(node.start + 1, node.end - 1, "")]
            if multiline or not node.members:
                nl = self.newline
                body = ("," + nl).join(indent + t for t in texts)
                return [(node.start + 1, node.end - 1, nl + body + nl + outer)]
            return [(node.start + 1, node.end - 1, ", ".join(texts))]
        edits = []
        last = len(node.members) - 1
        for run in _runs(sorted(removed)):
            first, final = run[0], run[-1]
            # Run before a kept member: delete up to that member's key.
            if final < last:
                edits.append((node.members[first].key_start, node.members[final + 1].key_start, ""))
            # Run at the end: delete from the previous kept value's end.
            else:
                edits.append((node.members[first - 1].node.end, node.members[final].node.end, ""))
        if texts:
            anchor = node.members[kept[-1]].node.end
            sep = ("," + self.newline + indent) if multiline else self._inline_sep(node)
            edits.append((anchor, anchor, "".join(sep + t for t in texts)))
        return edits

    def _colon(self, node: Node) -> str:
        """Text between key and value in this object (or the first one found)."""
        for candidate in [node, *_walk(self.root)]:
            # Any member shows the file's colon spacing.
            if candidate.kind == "object" and candidate.members:
                member = candidate.members[0]
                return self.text[member.key_end:member.node.start]
        return ": "

    def _inline_sep(self, node: Node) -> str:
        """Separator between members of a one-line object."""
        # Two members show the file's own separator.
        if len(node.members) > 1:
            return self.text[node.members[0].node.end:node.members[1].key_start]
        return ", "

    def _member_text(self, key: str, value: object, indent: str, unit: str, colon: str,
                     multiline: bool) -> str:
        """Text of a new member (without its leading indent) in the file's style."""
        head = self.encode_string(key) + colon
        # Leaf: one string literal.
        if not isinstance(value, dict):
            return head + self.encode_string(value)
        # New nested object on one line when its holder is on one line.
        if not multiline:
            inner = ", ".join(self._member_text(k, v, "", unit, colon, False) for k, v in value.items())
            return head + "{" + inner + "}"
        nl = self.newline
        child = indent + unit
        inner = ("," + nl).join(child + self._member_text(k, v, child, unit, colon, True)
                                for k, v in value.items())
        return head + "{" + nl + inner + nl + indent + "}"


def _walk(node: Node):
    """Every node under *node*, depth first, the node itself first."""
    yield node
    for member in node.members:
        yield from _walk(member.node)
    for item in node.items:
        yield from _walk(item)


def _nest(steps: list, value: str) -> object:
    """``{"a": {"b": value}}`` for steps ``["a", "b"]`` minus the first step."""
    out: object = value
    for step in reversed(steps[1:]):
        out = {step: out}
    return out


def _merge(into: dict, other: dict) -> None:
    """Merge nested new-member dicts (two new keys under one new parent)."""
    for key, value in other.items():
        # Both nested: recurse; otherwise the later value wins.
        if isinstance(into.get(key), dict) and isinstance(value, dict):
            _merge(into[key], value)
        else:
            into[key] = value


def _runs(indexes: list[int]) -> list[list[int]]:
    """Group sorted indexes into runs of consecutive numbers."""
    runs: list[list[int]] = []
    for index in indexes:
        # Extends the current run when consecutive.
        if runs and runs[-1][-1] == index - 1:
            runs[-1].append(index)
        else:
            runs.append([index])
    return runs


def _apply(text: str, edits: list[tuple[int, int, str]]) -> str:
    """Apply non-overlapping range edits; edits inside a deleted range are dropped."""
    deletions = [(s, e) for s, e, r in edits if e > s and r == ""]
    kept = []
    for start, end, repl in edits:
        # A change inside a member that is being deleted is moot. "Inside"
        # starts strictly after the deletion start: an insertion at the same
        # offset (new keys after the last kept member) must survive.
        inside = any(ds < start and end <= de for ds, de in deletions)
        if not inside:
            kept.append((start, end, repl))
    # From the end backwards so earlier offsets stay valid; a zero-width
    # insertion sorts after a range that starts at the same offset.
    kept.sort(key=lambda e: (e[0], e[1]), reverse=True)
    prev_start = len(text) + 1
    for start, end, repl in kept:
        # Overlap means two changes claim one range: a bug, never guess.
        if end > prev_start:
            raise AdapterRenderError("internal error: overlapping edits")
        text = text[:start] + repl + text[end:]
        prev_start = start
    return text
