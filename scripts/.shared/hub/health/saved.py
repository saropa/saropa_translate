"""The old tool's bad saved translations of the project's texts (``bad_translations --check``).

Saved translations are the old pipeline's cache, not project files, so they
are never problem rows: the result carries only how many were looked at and
how many are bad. ``bad_translations --purge`` removes them; nothing here
writes that cache.

The judging is ``bad_translations``' own. The answer is kept with the sizes
and times of everything it depends on, so a repeat check reads nothing.
"""
from __future__ import annotations

from pathlib import Path

from . import catalogs, oldchecks, store

import target_paths  # noqa: E402 - on the path once ``oldchecks`` is imported

# Files of the cache folder and of the rules that decide the answer.
_CACHE_FILES = ("mt_strings.json", "mt_provenance.json")
_RULE_FILES = ("bad_translations.py", "bad_translations_blocklist.json", "invented_phrases.json")


def _stamp(root: Path, resources) -> list:
    """Everything the count depends on: the saved translations, the rules, the English files, the languages."""
    cache = Path(target_paths.CACHE_DIR)
    files = [cache / n for n in _CACHE_FILES] + [oldchecks.I18N / n for n in _RULE_FILES]
    english = [[s.path, store.file_signature(root / s.path)] for res in resources for s in res.sources]
    languages = sorted({f"{r.locale} {r.file_tag}" for res in resources for r in res.targets})
    return [str(cache), [store.file_signature(f) for f in files], english, languages]


def _wanted(root: Path, resources) -> dict[tuple[str, str], tuple[str, ...]]:
    """``(language, English) -> tag spellings`` for every text of the project (the cache's own keys)."""
    wanted: dict[tuple[str, str], tuple[str, ...]] = {}
    for res in resources:
        # Only the English files are needed: the cache is keyed by language and English.
        for source in res.sources:
            entries = res.adapter.read(root, source, source)
            for ref in res.targets:
                # The old tool wrote either spelling of the tag.
                tags = tuple(dict.fromkeys((ref.locale, ref.file_tag)))
                for entry in entries:
                    if entry.english.strip():
                        wanted[(ref.locale, entry.english)] = tags
    return wanted


def count(hub: Path, folder: Path, config) -> tuple[dict | None, str]:
    """``({checked, found} or None when the saved translations cannot be read, note for the log)``."""
    # No cache file: nothing was ever saved, so the heavy modules are not loaded at all.
    if not (Path(target_paths.CACHE_DIR) / _CACHE_FILES[0]).is_file():
        return {"checked": 0, "found": 0}, ""
    try:
        resources = catalogs.discover(folder, config)
        stamp = _stamp(folder, resources)
        # Nothing it depends on changed: the stored count still holds.
        kept = store.load_saved(hub, folder, stamp)
        if kept is not None:
            return kept, ""
        import bad_translations  # noqa: PLC0415 - pulls in the heavy cache module; only when needed

        judged = bad_translations.judge_saved(_wanted(folder, resources), project=config.name)
        result = {"checked": judged.checked, "found": len(judged.doomed)}
    except Exception as exc:  # noqa: BLE001 - an optional part: a damaged cache never fails the check
        return None, f"saved translations: {type(exc).__name__}: {exc}"
    try:
        store.save_saved(hub, folder, stamp, result)
    except OSError as exc:
        # The count is right; only the next check works it out again.
        return result, f"cache: {exc}"
    return result, ""
