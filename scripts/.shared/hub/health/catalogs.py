"""Read a project's English and language files and judge every text, reusing unchanged files.

The counting follows the audit (``hub/audit/run.py``) so the two never
disagree: the same adapters read the files, the same validators judge each
value, and English left in place on purpose is counted apart. Two
differences, both from ``project-check.v1``: a text the project keeps in
English on purpose (``english_only``) is not missing, and every result is
kept per file pair so ``--incremental`` can reuse it (choice C13).

Read only. Unreadable files stop the check (:class:`ReadError`): a file that
cannot be read must never count as clean or as missing.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from hub import adapters
from hub.adapters import base
from hub.project_config import ProjectConfig, Resource
from hub.validate import ValidateContext, validate

from . import kinds as K
from . import oldchecks, store

# Cache entry kinds (the first part of a cache key).
_SOURCE = "src"
_PAIR = "pair"
_SEP = "\x1f"


class ReadError(RuntimeError):
    """A translation file could not be read or parsed; the check stops instead of guessing."""


@dataclass
class _Resource:
    """One configured resource with its adapter and files."""

    resource: Resource
    adapter: object
    sources: list[base.ResourceRef]
    targets: list[base.ResourceRef]


@dataclass
class PairResult:
    """The judged texts of one language file against one English file."""

    resource: str       # the resource's configured name
    path: str           # the language file, project-relative
    locale: str
    result: dict        # see evaluate()
    ref: object = None  # the language file's ResourceRef (``fixes`` hands it to the repair engine)


@dataclass
class Catalogs:
    """Everything the document needs from the files."""

    sources: list[dict] = field(default_factory=list)     # {resource, texts} per English file
    pairs: list[PairResult] = field(default_factory=list)
    reread: set[str] = field(default_factory=set)         # files read this time
    reused: set[str] = field(default_factory=set)         # files answered from the cache
    cache: dict = field(default_factory=dict)             # entries to store for the next check


def _key(*parts: str) -> str:
    """A cache key; U+001F cannot appear in a path, key or locale tag."""
    return _SEP.join(parts)


def discover(root: Path, config: ProjectConfig) -> list[_Resource]:
    """Every resource's adapter and file list; ReadError when a resource has no English file."""
    found: list[_Resource] = []
    for resource in config.resources:
        try:
            adapter = adapters.get(resource.adapter)
            refs = adapter.discover(root, resource.cfg)
        except (KeyError, base.AdapterError) as exc:
            # No English file or a broken pattern: nothing can be compared, so stop.
            raise ReadError(f"{resource.name}: {exc}") from exc
        found.append(_Resource(resource, adapter, [r for r in refs if r.is_source],
                               [r for r in refs if not r.is_source]))
    return found


def evaluate(config: ProjectConfig, resource: Resource, ref: base.ResourceRef,
             entries: list[base.Entry], *, file_missing: bool = False, memo: dict | None = None,
             old: oldchecks.OldChecks | None = None) -> dict:
    """Counts and findings of one language file, as plain JSON (it is cached as is).

    Fields: ``texts`` (English texts), ``missing`` (``[key, english]`` of each
    text without a value), ``english_only`` (absent on purpose),
    ``fallback`` (keys recorded as English left in place), ``identical``
    (equal to English and allowed), ``findings`` (validator results) and
    ``file_missing``, plus ``old_findings`` (what ``verify_locales`` and the
    garbage scan add to the validators, judged by *old*) and ``extra`` (keys
    the file holds that this English file does not).

    *memo* (one dict per check) keeps each verdict by its inputs. Projects
    often hold the same catalog more than once (a build copy beside the
    source), so the same English, value and language are judged once.
    """
    memo = {} if memo is None else memo
    out: dict = {"texts": len(entries), "missing": [], "english_only": 0, "fallback": [], "identical": 0,
                 "findings": [], "file_missing": file_missing,
                 "old_findings": [], "extra": []}
    for entry in entries:
        value = None if file_missing else entry.value
        if value is None:
            # Kept in English on purpose: not a gap (project-check.v1 release rule).
            if config.english_only_ok(resource.name, entry.key, ref.locale):
                out["english_only"] += 1
            else:
                out["missing"].append([entry.key, entry.english])
            continue
        # Equal to English where the project allows it: a finished translation.
        if value == entry.english and config.identical_ok(resource.name, entry.key, ref.locale):
            out["identical"] += 1
            # The garbage scan reads the value itself, so allowed English is still scanned.
            if old is not None:
                _old(out, old, ref.locale, entry, value, identical_ok=True, reported=set())
            continue
        fallback = bool(entry.meta.get(base.ENGLISH_FALLBACK))
        if fallback:
            out["fallback"].append(entry.key)
            # A pure copy has nothing to judge; a partly translated one can still be damaged.
            if value == entry.english:
                continue
        ctx = ValidateContext(locale=ref.locale, profile=resource.profile or entry.profile,
                              dnt_terms=config.dnt_terms,
                              parity_exception=config.parity_exception(resource.name, entry.key, ref.locale))
        # The context is frozen and hashable, so it is part of the key as a whole.
        verdict_key = (entry.english, value, ctx)
        if verdict_key not in memo:
            memo[verdict_key] = validate(entry.english, value, ctx)
        reported = set()
        for item in memo[verdict_key]:
            reported.add(K.kind_of(item.check_id, item.span_kind))
            out["findings"].append({"key": entry.key, "check_id": item.check_id, "severity": item.severity,
                                    "english": entry.english, "value": value, "detail": item.detail,
                                    "span_kind": item.span_kind, "profile": entry.profile})
        # English recorded as left in place is counted as such, not listed again by the old checks.
        if old is not None and not fallback:
            _old(out, old, ref.locale, entry, value,
                 identical_ok=config.identical_ok(resource.name, entry.key, ref.locale), reported=reported)
    return out


def _old(out: dict, old: oldchecks.OldChecks, locale: str, entry: base.Entry, value: str, *,
         identical_ok: bool, reported: set) -> None:
    """Add what the old checks say about one text, only for kinds the validators did not report."""
    for kind, found_by, detail in old.judge(locale, entry.english, value, identical_ok=identical_ok):
        # A short label is a damaged-text guess: it adds nothing where a validator already said damaged.
        if (K.GARBAGE if kind == K.SHORT_LABEL else kind) not in reported:
            out["old_findings"].append({"key": entry.key, "kind": kind, "found_by": found_by,
                                        "english": entry.english, "value": value, "detail": detail})


def _read_entries(adapter, root: Path, ref: base.ResourceRef, source: base.ResourceRef,
                  name: str) -> list[base.Entry]:
    """Entries of *ref*; any adapter failure stops the check with the resource named."""
    try:
        return adapter.read(root, ref, source)
    except base.AdapterError as exc:
        raise ReadError(f"{name}: {exc}") from exc


def read(root: Path, config: ProjectConfig, *, previous: dict, incremental: bool,
         on_source: Callable[[int, int], None] | None = None,
         on_locale: Callable[[str, int, int], None] | None = None) -> Catalogs:
    """Judge every language file of the project; reuse a stored result when *incremental* allows.

    *previous* holds the stored entries (``store.load_files``); a stored
    result is reused only when both its English file and its language file
    have the size and time they had then. *on_source* and *on_locale* report
    progress (``done``, ``total``; the locale also gets its tag).
    """
    root = Path(root)
    out = Catalogs()
    resources = discover(root, config)
    all_sources = [(r, s) for r in resources for s in r.sources]
    signatures: dict[str, list[int] | None] = {}

    def signature(path: str) -> list[int] | None:
        """One stat per file per check, however many pairs share it."""
        if path not in signatures:
            signatures[path] = store.file_signature(root / path)
        return signatures[path]

    english: dict[tuple[str, str], list[base.Entry]] = {}

    def english_of(res: _Resource, source: base.ResourceRef) -> list[base.Entry]:
        """The English entries of one source file, read at most once."""
        marker = (res.resource.name, source.path)
        if marker not in english:
            english[marker] = _read_entries(res.adapter, root, source, source, res.resource.name)
            out.reread.add(source.path)
        return english[marker]

    for done, (res, source) in enumerate(all_sources, start=1):
        key = _key(_SOURCE, res.resource.name, source.path)
        sig = signature(source.path)
        stored = previous.get(key)
        # Unchanged English file: its text count is still right.
        if incremental and isinstance(stored, dict) and stored.get("sig") == sig and sig is not None:
            texts = stored["texts"]
            out.reused.add(source.path)
        else:
            texts = len(english_of(res, source))
        out.cache[key] = {"sig": sig, "texts": texts}
        out.sources.append({"resource": source.path, "texts": texts})
        if on_source is not None:
            on_source(done, len(all_sources))
    # Language order is the project's, so progress reads like the language list.
    order = {tag: i for i, tag in enumerate(config.locales)}
    pairs = [(res, source, ref) for res in resources for source in res.sources for ref in res.targets]
    pairs.sort(key=lambda p: (order.get(p[2].locale, len(order)), p[2].locale))
    locales = list(dict.fromkeys(ref.locale for _res, _src, ref in pairs))
    # Verdicts shared by every file of this check (see evaluate).
    memo: dict = {}
    old = oldchecks.OldChecks(config.dnt_terms)
    # Keys each language file holds, read once however many English files it is paired with.
    held: dict[str, list[str]] = {}
    for index, (res, source, ref) in enumerate(pairs):
        key = _key(_PAIR, res.resource.name, source.path, ref.locale, ref.path)
        sig = [signature(source.path), signature(ref.path)]
        stored = previous.get(key)
        # Both files unchanged: the stored verdicts still hold (same validator and settings, see the stamp).
        if incremental and isinstance(stored, dict) and stored.get("sig") == sig and sig[0] is not None:
            result = stored["result"]
            # A missing language file stays missing; only a present one counts as reused.
            if sig[1] is not None:
                out.reused.add(ref.path)
        else:
            result = _judge(res, source, ref, root, config, english_of, memo, old, held)
            if sig[1] is not None:
                out.reread.add(ref.path)
        out.cache[key] = {"sig": sig, "result": result}
        out.pairs.append(PairResult(res.resource.name, ref.path, ref.locale, result, ref))
        # Pairs are grouped by language, so the language ends where the next pair's differs:
        # one progress line per language, sent when its last file is done.
        last_of_locale = index + 1 == len(pairs) or pairs[index + 1][2].locale != ref.locale
        if on_locale is not None and last_of_locale:
            on_locale(ref.locale, locales.index(ref.locale) + 1, len(locales))
    # A file both read and reused (two pairs, one changed English file) was read.
    out.reused -= out.reread
    return out


def _judge(res: _Resource, source: base.ResourceRef, ref: base.ResourceRef, root: Path,
           config: ProjectConfig, english_of, memo: dict,
           old: oldchecks.OldChecks, held: dict[str, list[str]]) -> dict:
    """Read one language file and judge it; a missing file makes every text missing."""
    try:
        entries = res.adapter.read(root, ref, source)
    except base.MissingResourceError:
        # Configured language without a file: every text is missing, and it is said once as a note.
        return evaluate(config, res.resource, ref, english_of(res, source), file_missing=True, memo=memo)
    except base.AdapterError as exc:
        raise ReadError(f"{res.resource.name}: {exc}") from exc
    result = evaluate(config, res.resource, ref, entries, memo=memo, old=old)
    if ref.path not in held:
        try:
            held[ref.path] = list(res.adapter.ADAPTER.locale_keys(root, ref))
        except base.AdapterError as exc:
            raise ReadError(f"{res.resource.name}: {exc}") from exc
    expected = {base.file_key(e) for e in entries}
    result["extra"] = [k for k in held[ref.path] if k not in expected]
    return result


def extra_keys(judged: Catalogs) -> list[dict]:
    """``{resource, locale, key}`` of each key no English file has (``verify_locales`` extra).

    A language file may serve several English files of a resource, so a key is
    extra only when every pair of that file calls it extra.
    """
    found: dict[tuple[str, str, str], set[str]] = {}
    for pair in judged.pairs:
        marker = (pair.resource, pair.path, pair.locale)
        mine = set(pair.result["extra"])
        found[marker] = mine if marker not in found else found[marker] & mine
    return [{"resource": path, "locale": locale, "key": key}
            for (_resource, path, locale), keys in found.items() for key in sorted(keys)]
