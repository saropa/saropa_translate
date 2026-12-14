"""Adapter for the saropa.com hash-keyed translation memory.

saropa.com extracts page and article text into catalog files
(``i18n_data/catalogs/<page>.en.json``: a flat, sorted object of the
12-hex hash of the normalized English to the English text) and keeps one
TM file per language, not per page (``i18n_data/tm/<tag>.json``: hash to
translated value), with a made-by (provenance) file beside it
(``<tag>.prov.json``). The TM files are named with the tool's own tags
(``pt-BR.json``, ``zh-Hans.json``), so no ``file_tags`` map is needed;
lower case is used only in the site's page URLs. This adapter accepts only
flat ``hash -> string`` objects and stops on anything else.

``tm/en-GB.json`` is a translation (en-GB is a target language the tool
makes by rule), not the English source. The site's integrity validator used
it as English and so missed 268 of 271 markup mismatches (config audit
section 6, finding 2); here English comes only from the configured catalogs.

Made-by file, read: when ``<tag>.prov.json`` exists beside a TM file, each
entry's record goes into ``Entry.meta["provenance"]`` (text values as they
are, structured values as compact JSON). The site writes one engine label
(``qwen3_8b_local``) or a list of labels, one per sentence; the tool writes
the object of ``made_by_record``. A missing file adds nothing; an
unreadable one stops the read like any other file. The label ``english``
(alone, in a per-sentence list, or as a record's ``engine``) means
saropa.com kept English there, so the entry also gets
``Entry.meta[base.ENGLISH_FALLBACK]`` and counts as untranslated.

Made-by file, write: ``render`` edits the TM file only. ``made_by_edit``
gives the new made-by file for the keys a write changed; the one write path
(``hub.write.commit``) calls it after each TM write, backs the file up in
the same run and writes it atomically, so Undo takes both back. Every
record the site wrote stays as it was (text and per-sentence lists stay
readable); only the written key's record changes. The site's upgrade step
skips any key whose record has ``by == "saropa_translate"``.

Config: ``catalogs`` (glob or list of globs of English catalog files,
``scripts/modules/i18n/i18n_data/catalogs/*.en.json``), ``pattern``
(``scripts/modules/i18n/i18n_data/tm/{file_tag}.json``), ``locales``, and the optional
``exclude_catalogs`` (list of catalog stems, e.g. ``["articles-generated"]``): a catalog file named
``<stem>.en.json`` is left out of discovery, so a normal run does not translate it (the site's default scope
leaves out its 12,000-segment article catalog). The TM files are untouched; only that catalog's English is not read.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

from hub.adapters import base
from hub.adapters._catalog import JsonCatalog, _plain
from hub.adapters._jsontext import JsonDoc
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# Provenance file suffix beside each TM file, and the meta key it fills.
PROV_SUFFIX = ".prov.json"
PROVENANCE = "provenance"
# The engine label saropa.com records when it keeps the English text.
ENGLISH_ENGINE = "english"
# Labels the site's own tool never replaces or prunes: hand-written, dictionary and cognate-accepted values
# (saropa.com PROV_MANUAL, PROV_DICTIONARY, PROV_COGNATE; its prune skips them).
LEGACY_PROTECTED_LABELS = frozenset({"manual", "dictionary", "cognate"})
_JSON = ".json"
# The made-by record's "by" for every value this tool writes; saropa.com's upgrade step skips these keys.
MADE_BY_TOOL = "saropa_translate"
# The made-by record's fields, in the order they are written (owner ruling: a bare tool name says too little).
MADE_BY_FIELDS = ("by", "version", "engine", "model", "at", "reviewed")
# Read a made-by value back as written; the marker below stands for "the key had no record".
ABSENT = object()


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


def is_legacy_protected(record: object) -> bool:
    """True when a decoded made-by value carries a curated label (manual, dictionary or cognate).

    Reads all three shapes the site's files hold: one label, a per-sentence list (any one curated
    sentence protects the whole entry, as pruning it would destroy that sentence) and an object, whose
    ``by`` is its label. A list tested against a set raised TypeError in the site's prune; each element
    is judged alone here, so a list or a malformed element cannot crash the read.
    """
    # Per-sentence list: one curated sentence protects the entry.
    if isinstance(record, list):
        return any(is_legacy_protected(item) for item in record)
    # Object record: only its ``by`` is a label (the tool's own records say saropa_translate, not curated here).
    if isinstance(record, dict):
        return is_legacy_protected(record.get("by"))
    # str guard: an unhashable or non-text value (number, null) is simply not a label.
    return isinstance(record, str) and record in LEGACY_PROTECTED_LABELS


def made_by_record(*, engine: str | None, model: str | None, reviewed: bool, version: str | None,
                   at: str) -> dict:
    """The made-by object the tool writes for one value.

    Owner ruling: a bare ``"saropa_translate"`` label is not enough to tell
    later which engine and model made a value, with which tool version, when,
    and whether a person stands behind it. The fields come from the tool's own
    per-value provenance (``hub.memory.provenance.Provenance``), so there is no
    second store to keep in step.
    """
    values = (MADE_BY_TOOL, version, engine, model, at, bool(reviewed))
    return dict(zip(MADE_BY_FIELDS, values))


def is_tool_record(record: object) -> bool:
    """True for a made-by record this tool wrote (an object whose ``by`` is the tool)."""
    return isinstance(record, Mapping) and record.get("by") == MADE_BY_TOOL


def _made_by_style(original: bytes) -> tuple[str, str, bool, bool]:
    """``(newline, indent unit, ascii escapes, keys sorted)`` of an existing made-by file.

    The site writes these files with Python's ``json`` (sorted, two spaces,
    no ASCII escapes); rewriting in the file's own style keeps every
    untouched record byte-identical, so a diff shows only the written keys.
    """
    doc = JsonDoc.parse(original, "html_tm made-by")
    keys = [m.key for m in doc.root.members] if doc.root.kind == "object" else []
    return doc.newline, doc.indent_unit(), doc.ascii_escapes, keys == sorted(keys)


def render_made_by(original: bytes | None, changes: Mapping[str, object]) -> bytes:
    """New bytes of a made-by file with *changes* applied (``ABSENT`` removes the key).

    A file that does not exist yet starts empty and is written the way the
    site writes it (sorted keys, two-space indent, no ASCII escapes). Any
    other value is a record (text, list or object) and is written as is.
    """
    # Default style is the site's own _save_json output.
    newline, unit, ascii_escapes, sorted_keys = "\n", "  ", False, True
    data: dict = {}
    if original is not None:
        newline, unit, ascii_escapes, sorted_keys = _made_by_style(original)
        data = safe_read.loads(original.decode("utf-8-sig"), "html_tm.render_made_by")
        # The site's made-by file is one object of records; anything else is not one to edit.
        if not isinstance(data, dict):
            raise base.AdapterRenderError("html_tm: made-by file is not a JSON object")
    for key, record in changes.items():
        # Removal: the TM key is gone, so its record goes too (a stale label would mislead the site).
        if record is ABSENT:
            data.pop(key, None)
        else:
            data[key] = record
    # Sorted files stay sorted (the site's style); a hand-ordered file keeps its order with new keys last.
    if sorted_keys:
        data = dict(sorted(data.items()))
    text = json.dumps(data, ensure_ascii=ascii_escapes, indent=unit)
    bom = "\ufeff" if original is not None and original.startswith(b"\xef\xbb\xbf") else ""
    # A final line break is kept when the file had one (the site's files end at the closing brace).
    tail = "\n" if original is not None and original.rstrip(b" \t").endswith(b"\n") else ""
    return (bom + (text + tail).replace("\n", newline)).encode("utf-8")


def made_by_entry(root: Path, tm_path: str, key: str) -> object:
    """The made-by record of *key* beside *tm_path* as decoded JSON, or ``ABSENT`` (no file or no key)."""
    path = Path(root) / provenance_path(tm_path)
    # No made-by file: nothing was recorded for any key.
    if not path.is_file():
        return ABSENT
    # Path passed to loads so a bad-JSON error names the file, not only the purpose.
    data = safe_read.loads(safe_read.read_bytes(path, "html_tm.made_by_entry").decode("utf-8-sig"), "html_tm.made_by_entry", path)
    # A file that is not an object holds no per-key record.
    if not isinstance(data, dict):
        return ABSENT
    return data.get(key, ABSENT)


def made_by_edit(root: Path, tm_path: str, changes: Mapping[str, object]) -> tuple[str, bytes | None, bytes]:
    """``(made-by path, its bytes before or None, its new bytes)`` for *changes* beside *tm_path*.

    Read only: the caller (the one write path) backs the file up and writes it.
    """
    rel = provenance_path(tm_path)
    path = Path(root) / rel
    original = safe_read.read_bytes(path, "html_tm.made_by_edit") if path.is_file() else None
    return rel, original, render_made_by(original, changes)


def _excluded_names(cfg: Mapping) -> frozenset[str]:
    """File names (``<stem>.en.json``) of the catalogs the config leaves out; empty when it names none."""
    raw = cfg.get("exclude_catalogs")
    if raw is None:
        return frozenset()
    # A typo such as a bare string would exclude single letters; require a real list of stems.
    if not isinstance(raw, list) or not all(isinstance(x, str) and x.strip() for x in raw):
        raise base.AdapterConfigError("exclude_catalogs must be a list of catalog names")
    return frozenset(f"{stem}.en.json" for stem in raw)


class _Adapter(JsonCatalog):
    """Hash-keyed catalog and TM reader; flat TM renderer."""

    name = "html_tm"
    profile = "html_tm"

    def discover(self, root: Path, cfg: Mapping) -> list[base.ResourceRef]:
        """One English ref per catalog file, one TM ref per configured locale."""
        sources = base.glob_sources(root, cfg, "catalogs")
        skip = _excluded_names(cfg)
        # Scope (d): a skipped catalog is not read at all, so a default run never reaches its segments.
        if skip:
            sources = [p for p in sources if Path(p).name not in skip]
            # Never read as "no English": a config that skips every catalog is a mistake.
            if not sources:
                raise base.MissingResourceError("exclude_catalogs: every catalog is excluded, nothing is left to translate")
        return base.standard_refs(self.name, cfg, sources)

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
        prov, fallbacks, curated = self._provenance(root, ref)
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
                # Curated by the site's own tool: the write path refuses machine changes to it.
                if entry.key in curated:
                    meta[base.LEGACY_PROTECTED] = "1"
                entry = base.Entry(entry.key, entry.english, entry.value, entry.profile, meta)
            out.append(entry)
        return out

    def _provenance(self, root: Path, ref: base.ResourceRef) -> tuple[dict[str, str], set[str], set[str]]:
        """``(hash -> engine text, hashes recorded as English, hashes with a curated label)``; empty without a file."""
        prov_ref = base.ResourceRef(self.name, provenance_path(ref.path), ref.locale, ref.file_tag, False)
        # Absent is allowed (provenance is optional); unreadable is not.
        if not (Path(root) / prov_ref.path).is_file():
            return {}, set(), set()
        doc = self.load(root, prov_ref)
        out = {}
        fallbacks = set()
        curated = set()
        for member in doc.root.members:
            value = _plain(member.node)
            # Engine names are text; richer records are kept as JSON text.
            out[member.key] = value if isinstance(value, str) else json.dumps(
                value, ensure_ascii=False, separators=(",", ":"))
            # Judged on the decoded value, before it was flattened to text.
            if is_english_fallback(value):
                fallbacks.add(member.key)
            # Same: judged on the decoded value, so a list or object record is understood too.
            if is_legacy_protected(value):
                curated.add(member.key)
        return out, fallbacks, curated


# Module-level contract (C4), so the module itself satisfies the Adapter protocol.
ADAPTER = _Adapter()
name = ADAPTER.name
# WS27 Design 7: region variety files are filled in full; nothing in this adapter proves the app
# falls back to the base language. Proof needed before "base": the page's loader (ENGLISH_FALLBACK is provenance, not a lookup rule).
variety_fallback_default = base.VARIETY_FALLBACK_FULL
discover = ADAPTER.discover
read = ADAPTER.read
render = ADAPTER.render
# The write path looks for these by name: only this format keeps a made-by file beside each TM file.
MADE_BY = True
