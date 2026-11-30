"""Shared machinery for the JSON-based adapters (every format except the TS registry source).

Each concrete adapter module picks one of the classes below and gives it a
name and a WS02 profile. The classes differ only in how a file maps to
``key -> value`` and how a key maps back to a JSON path for ``render``.
"""
from __future__ import annotations

import functools
from collections.abc import Mapping
from pathlib import Path

from hub.adapters import base
from hub.adapters._jsontext import JsonDoc, Node

# Field names of the VS Code "message with comment" value form, in one place.
MESSAGE = "message"
COMMENT = "comment"


# Parsed files kept: one English and one language file, with room for a second English file.
_PARSED_KEPT = 4


@functools.lru_cache(maxsize=_PARSED_KEPT)
def _parse(data: bytes, label: str) -> JsonDoc:
    """One parse per file content.

    Fix for slow checks: the English file was parsed again for every language,
    and a language file again for its key list. Keyed by the bytes themselves,
    so a changed file is always parsed afresh; nothing edits a loaded document
    (``render`` parses its own).
    """
    return JsonDoc.parse(data, label)


class JsonCatalog:
    """Base adapter: discover from config, read two JSON files, render by path."""

    name = ""
    profile = "generic"

    # ----- contract ----------------------------------------------------

    def discover(self, root: Path, cfg: Mapping) -> list[base.ResourceRef]:
        """English ref from ``source`` plus one ref per configured locale."""
        source = base.relative_path(cfg.get("source"), "source")
        return base.standard_refs(self.name, cfg, [source])

    def read(self, root: Path, ref: base.ResourceRef, source: base.ResourceRef) -> list[base.Entry]:
        """One Entry per English key, in English file order, with *ref*'s value or None."""
        base.check_pair(ref, source)
        english = self.source_map(self.load(root, source), source)
        # The English ref read against itself: values are the English text.
        if ref == source:
            values = {k: text for k, (text, _meta) in english.items()}
        else:
            values = self.locale_map(self.load(root, ref), ref)
        return [base.Entry(key, text, values.get(self.file_key_for(key, text)), self.profile, meta)
                for key, (text, meta) in english.items()]

    def render(self, original: bytes, changes: Mapping[str, str | None]) -> bytes:
        """New bytes of a locale file with *changes* applied (None removes the key)."""
        doc = JsonDoc.parse(original, self.name)
        self.check_root(doc, self.name)
        sets: dict[tuple, str] = {}
        removes: list[tuple] = []
        for key, value in changes.items():
            # None: remove the key (and its satellites, such as ARB "@key").
            if value is None:
                removes.extend(self.remove_paths(doc, key))
            else:
                sets[self.set_path(doc, key)] = value
        return doc.render(sets, removes)

    def locale_keys(self, root: Path, ref: base.ResourceRef) -> list[str]:
        """Every key the locale file holds, in file order (the audit looks for orphans)."""
        return list(self.locale_map(self.load(root, ref), ref))

    def key_lines(self, root: Path, ref: base.ResourceRef) -> dict[str, int]:
        """``file key -> 1-based line`` of every key *ref*'s file holds (project-check.v1 ``line``).

        Positions come from the parser that read the file, never from a text
        search: a key that also appears as a value, as an ARB ``@key``, under
        another parent (nested files) or written with escapes would send a
        search to the wrong line. A key the file does not hold is absent from
        the map, so the caller reports it as null. The parse is shared with
        ``read`` (``_parse`` cache), so a caller that just read the file pays
        only for one pass over its line breaks.
        """
        doc = self.load(root, ref)
        return {key: doc.line_of(offset) for key, offset in self.key_offsets(doc).items()}

    # ----- hooks -------------------------------------------------------

    def key_offsets(self, doc: JsonDoc) -> dict[str, int]:
        """``file key -> offset`` of where each key is written; flat files by default.

        The offset is the key's opening quote, the line an editor should open
        on. Formats with nested keys override this with their own walk.
        """
        return {m.key: m.key_start for m in doc.root.members}

    def load(self, root: Path, ref: base.ResourceRef) -> JsonDoc:
        """Read and parse *ref*'s file; every failure is an AdapterReadError."""
        doc = _parse(base.read_bytes(root, ref), f"{self.name}: {ref.path}")
        self.check_root(doc, ref.path)
        return doc

    def check_root(self, doc: JsonDoc, label: str) -> None:
        """Catalog files are JSON objects; anything else is not a catalog."""
        # An array or scalar root has no keys to read.
        if doc.root.kind != "object":
            raise base.AdapterReadError(f"{self.name}: {label}: top level is a {doc.root.kind}, not an object")

    def source_map(self, doc: JsonDoc, ref: base.ResourceRef) -> dict[str, tuple[str, dict]]:
        """``key -> (English, meta)`` of the English file."""
        raise NotImplementedError

    def locale_map(self, doc: JsonDoc, ref: base.ResourceRef) -> dict[str, str]:
        """``file key -> value`` of a locale file."""
        raise NotImplementedError

    def file_key_for(self, key: str, english: str) -> str:
        """Key under which a locale file holds *key* (the same key by default)."""
        return key

    def set_path(self, doc: JsonDoc, key: str) -> tuple:
        """JSON path that a new value for *key* goes to."""
        return (key,)

    def remove_paths(self, doc: JsonDoc, key: str) -> list[tuple]:
        """JSON member paths that removing *key* deletes."""
        return [(key,)]


def _fail(adapter: str, ref: base.ResourceRef, key: str, node: Node) -> base.AdapterReadError:
    """Uniform error for a value of the wrong JSON type."""
    return base.AdapterReadError(f"{adapter}: {ref.path}: value of {key!r} is a {node.kind}, not a string")


class FlatMessages(JsonCatalog):
    """Flat ``key -> string`` or ``key -> {"message", "comment"}`` (package.nls, vscode.l10n bundles)."""

    def _message(self, ref: base.ResourceRef, key: str, node: Node) -> tuple[str, dict]:
        """Text and meta of one value in either VS Code form."""
        # Plain form: the value is the text.
        if node.kind == "string":
            return node.value, {}
        # Object form: {"message": ..., "comment": [...] or "..."}.
        if node.kind == "object":
            fields = {m.key: m.node for m in node.members}
            message = fields.get(MESSAGE)
            # Without a string message there is no text to translate.
            if message is None or message.kind != "string":
                raise base.AdapterReadError(f"{self.name}: {ref.path}: {key!r} has no string {MESSAGE!r}")
            meta: dict[str, str] = {}
            comment = fields.get(COMMENT)
            # The comment is translator context; keep it as one text.
            if comment is not None:
                raw = _plain(comment)
                meta[COMMENT] = "\n".join(raw) if isinstance(raw, list) else str(raw)
            return message.value, meta
        raise _fail(self.name, ref, key, node)

    def source_map(self, doc: JsonDoc, ref: base.ResourceRef) -> dict[str, tuple[str, dict]]:
        """Every top-level member is one string."""
        return {m.key: self._message(ref, m.key, m.node) for m in doc.root.members}

    def locale_map(self, doc: JsonDoc, ref: base.ResourceRef) -> dict[str, str]:
        """Same shape as the English file."""
        return {m.key: self._message(ref, m.key, m.node)[0] for m in doc.root.members}

    def set_path(self, doc: JsonDoc, key: str) -> tuple:
        """The message field when the file already uses the object form for *key*."""
        node = doc.find((key,))
        # Keep the object form (and its comment); replace only the message.
        if node is not None and node.kind == "object":
            return (key, MESSAGE)
        return (key,)


def _plain(node: Node) -> object:
    """Decoded Python value of a node (comments only; small)."""
    # Arrays and objects rebuild from children; scalars carry their value.
    if node.kind == "array":
        return [_plain(item) for item in node.items]
    if node.kind == "object":
        return {m.key: _plain(m.node) for m in node.members}
    return node.value


class Nested(JsonCatalog):
    """Nested objects of strings, keys joined with dots (lints ``en.json`` layout).

    Same flattening as ``verify_locales.flatten`` in the ported pipeline.
    A file where two paths flatten to one dotted key (``{"a.b": .., "a":
    {"b": ..}}``) is refused, because a dotted key could not say which one
    it means.
    """

    def _flatten(self, ref: base.ResourceRef, node: Node, prefix: str, out: dict[str, str]) -> None:
        """Collect ``dotted key -> string`` under *node*."""
        for member in node.members:
            key = prefix + member.key
            # Objects nest; strings are leaves; anything else is not a catalog value.
            if member.node.kind == "object":
                self._flatten(ref, member.node, key + ".", out)
            elif member.node.kind == "string":
                # Two paths with one dotted name: ambiguous, so stop.
                if key in out:
                    raise base.AdapterReadError(f"{self.name}: {ref.path}: dotted key {key!r} is ambiguous")
                out[key] = member.node.value
            else:
                raise _fail(self.name, ref, key, member.node)

    def key_offsets(self, doc: JsonDoc) -> dict[str, int]:
        """``dotted key -> offset`` of each string leaf's member name.

        Same walk as ``_flatten``: the leaf's own member, not its parent's, so
        ``{"a": {"title": ..}, "b": {"title": ..}}`` gives ``a.title`` and
        ``b.title`` their own lines. A file ``_flatten`` refuses never gets here
        (``load`` and ``read`` already stopped on it).
        """
        out: dict[str, int] = {}

        def walk(node: Node, prefix: str) -> None:
            """Record each string leaf under *node*, descending into objects."""
            for member in node.members:
                key = prefix + member.key
                # Objects nest; only string leaves are keys of the catalog.
                if member.node.kind == "object":
                    walk(member.node, key + ".")
                elif member.node.kind == "string":
                    out.setdefault(key, member.key_start)

        walk(doc.root, "")
        return out

    def source_map(self, doc: JsonDoc, ref: base.ResourceRef) -> dict[str, tuple[str, dict]]:
        """Flattened English strings, in file order."""
        flat: dict[str, str] = {}
        self._flatten(ref, doc.root, "", flat)
        return {k: (v, {}) for k, v in flat.items()}

    def locale_map(self, doc: JsonDoc, ref: base.ResourceRef) -> dict[str, str]:
        """Flattened locale strings."""
        flat: dict[str, str] = {}
        self._flatten(ref, doc.root, "", flat)
        return flat

    def set_path(self, doc: JsonDoc, key: str) -> tuple:
        """Existing path for the dotted key, else one object level per dot."""
        found = _resolve_dotted(doc.root, key)
        return tuple(found) if found is not None else tuple(key.split("."))

    def remove_paths(self, doc: JsonDoc, key: str) -> list[tuple]:
        """The member that holds the dotted key, when it exists."""
        found = _resolve_dotted(doc.root, key)
        return [tuple(found)] if found is not None else []


def _resolve_dotted(node: Node, key: str) -> list[str] | None:
    """Member path whose names joined with dots equal *key*, or None."""
    # Only objects have named members.
    if node.kind != "object":
        return None
    for member in node.members:
        # Exact name of a string leaf ends the walk.
        if member.key == key and member.node.kind == "string":
            return [member.key]
        # A prefix at a dot boundary descends into that object.
        if member.node.kind == "object" and key.startswith(member.key + "."):
            rest = _resolve_dotted(member.node, key[len(member.key) + 1:])
            if rest is not None:
                return [member.key, *rest]
    return None
