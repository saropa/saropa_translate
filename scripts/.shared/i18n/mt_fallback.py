"""Optional machine translation fallback for locale generation.

Used when an English string has no curated dictionary entry. Results are cached
under ``.cache/mt_strings.json`` so repeat runs are offline.

Primary engine: Qwen 3 via local Ollama (``qwen_engine.py``). Google Translate
(``deep-translator``) is the per-string fallback when Qwen returns None.

Enable: ``pip install deep-translator`` and ``SAROPA_I18N_MACHINE_TRANSLATE=1``.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

# Match `{token}` segments so machine translation cannot rename interpolation keys.
_PLACEHOLDER_FULL = re.compile(r"\{[A-Za-z0-9_]+\}")
# saropa_translate: target and cache locations come from target_paths.py.
# The saropa_lints original derived them from this file's location, which
# pointed at the lints extension folder; see docs/PROVENANCE.md.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import target_paths  # noqa: E402
# target_paths puts scripts/.shared on sys.path, so the hub's one brand list imports here.
from hub.spans import brand_list  # noqa: E402

# Cache folder: SAROPA_TRANSLATE_CACHE_DIR or .cache beside this package.
_CACHE_DIR = target_paths.CACHE_DIR
_CACHE_PATH = _CACHE_DIR / "mt_strings.json"

# ASCII sentinel wrappers for shielded tokens (placeholders + brand terms).
# History: the shield first used Unicode noncharacters (U+FDD0/U+FDD1), then PUA
# code points (U+E000/U+E001). Google Translate mangles BOTH in non-Latin
# scripts -- it strips the wrappers and leaves residue ("0", "q0q") that shipped
# as visible garbage (e.g. Arabic "...q0q {target}"). A plain ASCII token
# round-trips cleanly in every script we ship (measured 48/48 vs 35/48 for PUA
# across ar/he/hi/ja/ru/th/tl/zh). "ZZ" is absent from the catalog, so there is
# no collision risk; the strict integrity check in _fetch_translation rejects
# any result where the exact sentinel failed to survive anyway.
_SHIELD_OPEN = "ZZ"
_SHIELD_CLOSE = "ZZ"

# Brand / proper-noun terms MT must NEVER translate or transliterate (each has one spelling worldwide, like
# "Google" or "Apple"), shielded exactly like placeholders so the engine cannot touch it. MT had translated the
# non-Saropa half of product names ("Saropa Lints" -> "Saropa Fusseln/Pelusas/..."), tool names ("VS Code" ->
# "VS Kodu") and code identifiers ("violations.json" -> Arabic, "dart analyze" -> "the projectile").
# The terms themselves live once, in hub/spans/brand_list.py (the one brand list); this is its ``shield`` scope plus
# the tool-wide do_not_translate setting. ORDER MATTERS (longest / most specific first, so a shorter term cannot
# shield inside a longer one); brand_list keeps that order, also for terms the developer adds.
# Resolved once per process: a run must not change its shield mid-way.
_DO_NOT_TRANSLATE = brand_list.effective(brand_list.SCOPE_SHIELD)
# Detects leftover sentinel residue from this or any past shield scheme so cached
# values poisoned by the old noncharacter/PUA shields get re-fetched: ASCII core
# "ZZ<n>ZZ", PUA "q<n>q", and the raw marker code points.
# Bare "ZZ" is also residue: engines drop the digits/closing half, leaving "ZZ",
# which the old "ZZ\d+ZZ" pattern missed so the value was cached. Mirrors
# bad_translations._LEAK_RE so write-time rejection and post-hoc detection agree.
# Also catches "_PH0_" / Cyrillic "ПХ0" leaks from engines rewriting a sentinel.
_SHIELD_RESIDUE_RE = re.compile(r"ZZ|q\d+q|[﷐﷑]|_PH\d+_|ПХ\d")

# LLM control tokens that must never appear in a cached translation. Rejects the
# value so it heals on the next run. Covers Qwen, Llama, ChatML, and Mistral
# chat-template tokens.
_LLM_CONTROL_TOKENS = [
    "/no_think", "/think",
    "<|endoftext|>", "<|im_start|>", "<|im_end|>",
    "<|im_sep|>", "<|endofprompt|>",
    "<|assistant|>", "<|user|>", "<|system|>",
    "[INST]", "[/INST]", "<<SYS>>", "<</SYS>>",
]
_LLM_CONTROL_RE = re.compile(
    "|".join(re.escape(t) for t in _LLM_CONTROL_TOKENS),
)

# Google Translate target codes (deep-translator / Google).
LOCALE_TO_GOOGLE: dict[str, str] = {
    "ar": "ar",
    "bn": "bn",
    "de": "de",
    "es": "es",
    "fa": "fa",
    "fil": "tl",
    "fr": "fr",
    # ISO 639-1 ``he``; Google / deep-translator expect legacy ``iw``.
    "he": "iw",
    "hi": "hi",
    "id": "id",
    "it": "it",
    "ja": "ja",
    "ko": "ko",
    "nl": "nl",
    "pl": "pl",
    "pt": "pt",
    "ru": "ru",
    "sw": "sw",
    "th": "th",
    "tr": "tr",
    "uk": "uk",
    "ur": "ur",
    "vi": "vi",
    "zh": "zh-CN",
}

def _mt_env_enabled() -> bool:
    # Opt-in: avoids surprise network use from ``generate_locales.py`` in CI.
    return os.environ.get("SAROPA_I18N_MACHINE_TRANSLATE", "0").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


class CacheLoadError(RuntimeError):
    """A cache or provenance file exists but could not be read as a JSON object.

    Raised instead of returning an empty dict (WS14 task 1, hazard H2): an empty
    load followed by the run's next save used to replace the file on disk,
    destroying cached translations or the provenance that protects manual values.
    Unreadable state stops the run (hub invariant 3); the file is left untouched.
    """


# Paths whose last load failed. The matching save refuses to write while a path
# is listed, so even a caller that catches CacheLoadError and carries on cannot
# overwrite the unread file with its empty in-memory state.
_unreadable_paths: set[Path] = set()


def _read_json_object(path: Path) -> dict | None:
    """Return the JSON object stored at *path*, or None when the file is absent.

    Absent is the only case that means "start empty" (a first run). A file that
    exists but fails to read, decode or parse, or that holds JSON that is not an
    object, raises CacheLoadError and marks the path unreadable for the save
    guard. UnicodeDecodeError is caught here too: it is a ValueError, not an
    OSError, and a truncated multi-byte sequence is the same damage as bad JSON.

    A file another program holds is retried like the save. Fix: a read failure
    used to advise restoring from .bak or moving the file aside, which would
    throw away a sound cache that was only held or permission-blocked. That
    advice is now given for damaged content only.
    """
    if not path.exists():
        # Nothing on disk yet: the empty state cannot overwrite anything.
        _unreadable_paths.discard(path)
        return None
    try:
        text = _held_file_helpers().retry_while_held(
            lambda: path.read_text(encoding="utf-8"), str(path), "read", _SLEEP)
        raw = json.loads(text)
    except OSError as exc:
        # The content was never seen, so it is not known to be damaged. After
        # the retries *exc* names the file and says to close it.
        _unreadable_paths.add(path)
        raise CacheLoadError(
            f"{path.name} exists but could not be read; refusing to start empty "
            f"and overwrite it. The file was not changed. {exc}"
        ) from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        # Read fine but damaged: only here is going back to the backup right.
        _unreadable_paths.add(path)
        raise CacheLoadError(
            f"{path.name} is damaged ({type(exc).__name__}); refusing to start "
            f"empty and overwrite it. Restore it from {path.name}.bak or move it "
            "aside, then re-run."
        ) from exc
    if not isinstance(raw, dict):
        # Valid JSON of the wrong shape is damage as well, never "no entries".
        _unreadable_paths.add(path)
        raise CacheLoadError(
            f"{path.name} holds JSON {type(raw).__name__}, not an object; "
            "refusing to start empty and overwrite it."
        )
    _unreadable_paths.discard(path)
    return raw


def load_mt_cache() -> dict[str, str]:
    """Load the value cache. Empty only when the file is absent.

    Raises CacheLoadError when the file exists but is unreadable (hazard H2).
    """
    raw = _read_json_object(_CACHE_PATH)
    return {} if raw is None else raw


# Seams for tests: the replace call and the wait between retries.
_REPLACE: Callable[[str, str], None] = os.replace
_SLEEP: Callable[[float], None] = time.sleep


def _held_file_helpers():
    """The hub write path's atomic module, which owns the held-file retry and message.

    Imported on first use: hub.write pulls in the hub write stack, which the
    i18n package must not load at import time (and a top-level import could
    cycle).
    """
    shared = str(Path(__file__).resolve().parent.parent)
    # The hub package sits beside i18n/, which may be the only folder on the path.
    if shared not in sys.path:
        sys.path.insert(0, shared)
    from hub.write import atomic  # noqa: PLC0415
    return atomic


def _replace_held(tmp: str, target: str) -> None:
    """``os.replace`` that retries while another program holds *target* open, then names it.

    Fix: on Windows an editor, antivirus or a second tool holding the cache
    file without share-delete made the save fail at once with a raw
    ``PermissionError: [WinError 5]`` naming only the temp file. After the
    retries it raises AtomicWriteError (an OSError) that names the held file.
    The cache and its backup are unchanged either way.
    """
    _held_file_helpers().replace_with_retry(tmp, target, _REPLACE, _SLEEP)


def _copy_held(source: Path, dest: str) -> None:
    """Copy *source* over *dest*, retrying while another program blocks reading *source*.

    Fix: a program holding the cache with no read sharing (or a byte-range
    lock) made the backup step fail with a raw PermissionError before any
    replace was tried. Each try reopens both files, so a partial copy from a
    failed try is overwritten, not appended to.
    """
    def copy() -> None:
        # Source first: when it is the held one, the temp file is not touched.
        with open(source, "rb") as src, open(dest, "wb") as out:
            shutil.copyfileobj(src, out)

    _held_file_helpers().retry_while_held(copy, str(source), "read", _SLEEP)


def _backup_before_write(target: Path) -> None:
    """Copy *target* to ``<name>.bak`` atomically; do nothing when it is absent.

    The copy goes to a temp file in the same folder and is then moved over the
    old backup with ``os.replace``, so a crash mid-copy leaves the previous
    backup intact rather than a half-written one. A copy failure raises: saving
    without the backup would break invariant 4. On Windows, ``os.replace`` over
    a backup another process holds open is LOCAL-VERIFY (WS14 task 4).
    """
    if not target.is_file():
        # First save: there is nothing to back up yet.
        return
    backup = target.with_name(target.name + ".bak")
    fd, tmp = tempfile.mkstemp(dir=str(target.parent), suffix=".bak.tmp", prefix=target.stem)
    try:
        # Only the name is needed; the copy reopens the temp file on every try.
        os.close(fd)
        # A cache that cannot be read yet gets the same retry and plain message.
        _copy_held(target, tmp)
        # A held backup file gets the same retry and plain message as the cache.
        _replace_held(tmp, str(backup))
    except BaseException:
        # Remove the partial temp copy; the existing backup is untouched.
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _stream_dict_to_json(target: Path, data: dict[str, str]) -> None:
    """Atomically write a str→str dict as JSON, streaming one entry at a time.

    Avoids the MemoryError that ``json.dumps(entire_dict)`` hits on large
    caches (100k+ entries with full Unicode translations). Each
    ``json.dumps`` call serialises a single short string, so peak memory
    stays O(1) regardless of dict size.

    Uses write-to-temp + ``os.replace`` so a crash mid-write never
    corrupts the existing cache file — the old file stays intact until
    the new one is fully flushed and closed.
    """
    if target in _unreadable_paths:
        # The last load of this file failed, so memory does not hold its
        # content; writing now would replace real data with a partial dict.
        raise CacheLoadError(
            f"{target.name} was not loaded (last load failed); refusing to save over it."
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    # Invariant 4 (backup before write): keep the current file as <name>.bak
    # before replacing it, so a bad save can be undone by copying it back.
    _backup_before_write(target)
    # Write to a temp file in the same directory so os.replace is atomic
    # (same-filesystem rename).
    fd, tmp = tempfile.mkstemp(
        dir=str(target.parent), suffix=".tmp", prefix=target.stem,
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write("{")
            first = True
            for key, value in data.items():
                # Comma-separate entries (skip comma before the first one).
                if not first:
                    fh.write(",")
                first = False
                fh.write("\n")
                # Serialise key and value independently — each is a short
                # string, so json.dumps never allocates a problematic amount.
                fh.write(json.dumps(key, ensure_ascii=False))
                fh.write(": ")
                fh.write(json.dumps(value, ensure_ascii=False))
            fh.write("\n}\n")
        # Atomic replace — old file is untouched until this succeeds; retried
        # while another program holds the cache open (Windows).
        _replace_held(tmp, str(target))
    except BaseException:
        # Clean up the temp file on any failure (including KeyboardInterrupt).
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def save_mt_cache(cache: dict[str, str]) -> None:
    """Persist the translation cache to disk (atomic, streaming)."""
    _stream_dict_to_json(_CACHE_PATH, cache)


# ---------------------------------------------------------------------------
# Persistent per-key engine provenance (sidecar to the value cache).
#
# Records the actual producing engine per cache key so a run can upgrade
# low-quality entries and protect manual overrides from re-translation.
# Engines: 'qwen*', 'google', 'english', 'manual', legacy 'nllb'.
# ---------------------------------------------------------------------------
_PROVENANCE_PATH = _CACHE_DIR / "mt_provenance.json"
_provenance: dict[str, str] = {}

# Provenance values that rank BELOW Qwen and are therefore re-translation
# candidates in 'upgrade' mode. 'qwen*' and 'manual' are never re-translated.
# Includes legacy 'nllb' entries from before the engine swap.
_LOW_QUALITY_PROVENANCE = frozenset({"google", "english", "legacy", "nllb", ""})

# Flush the value cache + provenance to disk every N translated strings so a long
# single-locale run survives a hard kill (or the cooperative stop) without losing
# more than this many strings of work.
_CHECKPOINT_EVERY = 25


def load_provenance() -> None:
    """Load the provenance sidecar into the module dict. Call once per run.

    Empty only when the file is absent. Raises CacheLoadError when it exists but
    is unreadable (hazard H2); provenance is what protects manual values, so a
    silent empty load followed by a save would erase that protection.
    """
    # Clear first so a failed load never leaves the previous run's records in
    # memory looking current; the save guard blocks writing this empty state.
    _provenance.clear()
    raw = _read_json_object(_PROVENANCE_PATH)
    if raw is not None:
        _provenance.update({str(k): str(v) for k, v in raw.items()})


def save_provenance() -> None:
    """Persist the engine-provenance sidecar to disk (atomic, streaming)."""
    _stream_dict_to_json(_PROVENANCE_PATH, _provenance)


def provenance_of(locale: str, text: str) -> str | None:
    """Engine that produced the cached translation for (locale, text), or None."""
    primary = _primary_engine(locale) or "google"
    return _provenance.get(_cache_key(locale, text, primary))


# ---------------------------------------------------------------------------
# Cooperative cancellation. The entry point installs a SIGINT handler that calls
# request_stop(); the prefetch loop checks stop_requested() between strings.
# ---------------------------------------------------------------------------
_stop_requested = False


def request_stop() -> None:
    global _stop_requested  # noqa: PLW0603
    _stop_requested = True


def clear_stop() -> None:
    global _stop_requested  # noqa: PLW0603
    _stop_requested = False


def stop_requested() -> bool:
    return _stop_requested


# ---------------------------------------------------------------------------
# Mode pruning + key management. Translation 'modes' are expressed as a pre-run
# cache prune followed by the normal gap-fill: removing an entry turns it back
# into a gap the next prefetch re-translates. This reuses ALL the gap-fill logic
# instead of threading a mode flag through every fetch.
# ---------------------------------------------------------------------------

# Every keyspace a cached value can sit in, in the order ``cache_lookup_any``
# probes them. Upgrade pruning and its audit walk the same tuple, so a value
# the gap-fill would promote is always one the prune can see.
_ALL_KEYSPACES: tuple[str, ...] = ("qwen", "nllb", "google")


def _low_quality_keys(cache: dict[str, str], locale: str, text: str) -> list[str] | None:
    """Cache keys of *text* in *locale* that upgrade mode must drop, or None to keep the string.

    None when the Qwen keyspace already holds a value whose provenance is not
    low quality (a real Qwen value or a manual override): that value is what
    the run serves, so nothing is re-translated. Otherwise every keyspace
    entry whose provenance ranks below Qwen is listed. A legacy entry with a
    ``manual`` (or Qwen) provenance in another keyspace is never listed, so a
    manual value set while Google was primary stays protected.
    """
    qwen_key = _cache_key(locale, text, "qwen")
    # A good Qwen-keyspace value is served first; leave the string alone.
    if qwen_key in cache and _provenance.get(qwen_key, "") not in _LOW_QUALITY_PROVENANCE:
        return None
    return [key for key in (_cache_key(locale, text, engine) for engine in _ALL_KEYSPACES)
            if key in cache and _provenance.get(key, "") in _LOW_QUALITY_PROVENANCE]


def prune_low_quality(
    cache: dict[str, str], locale: str, texts: list[str], dict_table: dict[str, str],
) -> int:
    """'upgrade' mode: drop cached entries for *locale* whose provenance ranks
    below Qwen, so the next run re-translates them via Qwen. No-op unless Qwen is
    the locale's primary engine. Returns the number of strings removed.

    Fix (hub bug: upgrade mode reused NLLB and Google values): only the
    ``qwen:`` key was dropped. The gap-fill (``_translate_one``) and the
    pending count (``_iter_pending_texts``) then found the same value again
    under its ``nllb:`` or bare Google key through ``cache_lookup_any`` and
    promoted it back as a cache hit, so an upgrade run re-translated nothing.
    Every keyspace's low-quality entry of the string is dropped now, so the
    string is a real gap and Qwen translates it.
    """
    if _primary_engine(locale) != "qwen":
        return 0
    removed = 0
    for text in texts:
        if not text or text in dict_table:
            continue
        keys = _low_quality_keys(cache, locale, text)
        # None: a good value is served already; []: nothing low quality is cached.
        if not keys:
            continue
        for key in keys:
            cache.pop(key, None)
            _provenance.pop(key, None)
        removed += 1
    return removed


def low_quality_entries(
    cache: dict[str, str], locale: str, texts: list[str], dict_table: dict[str, str],
    *, audit_only: bool = False,
) -> list[str]:
    """Audit counterpart to prune_low_quality: return source strings whose cached
    translation ranks below Qwen.

    When *audit_only* is True the check skips the engine-availability probe
    (which self-provisions Ollama) and scans all engine keyspaces instead.
    This keeps ``--mode audit`` a pure read-only operation with zero
    subprocess calls.
    """
    if not audit_only:
        # Live mode: only report low-quality when Qwen is the active engine.
        if _primary_engine(locale) != "qwen":
            return []
    found: list[str] = []
    for text in texts:
        if not text or text in dict_table:
            continue
        # Same rule as prune_low_quality in both modes (fix: live mode looked
        # at the qwen: key only, so it missed NLLB and Google values that had
        # not been promoted yet, and the list disagreed with the prune).
        if _low_quality_keys(cache, locale, text):
            found.append(text)
    return found


def prune_all(
    cache: dict[str, str], locale: str, texts: list[str], dict_table: dict[str, str],
) -> int:
    """'all' mode: drop every cached entry for *locale* EXCEPT manual overrides
    (the operator set those deliberately), forcing a full re-translate. Returns
    the number removed.
    """
    primary = _primary_engine(locale) or "google"
    removed = 0
    for text in texts:
        if not text or text in dict_table:
            continue
        key = _cache_key(locale, text, primary)
        if key in cache and _provenance.get(key, "") != "manual":
            cache.pop(key, None)
            _provenance.pop(key, None)
            removed += 1
    return removed


def cache_set(cache: dict[str, str], locale: str, english: str, value: str) -> str:
    """Manually override the translation for (locale, english). Marks provenance
    'manual' so upgrade/force runs never overwrite it. Returns the cache key."""
    primary = _primary_engine(locale) or "google"
    key = _cache_key(locale, english, primary)
    cache[key] = value
    _provenance[key] = "manual"
    return key


def cache_unset(cache: dict[str, str], locale: str, english: str) -> bool:
    """Remove the cached translation + provenance for (locale, english) so it is
    re-translated next run. Returns True if an entry existed."""
    primary = _primary_engine(locale) or "google"
    key = _cache_key(locale, english, primary)
    existed = key in cache or key in _provenance
    cache.pop(key, None)
    _provenance.pop(key, None)
    return existed


def cache_lookup(cache: dict[str, str], locale: str, english: str) -> tuple[str | None, str | None]:
    """Return (value, provenance) for (locale, english), or (None, None)."""
    primary = _primary_engine(locale) or "google"
    key = _cache_key(locale, english, primary)
    return cache.get(key), _provenance.get(key)


def cache_lookup_any(
    cache: dict[str, str], locale: str, english: str
) -> tuple[str | None, str | None]:
    """Engine-agnostic lookup: return a cached value from ANY engine's keyspace.

    Probes Qwen, legacy NLLB, and Google keyspaces so coverage counts are
    independent of which engine happens to be available right now.
    """
    for engine in ("qwen", "nllb", "google"):
        key = _cache_key(locale, english, engine)
        value = cache.get(key)
        if value is not None:
            return value, _provenance.get(key)
    return None, None


def _cache_key(locale: str, text: str, engine: str = "google") -> str:
    h = hashlib.sha256(f"v2|{locale}\n{text}".encode("utf-8")).hexdigest()
    # Google/legacy entries keep the bare ``locale:hash`` form; other engines
    # (qwen, nllb) namespace by name so translations coexist.
    return f"{locale}:{h}" if engine == "google" else f"{engine}:{locale}:{h}"


# Word-boundary patterns for brand terms (no letter on either side) so "Saropa"
# is shielded but a hypothetical "Saropas" would not be half-shielded.
_BRAND_PATTERNS: dict[str, re.Pattern[str]] = {
    term: re.compile(rf"(?<![A-Za-z]){re.escape(term)}(?![A-Za-z])")
    for term in _DO_NOT_TRANSLATE
}
# The terms every shield function walks. The shipped (plus tool-wide) list until a project run selects its own
# layers with :func:`use_project_brands`; resolved at selection, never mid-run, so sentinel numbers stay stable.
_active_terms: tuple[str, ...] = _DO_NOT_TRANSLATE


def use_project_brands(project: str | None) -> tuple[str, ...]:
    """Make the shield use *project*'s brand layers (accepted terms, switched-off defaults); None resets.

    Fix: the shield was frozen at import to the tool-wide list, so terms a developer accepted for a project were
    never shielded before a model call and switched-off defaults still were. Returns the terms now in force.
    """
    global _active_terms
    terms = _DO_NOT_TRANSLATE if project is None else brand_list.effective(brand_list.SCOPE_SHIELD, project=project)
    # Patterns are built once per term; a project's added terms were not in the import-time table.
    for term in terms:
        if term not in _BRAND_PATTERNS:
            _BRAND_PATTERNS[term] = re.compile(rf"(?<![A-Za-z]){re.escape(term)}(?![A-Za-z])")
    _active_terms = terms
    return terms


def _sentinel(index: int) -> str:
    """The shield token for slot *index* (e.g. ``ZZ0ZZ``)."""
    return f"{_SHIELD_OPEN}{index}{_SHIELD_CLOSE}"


def shield_placeholders(text: str) -> tuple[str, list[str]]:
    """Shield ``{tokens}`` AND do-not-translate brand terms with ASCII sentinels.

    Returns ``(masked, originals)`` where ``originals[i]`` is the substring that
    sentinel ``i`` stands for. Placeholders are shielded first, then brand terms,
    so MT can neither rename an interpolation key nor transliterate the brand.
    """
    originals: list[str] = []

    def repl(m: re.Match[str]) -> str:
        originals.append(m.group(0))
        return _sentinel(len(originals) - 1)

    masked = _PLACEHOLDER_FULL.sub(repl, text)
    for term in _active_terms:
        masked = _BRAND_PATTERNS[term].sub(repl, masked)
    return masked, originals


def _shield_brand_only(text: str) -> tuple[str, list[str]]:
    """Shield only brand terms, leaving ``{braces}`` raw.

    Used by the raw-brace fallback in ``_fetch_translation``: Google preserves
    literal ``{tokens}`` better than sentinels for some placeholder-leading
    strings, but the brand must STILL be protected on that path.
    """
    originals: list[str] = []

    def repl(m: re.Match[str]) -> str:
        originals.append(m.group(0))
        return _sentinel(len(originals) - 1)

    masked = text
    for term in _active_terms:
        masked = _BRAND_PATTERNS[term].sub(repl, masked)
    return masked, originals


def unshield_placeholders(translated: str, originals: list[str]) -> str:
    """Restore shielded tokens from their sentinels."""
    out = translated
    for i, orig in enumerate(originals):
        out = out.replace(_sentinel(i), orig)
    return out


def _sentinels_intact(translated: str, count: int) -> bool:
    """True when every sentinel ``0..count-1`` survived MT exactly once.

    Stricter than checking the placeholder names: MT sometimes strips a sentinel
    wrapper and leaves residue while a later restore re-appends the real token,
    which passed the loose check and shipped garbage (Arabic "...q0q {target}").
    Requiring the exact sentinel to round-trip rejects those outright.
    """
    return all(translated.count(_sentinel(i)) == 1 for i in range(count))


def _placeholders_preserved(source: str, candidate: str) -> bool:
    """True when *candidate* carries exactly the same ``{tokens}`` as *source*.

    Set comparison, not ordered: languages legitimately reorder placeholders.
    A mismatch means MT dropped, renamed, or leaked a token and the candidate
    must not be trusted.
    """
    return set(_PLACEHOLDER_FULL.findall(source)) == set(_PLACEHOLDER_FULL.findall(candidate))


def _cache_value_is_clean(source: str, cached: str) -> bool:
    """True when a cached translation is safe to serve without re-fetching.

    Rejects four poison classes so they heal on the next run with the current
    engine: placeholder loss/rename, leaked shield residue from any past scheme
    (``q0q`` / ``ZZ0ZZ`` / PUA chars), brand corruption (a do-not-translate
    term in *source* missing from *cached* because MT transliterated it), and
    LLM control tokens leaked into the translation output.
    """
    if not _placeholders_preserved(source, cached):
        return False
    if _SHIELD_RESIDUE_RE.search(cached):
        return False
    if _LLM_CONTROL_RE.search(cached):
        return False
    for term in _active_terms:
        if _BRAND_PATTERNS[term].search(source) and term not in cached:
            return False
    return True


def _translate_masked_with_timeout(
    gt: object,
    masked: str,
    *,
    timeout_sec: float = 28.0,
) -> str | None:
    """Run ``gt.translate(masked)`` in a worker thread so hung HTTP cannot stall forever."""
    out: list[str | None] = [None]
    err: list[BaseException | None] = [None]

    def worker() -> None:
        try:
            translated = gt.translate(masked)  # type: ignore[union-attr]
            out[0] = translated if isinstance(translated, str) else None
        except BaseException as exc:  # noqa: BLE001 — propagate any translator failure
            err[0] = exc

    th = threading.Thread(target=worker, daemon=True)
    th.start()
    th.join(timeout=timeout_sec)
    if th.is_alive():
        return None
    if err[0] is not None:
        raise err[0]
    return out[0]


_SKIP_EXACT: frozenset[str] = frozenset({
    "Daemon",
    "PID",
    "RSS",
})


def should_skip_machine_translate(text: str) -> bool:
    s = text.strip()
    if not s:
        return True
    if s in _SKIP_EXACT:
        return True
    # Letter-grade badges (vibrancy summary); MT would turn "A" into words.
    if len(s) == 1 and s.isalpha() and s.isupper():
        return True
    # Punctuation / ellipsis-only fragments.
    if re.fullmatch(r"[\s\u00b7\u2014\u2026\u25b6\u21aa]+", s):
        return True
    # Pure placeholder lines (rare) — keep English shape.
    if re.fullmatch(r"(\{[A-Za-z0-9_]+\})+", s):
        return True
    # Emoji/symbol + placeholder only ("⚠ {size}", "🔴 {size}").
    # Require at least one non-ASCII char so ASCII-only prefixes like "* {x}"
    # are not silently skipped.
    if re.fullmatch(r"[^\w{}]+\s*(\{[A-Za-z0-9_]+\}\s*)+", s) and re.search(r"[^\x00-\x7f]", s):
        return True
    # Pure brand: the whole string is a do-not-translate term plus spacing /
    # separators. MT can only echo or transliterate it, so keep English
    # ("Saropa", "Saropa "). Counting these as missing forever is noise — the
    # brand has one spelling worldwide.
    brandless = s
    for term in _active_terms:
        brandless = _BRAND_PATTERNS[term].sub("", brandless)
    if brandless != s and re.fullmatch(r"[\s·—…▶↪]*", brandless):
        return True
    # Brand + placeholders + separators only ("Saropa Lints: {message}",
    # "Saropa Lints {label}: {from} → {to}"): once the shielded brand AND the
    # {tokens} are stripped, only punctuation/whitespace remains, so MT can only
    # echo the source — yet the unchanged echo is counted as Missing forever. The
    # pure-brand case above misses this because a placeholder survives brand
    # stripping; the single-letter-label case below misses it because the brand
    # leaves more than one letter once tokens are removed. Gate on "no alphanumeric
    # remains" (any script) so a real word next to the brand still translates.
    if brandless != s:
        non_brand_residue = _PLACEHOLDER_FULL.sub("", brandless)
        if not any(ch.isalnum() for ch in non_brand_residue):
            return True
    # Placeholders + punctuation/whitespace only ("{category} ({count})",
    # "{symbol} ({count})"): once {tokens} are stripped, no translatable word
    # remains — MT can only echo or corrupt the template. Copy verbatim.
    residue = re.sub(r"[\s\W_]+", "", _PLACEHOLDER_FULL.sub("", s), flags=re.UNICODE)
    if _PLACEHOLDER_FULL.search(s) and not any(ch.isalnum() for ch in residue):
        return True
    # Single-letter label wrapping placeholders: once the {tokens} are removed
    # nothing translatable remains, and MT only renames the token ("L{line}" ->
    # "L{Linie}"). Keep the English label. Residue must be exactly one ASCII
    # letter so real phrases ("of {total}") are unaffected.
    if _PLACEHOLDER_FULL.search(s) and len(residue) == 1 and residue.isascii() and residue.isalpha():
        return True
    return False


def _translate_with_retry(gt: object, payload: str) -> str | None:
    """`_translate_masked_with_timeout` wrapped in TooManyRequests backoff.

    Returns the raw translated string, or None on hard failure / repeated
    rate-limiting. Re-raises ``KeyboardInterrupt`` so callers can save the
    partial cache and exit cleanly.
    """
    try:
        from deep_translator.exceptions import TooManyRequests  # type: ignore[import-untyped]
    except ImportError:  # deep-translator absent — nothing specific to back off on
        TooManyRequests = ()  # type: ignore[assignment]
    for attempt in range(4):
        try:
            raw = _translate_masked_with_timeout(gt, payload)
            if raw is not None:
                return raw
        except TooManyRequests:  # type: ignore[misc]
            time.sleep(6.0 + float(attempt) * 3.0)
        except KeyboardInterrupt:
            raise
        except Exception as exc:  # noqa: BLE001 — any other engine failure is non-retryable here
            # Logged with context (was silent): the caller sees None (text untranslated), the record says why.
            from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

            crash.note("mt_fallback machine-translation attempt", exc)
            return None
    return None


def _accept(text: str, candidate: str) -> bool:
    """True when *candidate* is a usable translation: placeholders intact, no
    leaked sentinel residue, and actually different from the English source."""
    return (
        candidate is not None
        and candidate.strip() != ""
        and candidate != text
        and _placeholders_preserved(text, candidate)
        and not _has_residue(text, candidate)
    )


def _has_residue(text: str, candidate: str) -> bool:
    """True when *candidate* carries shield residue the English *text* does not.
    A source that legitimately contains e.g. "ZZ" must not be rejected forever,
    which would re-fetch it on every run."""
    return any(m.group(0) not in text for m in _SHIELD_RESIDUE_RE.finditer(candidate))


def _fetch_translation(translate_fn, text: str) -> str | None:
    """Translate *text* preserving every ``{token}`` and brand term, or give up.

    Engine-agnostic: *translate_fn* takes a (possibly shielded) string and
    returns the engine's raw output or ``None``. Google and Qwen both plug in
    here so the shield / validate / echo handling stays identical across engines.

    Two stages, because engines handle shielded tokens inconsistently:
      1. Shield placeholders + brand with ASCII sentinels, translate, and accept
         only if every sentinel round-tripped EXACTLY (``_sentinels_intact``) and
         the unshielded result has no residue and changed the text.
      2. Otherwise retry with RAW ``{braces}`` (which Google preserves better for
         placeholder-leading strings) while STILL shielding the brand, so the
         brand can never be transliterated on this path either.

    Returns a clean translation, or — when MT only ever echoes the source — the
    identical-but-clean source so the coverage gate flags it for curation rather
    than shipping garbage. ``None`` when the engine returned nothing usable.
    """
    masked, holders = shield_placeholders(text)
    n = len(holders)
    shielded = translate_fn(masked)
    echoed_clean: str | None = None
    if shielded is not None and shielded.strip() and _sentinels_intact(shielded, n):
        restored = unshield_placeholders(shielded, holders)
        if _accept(text, restored):
            return restored
        # MT echoed the source unchanged (or only the brand differs); remember it
        # as a clean last resort but try the raw-brace path first.
        if restored == text and not _SHIELD_RESIDUE_RE.search(restored):
            echoed_clean = restored

    # Raw-brace fallback (brand still shielded).
    brand_masked, brand_holders = _shield_brand_only(text)
    if _PLACEHOLDER_FULL.search(text) or brand_holders:
        raw = translate_fn(brand_masked)
        if raw is not None and raw.strip() and _sentinels_intact(raw, len(brand_holders)):
            cand = unshield_placeholders(raw, brand_holders)
            if _accept(text, cand):
                return cand

    return echoed_clean


def _qwen_active_for(locale: str) -> bool:
    """True when the local Qwen/Ollama engine is available for this locale."""
    if os.environ.get("SAROPA_SKIP_QWEN", "").strip() == "1":
        return False
    try:
        import qwen_engine  # local sibling module (extension/scripts/i18n)
    except ImportError:
        return False
    if qwen_engine.qwen_lang_code(locale) is None:
        return False
    return qwen_engine.qwen_model_available()


def _primary_engine(locale: str) -> str | None:
    """Primary MT engine for *locale*: ``"qwen"`` when Ollama is available,
    else ``"google"``, else ``None`` (no engine can handle the locale)."""
    if locale == "en":
        return None
    if _qwen_active_for(locale):
        return "qwen"
    if LOCALE_TO_GOOGLE.get(locale):
        return "google"
    return None


def active_engine_name(locale: str) -> str | None:
    """Public name of the primary engine for *locale* (``"qwen"`` / ``"google"`` /
    ``None``), for callers that want to log which engine a run will use."""
    return _primary_engine(locale)


def describe_engine_availability() -> str:
    """One-line human summary of which MT engine the run will use."""
    if os.environ.get("SAROPA_SKIP_QWEN", "").strip() == "1":
        return "Qwen disabled (SAROPA_SKIP_QWEN=1) — using Google Translate."
    try:
        import qwen_engine
    except ImportError:
        return "Qwen engine module not found — using Google Translate."
    if qwen_engine.qwen_model_available():
        tag = qwen_engine._model_tag()
        return f"Qwen ({tag}) available — primary engine (Google fallback per string)."
    return (
        "Qwen/Ollama not available — using Google Translate. For higher quality "
        "install Ollama from https://ollama.com/download (model pull is automatic)."
    )


def _google_fetch(locale: str, text: str) -> str | None:
    """Translate via Google (deep-translator), preserving placeholders + brand.

    Returns a clean translation, an echoed-clean source, or ``None``. Sleeps the
    free-tier pacing gap only after an accepted result so we never throttle on a
    failed call.
    """
    google_lang = LOCALE_TO_GOOGLE.get(locale)
    if not google_lang:
        return None
    try:
        from deep_translator import GoogleTranslator  # type: ignore[import-untyped]
    except ImportError:
        return None
    gt = GoogleTranslator(source="en", target=google_lang)
    out = _fetch_translation(lambda m: _translate_with_retry(gt, m), text)
    if isinstance(out, str) and out.strip():
        time.sleep(_MT_REQUEST_GAP_SEC)
    return out


def _qwen_fetch(locale: str, text: str) -> str | None:
    """Translate via the local Qwen/Ollama model, preserving placeholders + brand.

    Uses the same ``_fetch_translation`` shield/validate path as Google so
    placeholder + brand handling stays identical. Returns ``None`` — so the
    caller falls back to Google — when Qwen returns nothing usable.
    """
    try:
        import qwen_engine  # local sibling module
    except ImportError:
        return None
    out = _fetch_translation(
        lambda masked: qwen_engine.qwen_translate(masked, locale),
        text,
    )
    return out


# Per-locale, per-run tally of which engine actually produced each served
# string. Keyed locale -> engine -> count. Engines: 'qwen', 'google',
# 'english' (no engine produced a real translation), 'cached' (served from a
# prior run's cache; original engine not re-derived).
_engine_stats: dict[str, dict[str, int]] = {}


# Guards the shared tallies/logs: parallel Qwen workers call _record_* at once
# and ``d[k] = d.get(k, 0) + 1`` is a read-modify-write that loses counts.
_state_lock = threading.Lock()


def _record_engine(locale: str, engine: str) -> None:
    with _state_lock:
        _engine_stats.setdefault(locale, {})
        _engine_stats[locale][engine] = _engine_stats[locale].get(engine, 0) + 1


def engine_stats_for(locale: str) -> dict[str, int]:
    """Engine tally for *locale* this run (see ``_engine_stats``)."""
    return dict(_engine_stats.get(locale, {}))


# Every string Qwen did not produce — served by Google or left English instead.
# Entries: (locale, engine 'google'|'english', source text).
_fallback_log: list[tuple[str, str, str]] = []


def _record_fallback(locale: str, engine: str, text: str) -> None:
    with _state_lock:
        _fallback_log.append((locale, engine, text))


def fallback_log() -> list[tuple[str, str, str]]:
    """Every (locale, engine, source) Qwen could not translate this run."""
    return list(_fallback_log)


def reset_engine_stats() -> None:
    """Clear the per-run engine tally and fallback log. Call once per run start."""
    _engine_stats.clear()
    _fallback_log.clear()


def _translate_one(
    locale: str,
    text: str,
    *,
    cache: dict[str, str],
    primary: str,
    cache_only: bool = False,
) -> str:
    """Translate one string under *primary* (Qwen or Google) with Google fallback.

    ``cache_only`` serves cache hits and otherwise returns the English source
    WITHOUT any live engine call. The mapping pass after ``prefetch`` uses it:
    strings the engines already failed on were not cached, so a live retry there
    re-ran Qwen plus Google (28 s timeout + 6 s+ backoff) per failed string with
    no output — a multi-minute apparent stall that repeated the failure anyway.
    """
    key = _cache_key(locale, text, primary)
    cached = cache.get(key)
    if cached is not None and _cache_value_is_clean(text, cached):
        _record_engine(locale, "cached")
        return cached

    # Promote a clean legacy translation (NLLB/Google) to the current engine's
    # keyspace so "gaps only" doesn't re-translate the entire catalog after an
    # engine swap. The value is served as-is; "upgrade" mode prunes these later.
    any_cached, any_prov = cache_lookup_any(cache, locale, text)
    if any_cached is not None and _cache_value_is_clean(text, any_cached):
        cache[key] = any_cached
        _provenance[key] = any_prov or "legacy"
        _record_engine(locale, "cached")
        return any_cached

    # No cache hit and live calls are forbidden: the prefetch pass already tried
    # this string and failed, so report English (stats were recorded there).
    if cache_only:
        return text

    if stop_requested():
        return text

    if not _mt_env_enabled():
        _record_engine(locale, "english")
        return text

    out: str | None = None
    used = "english"
    if primary == "qwen":
        out = _qwen_fetch(locale, text)
        if out is not None:
            used = "qwen"
        else:
            out = _google_fetch(locale, text)
            if isinstance(out, str) and out.strip():
                used = "google"
    else:
        out = _google_fetch(locale, text)
        if isinstance(out, str) and out.strip():
            used = "google"

    if isinstance(out, str) and out.strip():
        cache[key] = out
        eng = "english" if out == text else used
        _provenance[key] = eng
        _record_engine(locale, eng)
        if eng == "english" or (eng == "google" and primary == "qwen"):
            _record_fallback(locale, eng, text)
        return out
    _record_engine(locale, "english")
    _record_fallback(locale, "english", text)
    return text


def machine_translate(
    text: str, locale: str, *, cache: dict[str, str], cache_only: bool = False
) -> str:
    """Translate *text* from English to *locale*; update *cache* in memory.

    Uses the local Qwen/Ollama model as the primary engine when available,
    falling back to Google per string. With ``cache_only`` no engine is called.
    """
    if locale == "en" or should_skip_machine_translate(text):
        return text
    primary = _primary_engine(locale)
    if primary is None:
        return text
    return _translate_one(locale, text, cache=cache, primary=primary, cache_only=cache_only)


# Pace Google free tier (~5 req/s); ``prefetch`` does one call per string with this gap.
_MT_REQUEST_GAP_SEC = 0.22


def _iter_pending_texts(
    locale: str,
    texts: list[str],
    *,
    cache: dict[str, str],
    dict_table: dict[str, str],
):
    """Yield strings that would require a fresh MT network call.

    Shared by ``count_pending_translations`` and ``prefetch_machine_translations``
    so both apply identical filter rules — keep them in lockstep here.

    ``_primary_engine()`` is deferred until a string is confirmed NOT already
    cached under any engine's keyspace. On Qwen locales that call
    self-provisions Ollama (starts the daemon, pulls a multi-GB model on first
    use) — running it eagerly for every locale on every invocation meant a
    fully-cached run (nothing left to translate) still paid that cost. Probing
    ``cache_lookup_any`` first (which checks the qwen keyspace too) answers
    "is this already cached" without ever needing to know the primary engine.
    """
    primary: str | None = None
    primary_checked = False
    for text in texts:
        if not text or text in dict_table or should_skip_machine_translate(text):
            continue
        # Engine-agnostic cache probe first — covers the primary engine's own
        # keyspace plus legacy ones, so a fully-cached locale never needs to
        # determine (and thus never provisions) its primary engine.
        any_cached, _ = cache_lookup_any(cache, locale, text)
        if any_cached is not None and _cache_value_is_clean(text, any_cached):
            continue
        if not primary_checked:
            primary = _primary_engine(locale)
            primary_checked = True
            if primary is None:
                return
        cached = cache.get(_cache_key(locale, text, primary))
        if cached is not None and _cache_value_is_clean(text, cached):
            continue
        yield text


def count_pending_translations(
    locale: str,
    texts: list[str],
    *,
    cache: dict[str, str],
    dict_table: dict[str, str],
) -> int:
    """How many strings prefetch would translate. 0 when MT is disabled.

    Does not force primary-engine detection itself — ``_iter_pending_texts``
    only calls ``_primary_engine()`` (which self-provisions Qwen/Ollama) once
    it finds a string that isn't already cached under any engine.
    """
    if locale == "en" or not _mt_env_enabled():
        return 0
    return sum(1 for _ in _iter_pending_texts(locale, texts, cache=cache, dict_table=dict_table))


def _prefetch_workers(primary: str) -> int:
    """Concurrent request count: Qwen only (local GPU); Google stays serial so
    its free-tier pacing gap keeps meaning something."""
    if primary != "qwen":
        return 1
    try:
        import qwen_engine
    except ImportError:
        return 1
    return qwen_engine.parallel_requests()


def _checkpoint(save: Callable[[], None]) -> None:
    """Run a periodic save; a failed one is reported and the run goes on.

    Fix: a cache held open (or a full disk) at a checkpoint raised out of the
    prefetch loop, aborting the run and discarding every translation still only
    in memory. Memory is untouched by a failed save, so the next checkpoint or
    the caller's own save writes it. Only OSError is tolerated: CacheLoadError
    (refusing to overwrite an unread file) still stops the run.
    """
    try:
        save()
    except OSError as exc:
        print(f"\n[i18n] checkpoint not saved: {exc}\n[i18n] The run continues; "
              "the translations stay in memory for the next save.",
              file=sys.stderr, flush=True)


def _prefetch_parallel(
    locale: str,
    pending: list[str],
    cache: dict[str, str],
    primary: str,
    workers: int,
    progress: Callable[[int, int, str], None] | None,
) -> None:
    """Translate *pending* with a bounded thread pool.

    Each task is keyed to its own source string and writes only
    ``cache[key(src)]``, so concurrent results cannot be mismatched. Progress,
    checkpointing and stop handling stay on the calling thread (as_completed
    loop) so the progress bar and cache file writes are never concurrent.
    Stop: queued-but-unstarted strings are skipped via ``stop_requested()``
    inside the task; in-flight ones finish, matching the serial semantics.
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    def task(src: str) -> str:
        if stop_requested():
            return src
        _translate_one(locale, src, cache=cache, primary=primary)
        return src

    def save_snapshot() -> None:
        # Workers are still inserting into cache/_provenance, and the
        # streaming writer iterates its dict ("dictionary changed size
        # during iteration" crashed a run). dict(d) is a single atomic
        # C-level copy under the GIL, so write from a snapshot.
        save_mt_cache(dict(cache))
        _stream_dict_to_json(_PROVENANCE_PATH, dict(_provenance))

    total = len(pending)
    done = 0
    pool = ThreadPoolExecutor(max_workers=workers)
    try:
        futures = [pool.submit(task, s) for s in pending]
        for fut in as_completed(futures):
            src = fut.result()
            done += 1
            if progress is not None:
                progress(done, total, src)
            if done % _CHECKPOINT_EVERY == 0:
                # A failed checkpoint must not cancel the queued strings.
                _checkpoint(save_snapshot)
    except BaseException:
        # Hard abort (second Ctrl-C): drop queued work instead of waiting for
        # every remaining string to run to completion.
        pool.shutdown(wait=False, cancel_futures=True)
        raise
    pool.shutdown(wait=True)


def prefetch_machine_translations(
    locale: str,
    texts: list[str],
    *,
    cache: dict[str, str],
    dict_table: dict[str, str],
    progress: Callable[[int, int, str], None] | None = None,
) -> None:
    """Translate strings missing from *dict_table* and *cache* (Qwen: bounded thread pool; Google: sequential, rate-limited).

    Raises ``KeyboardInterrupt`` so the caller can save the partial cache and
    exit cleanly. Anything fetched before interrupt is already in *cache*.

    *progress*, when supplied, is called after each string with
    ``(done, total, source)`` so the caller can render a live throughput / ETA
    bar. Presentation lives in the caller (``generate_locales``) — this loop owns
    only the per-string completion signal, not how it is displayed. The source
    string is passed so the caller can size throughput by word count (the
    operator-requested "words per minute").
    """
    if locale == "en" or not _mt_env_enabled():
        return

    # Build the pending list first — it only resolves the primary engine (and
    # thus only self-provisions Qwen/Ollama) once it hits a string that isn't
    # already cached under any engine. A fully-cached locale never reaches that.
    pending = list(_iter_pending_texts(locale, texts, cache=cache, dict_table=dict_table))
    if not pending:
        return

    primary = _primary_engine(locale)
    if primary is None:
        return

    total = len(pending)
    workers = _prefetch_workers(primary)
    if workers > 1:
        _prefetch_parallel(locale, pending, cache, primary, workers, progress)
        return

    def save_both() -> None:
        # Serial path: nothing else is writing the dicts, so no snapshot.
        save_mt_cache(cache)
        save_provenance()

    for i, src in enumerate(pending):
        if stop_requested():
            break
        _translate_one(locale, src, cache=cache, primary=primary)
        if progress is not None:
            progress(i + 1, total, src)
        # Periodic checkpoint so a hard kill mid-locale loses at most
        # _CHECKPOINT_EVERY strings of work, not the whole locale.
        if (i + 1) % _CHECKPOINT_EVERY == 0:
            _checkpoint(save_both)

