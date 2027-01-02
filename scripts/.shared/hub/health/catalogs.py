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
from hub.validate import VALIDATOR_VERSION, ValidateContext
from hub.validate import memo as validate_memo
from hub.validate.passthrough import fragment_done
from hub.variants import coverage, varieties

from . import kinds as K
from . import oldchecks, outdated, store

# Cache entry kinds (the first part of a cache key).
_SOURCE = "src"
_PAIR = "pair"
_SEP = "\x1f"


class ReadError(RuntimeError):
    """A translation file could not be read or parsed; the check stops instead of guessing."""


class _Broken(Exception):
    """Internal: a language file is not valid JSON; carries the adapter's error from ``_judge`` to ``read``."""

    def __init__(self, error: base.AdapterError):
        """Keep the adapter's own error for the card's sentence."""
        super().__init__(str(error))
        self.error = error


def _note_broken(out: "Catalogs", res: "_Resource", ref: base.ResourceRef, error: base.AdapterError) -> None:
    """Add one language file to ``out.broken`` (once: several English files can be read against one language file)."""
    if any(b["path"] == ref.path for b in out.broken):
        return
    conflict = isinstance(error, base.ConflictMarkersError)
    out.broken.append({"resource": res.resource.name, "path": ref.path, "locale": ref.locale,
                       "kind": "conflict" if conflict else "invalid_json",
                       "line": getattr(error, "line", 0) or None, "column": getattr(error, "column", 0) or None,
                       "blocks": getattr(error, "blocks", 0) if conflict else 0, "detail": str(error),
                       # Filled by the check (Resolve Conflict's preview); None until then and for other invalid JSON.
                       "resolve": None})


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
    # Language files left out because they are not valid JSON (conflict markers or a grammar error), one dict each:
    # resource, path, locale, kind ("conflict" | "invalid_json"), line, column, blocks. Never read as clean or missing.
    broken: list[dict] = field(default_factory=list)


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


def cache_stamp(config_stamp: str) -> str:
    """What a stored result must have been judged with to be reused: checker, settings, old rules and spelling rules.

    One place for every reader of the stored results. Fix: the failed-translations report kept its own copy of this
    line, which missed the spelling rules added to it later, so it read and judged the whole project again each time.
    """
    from hub.variants import generate as variant_rules  # noqa: PLC0415 - reads the rule files, only when asked

    # "rules-made-N" re-reads results kept from before the counting of rule-made files and of English left in place
    # changed; the spelling rule file's hash does the same when the rules change.
    return f"{VALIDATOR_VERSION}:{config_stamp}:{oldchecks.rules_stamp()}:rules-made-2:{variant_rules.rules_version()}"


def evaluate(config: ProjectConfig, resource: Resource, ref: base.ResourceRef,
             entries: list[base.Entry], *, file_missing: bool = False, memo: dict | None = None,
             old: oldchecks.OldChecks | None = None, history: dict | None = None) -> dict:
    """Counts and findings of one language file, as plain JSON (it is cached as is).

    Fields: ``texts`` (English texts), ``missing`` (``[key, english]`` of each
    text without a value), ``english_only`` (absent on purpose),
    ``fallback`` (keys recorded as English left in place), ``base_covered``
    (WS27: texts an "only differences" region file leaves to its base, not
    missing), ``rules_pending`` (texts the rules have still to write into a
    rule-made file: never missing, since no model translates them), ``identical``
    (equal to English and allowed), ``findings`` (validator results) and
    ``file_missing``, plus ``old_findings`` (what ``verify_locales`` and the
    garbage scan add to the validators, judged by *old*) and ``extra`` (keys
    the file holds that this English file does not), plus ``hist`` (each
    translated text's hashes for the outdated record, see ``outdated``; an
    ``outdated`` warning goes into ``old_findings`` when *history* says so)
    and ``english_only_translated`` (keys the settings keep in English that
    have a value in this file anyway), and ``fallback_values`` (``{key:
    [english, value]}`` of each ``fallback`` text).

    *memo* (one dict per check) keeps each verdict by its inputs. Projects
    often hold the same catalog more than once (a build copy beside the
    source), so the same English, value and language are judged once.
    """
    memo = {} if memo is None else memo
    out: dict = {"texts": len(entries), "missing": [], "english_only": 0, "fallback": [], "identical": 0,
                 "findings": [], "file_missing": file_missing,
                 "old_findings": [], "extra": [], "base_covered": 0, "hist": {},
                 "english_only_translated": [], "rules_pending": 0, "fallback_values": {}}
    # WS27 (Design 11): read once per file, since the answer is the same for every text in it.
    covered_by_base = varieties.base_covers_missing(config, resource, ref.locale)
    # Fix (owner report): a rule-made file holds only what the rules change (or a copy of its base), yet every
    # other text counted as missing, so en-GB read "3% complete" and offered 26,000 texts to a model.
    by_rules = coverage.made_by_rules(config, resource, ref.locale)
    english_rules = by_rules and coverage.english_made(config, ref.locale)
    for entry in entries:
        value = None if file_missing else entry.value
        if value is None:
            # Kept in English on purpose: not a gap (project-check.v1 release rule).
            if config.english_only_ok(resource.name, entry.key, ref.locale):
                out["english_only"] += 1
            elif covered_by_base:
                # "Only differences": the app shows the base text, and a missing base is counted on
                # the bare tag, so the region file has no gap here.
                out["base_covered"] += 1
            elif english_rules:
                # Measured against what the rules would write: the same spelling needs no value at all.
                if coverage.english_pending(config, resource, ref.locale, entry, memo):
                    out["rules_pending"] += 1
                else:
                    out["base_covered"] += 1
            elif by_rules:
                # A full region file the rules have not copied into yet.
                out["rules_pending"] += 1
            else:
                out["missing"].append([entry.key, entry.english])
            continue
        # The settings keep this text in English, yet the file has a value: said once as a settings note (A18).
        if config.english_only_ok(resource.name, entry.key, ref.locale):
            out["english_only_translated"].append(entry.key)
        # Every translated text is recorded for the outdated check, whatever else is said about it (A10).
        outdated.judge(history, resource.name, ref.path, entry.key, entry.english, value, out)
        # A grammar fragment written the way its language needs (an empty article in ja/zh/ko) is finished.
        if fragment_done(ref.locale, entry.key, entry.english, value):
            out["identical"] += 1
            continue
        # Equal to English where the project allows it: a finished translation.
        if value == entry.english and config.identical_ok(resource.name, entry.key, ref.locale, entry.english):
            out["identical"] += 1
            # The garbage scan reads the value itself, so allowed English is still scanned.
            if old is not None:
                _old(out, old, ref.locale, entry, value, identical_ok=True, reported=set())
            continue
        fallback = bool(entry.meta.get(base.ENGLISH_FALLBACK))
        if fallback:
            out["fallback"].append(entry.key)
            # Listed as a missing text with what the file holds, so an answer for it names the value it replaces.
            out["fallback_values"][entry.key] = [entry.english, value]
            # A pure copy has nothing to judge; a partly translated one can still be damaged.
            if value == entry.english:
                continue
        ctx = ValidateContext(locale=ref.locale, profile=resource.profile or entry.profile,
                              dnt_terms=config.dnt_terms,
                              project=config.name,
                              parity_exception=config.parity_exception(resource.name, entry.key, ref.locale))
        # The context is frozen and hashable, so it is part of the key as a whole.
        verdict_key = (entry.english, value, ctx)
        if verdict_key not in memo:
            # From the record kept on disk: an unchanged text is judged once, not on every check of every command,
            # and a check stopped at its time limit keeps what it had judged (validate.memo).
            memo[verdict_key] = validate_memo.shared_full().judge(entry.english, value, ctx)
        reported = set()
        for item in memo[verdict_key]:
            reported.add(K.kind_of(item.check_id, item.span_kind))
            out["findings"].append({"key": entry.key, "check_id": item.check_id, "severity": item.severity,
                                    "english": entry.english, "value": value, "detail": item.detail,
                                    "span_kind": item.span_kind, "profile": entry.profile,
                                    # The measured numbers of a count check (length.blowup: limit and length), kept so
                                    # the Problems screen can say how far over the limit a value is.
                                    "expected": item.expected, "actual": item.actual})
        # English recorded as left in place is counted as such, not listed again by the old checks.
        if old is not None and not fallback:
            _old(out, old, ref.locale, entry, value,
                 identical_ok=config.identical_ok(resource.name, entry.key, ref.locale, entry.english),
                 reported=reported)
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
         on_locale: Callable[[str, int, int], None] | None = None, history: dict | None = None) -> Catalogs:
    """Judge every language file of the project; reuse a stored result when *incremental* allows.

    *previous* holds the stored entries (``store.load_files``); a stored
    result is reused only when both its English file and its language file
    have the size and time they had then. *on_source* and *on_locale* report
    progress (``done``, ``total``; the locale also gets its tag). *history*
    is the outdated record (``outdated.load``); None means the first check.
    A reused result keeps the warnings it had: both its files are unchanged,
    so the English cannot have moved since.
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
    old = oldchecks.OldChecks(config.dnt_terms, project=config.name)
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
            try:
                result = _judge(res, source, ref, root, config, english_of, memo, old, held, history)
            except _Broken as broken:
                # Fix (owner bug report, contacts): one language file with git conflict markers stopped the whole check
                # with "invalid JSON at line 26724" and no fix. The file is now one entry of ``broken`` (a card with its
                # fix) and every other language is still judged. It adds no pair and no cache entry, so it counts
                # neither as clean nor as missing, and is read again at the next check.
                _note_broken(out, res, ref, broken.error)
                if on_locale is not None and (index + 1 == len(pairs) or pairs[index + 1][2].locale != ref.locale):
                    on_locale(ref.locale, locales.index(ref.locale) + 1, len(locales))
                continue
            if sig[1] is not None:
                out.reread.add(ref.path)
        out.cache[key] = {"sig": sig, "result": result}
        out.pairs.append(PairResult(res.resource.name, ref.path, ref.locale, result, ref))
        # Pairs are grouped by language, so the language ends where the next pair's differs:
        # one progress line per language, sent when its last file is done.
        last_of_locale = index + 1 == len(pairs) or pairs[index + 1][2].locale != ref.locale
        if on_locale is not None and last_of_locale:
            on_locale(ref.locale, locales.index(ref.locale) + 1, len(locales))
    # What was judged is written now, not at process exit: the steps after this one can outlast a time limit.
    validate_memo.shared_full().flush()
    # A file both read and reused (two pairs, one changed English file) was read.
    out.reused -= out.reread
    return out


def _judge(res: _Resource, source: base.ResourceRef, ref: base.ResourceRef, root: Path,
           config: ProjectConfig, english_of, memo: dict,
           old: oldchecks.OldChecks, held: dict[str, list[str]], history: dict | None = None) -> dict:
    """Read one language file and judge it; a missing file makes every text missing."""
    try:
        entries = res.adapter.read(root, ref, source)
    except base.MissingResourceError:
        # Configured language without a file: every text is missing, and it is said once as a note.
        return evaluate(config, res.resource, ref, english_of(res, source), file_missing=True, memo=memo)
    except (base.ConflictMarkersError, base.InvalidJsonError) as exc:
        # Not fatal for the project: ``read`` records the file and goes on with the other languages.
        raise _Broken(exc) from exc
    except base.AdapterError as exc:
        raise ReadError(f"{res.resource.name}: {exc}") from exc
    result = evaluate(config, res.resource, ref, entries, memo=memo, old=old, history=history)
    if ref.path not in held:
        try:
            held[ref.path] = list(res.adapter.ADAPTER.locale_keys(root, ref))
        except base.AdapterError as exc:
            raise ReadError(f"{res.resource.name}: {exc}") from exc
    expected = {base.file_key(e) for e in entries}
    result["extra"] = [k for k in held[ref.path] if k not in expected]
    _add_lines(res, ref, root, entries, result)
    return result


def _add_lines(res: _Resource, ref: base.ResourceRef, root: Path, entries: list[base.Entry], result: dict) -> None:
    """Record the 1-based line of each key with a finding, and of each extra key (project-check.v1 ``line``).

    Done here, while the file was just parsed (the adapter's parse cache makes
    the second look cheap), and stored with the result, so ``--incremental``
    reuses the lines with the verdicts instead of reading unchanged files
    again. Only files with something to point at pay for it. ``lines`` is
    keyed by the text's key, ``extra_lines`` by the file's own key (they
    differ for TypeScript registries, whose bundles are keyed by English).
    A key the file lacks has no line and is left out (read as null).
    """
    flagged = {f["key"] for f in result["findings"]} | {f["key"] for f in result["old_findings"]}
    result["lines"] = {}
    result["extra_lines"] = {}
    # Nothing to point at: no reason to look for lines in this file.
    if not flagged and not result["extra"]:
        return
    try:
        by_file_key = res.adapter.ADAPTER.key_lines(root, ref)
    except base.AdapterError:
        # The file was read a moment ago; if it cannot be located now, a line is unknown, not a failure.
        return
    for entry in entries:
        # Only keys with a row get a line; the file key bridges registry keys to bundle keys.
        if entry.key in flagged and base.file_key(entry) in by_file_key:
            result["lines"][entry.key] = by_file_key[base.file_key(entry)]
    for key in result["extra"]:
        # Extra keys are the file's own keys, so they are looked up as written.
        if key in by_file_key:
            result["extra_lines"][key] = by_file_key[key]


def extra_keys(judged: Catalogs) -> list[dict]:
    """``{resource, locale, key, file, line}`` of each key no English file has (``verify_locales`` extra).

    A language file may serve several English files of a resource, so a key is
    extra only when every pair of that file calls it extra. ``file`` is the
    language file and ``line`` the key's line in it (null when unknown).
    """
    found: dict[tuple[str, str, str], set[str]] = {}
    lines: dict[tuple[str, str, str], dict[str, int]] = {}
    for pair in judged.pairs:
        marker = (pair.resource, pair.path, pair.locale)
        mine = set(pair.result["extra"])
        found[marker] = mine if marker not in found else found[marker] & mine
        # Every pair of one file reads the same file, so any pair's lines will do.
        lines.setdefault(marker, {}).update(pair.result.get("extra_lines") or {})
    return [{"resource": path, "locale": locale, "key": key, "file": path, "line": lines[marker].get(key)}
            for marker, keys in found.items() for key in sorted(keys)
            for _resource, path, locale in [marker]]
