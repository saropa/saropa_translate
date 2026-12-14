"""Latin text that is correct inside a translated value: code, command words, placeholders and kept terms.

Fix (analysis ``docs/analysis/more_auto_fixes.md`` classes 7 and 8): the checks for English left untranslated
(``english.leftover``) and for the wrong script (``script.wrong``) read every Latin word as English. A correct
Arabic or French sentence around ``translate.py llamacpp install`` or ``--accept-finding`` was flagged, because
the command, its flags and its file name stay Latin by design. ``blank`` removes exactly that text from both
sides before the checks count words or letters, and nothing else.

Every exemption is narrow so it cannot hide a real defect:

* a code chunk of the value is exempt only when the English holds the same chunk byte for byte;
* a value that mangles a code chunk or a command (``modele_tracked_model_registry.json``, a translated
  subcommand) is not exempted at all, so the checks judge it as before;
* command words are exempt only as a short lowercase run that is identical in English and value and sits next
  to a code token (or leads into a placeholder after a colon), never an ordinary word on its own.
"""
from __future__ import annotations

import re
from functools import lru_cache

from hub.spans import brand_list

# A maximal run of ASCII code characters. Non-ASCII letters end it, so "و--remove" yields "--remove".
_CHUNK = re.compile(r"[A-Za-z0-9_*@./\-]+")
# Placeholders and angle-bracket values such as <id> or {name}: blanked, never counted as words.
_PLACEHOLDER = re.compile(r"\{[^{}]*\}|<[A-Za-z][^<>\s]*>")
# Edge punctuation that is not part of a word or token ("install)." keeps "install"); the colon stays so a token
# ending in one is never read as a command word.
_EDGE = ".,;()[]\"'“”«»،؛"
# A tool named in words and then by its file, "Services (services.msc)": the name is the file's stem, not prose.
_NAMED_BY_FILE = re.compile(r"(?i)\b([A-Za-z]{4,})(?=\s*\(\s*\1\.\w+\s*\))")
_COMMAND_WORD = re.compile(r"[a-z][a-z0-9]*")
# Audit fix: English function words are never command words. "in pubspec.yaml" sits identically in the English and
# in a Japanese value that kept the English "in", so the shared-command rule blanked the "in" with the file name
# and the untranslated word disappeared from every check. script.py reads this same list to flag such a word.
FUNCTION_WORDS = frozenset({"in", "to", "for", "and", "the", "of", "or", "on", "with", "from", "by", "is", "are",
                            "not", "as", "at", "an", "be", "if", "no"})
# Longest run of command words that is exempted ("brew install", "launchctl setenv").
_MAX_RUN = 3


def _is_code_chunk(chunk: str) -> bool:
    """True for a flag, file name, identifier or path: it has ``--``, ``_``, ``/``, ``@`` or a dot between characters."""
    if chunk.startswith("--") and len(chunk) > 2:
        return True
    if chunk.startswith(".") and len(chunk) > 1 and chunk[1].isalnum():
        return True
    # A dot, slash, at-sign or underscore between two word characters: services.msc, a/b, python@3.14, key_scan.
    return re.search(r"[A-Za-z0-9*][._/@][A-Za-z0-9*]", chunk) is not None


def kept_terms(project: str | None = None) -> tuple[str, ...]:
    """Terms that stay Latin in any sentence: the shared brand list (parser scope) plus its kept scope.

    One list for every check (plan decision 8): a brand or product word the parser protects is never English
    left untranslated, and neither are the technical words of the kept scope.
    """
    return tuple(dict.fromkeys(brand_list.effective(brand_list.SCOPE_PARSER, project=project)
                               + brand_list.effective(brand_list.SCOPE_KEPT, project=project)))


def code_chunks(text: str) -> list[str]:
    """The code chunks of *text* (flags, file names, identifiers), trailing sentence punctuation removed."""
    out = []
    for m in _CHUNK.finditer(text):
        chunk = m.group(0).rstrip(".-")
        if chunk and _is_code_chunk(chunk):
            out.append(chunk)
    return out


@lru_cache(maxsize=64)
def _terms_pattern(terms: tuple[str, ...]):
    """One compiled pattern for the kept terms, longest first, or None when there are none."""
    if not terms:
        return None
    ordered = sorted(terms, key=len, reverse=True)
    # Unicode-aware edges: "llama" inside another letter run (Spanish "llamada") is not the term.
    return re.compile(r"(?<![^\W_])(?:" + "|".join(re.escape(t) for t in ordered) + r")(?![^\W_])")


def _blank_chunks(text: str, allowed: set[str]) -> str:
    """*text* with every code chunk that is in *allowed* replaced by a space (same chunk reading as code_chunks)."""
    def repl(m: re.Match) -> str:
        raw = m.group(0)
        chunk = raw.rstrip(".-")
        return " " + raw[len(chunk):] if chunk in allowed else raw
    return _CHUNK.sub(repl, text)


def _tokens(text: str, anchors: set[str]) -> list[tuple[str, bool, bool, bool]]:
    """Whitespace tokens as (token, is_code, is_placeholder, is_command_word).

    A token is code when it holds an anchor chunk, a placeholder when it holds one, and a command word when it is
    a lowercase ASCII word with no colon (the colon makes it a label such as "domain:", never a command).
    """
    out = []
    for raw in text.split():
        is_code = any(c in anchors for c in code_chunks(raw))
        is_ph = _PLACEHOLDER.search(raw) is not None
        word = raw.strip(_EDGE)
        is_cmd = (not is_code and not is_ph and ":" not in raw and "：" not in raw
                  and word not in FUNCTION_WORDS and _COMMAND_WORD.fullmatch(word) is not None)
        out.append((raw, is_code, is_ph, is_cmd))
    return out


def _groups(tokens: list[tuple[str, bool, bool, bool]]) -> list[tuple[tuple[str, ...], list[int]]]:
    """Runs of one to three command words next to a code token, or leading into a placeholder after a colon.

    Returns (words, token indexes). A placeholder neighbor alone does not anchor a run (``{tag} locale
    {locale}:`` is a label, not a command); a run must follow the start of the text or a colon token to
    count as a command before a placeholder.
    """
    out = []
    i, n = 0, len(tokens)
    while i < n:
        if not tokens[i][3]:
            i += 1
            continue
        j = i
        while j < n and tokens[j][3]:
            j += 1
        size = j - i
        before_code = i > 0 and tokens[i - 1][1]
        after_code = j < n and tokens[j][1]
        after_ph = j < n and tokens[j][2]
        after_colon = i == 0 or ":" in tokens[i - 1][0] or "：" in tokens[i - 1][0]
        if size <= _MAX_RUN and (before_code or after_code or (after_ph and after_colon)):
            words = tuple(tokens[k][0].strip(_EDGE) for k in range(i, j))
            out.append((words, list(range(i, j))))
        i = j
    return out


def _mangled(en_groups, v_tokens, v_groups) -> bool:
    """True when the value starts an English command run next to code but does not finish it.

    ``models table`` that became ``models <translated word>``: the first English word is still there beside a
    code token, the run is not. The command no longer runs, so nothing of the value is exempted.
    """
    v_sets = {g for g, _ in v_groups}
    for words, _ in en_groups:
        if len(words) < 2 or words in v_sets:
            continue
        for g, idx in v_groups:
            if g[0] == words[0]:
                return True
        # The shortened run may have no group left at all: look for the first word beside a code token.
        for k, (raw, _c, _p, is_cmd) in enumerate(v_tokens):
            if is_cmd and raw.strip(_EDGE) == words[0]:
                near = (k > 0 and v_tokens[k - 1][1]) or (k + 1 < len(v_tokens) and v_tokens[k + 1][1])
                if near:
                    return True
    return False


def blank(english: str, value: str, terms: tuple[str, ...] = (), raw_english: str | None = None,
          raw_value: str | None = None) -> tuple[str, str]:
    """(english, value) with the correct Latin text removed: code, shared commands, placeholders, kept terms.

    *english* and *value* are the texts to clean (the checks pass the translatable runs, where placeholders are
    already gone). *raw_english* and *raw_value* are the full strings: commands are found there, because a
    placeholder next to a command ("ollama pull {tag}") shows only in the full string. Without them the texts
    themselves are read. A value that mangles a code chunk or a command is returned judged in full: only its
    placeholders are blanked, so a broken command keeps counting against it.
    """
    det_en = english if raw_english is None else raw_english
    det_val = value if raw_value is None else raw_value
    en_code = set(code_chunks(det_en))
    # A value chunk that wraps an English chunk without equalling it is that chunk mangled (extra letters stuck on).
    mangled = any(c not in en_code and any(e in c for e in en_code) for c in code_chunks(det_val))
    shared_words: set[str] = set()
    if not mangled:
        e_tokens, v_tokens = _tokens(det_en, en_code), _tokens(det_val, en_code)
        e_groups, v_groups = _groups(e_tokens), _groups(v_tokens)
        if _mangled(e_groups, v_tokens, v_groups):
            mangled = True
        else:
            # A run counts only when English and value hold the very same words.
            shared = {g for g, _ in e_groups} & {g for g, _ in v_groups}
            shared_words = {w for g in shared for w in g}
    if mangled:
        return _PLACEHOLDER.sub(" ", english), _PLACEHOLDER.sub(" ", value)
    out = []
    pattern = _terms_pattern(terms)
    # Audit fix: a code chunk is taken out of the English only when the value holds it too. "show/hide" in
    # "click to show/hide code markers" is two plain words the value translated; blanking it from the English
    # alone shrank the word count and pushed a correct Korean sentence over the leftover share.
    val_code = set(code_chunks(det_val))
    for text, anchors in ((english, en_code & val_code), (value, en_code)):
        # Only a text that holds code is read for a tool named by its file (the file is blanked below).
        text = _NAMED_BY_FILE.sub(" ", text) if en_code else text
        text = _blank_chunks(_PLACEHOLDER.sub(" ", text), anchors)
        # Shared command words go by whole token, so "pull" in "pull request" of another sentence is not touched
        # unless the same word is a shared command; the token must also be a lowercase ASCII word.
        text = " ".join(t for t in text.split() if t.strip(_EDGE) not in shared_words)
        if pattern is not None:
            text = pattern.sub(" ", text)
        out.append(text)
    return out[0], out[1]
