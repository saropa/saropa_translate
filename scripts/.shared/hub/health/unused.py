"""The unused-text scan of the project check, and where code uses each text.

Built on the key scan (``hub.keyscan``, contract C17) with its own driver,
because the check needs two things ``scan_config`` does not return: the
places code uses each text (the ``where`` of a problem row) and the English
file each unused text lives in. The classification is the key scan's own
``compare``, so "unused" means exactly what ``keyscan scan`` says (ruling
R31: a text a built-up ID may still use is never called unused).

Read only. It is the slowest step (it reads the project's code), so the check
runs it last.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from hub import adapters
from hub.adapters import base
from hub.keyscan import KeyScanError, KeyScanResult, _scanner
from hub.keyscan import scan as _scan
from hub.project_config import ProjectConfig

# Places listed per text (contract: up to 5).
WHERE_LIMIT = 5


@dataclass
class Unused:
    """What the scan found: unused texts, where texts are used, and the C17 block for the audit file."""

    unused: list[dict] = field(default_factory=list)            # {key, resource, dynamic, reason, where}
    where: dict[tuple[str, str], list[dict]] = field(default_factory=dict)  # (resource name, key) -> places
    result: KeyScanResult = field(default_factory=KeyScanResult)


def _english_files(root: Path, cfg: dict, catalog: _scan.Catalog) -> dict[str, str]:
    """Key -> the English file that defines it.

    One English file (the usual case) needs no reading. Formats spread over
    several files (TypeScript registries) are read once more per file so an
    unused text names the file it is in.
    """
    if len(catalog.source_paths) == 1:
        return {key: catalog.source_paths[0] for key in catalog.keys}
    adapter = adapters.get(cfg[_scan.CFG_ADAPTER])
    owner: dict[str, str] = {}
    for source in [r for r in adapter.discover(root, cfg) if r.is_source]:
        for entry in adapter.read(root, source, source):
            # First file wins, as the catalog itself counts a repeated key once.
            owner.setdefault(entry.key, source.path)
    return owner


def scan(root: Path, config: ProjectConfig) -> Unused:
    """Unused texts and usage places of every resource that has a scanner.

    Raises :class:`KeyScanError` when a file cannot be read: an answer from
    half the code would call used texts unused.
    """
    root = Path(root)
    # A missing root would find no code and call every text unused.
    if not root.is_dir():
        raise KeyScanError("project root is not a folder")
    out = Unused()
    for cfg in _scan.resource_cfgs(config):
        adapter_name = cfg.get(_scan.CFG_ADAPTER)
        module = _scan.SCANNERS.get(adapter_name)
        options = _scanner.options_from(cfg)
        # No scanner for the format, or the project turned it off: listed in the
        # audit's key scan as skipped, never reported as all unused.
        if module is None or not options.enabled:
            _scan.scan_resource(root, cfg, out.result)
            continue
        catalog = _scan.load_catalog(root, cfg)
        found = module.scan(root, options, adapter_name)
        out.result.scanned_files += found.files
        before_unused = len(out.result.unused_in_source)
        before_possible = len(out.result.possibly_used)
        _scan.compare(catalog, found, options.dynamic_keys, out.result)
        name = cfg[_scan.CFG_NAME]
        for use in found.uses:
            # Same key resolution as compare: English-text lookups map to the symbolic key.
            key = catalog.by_english.get(use.key, use.key) if use.english else use.key
            places = out.where.setdefault((name, key), [])
            place = {"file": use.file, "line": use.line}
            if place not in places:
                places.append(place)
        try:
            owner = _english_files(root, cfg, catalog)
        except (KeyError, base.AdapterError) as exc:
            raise KeyScanError(f"cannot read catalog of {adapter_name!r}: {exc}") from exc
        fallback = catalog.source_paths[0] if catalog.source_paths else name
        for item in out.result.unused_in_source[before_unused:]:
            # Certain: no reason to doubt, no place to look.
            out.unused.append({"key": item.key, "resource": owner.get(item.key, fallback), "dynamic": False,
                               "reason": "", "where": []})
        # Uncertain (the key scan's possibly used): shown apart, with why and where to
        # look, never offered for removal. "dynamic" stays the removal flag readers check.
        for item in out.result.possibly_used[before_possible:]:
            where = [{"file": item.file, "line": item.line}] if item.file else []
            out.unused.append({"key": item.key, "resource": owner.get(item.key, fallback), "dynamic": True,
                               "reason": item.reason, "where": where})
    for places in out.where.values():
        places.sort(key=lambda p: (p["file"], p["line"]))
        del places[WHERE_LIMIT:]
    out.unused.sort(key=lambda u: (u["resource"], u["key"]))
    out.result.missing_from_catalog.sort(key=lambda m: (m.resource, m.file, m.line, m.key))
    out.result.undetermined_calls.sort(key=lambda u: (u.resource, u.file, u.line))
    return out
