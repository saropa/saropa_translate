"""Adapter for static JSON data with translatable strings (contacts JSON bundles and CDN packs).

Static data mixes text with ids, numbers and arrays, so keys are JSON
Pointers (RFC 6901: ``/items/0/title``), which name array items without the
ambiguity of dotted keys. Every string leaf is an entry; numbers, booleans
and null are not text and are skipped. The top level may be an object or an
array.

Render can replace any existing string and insert a missing object member,
but refuses to add or remove array items, because that would renumber every
later item and so change their keys.

Which string leaves are text and which are ids is unverified against the
real contacts files (WS05 task 5, LOCAL); recorded as an open item.

Config: ``source``, ``pattern``, ``locales``, optional ``file_tags``.
"""
from __future__ import annotations

from hub.adapters import base
from hub.adapters._catalog import JsonCatalog
from hub.adapters._jsontext import JsonDoc, Node


def escape(step: str) -> str:
    """One pointer step escaped (``~`` as ``~0``, ``/`` as ``~1``)."""
    return step.replace("~", "~0").replace("/", "~1")


def unescape(step: str) -> str:
    """Inverse of :func:`escape`; order matters (``~1`` before ``~0``)."""
    return step.replace("~1", "/").replace("~0", "~")


class _Adapter(JsonCatalog):
    """JSON Pointer keyed reader and renderer."""

    name = "static_json"
    profile = "static_json"

    def check_root(self, doc: JsonDoc, label: str) -> None:
        """Static data may be an object or an array at the top."""
        # A scalar file has no strings to translate.
        if doc.root.kind not in ("object", "array"):
            raise base.AdapterReadError(f"static_json: {label}: top level is a {doc.root.kind}")

    def _leaves(self, node: Node, prefix: str, out: dict[str, str]) -> None:
        """Collect ``pointer -> string`` under *node*."""
        # Objects and arrays recurse with the step appended; strings are leaves.
        if node.kind == "object":
            for member in node.members:
                self._leaves(member.node, f"{prefix}/{escape(member.key)}", out)
        elif node.kind == "array":
            for index, item in enumerate(node.items):
                self._leaves(item, f"{prefix}/{index}", out)
        elif node.kind == "string":
            out[prefix] = node.value

    def key_offsets(self, doc: JsonDoc) -> dict[str, int]:
        """``pointer -> offset`` of each string leaf, by the same walk as ``_leaves``.

        An object member points at its name; an array item has no name, so it
        points at the string itself.
        """
        out: dict[str, int] = {}

        def walk(node: Node, prefix: str, at: int) -> None:
            """Record string leaves; *at* is where the current value is named."""
            # Same branches as _leaves, so a pointer here is a key read gives.
            if node.kind == "object":
                for member in node.members:
                    walk(member.node, f"{prefix}/{escape(member.key)}", member.key_start)
            elif node.kind == "array":
                for index, item in enumerate(node.items):
                    walk(item, f"{prefix}/{index}", item.start)
            elif node.kind == "string":
                out[prefix] = at

        walk(doc.root, "", doc.root.start)
        return out

    def source_map(self, doc: JsonDoc, ref: base.ResourceRef) -> dict[str, tuple[str, dict]]:
        """Every English string leaf."""
        flat: dict[str, str] = {}
        self._leaves(doc.root, "", flat)
        return {k: (v, {}) for k, v in flat.items()}

    def locale_map(self, doc: JsonDoc, ref: base.ResourceRef) -> dict[str, str]:
        """Every locale string leaf."""
        flat: dict[str, str] = {}
        self._leaves(doc.root, "", flat)
        return flat

    def _path(self, doc: JsonDoc, key: str) -> tuple:
        """Pointer to a JsonDoc path: steps into arrays become integers."""
        # Every pointer starts with "/"; the empty pointer is the whole file.
        if not key.startswith("/"):
            raise base.AdapterRenderError(f"static_json: key {key!r} is not a JSON Pointer")
        node: Node | None = doc.root
        path: list = []
        for raw in key[1:].split("/"):
            step = unescape(raw)
            # Inside an array the step is an index.
            if node is not None and node.kind == "array":
                # A non-number under an array cannot address an item.
                if not step.isdigit():
                    raise base.AdapterRenderError(f"static_json: {key!r}: {step!r} is not an array index")
                path.append(int(step))
            else:
                path.append(step)
            node = doc.find(path) if node is not None else None
        return tuple(path)

    def set_path(self, doc: JsonDoc, key: str) -> tuple:
        """Path of the pointer (insertion is refused by JsonDoc under arrays)."""
        return self._path(doc, key)

    def remove_paths(self, doc: JsonDoc, key: str) -> list[tuple]:
        """Member path of the pointer; array items are refused."""
        path = self._path(doc, key)
        parent = doc.find(path[:-1])
        # Removing an array item would renumber later items' keys.
        if parent is not None and parent.kind == "array":
            raise base.AdapterRenderError(f"static_json: {key!r}: array items cannot be removed")
        return [path]


# Module-level contract (C4), so the module itself satisfies the Adapter protocol.
ADAPTER = _Adapter()
name = ADAPTER.name
# WS27 Design 7: region variety files are filled in full; nothing in this adapter proves the app
# falls back to the base language. Proof needed before "base": the project's own loader (the user's choice is the only source).
variety_fallback_default = base.VARIETY_FALLBACK_FULL
discover = ADAPTER.discover
read = ADAPTER.read
render = ADAPTER.render
