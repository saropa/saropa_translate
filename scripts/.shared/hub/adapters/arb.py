"""Adapter for Flutter ARB catalogs (contacts, jupiter-tablet, saropa_kykto, saropa_radiance_vector).

ARB is a flat JSON object. Keys without ``@`` are strings (ICU plural and
select, ``$_keyword`` variables; the ``arb`` span profile parses them).
``@key`` objects carry metadata (description, placeholders, context) and
``@@locale`` names the file's locale. Metadata comes from the English
(template) file and goes into ``Entry.meta``: plain text fields as they are,
structured fields (``placeholders``) as compact JSON text, because
``Entry.meta`` holds text only.

``@@locale`` must agree with the file the config points at: a file whose
``@@locale`` names another locale was copied or renamed by mistake, and
reading it as this locale would file its values under the wrong language.

Config: ``source`` (``lib/l10n/app_en.arb``), ``pattern``
(``lib/l10n/app_{file_tag}.arb``), ``locales``, optional ``file_tags``.
"""
from __future__ import annotations

import json
from collections.abc import Mapping

from hub.adapters import base
from hub.adapters._catalog import JsonCatalog, _plain
from hub.adapters._jsontext import JsonDoc

# ARB markers, in one place.
META_PREFIX = "@"
LOCALE_KEY = "@@locale"


def _norm(tag: str) -> str:
    """Tag folded for comparison: ARB writes ``pt_BR``, file names ``pt-BR`` or ``pt-br``."""
    return tag.replace("_", "-").lower()


def to_lf(raw: bytes) -> bytes:
    """*raw* with every CR LF pair turned into LF; every other byte (BOM, lone CR, text) is kept as it is.

    The one place the ARB rule of the consumers (".arb text eol=lf") is applied: the renderer below starts
    from these bytes, and the one-click fix of the ``arb.crlf_line_endings`` finding
    (``hub.issues.setting_fixes``) rewrites files with it, so the two can never disagree about what LF means.
    """
    return raw.replace(b"\r\n", b"\n")


class _Adapter(JsonCatalog):
    """ARB reader and renderer."""

    name = "arb"
    profile = "arb"

    def load(self, root, ref: base.ResourceRef) -> JsonDoc:
        """Parse, then check ``@@locale`` against the ref."""
        doc = super().load(root, ref)
        node = doc.find((LOCALE_KEY,))
        # No @@locale: nothing to compare (it is optional in ARB).
        if node is None:
            return doc
        # A non-string @@locale cannot name a locale.
        if node.kind != "string":
            raise base.AdapterReadError(f"arb: {ref.path}: {LOCALE_KEY} is not a string")
        allowed = {_norm(ref.file_tag), _norm(ref.locale)}
        # Wrong file for this locale: stop instead of misfiling its values.
        if _norm(node.value) not in allowed:
            raise base.AdapterReadError(
                f"arb: {ref.path}: {LOCALE_KEY} is {node.value!r}, expected {ref.file_tag!r}")
        return doc

    def _strings(self, doc: JsonDoc, ref: base.ResourceRef) -> dict[str, str]:
        """Every non-metadata member, which must be a string."""
        out: dict[str, str] = {}
        for member in doc.root.members:
            # "@key" and "@@x" are metadata, not strings to translate.
            if member.key.startswith(META_PREFIX):
                continue
            if member.node.kind != "string":
                raise base.AdapterReadError(f"arb: {ref.path}: value of {member.key!r} is not a string")
            out[member.key] = member.node.value
        return out

    def source_map(self, doc: JsonDoc, ref: base.ResourceRef) -> dict[str, tuple[str, dict]]:
        """English strings with their ``@key`` metadata."""
        out = {}
        for key, text in self._strings(doc, ref).items():
            out[key] = (text, self._meta(doc, key))
        return out

    def _meta(self, doc: JsonDoc, key: str) -> dict[str, str]:
        """``@key`` fields as text: strings as they are, the rest as compact JSON."""
        node = doc.find((META_PREFIX + key,))
        # No metadata object for this key (common for simple strings).
        if node is None or node.kind != "object":
            return {}
        meta = {}
        for member in node.members:
            value = _plain(member.node)
            # Text stays text; structures (placeholders) become JSON text.
            meta[member.key] = value if isinstance(value, str) else json.dumps(
                value, ensure_ascii=False, separators=(",", ":"))
        return meta

    def locale_map(self, doc: JsonDoc, ref: base.ResourceRef) -> dict[str, str]:
        """Locale strings (metadata in locale files is ignored on read)."""
        return self._strings(doc, ref)

    def render(self, original: bytes, changes: Mapping[str, str | None]) -> bytes:
        """Refuse metadata keys as changes, then render as usual."""
        for key in changes:
            # Metadata is not a translation; the write path must not edit it.
            if key.startswith(META_PREFIX):
                raise base.AdapterRenderError(f"arb: {key!r} is metadata, not a translatable key")
        # Fix (bug infra_arb_output_crlf_in_lib_l10n): the JSON renderer keeps whatever line ending the file
        # already has (any CRLF makes the whole file CRLF), so one CRLF ARB file, or a CRLF English template
        # a new locale file copies its endings from, stayed CRLF through every later write. The ARB rule of
        # the consumers is LF (".arb text eol=lf"), so every ARB render starts from LF bytes: a CRLF file
        # is repaired by its next write and a new file is never born CRLF. Raw CR LF can only be a line
        # break here: inside a JSON string a line break is the escape \r\n, which has no raw CR byte.
        return super().render(to_lf(original), changes)

    def remove_paths(self, doc: JsonDoc, key: str) -> list[tuple]:
        """The key and its ``@key`` metadata in this file, so no orphan metadata stays."""
        return [(key,), (META_PREFIX + key,)]


# Module-level contract (C4), so the module itself satisfies the Adapter protocol.
ADAPTER = _Adapter()
name = ADAPTER.name
# WS27 Design 7: region variety files are filled in full; nothing in this adapter proves the app
# falls back to the base language. Proof needed before "base": gen-l10n output of a fixture app with a sparse app_fr_CA.arb (needs local Flutter).
variety_fallback_default = base.VARIETY_FALLBACK_FULL
discover = ADAPTER.discover
read = ADAPTER.read
render = ADAPTER.render
