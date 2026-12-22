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

from collections.abc import Callable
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

    unused: list[dict] = field(default_factory=list)            # {key, resource, dynamic, reason, pattern, where, file, line}
    where: dict[tuple[str, str], list[dict]] = field(default_factory=dict)  # (resource name, key) -> places
    result: KeyScanResult = field(default_factory=KeyScanResult)


def _english_files(root: Path, cfg: dict, catalog: _scan.Catalog) -> dict[str, str]:
    """Key -> the English file its row names: the first that defines it.

    One English file (the usual case) needs no reading. Formats spread over
    several files (TypeScript registries) are read through the same
    ``defining_files`` that removal uses, so the two cannot disagree about
    where a text is defined.
    """
    if len(catalog.source_paths) == 1:
        return {key: catalog.source_paths[0] for key in catalog.keys}
    return {key: paths[0] for key, paths in _scan.defining_files(root, cfg).items()}


def _add_lines(root: Path, cfg: dict, rows: list[dict]) -> None:
    """Set ``file`` (the English file) and ``line`` (the key's line there) on one resource's unused rows.

    Each English file with unused rows is located once by its adapter, the
    parser that read it (so a key also written as a value, or nested, gets
    its own line); files without unused rows are not read again. A key
    that cannot be located, or a file that no longer reads, gets a null line:
    the row itself is already decided and must not be lost over a position.
    """
    for row in rows:
        row["file"], row["line"] = row["resource"], None
    # No unused text in this resource: nothing to locate.
    if not rows:
        return
    try:
        adapter = adapters.get(cfg[_scan.CFG_ADAPTER])
        sources = {r.path: r for r in adapter.discover(root, cfg) if r.is_source}
    except (KeyError, base.AdapterError):
        # The format cannot list its files now; every line stays unknown.
        return
    by_file: dict[str, list[dict]] = {}
    for row in rows:
        by_file.setdefault(row["resource"], []).append(row)
    for path, items in by_file.items():
        ref = sources.get(path)
        # A resource named by its fallback (no English path) has no file to look in.
        if ref is None:
            continue
        try:
            lines = adapter.ADAPTER.key_lines(root, ref)
        except base.AdapterError:
            # Unreadable now: unknown line, the row stays.
            continue
        for row in items:
            row["line"] = lines.get(row["key"])


def _source_scan(root: Path, module, adapter_name: str, options: _scanner.ScanOptions, done: list):
    """The format scanner's result for *options*, scanning the code only once per equal set of options.

    Fix for a slow project check: a project with two catalogs of one format
    (contacts: two ARB resources, neither with a ``key_scan`` section) had
    the whole code base lexed and scanned once per catalog. The scan reads
    only the code and the options (never the catalog), and every reader of
    its result (``compare``, the ``where`` lists) only reads it, so one
    result serves every resource with the same scanner, adapter name and
    options. *done* holds the scans of this check; options are compared with ``==``
    because their ``extra`` mapping makes them unhashable.
    """
    for seen_module, seen_adapter, seen_options, seen_found in done:
        # Same scanner, same adapter name and equal options read the same code the same way.
        if seen_module is module and seen_adapter == adapter_name and seen_options == options:
            return seen_found
    found = module.scan(root, options, adapter_name)
    done.append((module, adapter_name, options, found))
    return found


def _one_per_text(rows: list[dict]) -> list[dict]:
    """*rows* with one row per English file and key.

    Fix (review): two resources sharing an English file listed a text twice
    (one row id, counted twice). Which rows may stay certain is already
    decided by ``keyscan.scan.apply_shared_rule``; this only folds repeats.
    """
    kept: dict[tuple[str, str, bool], dict] = {}
    for row in rows:
        # The first resource's row stands for the file's text.
        kept.setdefault((row["resource"], row["key"], row["dynamic"]), row)
    return list(kept.values())


def scan(root: Path, config: ProjectConfig, progress: Callable[[int, int, str], None] | None = None) -> Unused:
    """Unused texts and usage places of every resource of saved settings that has a scanner."""
    return scan_resources(root, _scan.resource_cfgs(config), progress)


def scan_resources(root: Path, cfgs: list[dict], progress: Callable[[int, int, str], None] | None = None) -> Unused:
    """Unused texts and usage places of every resource config in *cfgs* that has a scanner.

    Takes plain resource configs so a project with only English (which has no
    settings to load) is scanned the same way, with the same uncertain-text
    rules, as one with settings. Raises :class:`KeyScanError` when a file
    cannot be read: an answer from half the code would call used texts unused.

    *progress* is called as ``progress(done, total, resource name)`` before each resource and once at the
    end. Fix (health timeouts): this scan is the longest silent stretch of a check, so a hang in it
    showed nothing until the 10-minute limit; each call is one progress line the extension can show.
    """
    root = Path(root)
    # A missing root would find no code and call every text unused.
    if not root.is_dir():
        raise KeyScanError("project root is not a folder")
    out = Unused()
    cfgs = list(cfgs)
    # Source scans already done in this call: (scanner module, adapter name, options, result).
    done: list[tuple[object, str, _scanner.ScanOptions, object]] = []
    # (resource name, row) of every certain row, so the shared-file rule can take rows back.
    certain: list[tuple[str, dict]] = []
    # (resource name, key) -> the (file, line) pairs already listed in ``out.where``, for constant-time repeats.
    seen_places: dict[tuple[str, str], set[tuple[str, int]]] = {}
    for index, (cfg, siblings) in enumerate(zip(cfgs, _scan.sibling_keys_for(root, cfgs))):
        # Said before the resource's (possibly long) code scan starts, so a stall names where it is.
        if progress:
            progress(index, len(cfgs), str(cfg.get(_scan.CFG_NAME, "")))
        adapter_name = cfg.get(_scan.CFG_ADAPTER)
        module = _scan.SCANNERS.get(adapter_name)
        options = _scanner.options_from(cfg)
        # No scanner for the format, or the project turned it off: listed in the
        # audit's key scan as skipped, never reported as all unused.
        if module is None or not options.enabled:
            _scan.scan_resource(root, cfg, out.result)
            continue
        catalog = _scan.load_catalog(root, cfg)
        found = _source_scan(root, module, adapter_name, options, done)
        out.result.scanned_files += found.files
        before_unused = len(out.result.unused_in_source)
        before_possible = len(out.result.possibly_used)
        _scan.compare(catalog, found, options.dynamic_keys, out.result, siblings)
        name = cfg[_scan.CFG_NAME]
        for use in found.uses:
            # Same key resolution as compare: English-text lookups map to the symbolic key.
            key = catalog.by_english.get(use.key, use.key) if use.english else use.key
            places = out.where.setdefault((name, key), [])
            # Fix (health timeouts on a large project): ``place not in places`` compared the new place
            # with every place already listed for the key, so a text used in thousands of places cost
            # quadratic time per key. A set of (file, line) pairs answers "already listed" in constant
            # time; the list keeps first-seen order for the output.
            marks = seen_places.setdefault((name, key), set())
            mark = (use.file, use.line)
            if mark not in marks:
                marks.add(mark)
                places.append({"file": use.file, "line": use.line})
        owner = _english_files(root, cfg, catalog)
        fallback = catalog.source_paths[0] if catalog.source_paths else name
        # This resource's rows start here; earlier rows belong to other resources.
        first_new = len(out.unused)
        for item in out.result.unused_in_source[before_unused:]:
            # Certain: no reason to doubt, no place to look.
            out.unused.append({"key": item.key, "resource": owner.get(item.key, fallback), "dynamic": False,
                               "reason": "", "where": []})
            certain.append((item.resource, out.unused[-1]))
        # Uncertain (the key scan's possibly used): shown apart, with why and where to
        # look, never offered for removal. "dynamic" stays the removal flag readers check.
        for item in out.result.possibly_used[before_possible:]:
            where = [{"file": item.file, "line": item.line}] if item.file else []
            # "pattern" is what blocks the proof (the run-time key's known start, or the name found in code):
            # the screen groups uncertain texts by it instead of listing each text on its own.
            out.unused.append({"key": item.key, "resource": owner.get(item.key, fallback), "dynamic": True,
                               "reason": item.reason, "pattern": item.pattern, "where": where})
        _add_lines(root, cfg, out.unused[first_new:])
    if progress:
        progress(len(cfgs), len(cfgs), "")
    # The same shared-file rule ``keyscan scan``, the audit and removal use, then one row per text.
    _scan.apply_shared_rule(root, cfgs, out.result)
    still = {(u.resource, u.key) for u in out.result.unused_in_source}
    withdrawn = {id(row) for name, row in certain if (name, row["key"]) not in still}
    out.unused = _one_per_text([row for row in out.unused if id(row) not in withdrawn])
    for places in out.where.values():
        places.sort(key=lambda p: (p["file"], p["line"]))
        del places[WHERE_LIMIT:]
    out.unused.sort(key=lambda u: (u["resource"], u["key"]))
    out.result.missing_from_catalog.sort(key=lambda m: (m.resource, m.file, m.line, m.key))
    out.result.undetermined_calls.sort(key=lambda u: (u.resource, u.file, u.line))
    return out
