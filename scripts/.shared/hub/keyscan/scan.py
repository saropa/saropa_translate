"""Two-way key scan driver (WS23 task 1, contract C17, owner ruling R31).

For each catalog resource of a project: read the English keys through the
resource's C4 adapter, scan the project's source files with the format
scanner for that adapter, and compare the two sets.

Classification rules, in order (R31: undecidable keys are never "unused"):

1. A literal key in source that the catalog lacks is **missing**.
2. A catalog key matched by a literal use, or by a configured
   ``dynamic_keys`` family (``voiceLex*``), is **used** (not reported).
3. A dynamic call whose literal prefix lies inside a configured family is
   explained by that family and is not reported as undetermined.
4. A catalog key not used, whose text starts with the literal prefix of a
   remaining dynamic call (``'status.' + name`` against ``status.idle``), is
   **possibly used**, never unused.
5. Safety net (removal deletes from the unused list, so "unused" must be
   certain). A key not used is still **possibly used**, with a reason, when:

   * its name still appears in the scanned code as an identifier or in a
     string, or a literal ends where the key's next segment starts
     (``'status.'``), outside the catalog's own files (``name_in_source``):
     some access pattern the scanner does not know reads it;
   * a remaining dynamic call has no known start, so it can build any key
     (``dynamic_unknown``);
   * the scan itself is not trusted (``scan_untrusted``): no source file was
     scanned, no key at all was found in use, or more than
     ``MAX_UNUSED_SHARE`` of a catalog of ``MIN_KEYS_FOR_SHARE`` keys or more
     has no literal use (a scanner that missed the project's accessor, as
     jupiter-tablet's ``l.sendToFamily`` did).
6. Every other catalog key is **unused**; every remaining dynamic call is
   **undetermined**.

The scan only reads. Removing a key is a separate, explicit action
(``hub.keyscan.remove``).
"""
from __future__ import annotations

import fnmatch
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from hub import adapters
from hub.adapters import base
from hub.keyscan import _scanner, dart, html_hash, nls, ts_bundle, ts_l10n, web
from hub.l10n import t
from hub.keyscan.model import (
    MAX_UNUSED_SHARE,
    MIN_KEYS_FOR_SHARE,
    REASON_DYNAMIC_PREFIX,
    REASON_DYNAMIC_UNKNOWN,
    REASON_NAME_IN_SOURCE,
    REASON_SCAN_UNTRUSTED,
    REFERENCE_FILES_CAP,
    SHARED_HELD,
    SHARED_PER_RESOURCE,
    SKIP_DISABLED,
    SKIP_NO_SCANNER,
    DynamicCall,
    KeyScanError,
    KeyScanResult,
    MissingKey,
    PossiblyUsed,
    ResourceClash,
    SharedText,
    SkippedResource,
    SourceScan,
    UndeterminedCall,
    UnusedKey,
)

# Format scanner modules; each lists the adapters it serves.
SCANNER_MODULES = (dart, ts_l10n, nls, ts_bundle, web, html_hash)
# adapter name -> scanner module, built once from the modules' own lists.
SCANNERS = {adapter: module for module in SCANNER_MODULES for adapter in module.ADAPTERS}
# Config key naming a resource in reports.
CFG_NAME = "name"
CFG_ADAPTER = "adapter"
# Characters that start a wildcard in a family glob.
_WILDCARDS = "*?["
# Characters that separate a key's segments; a literal ending in one can start a built key.
_SEGMENT_SEPARATORS = "._-:/"


@dataclass
class Catalog:
    """English keys of one resource, as its adapter reads them."""

    resource: str
    adapter: str
    keys: list[str] = field(default_factory=list)            # catalog order
    by_english: dict[str, str] = field(default_factory=dict)  # file key (English text) -> key
    source_paths: list[str] = field(default_factory=list)


def resource_name(cfg: Mapping, refs: Iterable[base.ResourceRef]) -> str:
    """Name of a resource in reports: config ``name``, else its one English file, else adapter and pattern."""
    name = cfg.get(CFG_NAME)
    # An explicit name wins: it is what the owner sees in other reports.
    if isinstance(name, str) and name.strip():
        return name.strip()
    sources = [r.path for r in refs if r.is_source]
    # Several English files (registries, saropa.com catalogs): name by the locale pattern.
    if len(sources) == 1:
        return sources[0]
    return f"{cfg.get(CFG_ADAPTER)}:{cfg.get('pattern', '')}"


def load_catalog(root: Path, cfg: Mapping) -> Catalog:
    """English keys of the resource *cfg* through its C4 adapter; adapter failures stop the scan."""
    adapter_name = cfg.get(CFG_ADAPTER)
    try:
        adapter = adapters.get(adapter_name)
        refs = adapter.discover(root, cfg)
        sources = [r for r in refs if r.is_source]
        catalog = Catalog(resource_name(cfg, refs), adapter_name, source_paths=[s.path for s in sources])
        seen: set[str] = set()
        for source in sources:
            for entry in adapter.read(root, source, source):
                # One key in two English files counts once.
                if entry.key not in seen:
                    seen.add(entry.key)
                    catalog.keys.append(entry.key)
                catalog.by_english.setdefault(base.file_key(entry), entry.key)
    except (KeyError, base.AdapterError) as exc:
        # An unreadable catalog must not read as "every source key is missing".
        raise KeyScanError(f"cannot read catalog of {adapter_name!r}: {exc}") from exc
    return catalog


def _stem(pattern: str) -> str:
    """Literal start of a family glob (``voiceLex*`` -> ``voiceLex``)."""
    cut = min((pattern.index(c) for c in _WILDCARDS if c in pattern), default=len(pattern))
    return pattern[:cut]


def _family_of(key: str, families: Iterable[str]) -> str | None:
    """The first configured family glob that *key* matches."""
    return next((f for f in families if fnmatch.fnmatchcase(key, f)), None)


def _explained(call: DynamicCall, families: Iterable[str]) -> bool:
    """True when a configured family covers every key *call* can build.

    Only a call whose known prefix starts with the family's literal stem is
    covered (``'voiceLex' + n`` by ``voiceLex*``): a shorter prefix could
    build keys outside the family.
    """
    return any(_stem(f) and call.prefix.startswith(_stem(f)) for f in families)


def _name_reference(key: str, found: SourceScan, own_files: set[str]) -> tuple[str, str, int] | None:
    """``(matched name, file, line)`` where code outside *own_files* still names *key*, or None.

    The key itself counts, and so does each start of it that ends at a
    segment separator (``status.`` for ``status.idle``): such a literal is how
    a key is built at run time through a variable the scanner cannot follow.
    """
    candidates = [key] + [key[:i + 1] for i, ch in enumerate(key[:-1]) if ch in _SEGMENT_SEPARATORS and i]
    for name in candidates:
        places = found.references.get(name, [])
        for file, line in places:
            # The catalog's own files (a TS registry) name every key; they prove nothing.
            if file not in own_files:
                return name, file, line
        # Cap reached with only own files seen: more files may name it; doubt the key.
        if len(places) >= REFERENCE_FILES_CAP:
            return name, places[0][0], places[0][1]
    return None


def _untrusted(catalog: Catalog, found: SourceScan, used: set[str], families: tuple[str, ...]) -> bool:
    """True when the scan of this resource found too little to call any key unused.

    No scanned file, no key found in use at all, or most of a sizable catalog
    without a literal use: each means the scanner missed how the project reads
    its texts, and removing from that list would delete texts still in use.
    """
    total = len(catalog.keys)
    # An empty catalog has nothing to remove.
    if not total:
        return False
    # Sources glob matched nothing: every key would look unused.
    if not found.files:
        return True
    explained = sum(1 for k in catalog.keys if k in used or _family_of(k, families))
    # Code exists but no catalog key is read in it: the access pattern is unknown.
    if not explained:
        return True
    return total >= MIN_KEYS_FOR_SHARE and (total - explained) / total > MAX_UNUSED_SHARE


def compare(catalog: Catalog, found: SourceScan, families: tuple[str, ...], result: KeyScanResult,
            sibling_keys: frozenset[str] = frozenset()) -> None:
    """Apply the classification rules to one resource and append to *result*.

    *sibling_keys*: keys of the other catalogs read by the same code (see
    :func:`sibling_keys_for`). A literal found in one of them is that
    catalog's text, not a typo here.
    """
    catalog_keys = set(catalog.keys)
    used: set[str] = set()
    seen_missing: set[tuple[str, str, int]] = set()
    for use in found.uses:
        # English-text lookups map to the symbolic key (ts_registry); unknown text stays as is.
        key = catalog.by_english.get(use.key, use.key) if use.english else use.key
        if key in catalog_keys:
            used.add(key)
            continue
        # A derived accessor reading a non-key member is another object with the
        # same name ("l.length"), not a missing key.
        if use.inferred:
            continue
        # One lookup function serves several catalogs (the dashboard's per-screen
        # files): a key of a sibling catalog is not missing from this one.
        if key in sibling_keys:
            continue
        # A literal key absent from the catalog is missing even when it fits a
        # family: families explain dynamic calls, not typos in literals.
        marker = (key, use.file, use.line)
        # The same key twice on one line is one finding.
        if marker not in seen_missing:
            seen_missing.add(marker)
            result.missing_from_catalog.append(MissingKey(key, use.file, use.line, catalog.resource))
    remaining = [c for c in found.dynamic if not _explained(c, families)]
    # A dynamic call with no known start could build any key of the catalog.
    unknown = next((c for c in remaining if not c.prefix), None)
    untrusted = _untrusted(catalog, found, used, families)
    own_files = set(catalog.source_paths)
    for key in catalog.keys:
        # Literal use or configured family: used, nothing to report.
        if key in used or _family_of(key, families):
            continue
        call = next((c for c in remaining if c.prefix and key.startswith(c.prefix)), None)
        if call is not None:
            result.possibly_used.append(PossiblyUsed(key, call.prefix + "*", call.file, call.line,
                                                     catalog.resource, REASON_DYNAMIC_PREFIX))
            continue
        ref = _name_reference(key, found, own_files)
        # The name is still in the code: some pattern the scanner does not know may read it.
        if ref is not None:
            result.possibly_used.append(PossiblyUsed(key, ref[0], ref[1], ref[2], catalog.resource,
                                                     REASON_NAME_IN_SOURCE))
        # Any key could be the one a run-time call builds.
        elif unknown is not None:
            result.possibly_used.append(PossiblyUsed(key, "*", unknown.file, unknown.line, catalog.resource,
                                                     REASON_DYNAMIC_UNKNOWN))
        # The scan missed too much to be believed about this key.
        elif untrusted:
            result.possibly_used.append(PossiblyUsed(key, "", "", 0, catalog.resource, REASON_SCAN_UNTRUSTED))
        else:
            result.unused_in_source.append(UnusedKey(key, catalog.resource))
    for call in remaining:
        result.undetermined_calls.append(UndeterminedCall(call.file, call.line, call.expression,
                                                          catalog.resource))


def sibling_keys_for(root: Path, cfgs: Iterable[Mapping]) -> list[frozenset[str]]:
    """For each config, the keys of the OTHER catalogs scanned with the same adapter and ``key_scan`` section.

    Catalogs split over several files (the dashboard has one per screen) are
    read by one lookup function over the same sources, so every file's scan
    sees every other file's literals. Without this, each catalog reported the
    others' keys as missing. Resources without a ``key_scan`` section share
    nothing (their default sources differ per format), and a catalog that
    cannot be read is skipped here (its own scan reports the error).
    """
    cfgs = list(cfgs)
    groups: dict[str, list[int]] = {}
    for i, cfg in enumerate(cfgs):
        section = cfg.get(_scanner.CFG_SECTION) if isinstance(cfg, Mapping) else None
        # Only an explicit, shared section ties catalogs together.
        if section:
            groups.setdefault(json.dumps([cfg.get(CFG_ADAPTER), section], sort_keys=True, default=str), []).append(i)
    out: list[frozenset[str]] = [frozenset() for _ in cfgs]
    for members in groups.values():
        if len(members) < 2:
            continue
        keys: dict[int, set[str]] = {}
        for i in members:
            try:
                keys[i] = set(load_catalog(root, cfgs[i]).keys)
            except KeyScanError:
                keys[i] = set()
        for i in members:
            out[i] = frozenset().union(*(keys[j] for j in members if j != i))
    return out


def scan_resource(root: Path, cfg: Mapping, result: KeyScanResult, siblings: frozenset[str] = frozenset()) -> None:
    """Scan one resource into *result* (or record why it was skipped)."""
    # A resource entry that is not an object cannot name an adapter.
    if not isinstance(cfg, Mapping):
        raise KeyScanError("each resource must be an object")
    adapter_name = cfg.get(CFG_ADAPTER)
    options = _scanner.options_from(cfg)
    module = SCANNERS.get(adapter_name)
    # Formats without a scanner (static_json) or turned off: visible, not silently clean.
    if module is None or not options.enabled:
        label = cfg.get(CFG_NAME) or cfg.get("source") or str(adapter_name)
        reason = SKIP_DISABLED if module is not None else SKIP_NO_SCANNER
        result.skipped_resources.append(SkippedResource(str(label), str(adapter_name), reason))
        return
    catalog = load_catalog(root, cfg)
    found = module.scan(Path(root), options, adapter_name)
    result.scanned_files += found.files
    compare(catalog, found, options.dynamic_keys, result, siblings)


def scan_project(root: Path, resources: Iterable[Mapping]) -> KeyScanResult:
    """The C17 result for the project at *root* with the configured *resources*.

    Reads files only. Any unreadable catalog or source file raises
    :class:`KeyScanError` instead of returning a partial result.
    """
    root = Path(root)
    # A missing root would glob nothing and report every key unused.
    if not root.is_dir():
        raise KeyScanError("project root is not a folder")
    result = KeyScanResult()
    resources = list(resources)
    for cfg, siblings in zip(resources, sibling_keys_for(root, resources)):
        scan_resource(root, cfg, result, siblings)
    # After every resource is classified: a text one of them holds is not unused in the others sharing its file.
    apply_shared_rule(root, resources, result)
    result.missing_from_catalog.sort(key=lambda m: (m.resource, m.file, m.line, m.key))
    result.undetermined_calls.sort(key=lambda u: (u.resource, u.file, u.line))
    return result


def resource_cfgs(config) -> list[dict]:
    """Scan configs of a WS07 ``ProjectConfig``: each resource's adapter cfg plus its name and adapter.

    WS07 strips ``name`` and ``adapter`` from ``Resource.cfg`` (they are its
    own fields); the scan needs both, and ``key_scan`` passes through as an
    adapter key.
    """
    return [{**dict(r.cfg), CFG_NAME: r.name, CFG_ADAPTER: r.adapter} for r in config.resources]


def matching_resources(root: Path, cfgs: Iterable[Mapping], ref: str) -> list[Mapping]:
    """The configs *ref* names: the resource of that name, else every resource with that English file.

    Fix: the project check names each unused text's resource by its English
    file (``lib/l10n/app_en.arb``, see ``hub.health.unused``), and the screens
    pass that on to ``keyscan remove --resource``, which only matched config
    names (``app``), so Remove Unused Text always stopped. The other write
    commands (``set``, ``run``) already take the file path.

    Several results are normal: two resources may list one English file. A
    resource whose files cannot be listed is passed over while another one
    matches; when none matches, its fault is raised (:class:`KeyScanError`
    from the adapter error), since the path may well be that resource's own.
    """
    cfgs = list(cfgs)
    # A name wins: it is unique (project config schema), so nothing needs reading.
    named = [cfg for cfg in cfgs if cfg.get(CFG_NAME) == ref]
    if named:
        return named
    # Windows callers may pass backslashes; adapters list project-relative paths with forward slashes.
    wanted = ref.replace("\\", "/")
    matches: list[Mapping] = []
    # The first resource that could not list its files, kept for the case that nothing else matches.
    failure: tuple[Mapping, Exception] | None = None
    for cfg in cfgs:
        try:
            refs = adapters.get(cfg.get(CFG_ADAPTER)).discover(Path(root), cfg)
        except (KeyError, base.AdapterError) as exc:
            # Another resource may still own the path, so a broken one does not stop the search.
            failure = failure or (cfg, exc)
            continue
        # Only English files identify a resource: a removal is asked for by where the unused text is defined.
        if any(r.is_source and r.path == wanted for r in refs):
            matches.append(cfg)
    # Fix (review): the fault was dropped here, so a missing file or a bad setting was reported as an
    # unknown resource. The adapter error stays in the chain, which is what picks the screen's cause.
    if not matches and failure is not None:
        cfg, exc = failure
        raise KeyScanError(f"cannot list the files of resource {cfg.get(CFG_NAME)!r}: {exc}") from exc
    return matches


def is_scanned(cfg: Mapping) -> bool:
    """True when the key scan reads *cfg*'s usage: its format has a scanner and the project left it on."""
    return SCANNERS.get(cfg.get(CFG_ADAPTER)) is not None and _scanner.options_from(cfg).enabled


def listed_refs(root: Path, cfg: Mapping) -> list[base.ResourceRef]:
    """Every file the resource *cfg* lists; an adapter fault stops, since an unlisted file could be shared."""
    try:
        return adapters.get(cfg.get(CFG_ADAPTER)).discover(Path(root), cfg)
    except (KeyError, base.AdapterError) as exc:
        raise KeyScanError(f"cannot list the files of resource {cfg.get(CFG_NAME)!r}: {exc}") from exc


def defining_files(root: Path, cfg: Mapping) -> dict[str, tuple[str, ...]]:
    """``key -> every English file of *cfg* that defines it``, in the adapter's file order.

    The one answer to "where is this text defined", for the project check (its
    row names the first file) and for removal (every file counts), so a key
    written in two English files cannot be judged differently by the two.
    """
    found: dict[str, list[str]] = {}
    refs = listed_refs(root, cfg)
    try:
        adapter = adapters.get(cfg.get(CFG_ADAPTER))
        for source in [r for r in refs if r.is_source]:
            for entry in adapter.read(Path(root), source, source):
                paths = found.setdefault(entry.key, [])
                # A key written twice in one file is one definition.
                if source.path not in paths:
                    paths.append(source.path)
    except (KeyError, base.AdapterError) as exc:
        # An unreadable file must not read as "this resource has none of these keys".
        raise KeyScanError(f"cannot read catalog of {cfg.get(CFG_ADAPTER)!r}: {exc}") from exc
    return {key: tuple(paths) for key, paths in found.items()}


def apply_shared_rule(root: Path, cfgs: Iterable[Mapping], result: KeyScanResult) -> None:
    """The one rule for resources that share files: a text any of them holds is unused in none of them.

    Two scanned resources share a text when both define its key and either one
    English file defines it for both (the person deletes that line by hand,
    which takes it from both) or both list one language file (a removal
    rewrites it for both). "Holds" means not on the resource's own unused
    list: it reads the text or may. The rule repeats until nothing changes, so
    afterwards two sharing resources always agree. Resources that are not
    scanned prove nothing either way and take no part.

    Every path that offers or performs a removal reads a result this has run
    on: ``keyscan scan``, the audit's ``key_scan`` block, the project check,
    ``keyscan remove`` (by name or by file) and the dashboard helper.
    """
    root = Path(root)
    entries: list[tuple[str, Mapping, list[base.ResourceRef]]] = []
    for cfg in cfgs:
        # A resource that is not scanned may be unlistable without stopping the scan of the others.
        if not is_scanned(cfg):
            continue
        refs = listed_refs(root, cfg)
        entries.append((resource_name(cfg, refs), cfg, refs))
    names = [name for name, _cfg, _refs in entries]
    twice = sorted({name for name in names if names.count(name) > 1})
    # Fix (hardening): the result is keyed by resource name, so two of one name would share an unused list
    # and a removal could take a text the other reads. Saved settings refuse this; other callers did not.
    if twice:
        raise ResourceClash(t("keyscan.clash.names", names=", ".join(twice)))
    paths = {name: {r.path for r in refs} for name, _cfg, refs in entries}
    # Only resources with a file in common are read again, so the ordinary project pays nothing.
    involved = [(name, cfg, refs) for name, cfg, refs in entries
                if any(other != name and paths[name] & paths[other] for other in names)]
    if not involved:
        return
    english = {name: defining_files(root, cfg) for name, cfg, _refs in involved}
    language = {name: {r.path for r in refs if not r.is_source} for name, _cfg, refs in involved}

    def sharing(name: str, key: str) -> list[str]:
        """The other resources that share *key* of resource *name*."""
        return [other for other in english
                if other != name and key in english[other]
                and (set(english[name].get(key, ())) & set(english[other][key]) or language[name] & language[other])]

    unused = {(u.resource, u.key) for u in result.unused_in_source}
    held: list[tuple[str, str]] = []
    changed = True
    while changed:
        changed = False
        for item in result.unused_in_source:
            pair = (item.resource, item.key)
            if pair not in unused or item.resource not in english:
                continue
            # One sharing resource that holds the text is enough.
            if any((other, item.key) not in unused for other in sharing(item.resource, item.key)):
                unused.discard(pair)
                held.append(pair)
                changed = True
    result.unused_in_source = [u for u in result.unused_in_source if (u.resource, u.key) in unused]
    for name, key in held:
        result.shared_texts.append(SharedText(key, english[name].get(key, ()), (name,), SHARED_HELD))
    # Texts still unused in several sharing resources: listed per resource here, once by the project check.
    grouped: dict[tuple[str, str], list[str]] = {}
    for item in result.unused_in_source:
        files = english.get(item.resource, {}).get(item.key)
        if files:
            grouped.setdefault((files[0], item.key), []).append(item.resource)
    for (path, key), resources in grouped.items():
        if len(resources) > 1:
            result.shared_texts.append(SharedText(key, (path,), tuple(resources), SHARED_PER_RESOURCE))


def scan_config(root: Path, config) -> KeyScanResult:
    """The C17 result for a project loaded with ``hub.project_config.load``."""
    return scan_project(root, resource_cfgs(config))

