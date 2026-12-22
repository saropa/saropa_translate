"""The "changed only the targeted span" guard of the rule repairs, and the structure checks every result must pass.

Why it exists: the 59 rule repairs each build the whole new value, so a bug in one rule could rewrite more than its
stated span and still pass the validators (a hard-finding-free value that is merely different). This module looks
at the old and the new value only, never at the rule's own code, and refuses a result whose difference is not the
shape the rule promises:

* ``remove_extra_placeholder``: one deletion holding the extra placeholder, plus at most a capital-letter change
  of the first word left over (the rule restores English's capital after cutting a leading count);
* ``append_label_placeholder``: text added at the very end, made only of placeholders and punctuation;
* ``restore_brand_term``: one word of the table's generic nouns replaced by a brand English holds;
* ``remove_extra_brand``: one deletion that is a brand;
* ``restore_label_infinitive``: edits inside the leading verb (or the leading ``Mise à jour`` phrase) only;
* ``remove_english_gloss``: deletions that are each a bracketed run of Latin words;
* ``restore_code_name``: replacements that put a piece of an English code token in place of a damaged word;
* ``restore_command_words``: replacements of non-Latin words by words English holds.

The structure checks need no language knowledge: no new double space, no new stray punctuation, no new edge
whitespace, brackets as balanced as before, no letters of a script neither the old value nor English uses, and no
word the old value, the English or the rule tables do not hold (a truncated or invented word).

Both functions return a short English reason for the log, or None when the result is fine.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from difflib import SequenceMatcher
from functools import lru_cache

from hub.spans import brand_list

from . import brand_fix, code_token_fix, fullwidth_fix, gloss_fix, label_tail_fix, label_verb_fix, placeholder_extra_fix, rule_common
from .fixes import _parse_pair

# One piece of text for the diff: a run of word characters, a run of whitespace, or one other character. Diffing
# pieces (not characters) keeps a replaced word one edit instead of a scatter of matching letters.
_PIECE = re.compile(r"\w+|\s+|[^\w\s]", re.UNICODE)
# A bare placeholder token and a letters-only word (digits and underscores split a word, so file names are checked
# by their parts).
_BRACE = re.compile(r"\{[^{}]*\}")
_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)
# A bracketed run of Latin words: the one thing the gloss rule may delete.
_LATIN_BRACKET = re.compile(r"[(（][A-Za-z][A-Za-z '\-]*[)）]")
# Punctuation that never follows or doubles up in a sound sentence (ellipsis is allowed through its own test).
_DOUBLED = re.compile(r"[,;:.،؛]{2}")
_SPACE_BEFORE = re.compile(r"\s[,.،؛]")
_LEADING_PUNCT = re.compile(r"^[,.;:)\]}،؛]")
_PAIRS = ("()", "[]", "{}")
# How many separate edits each rule may make in one value; more means the rule touched text it does not own.
_MAX_EDITS = {
    placeholder_extra_fix.EXTRA_PLACEHOLDER: 2,
    brand_fix.BRAND_RESTORE: 1,
    brand_fix.BRAND_REMOVE: 1,
    label_verb_fix.LABEL_INFINITIVE: 3,
    gloss_fix.REMOVE_GLOSS: 4,
    # A value may hold several marks; each is one edit, and a few more than the other rules is still one defect.
    fullwidth_fix.NORMALIZE_FULLWIDTH: 8,
    code_token_fix.CODE_NAME: 4,
    code_token_fix.COMMAND_WORDS: 6,
}


def _edits(before: str, after: str) -> list[tuple[int, int, str, str]]:
    """The differing runs of *before* and *after* as ``(start, end, removed, inserted)``, offsets in *before*."""
    old, new = _PIECE.findall(before), _PIECE.findall(after)
    # Offsets of each old piece, so an opcode over pieces becomes a character range.
    at = [0]
    for piece in old:
        at.append(at[-1] + len(piece))
    out = []
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag != "equal":
            out.append((at[i1], at[i2], "".join(old[i1:i2]), "".join(new[j1:j2])))
    return out


def _scripts(text: str) -> set[str]:
    """The scripts (first word of the Unicode name) of the letters of *text*."""
    return {unicodedata.name(ch, "X").split()[0] for ch in text if ch.isalpha()}


@lru_cache(maxsize=1)
def _table_words() -> frozenset[str]:
    """Every word the per-language rule tables can put into a value (infinitives and their phrases), lower case.

    Fix: rebuilt from the tables on every row checked; the tables are read once (``rule_common.tables`` is
    cached), so the word set is built once too.
    """
    out: set[str] = set()
    for key, table in rule_common.tables()["label_infinitive"].items():
        if key == "_about":
            continue
        out |= {w.lower() for w in table["words"].values()}
        out |= {w.lower() for _, new in table["phrases"] for w in _WORD.findall(new)}
    return frozenset(out)


@lru_cache(maxsize=1)
def _noun_words() -> frozenset[str]:
    """Every generic tool noun of the per-language table, lower case (built once, as ``_table_words``)."""
    return frozenset(n.lower() for group in rule_common.tables()["brand_nouns"].values()
                     if isinstance(group, list) for n in group)


def structure_violation(english: str, before: str, after: str) -> str | None:
    """The structural defect a rule result introduced (None when it has none).

    Only defects the old value did not already have count: the repair is not blamed for damage that was there.
    """
    if re.search(r"\s{2,}", after) and not re.search(r"\s{2,}", before):
        return "a double space was introduced"
    # Whitespace at an edge that the old value did not have (a deletion or an append left a stray space).
    if (after[:1].isspace() and not before[:1].isspace()) or (after[-1:].isspace() and not before[-1:].isspace()):
        return "whitespace was left at an edge"
    if _DOUBLED.search(after.replace("...", "")) and not _DOUBLED.search(before.replace("...", "")):
        return "doubled punctuation was introduced"
    if _SPACE_BEFORE.search(after) and not _SPACE_BEFORE.search(before):
        return "a space was left before a comma or full stop"
    if _LEADING_PUNCT.search(after) and not _LEADING_PUNCT.search(before):
        return "the text now starts with punctuation"
    # A comma or semicolon at the very end that neither the old value nor the English ends with is a cut-off clause.
    ends = after.rstrip()[-1:]
    if ends in ",;،؛" and ends not in (before.rstrip()[-1:] + english.rstrip()[-1:]):
        return "the text now ends with a comma or semicolon"
    for opener, closer in _PAIRS:
        # Balance is compared with the old value: a text that was lopsided already stays as lopsided as it was.
        if after.count(opener) - after.count(closer) != before.count(opener) - before.count(closer):
            return f"brackets {opener}{closer} are no longer balanced"
    if not _scripts(after) <= (_scripts(before) | _scripts(english)):
        return "letters of a new script appeared"
    known = {w.lower() for w in _WORD.findall(before + " " + english)} | _table_words()
    unknown = sorted({w.lower() for w in _WORD.findall(after)} - known)
    if unknown:
        # A word in neither the old value, the English nor a rule table is truncated or invented.
        return "new word(s) not in the old value, the English or the tables: " + ", ".join(unknown)
    return None


def _case_only(removed: str, inserted: str) -> bool:
    """True when two pieces of text differ only in letter case."""
    return removed != inserted and removed.lower() == inserted.lower()


def _extra_placeholder(english: str, before: str, after: str, edits) -> str | None:
    """One deletion holding the extra placeholder, plus at most a capital letter after a leading deletion."""
    parts = []
    for start, end, removed, inserted in edits:
        # A leading count deleted and the next word capitalized are adjacent, so the diff reports them as one
        # replacement ("{count} le" becomes "Le"): split it back into the deletion and the capital letter.
        if inserted and removed.lower().endswith(inserted.lower()) and removed != inserted and start == 0:
            cut = len(removed) - len(inserted)
            parts += [(start, start + cut, removed[:cut], ""), (start + cut, end, removed[cut:], inserted)]
        else:
            parts.append((start, end, removed, inserted))
    deletes = [e for e in parts if not e[3]]
    others = [e for e in parts if e[3]]
    if len(deletes) != 1 or not _BRACE.search(deletes[0][2]):
        return "the deletion does not hold the extra placeholder"
    # The one allowed second edit: the first word left after a leading deletion gets English's capital.
    if others and not (len(others) == 1 and deletes[0][0] == 0 and _case_only(others[0][2], others[0][3])):
        return "an edit other than the deletion and a capital letter"
    return None


def _label_tail(english: str, before: str, after: str, edits) -> str | None:
    """Text added after the old value, made of placeholders and punctuation only."""
    head = before.rstrip()
    if not after.startswith(head) or len(after) <= len(head):
        return "the old value is not kept whole in front of the added text"
    added = after[len(head):]
    if not added.startswith(" ") or any(ch.isalnum() for ch in _BRACE.sub("", added)):
        return "the added text holds more than placeholders and punctuation"
    return None


def _brand_restore(english: str, before: str, after: str, edits, brands: Sequence[str] = ()) -> str | None:
    """One generic noun of the table replaced by a whole brand term that English holds."""
    (_, _, removed, inserted), = edits
    # Only a word the per-language table lists may leave: anything else is a word of the sentence.
    if removed.lower() not in _noun_words():
        return "the replaced text is not a generic tool noun of the table"
    # Fix: any substring of the English passed ("e" from "Saropa Translate"). The inserted text must be a whole
    # term of the effective brand list (the one the checks use) and the English must write it.
    if not inserted or inserted not in english or inserted.lower() not in {b.lower() for b in brands}:
        return "the inserted text is not a whole brand term of the brand list that the English holds"
    return None


def _brand_remove(english: str, before: str, after: str, edits) -> str | None:
    """One deletion of a brand with a space."""
    (_, _, removed, inserted), = edits
    if inserted or not removed.strip() or removed.strip() in english or removed.strip() not in before:
        return "the deletion is not one brand English does not have"
    return None


def _infinitive(english: str, before: str, after: str, edits) -> str | None:
    """Edits only inside the leading verb, or the leading phrase the table matched."""
    lead = 0
    for key, table in rule_common.tables()["label_infinitive"].items():
        if key == "_about":
            continue
        for old, _ in table["phrases"]:
            if before.startswith(old):
                lead = max(lead, len(old))
    if not lead:
        match = re.match(r"[^\W\d_]+", before)
        lead = match.end() if match else 0
    if any(end > lead for _, end, _, _ in edits):
        return "an edit lies beyond the leading verb"
    return None


def _gloss(english: str, before: str, after: str, edits) -> str | None:
    """Only deletions, each a bracketed run of Latin words."""
    for _, _, removed, inserted in edits:
        if inserted or not _LATIN_BRACKET.fullmatch(removed.strip()):
            return "an edit is not the deletion of a bracketed English gloss"
    return None


def _code_name(english: str, before: str, after: str, edits) -> str | None:
    """Only replacements that put a piece of an English code token where a longer damaged word stood."""
    for _, _, removed, inserted in edits:
        if not inserted or inserted not in english or inserted not in removed or inserted == removed:
            return "an edit is not a damaged code name restored from the English"
    return None


def _command_words(english: str, before: str, after: str, edits) -> str | None:
    """Only replacements of words with no Latin letter by a word of the English."""
    english_words = set(re.findall(r"[A-Za-z][\w-]*", english))
    for _, _, removed, inserted in edits:
        if inserted not in english_words or re.search(r"[A-Za-z]", removed):
            return "an edit is not a translated command word put back from the English"
    return None


def _fullwidth(english: str, before: str, after: str, edits) -> str | None:
    """Only fullwidth characters replaced by their ASCII twins, with at most the spaces the fullwidth glyph implied."""
    for _, _, removed, inserted in edits:
        # Every difference must start from a fullwidth character in the old text.
        if not fullwidth_fix.FULLWIDTH_PUNCT.search(removed):
            return "an edit is not a fullwidth mark replaced by ordinary punctuation"
        # Fix: fullwidth letters and digits (flagged by the same check) are repaired too, so the inserted text may
        # hold ASCII letters and digits; but only as the exact twins of what was removed. Comparing the twin text
        # (spaces ignored, since the rule may add the spacing the glyph implied) keeps any other word change out.
        twin = "".join(fullwidth_fix.ascii_twin_text(removed).split())
        if "".join(inserted.split()) != twin:
            return "an edit is not a fullwidth mark replaced by ordinary punctuation"
    return None


# The shape check of each rule kind. A kind without an entry is not a rule repair and is not judged here.
_SHAPES = {
    placeholder_extra_fix.EXTRA_PLACEHOLDER: _extra_placeholder,
    label_tail_fix.LABEL_TAIL: _label_tail,
    brand_fix.BRAND_RESTORE: _brand_restore,
    brand_fix.BRAND_REMOVE: _brand_remove,
    label_verb_fix.LABEL_INFINITIVE: _infinitive,
    gloss_fix.REMOVE_GLOSS: _gloss,
    fullwidth_fix.NORMALIZE_FULLWIDTH: _fullwidth,
    code_token_fix.CODE_NAME: _code_name,
    code_token_fix.COMMAND_WORDS: _command_words,
}


def violation(kind: str, english: str, before: str, after: str, locale: str = "", *,
              brands: Sequence[str] | None = None, project: str | None = None) -> str | None:
    """Why the repair *kind* of *before* into *after* changes more than its stated span; None when it does not.

    *brands* is the effective brand list of the row's project (the parser's scope, plus the project's own terms);
    when the caller gives none it is read for *project* here. Only ``restore_brand_term`` uses it.
    """
    shape = _SHAPES.get(kind)
    if shape is None:
        return None
    edits = _edits(before, after)
    if not edits:
        return "the repair changes nothing"
    # Fix: a rule that edits in more places than its shape has is rewriting text it does not own.
    if len(edits) > _MAX_EDITS.get(kind, 1):
        return f"{len(edits)} separate edits, more than this rule makes"
    if shape is _brand_restore:
        terms = brands if brands is not None else brand_list.effective(brand_list.SCOPE_PARSER, project=project)
        found = _brand_restore(english, before, after, edits, terms)
    else:
        found = shape(english, before, after, edits)
    # Fix: the fullwidth rule changes bracket balance by design (a lopsided "(...）" becomes "(...)"), so its result
    # is compared with the old value written with ASCII twins, which still exposes any spacing the rule added.
    base = fullwidth_fix.ascii_twin_text(before) if kind == fullwidth_fix.NORMALIZE_FULLWIDTH else before
    return found or structure_violation(english, base, after)
