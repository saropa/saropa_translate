"""Adapter for the saropa.com hash-keyed translation memory.

saropa.com extracts page and article text into catalog files (English, keyed
by a hash of the normalized English) and keeps one TM file per locale
(``i18n_data/tm/<tag>.json``: hash to translated value) with a provenance
file beside it (``<tag>.prov.json``: hash to engine). Hub plan 7.1 and the
config audit (section 6) describe the layout; the exact catalog file shape
is unverified from the cloud, so this adapter accepts only flat
``hash -> string`` objects and stops on anything else (WS05 task 5 checks
the real files).

Note: ``tm/en-GB.json`` is a translation (en-GB is a target locale), not the
English source. The site's integrity validator used it as English and so
missed 268 of 271 markup mismatches (config audit section 6, finding 2);
here English comes only from the configured catalogs.

Provenance: when ``<tag>.prov.json`` exists beside a locale TM, each entry's
engine goes into ``Entry.meta["provenance"]`` (text values as they are,
structured values as compact JSON). A missing provenance file adds nothing;
an unreadable one stops the read like any other file. The engine label
``english`` (alone, in a per-sentence list, or as a record's ``engine``)
means saropa.com kept English there, so the entry also gets
``Entry.meta[base.ENGLISH_FALLBACK]``. Render edits the TM
file only; provenance is written by the write path (WS09).

Config: ``catalogs`` (glob or list of globs of English catalog files),
``pattern`` (``i18n_data/tm/{file_tag}.json``), ``locales``, optional
``file_tags`` (``{"pt-BR": "pt-br", "zh-Hans": "zh-hans"}``: saropa.com
uses ``pt-BR`` tags and ``pt-br`` paths).
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

from hub.adapters import base
from hub.adapters._catalog import JsonCatalog, _plain
from hub.adapters._jsontext import JsonDoc

# Provenance file suffix beside each TM file, and the meta key it fills.
PROV_SUFFIX = ".prov.json"
PROVENANCE = "provenance"
# The engine label saropa.com records when it keeps the English text.
ENGLISH_ENGINE = "english"
_JSON = ".json"


def provenance_path(tm_path: str) -> str:
    """``i18n_data/tm/de.json`` -> ``i18n_data/tm/de.prov.json``."""
    # A TM path not ending in .json has no defined provenance file.
    if not tm_path.endswith(_JSON):
        raise base.AdapterConfigError(f"html_tm: TM path {tm_path!r} does not end in {_JSON}")
    return tm_path[: -len(_JSON)] + PROV_SUFFIX


def is_english_fallback(record: object) -> bool:
    """True when a decoded provenance value says some of the text stayed English.

    saropa.com writes one label, or one label per sentence when engines
    differ, and treats a key as English when any sentence is (worst label
    wins). A structured record names it under ``engine``.
    """
    # Per-sentence list: one English sentence is enough.
    if isinstance(record, list):
        return any(is_english_fallback(item) for item in record)
    # Structured record: only its engine field is a label.
    if isinstance(record, dict):
        return is_english_fallback(record.get("engine"))
    return record == ENGLISH_ENGINE


class _Adapter(JsonCatalog):
    """Hash-keyed catalog and TM reader; flat TM renderer."""

    name = "html_tm"
    profile = "html_tm"

    def discover(self, root: Path, cfg: Mapping) -> list[base.ResourceRef]:
        """One English ref per catalog file, one TM ref per configured locale."""
        return base.standard_refs(self.name, cfg, base.glob_sources(root, cfg, "catalogs"))

    def _flat(self, doc: JsonDoc, ref: base.ResourceRef) -> dict[str, str]:
        """``hash -> string``; any other value type stops the read."""
        out = {}
        for member in doc.root.members:
            # Only text is a translation or an English source.
            if member.node.kind != "string":
                raise base.AdapterReadError(f"html_tm: {ref.path}: value of {member.key!r} is not a string")
            out[member.key] = member.node.value
        return out

    def source_map(self, doc: JsonDoc, ref: base.ResourceRef) -> dict[str, tuple[str, dict]]:
        """English catalog strings."""
        return {k: (v, {}) for k, v in self._flat(doc, ref).items()}

    def locale_map(self, doc: JsonDoc, ref: base.ResourceRef) -> dict[str, str]:
        """TM values of one locale."""
        return self._flat(doc, ref)

    def read(self, root: Path, ref: base.ResourceRef, source: base.ResourceRef) -> list[base.Entry]:
        """Entries of one catalog with one locale's TM values and provenance."""
        entries = super().read(root, ref, source)
        # The English catalog has no provenance file.
        if ref.is_source:
            return entries
        prov, fallbacks = self._provenance(root, ref)
        # No provenance file: entries stay as read.
        if not prov:
            return entries
        out = []
        for entry in entries:
            # Provenance is recorded only for keys that have it.
            if entry.key in prov:
                meta = {**entry.meta, PROVENANCE: prov[entry.key]}
                # Flag recorded English so counts do not treat it as translated.
                if entry.key in fallbacks:
                    meta[base.ENGLISH_FALLBACK] = "1"
                entry = base.Entry(entry.key, entry.english, entry.value, entry.profile, meta)
            out.append(entry)
        return out

    def _provenance(self, root: Path, ref: base.ResourceRef) -> tuple[dict[str, str], set[str]]:
        """``(hash -> engine text, hashes recorded as English)``; both empty without a file."""
        prov_ref = base.ResourceRef(self.name, provenance_path(ref.path), ref.locale, ref.file_tag, False)
        # Absent is allowed (provenance is optional); unreadable is not.
        if not (Path(root) / prov_ref.path).is_file():
            return {}, set()
        doc = self.load(root, prov_ref)
        out = {}
        fallbacks = set()
        for member in doc.root.members:
            value = _plain(member.node)
            # Engine names are text; richer records are kept as JSON text.
            out[member.key] = value if isinstance(value, str) else json.dumps(
                value, ensure_ascii=False, separators=(",", ":"))
            # Judged on the decoded value, before it was flattened to text.
            if is_english_fallback(value):
                fallbacks.add(member.key)
        return out, fallbacks


# Module-level contract (C4), so the module itself satisfies the Adapter protocol.
ADAPTER = _Adapter()
name = ADAPTER.name
# WS27 Design 7: region variety files are filled in full; nothing in this adapter proves the app
# falls back to the base language. Proof needed before "base": the page's loader (ENGLISH_FALLBACK is provenance, not a lookup rule).
variety_fallback_default = base.VARIETY_FALLBACK_FULL
discover = ADAPTER.discover
read = ADAPTER.read
render = ADAPTER.render
