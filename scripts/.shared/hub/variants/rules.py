"""Language-neutral variety rules (WS27 task 5): one engine for every language's word tables.

A *rule set* is the list of rows that turn text written in one variety into
another (``pt-BR`` -> ``pt-PT``, US English -> ``en-GB``, Mainland
vocabulary -> Taiwan vocabulary in Traditional characters). This module
applies a rule set to one catalog value and keeps every protected span:

* The value is parsed with the hub's one placeholder parser (``hub.spans``,
  contract C1) under the resource's profile. Only translatable runs are
  edited; placeholders, ICU frames, URLs, e-mail addresses, markup and
  do-not-translate terms are kept byte for byte. ICU branch bodies are
  edited branch by branch and put back with ``render_icu``.
* Protected phrases (the rule data's own list, the caller's config list and
  ``dnt_terms``) are passed to the parser as do-not-translate terms, so the
  rules never touch them.
* A word row matches a whole word (``word`` match: not inside a longer word,
  not next to a digit or underscore) or, for scripts written without spaces
  (Chinese), any occurrence (``substring`` match). Case is kept: lower,
  Title or UPPER.
* A punctuation row (flag ``punct``) changes the space before a mark (French:
  a narrow no-break space before ``; ! ?`` in France, none in Canada).

Row ids are computed, never typed (Design 3a): ``sha256`` of the canonical
JSON of ``[tag, from, to, flags]``, first 12 hex digits. A changed or removed
row simply has an id that is no longer in the set, so staleness needs no
hand-kept counter.

Loader guards make "apply again" equal "apply once" (Design 3a): a row whose
``to`` contains its own ``from`` is refused (the value would grow on every
pass), and a set where a row's ``to`` contains another row's ``from`` is
refused (the result would depend on order). A ``from`` on the language's
stop list (ambiguous words) is refused too, so a stop-listed word can never
be changed by a later table edit.

Language tables are data, one JSON file per language beside this module
(``portuguese_rules.json`` ...), for the same reason as
``english_rules.json``: regional spellings would trip the repository's US
spelling gate in ``.py`` files. English keeps its own file and loader
(``english.py``) and builds its rule sets through :func:`build_rule_set`.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from hub.locale_tags import fold, is_traditional_chinese, language_of
from hub.spans import IcuBlock, Parsed, Run, SpanParseError, parse, render_icu
from hub.validate.script import simplified_in_traditional

SCHEMA = "variety-rules.v1"
_HERE = Path(__file__).resolve().parent
# Language code -> its rule file. English is absent: it has its own schema and loader (english.py).
RULE_FILES: Mapping[str, str] = {
    "pt": "portuguese_rules.json",
    "es": "spanish_rules.json",
    "fr": "french_rules.json",
    "zh": "chinese_rules.json",
}

MATCH_WORD = "word"
MATCH_SUBSTRING = "substring"
MATCHES = (MATCH_WORD, MATCH_SUBSTRING)
# Flag of a row that changes the space before a punctuation mark, not a word.
FLAG_PUNCT = "punct"
# Spaces a punctuation row may find or remove before a mark: plain, no-break, narrow no-break.
_SPACES = "   "
# A punctuation row inserts its space only when the mark ends a phrase: followed by nothing,
# white space, a closing quote or bracket, or another mark (French "?!").
_AFTER_MARK_OK = set(" \t\r\n  »”\")]'!?;:.,")
# An HTML or XML character entity ("&amp;"): its ";" is code, never French punctuation.
_ENTITY_TAIL = re.compile(r"&#?\w+$")


class RulesError(ValueError):
    """Rule data is missing a field, has a value of the wrong type, or breaks a loader guard."""


class VariantError(ValueError):
    """A value could not be edited (its placeholders do not parse); it is left alone."""


def row_id(tag: str, source: str, target: str, flags: Sequence[str] = ()) -> str:
    """The computed id of one row: first 12 hex digits of sha256 over ``[tag, from, to, flags]``.

    Canonical JSON (no spaces, characters unescaped, flags sorted) so the id
    depends only on what the row does, never on file layout or key order.
    """
    payload = json.dumps([tag, source, target, sorted(flags)], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


@dataclass(frozen=True)
class Row:
    """One rule row: in text for *tag*, *source* becomes *target*.

    ``row_id`` is computed from the other fields at construction (never
    typed in a file), so an edited row is a new id.
    """

    tag: str
    source: str
    target: str
    flags: tuple[str, ...] = ()
    row_id: str = field(init=False)

    def __post_init__(self) -> None:
        """Compute the id once; frozen dataclasses need object.__setattr__ for derived fields."""
        object.__setattr__(self, "row_id", row_id(self.tag, self.source, self.target, self.flags))

    @property
    def is_punct(self) -> bool:
        """True for a punctuation-spacing row (applied by mark, not by word)."""
        return FLAG_PUNCT in self.flags


def _match_case(original: str, replacement: str) -> str:
    """*replacement* re-cased like *original* (lower, Title or UPPER)."""
    # A one-letter word is never all-caps in the sense that matters here.
    if original.isupper() and len(original) > 1:
        return replacement.upper()
    # Title case: only the first letter is raised, the rest of the row's spelling is kept.
    if original[:1].isupper():
        return replacement[:1].upper() + replacement[1:]
    return replacement


def _alternation(sources: Iterable[str], match: str) -> re.Pattern[str] | None:
    """One case-insensitive pattern for every *source*, longest first, or None when there are none.

    Longest first so a phrase row ("teléfono móvil") wins over a shorter row
    starting at the same place. In ``word`` match the lookarounds stop a
    match inside a longer word or next to a digit or underscore (the same
    word edges as WS24's ``\\b[A-Za-z]+\\b`` tokenizer).
    """
    ordered = sorted(set(sources), key=lambda s: (-len(s), s))
    # An empty table matches nothing; a pattern of no alternatives would match everywhere.
    if not ordered:
        return None
    body = "|".join(re.escape(s) for s in ordered)
    # Substring match is for scripts without spaces, where a word edge cannot be found by regex.
    if match == MATCH_SUBSTRING:
        return re.compile(f"(?:{body})", re.IGNORECASE)
    return re.compile(rf"(?<!\w)(?:{body})(?!\w)", re.IGNORECASE)


@dataclass(frozen=True)
class RuleSet:
    """Every row for one target tag, ready to apply.

    Fields:
        tag: the tag the rows write (``pt-PT``, ``en-GB``, ``zh-TW``).
        rows: word and punctuation rows, in a stable order.
        match: ``word`` or ``substring`` (module docstring).
        protected_phrases: text these rules never touch (the data's own list).
        transforms: extra text edits run after the rows on each run of text
            (English ``-ize`` -> ``-ise``); they carry no row id.
    """

    tag: str
    rows: tuple[Row, ...]
    match: str = MATCH_WORD
    protected_phrases: tuple[str, ...] = ()
    transforms: tuple[Callable[[str], str], ...] = ()
    _by_source: Mapping[str, Row] = field(default_factory=dict, repr=False, compare=False)
    _pattern: re.Pattern[str] | None = field(default=None, repr=False, compare=False)
    _punct: tuple[Row, ...] = field(default=(), repr=False, compare=False)

    @property
    def row_ids(self) -> tuple[str, ...]:
        """Every row id of this set, sorted (the input of ``rule_set_hash``)."""
        return tuple(sorted(r.row_id for r in self.rows))

    @property
    def rule_set_hash(self) -> str:
        """Hash of the sorted row ids: changes when any row is added, changed or removed (Design 5)."""
        payload = json.dumps(list(self.row_ids), separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _guard_word_rows(tag: str, rows: Sequence[Row], match: str) -> None:
    """Refuse a self-growing row and any chain, so applying twice equals applying once.

    One pattern over every ``from`` is searched in every ``to``: a hit on the
    row's own ``from`` means the value would grow on each pass; a hit on
    another row's ``from`` means a second pass would change the result.
    """
    pattern = _alternation((r.source for r in rows), match)
    # No rows: nothing can grow or chain.
    if pattern is None:
        return
    for row in rows:
        hit = pattern.search(row.target)
        # A clean target holds no row's source at all.
        if hit is None:
            continue
        # Same row: "x" -> "x y" grows forever; otherwise it is a chain between two rows.
        if hit.group(0).lower() == row.source.lower():
            raise RulesError(f"{tag}: row {row.source!r} -> {row.target!r} contains its own source "
                             f"(it would grow on every pass)")
        raise RulesError(f"{tag}: row {row.source!r} -> {row.target!r} contains another row's source "
                         f"{hit.group(0)!r} (a chain: the result would depend on order)")


def build_rule_set(tag: str, rows: Iterable[Row], *, match: str = MATCH_WORD,
                   protected_phrases: Iterable[str] = (), stoplist: Iterable[str] = (),
                   transforms: Sequence[Callable[[str], str]] = ()) -> RuleSet:
    """A checked :class:`RuleSet`; RulesError when a loader guard fails.

    Guards: every row writes *tag*; no empty or identity row; no word row
    twice with different targets; no ``from`` on *stoplist*; no
    self-growing row or chain; for a Traditional Chinese tag, no Simplified
    character on either side (owner decision D1: vocabulary only, never a
    character conversion table).
    """
    # An unknown match mode would silently fall back to some behavior: refuse instead.
    if match not in MATCHES:
        raise RulesError(f"{tag}: match must be one of {', '.join(MATCHES)}")
    stop = {s.lower() for s in stoplist}
    words: dict[str, Row] = {}
    punct: list[Row] = []
    for row in rows:
        # A row for another tag would be applied to the wrong catalog.
        if fold(row.tag) != fold(tag):
            raise RulesError(f"{tag}: row {row.source!r} is for {row.tag}")
        # Punctuation rows are checked by shape (space + one mark), not by the word guards.
        if row.is_punct:
            if not row.source or not row.target or row.source[-1] != row.target[-1] or row.source == row.target:
                raise RulesError(f"{tag}: punctuation row {row.source!r} -> {row.target!r} must change "
                                 f"only the space before one mark")
            punct.append(row)
            continue
        # Empty or identity rows do nothing but still change the set's hash: refuse them.
        if not row.source.strip() or not row.target.strip() or row.source.lower() == row.target.lower():
            raise RulesError(f"{tag}: row {row.source!r} -> {row.target!r} is empty or changes nothing")
        key = row.source.lower()
        # Stop-listed words are ambiguous by decision; a table edit must not start changing them.
        if key in stop:
            raise RulesError(f"{tag}: {row.source!r} is on the stop list (ambiguous) and may not be a row")
        # The same source twice with different targets would make the result depend on file order.
        if key in words and words[key].target != row.target:
            raise RulesError(f"{tag}: {row.source!r} has two targets: {words[key].target!r}, {row.target!r}")
        # Traditional Chinese tables hold vocabulary in Traditional characters only (D1).
        if is_traditional_chinese(tag):
            for side in (row.source, row.target):
                if simplified_in_traditional("", side, tag):
                    raise RulesError(f"{tag}: {side!r} has Simplified characters (vocabulary rows are "
                                     f"written in Traditional characters on both sides)")
        words[key] = row
    word_rows = tuple(words.values())
    _guard_word_rows(tag, word_rows, match)
    return RuleSet(tag=tag, rows=(*word_rows, *punct), match=match,
                   protected_phrases=tuple(protected_phrases), transforms=tuple(transforms),
                   _by_source=words, _pattern=_alternation(words, match), _punct=tuple(punct))


def _apply_punct(text: str, row: Row, fired: set[str] | None) -> str:
    """Set the space before each of *row*'s mark in *text* to the row's target space.

    Removal (target space empty) drops any plain, no-break or narrow space
    right before the mark. Insertion adds the target space only where the
    mark follows a letter or digit and ends a phrase, so "a;b", "?!" and the
    ";" of an HTML entity are never split. An existing space run is set to
    the target space. Each case leaves a value already in the target form
    unchanged, so the row is idempotent.
    """
    mark, space = row.target[-1], row.target[:-1]
    out: list[str] = []
    changed = False
    i = 0
    for pos, char in enumerate(text):
        # Only this row's mark is handled; everything else is copied through below.
        if char != mark:
            continue
        start = pos
        # Walk back over the space run before the mark (it may be empty).
        while start > i and text[start - 1] in _SPACES:
            start -= 1
        before = text[:start]
        after = text[pos + 1:pos + 2]
        # Removal: the target writes no space, so a space run before the mark goes.
        if not space:
            new = ""
        # Insertion needs a word character before and a phrase end after; otherwise the mark is code-like.
        elif start == pos and (not before or not before[-1].isalnum() or (after and after not in _AFTER_MARK_OK)
                               or (mark == ";" and _ENTITY_TAIL.search(before))):
            new = text[start:pos]
        # A space run with nothing printable before it is layout, not typography: left alone.
        elif start < pos and not before.strip():
            new = text[start:pos]
        else:
            new = space
        out.append(text[i:start])
        out.append(new + mark)
        # Only a real change counts as the row firing (Design 3a rule_rows).
        if new != text[start:pos]:
            changed = True
        i = pos + 1
    out.append(text[i:])
    if changed and fired is not None:
        fired.add(row.row_id)
    return "".join(out) if changed else text


def apply_text(text: str, rule_set: RuleSet, fired: set[str] | None = None) -> str:
    """Edit plain prose (no placeholders) with *rule_set*; the ids of rows that changed it go in *fired*."""
    # Empty text has nothing to edit and no row can fire.
    if not text:
        return text
    out = text
    # Word rows first, in one pass, so no row reads another row's output.
    if rule_set._pattern is not None:

        def word(m: re.Match[str]) -> str:
            """One matched source swapped for its row's target, case kept."""
            row = rule_set._by_source[m.group(0).lower()]
            # Record the row only when the text really changes (a case-only hit never does).
            new = _match_case(m.group(0), row.target)
            if fired is not None and new != m.group(0):
                fired.add(row.row_id)
            return new

        out = rule_set._pattern.sub(word, out)
    for row in rule_set._punct:
        out = _apply_punct(out, row, fired)
    for transform in rule_set.transforms:
        out = transform(out)
    return out


def _apply_parsed(parsed: Parsed, rule_set: RuleSet, fired: set[str] | None) -> str:
    """The parsed string rebuilt with every run edited and every span kept."""
    out: list[str] = []
    for item in parsed.items:
        # Translatable prose: the only text the rules may change.
        if isinstance(item, Run):
            out.append(apply_text(item.text, rule_set, fired))
        # Branch bodies are text; the frame (argument, keyword, selectors) is code.
        elif isinstance(item, IcuBlock):
            out.append(render_icu(item, [_apply_parsed(b.body, rule_set, fired) for b in item.branches]))
        else:
            out.append(item.text)
    return "".join(out)


def apply_rules_traced(text: str, locale: str, rule_set: RuleSet, *, profile: str = "generic",
                       dnt_terms: Sequence[str] = (), protected_phrases: Iterable[str] = (),
                       project: str | None = None) -> tuple[str, tuple[str, ...]]:
    """:func:`apply_rules` plus the sorted ids of the rows that changed the value (``rule_rows``)."""
    # Applying one tag's rows to another tag's catalog is a programming error, never a silent edit.
    if fold(locale) != fold(rule_set.tag):
        raise ValueError(f"rule set is for {rule_set.tag}, not {locale!r}")
    terms = (*rule_set.protected_phrases, *protected_phrases, *dnt_terms)
    try:
        parsed = parse(text, profile, terms, project=project)
    except SpanParseError as exc:
        # A value the parser cannot read is never guessed at (WS24 plan 3.7 item 1).
        raise VariantError(str(exc)) from exc
    fired: set[str] = set()
    return _apply_parsed(parsed, rule_set, fired), tuple(sorted(fired))


def apply_rules(text: str, locale: str, rule_set: RuleSet, *, profile: str = "generic",
                dnt_terms: Sequence[str] = (), protected_phrases: Iterable[str] = (),
                project: str | None = None) -> str:
    """Edit one catalog value for *locale* with *rule_set*, keeping every protected span.

    Raises VariantError when the value does not parse under *profile*, and
    ValueError when *rule_set* writes another tag.
    """
    return apply_rules_traced(text, locale, rule_set, profile=profile, dnt_terms=dnt_terms,
                              protected_phrases=protected_phrases, project=project)[0]


# ---- language rule files (pt, es, fr, zh) -----------------------------------------------------


def _need(data: Mapping, key: str, kind: type, where: str):
    """``data[key]`` checked against *kind*; RulesError names the field."""
    value = data.get(key)
    if not isinstance(value, kind):
        raise RulesError(f"{where}.{key}: must be a {kind.__name__}")
    return value


def _text_list(raw: object, where: str) -> tuple[str, ...]:
    """A list of non-empty strings, as a tuple."""
    if not isinstance(raw, list) or not all(isinstance(s, str) and s for s in raw):
        raise RulesError(f"{where}: must be a list of text")
    return tuple(raw)


@dataclass(frozen=True)
class Pair:
    """One word in several varieties (``{"pt-BR": "ônibus", "pt-PT": "autocarro"}``).

    ``only_from`` limits the bases the pair is read from: a pair that is
    safe in one direction only (es-ES "fichero" -> es-419 "archivo", where
    the reverse would change the Spanish "archivo" = archive) lists that
    base. Empty means every direction.
    """

    words: Mapping[str, str]
    only_from: tuple[str, ...] = ()


@dataclass(frozen=True)
class LanguageRules:
    """One language's rule file, parsed; :meth:`rule_set` builds the rows for one direction.

    Fields:
        language: the bare tag (``pt``).
        varieties: canonical tags the file knows (``pt-BR``, ``pt-PT``).
        match: ``word`` or ``substring``.
        pairs: word pairs, read from base to target (Design 3: directional by base).
        post_edit: per target tag, rows applied whatever the base (Chinese
            vocabulary on engine output, Design 3a).
        punctuation: per mark, the space each variety writes before it.
        stoplist: ambiguous words, lower case, never a row's source.
        protected_phrases: text no row touches.
    """

    language: str
    varieties: tuple[str, ...]
    match: str
    pairs: tuple[Pair, ...]
    post_edit: Mapping[str, tuple[tuple[str, str], ...]]
    punctuation: tuple[tuple[str, Mapping[str, str]], ...]
    stoplist: frozenset[str]
    protected_phrases: tuple[str, ...]
    _sets: dict = field(default_factory=dict, repr=False, compare=False, hash=False)

    def canonical(self, tag: str) -> str | None:
        """The file's spelling of *tag* (``pt_pt`` -> ``pt-PT``) when it is a known variety, else None."""
        want = fold(tag)
        return next((v for v in self.varieties if fold(v) == want), None)

    def rows(self, base: str, target: str) -> tuple[Row, ...]:
        """Every row that turns *base* text into *target* text, in file order."""
        rows: list[Row] = []
        for pair in self.pairs:
            # A pair limited to other bases is unsafe in this direction (Pair docstring).
            if pair.only_from and base not in pair.only_from:
                continue
            source, wanted = pair.words.get(base), pair.words.get(target)
            # A pair without both sides, or the same word in both, says nothing for this direction.
            if source is None or wanted is None or source.lower() == wanted.lower():
                continue
            rows.append(Row(target, source, wanted))
        rows.extend(Row(target, s, t) for s, t in self.post_edit.get(target, ()))
        for mark, spaces in self.punctuation:
            # Both varieties must name their space; equal spaces need no row.
            if base in spaces and target in spaces and spaces[base] != spaces[target]:
                rows.append(Row(target, spaces[base] + mark, spaces[target] + mark, (FLAG_PUNCT,)))
        return tuple(rows)

    def rule_set(self, base: str, target: str) -> RuleSet:
        """The checked rule set from *base* to *target* (any casing), built once per direction."""
        b, t = self.canonical(base), self.canonical(target)
        # A tag outside the file is a programming error, never an empty rule set.
        if b is None or t is None:
            raise ValueError(f"{self.language}: {base!r} -> {target!r} is not a known variety pair")
        key = (b, t)
        # Built and guarded once per process; the file is read-only data.
        if key not in self._sets:
            self._sets[key] = build_rule_set(t, self.rows(b, t), match=self.match,
                                             protected_phrases=self.protected_phrases, stoplist=self.stoplist)
        return self._sets[key]

    def all_rule_sets(self) -> tuple[RuleSet, ...]:
        """Every direction the file can build (each variety as base, each other as target).

        Used by the loader so a guard failure anywhere in the file fails the
        load, not the first run that happens to need that direction.
        """
        return tuple(self.rule_set(b, t) for b in self.varieties for t in self.varieties if b != t)


def parse_language_rules(data: Mapping, language: str | None = None) -> LanguageRules:
    """Build and fully check :class:`LanguageRules` from parsed JSON; RulesError on any defect."""
    where = "rules"
    # A different schema may mean different field meanings: refuse, never guess.
    if data.get("schema") != SCHEMA:
        raise RulesError(f"{where}.schema: must be {SCHEMA!r}")
    code = _need(data, "language", str, where)
    # The file must describe the language it was loaded for (a copied file left unedited).
    if language is not None and code != language:
        raise RulesError(f"{where}.language: is {code!r}, expected {language!r}")
    # Every table states its review status, so an unreviewed list is never mistaken for a checked one.
    _need(data, "native_review", str, where)
    varieties = _text_list(_need(data, "varieties", list, where), f"{where}.varieties")
    # Every variety must belong to the file's language, or rows would land in another language.
    for tag in varieties:
        if language_of(tag) != code:
            raise RulesError(f"{where}.varieties: {tag!r} is not a {code} tag")
    known = set(varieties)
    match = data.get("match", MATCH_WORD)
    if match not in MATCHES:
        raise RulesError(f"{where}.match: must be one of {', '.join(MATCHES)}")
    pairs: list[Pair] = []
    for i, raw in enumerate(_need(data, "pairs", list, where)):
        at = f"{where}.pairs[{i}]"
        if not isinstance(raw, dict):
            raise RulesError(f"{at}: must be an object")
        words = _need(raw, "words", dict, at)
        # Tags are written canonically in the file; an unknown tag is a typo, not a new variety.
        if not words or not all(k in known and isinstance(v, str) and v for k, v in words.items()):
            raise RulesError(f"{at}.words: must map known varieties to text")
        only = _text_list(raw.get("only_from", []), f"{at}.only_from") if "only_from" in raw else ()
        if not set(only) <= set(words):
            raise RulesError(f"{at}.only_from: must name varieties of this pair")
        pairs.append(Pair(dict(words), only))
    post: dict[str, tuple[tuple[str, str], ...]] = {}
    for tag, raw_rows in (data.get("post_edit") or {}).items():
        at = f"{where}.post_edit.{tag}"
        if tag not in known or not isinstance(raw_rows, list):
            raise RulesError(f"{at}: must be a known variety with a list of rows")
        rows: list[tuple[str, str]] = []
        for j, raw in enumerate(raw_rows):
            if not isinstance(raw, dict):
                raise RulesError(f"{at}[{j}]: must be an object")
            rows.append((_need(raw, "from", str, f"{at}[{j}]"), _need(raw, "to", str, f"{at}[{j}]")))
        post[tag] = tuple(rows)
    punctuation: list[tuple[str, Mapping[str, str]]] = []
    for i, raw in enumerate(data.get("punctuation") or []):
        at = f"{where}.punctuation[{i}]"
        mark = raw.get("mark") if isinstance(raw, dict) else None
        spaces = raw.get("space") if isinstance(raw, dict) else None
        # One mark character and, per known variety, a space made only of space characters.
        if not isinstance(mark, str) or len(mark) != 1 or not isinstance(spaces, dict) or not all(
                k in known and isinstance(v, str) and all(c in _SPACES for c in v) for k, v in spaces.items()):
            raise RulesError(f"{at}: must be {{mark: one character, space: {{variety: spaces}}}}")
        punctuation.append((mark, dict(spaces)))
    stop_raw = data.get("stoplist", {})
    # The stop list is {word: why}: the reason sits beside the word it excludes.
    if not isinstance(stop_raw, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in stop_raw.items()):
        raise RulesError(f"{where}.stoplist: must map a word to the reason it is excluded")
    phrases = _text_list(data.get("protected_phrases", []), f"{where}.protected_phrases")
    rules = LanguageRules(code, varieties, match, tuple(pairs), post, tuple(punctuation),
                          frozenset(k.lower() for k in stop_raw), phrases)
    # Build every direction now: a broken row fails the load, not a later run.
    rules.all_rule_sets()
    return rules


@lru_cache(maxsize=8)
def load_language_rules(language: str, path: Path | None = None) -> LanguageRules:
    """The rule file of *language* (``pt``), parsed and checked once per process.

    Raises KeyError for a language with no rule file and RulesError for an
    unreadable or broken file (an unreadable file must not mean "no rules").
    """
    code = language_of(language)
    # Only the languages listed in RULE_FILES have tables; English has its own loader.
    if path is None:
        path = _HERE / RULE_FILES[code]
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RulesError(f"cannot read {Path(path).name}: {exc}") from exc
    if not isinstance(data, dict):
        raise RulesError("rules: top level must be an object")
    return parse_language_rules(data, code)


def rule_set_for(base: str, target: str) -> RuleSet:
    """The rule set from *base* to *target* of one language (``pt-BR`` -> ``pt-PT``)."""
    # Two languages can never share a rule set.
    if language_of(base) != language_of(target):
        raise ValueError(f"{base!r} and {target!r} are different languages")
    return load_language_rules(language_of(base)).rule_set(base, target)
