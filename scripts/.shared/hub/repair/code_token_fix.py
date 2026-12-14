"""Restore code text a translation damaged, from the English (``restore_code_name``, ``restore_command_words``).

Both repairs copy code text from English; they never invent it and never change a word of prose.

* ``restore_code_name``: a file name or identifier English writes (``model_registry.json``) that the value wrote
  with extra letters glued on (``modèle_tracked_model_registry.json``) is replaced by the English token. The
  result holds the token no more often than English does. Words glued on are lost, so it is marked for review.
* ``restore_command_words``: a command line English shows (``python scripts/translate.py models table``) whose
  last words the value translated (``models الجدول``) is put back word for word. The command head
  (``python scripts/translate.py``) must occur as often in the value as in English, so each damaged command is
  matched with its English one by order, and a translated word is replaced only by the English word in its slot.
"""
from __future__ import annotations

import re
from collections import Counter

from hub.validate import ValidateContext

from . import rule_common
from .fixes import NO_SAFE_FIX, Fix, NoFix

# repair.v1 kinds.
CODE_NAME = "restore_code_name"
COMMAND_WORDS = "restore_command_words"

# A code token English writes: letters or digits joined by dots or underscores, with at least one of them.
_CODE_TOKEN = re.compile(r"[A-Za-z0-9]+(?:[._][A-Za-z0-9]+)+")
# A value word: everything up to whitespace or a bracket or quote around it.
_VALUE_WORD = re.compile(r"[^\s()\[\]{}\"'،,;:؛]+")
# A character that can be glued onto a code name by damage (letters, digits, underscore; never '.', '/' or '\\').
_GLUE = re.compile(r"\w")
# A command line of English: optional python, a .py file, then lowercase word arguments.
_COMMAND = re.compile(r"(?:python\s+)?[\w./\\-]+\.py(?:\s+[a-z][\w-]*)*")
# A word of a non-Latin script (letters, none of them ASCII), and a Latin word.
_FOREIGN_WORD = re.compile(r"(?:(?![A-Za-z])[^\W\d_])+")
_LATIN_WORD = re.compile(r"[A-Za-z][\w-]*")


def code_name_fix(english: str, value: str, ctx: ValidateContext) -> Fix:
    """Damaged code names in *value* replaced by English's; NoFix when none is damaged."""
    names = {t for t in _CODE_TOKEN.findall(english) if len(t) >= 6}
    edits: list[tuple[int, int, str]] = []
    for word in _VALUE_WORD.finditer(value):
        text = word.group(0)
        for name in names:
            at = text.find(name)
            if at < 0:
                continue
            # Fix: the whole word used to be replaced, and _VALUE_WORD does not stop at '.', '/' or '\\', so a
            # correct 'scripts/model_registry.json.' (path before, sentence dot after) was cut down to the bare
            # name. Only the run of word characters glued to the name is damage; a separator beside it is not.
            lo, hi = at, at + len(name)
            while lo > 0 and _GLUE.match(text[lo - 1]):
                lo -= 1
            while hi < len(text) and _GLUE.match(text[hi]):
                hi += 1
            if (lo, hi) != (at, at + len(name)):
                edits.append((word.start() + lo, word.start() + hi, name))
                break
    if not edits:
        raise NoFix(NO_SAFE_FIX)
    after = value
    for start, end, name in reversed(edits):
        after = after[:start] + name + after[end:]
    # More copies of a name than English has would mean the match was not the damaged one.
    if any(after.count(n) > english.count(n) for n in names):
        raise NoFix(NO_SAFE_FIX)
    return rule_common.diff_fix(CODE_NAME, value, after)


def command_words_fix(english: str, value: str, ctx: ValidateContext) -> Fix:
    """Translated command words of *value* put back from English; NoFix when no command is damaged."""
    commands = [m.group(0) for m in _COMMAND.finditer(english)]
    # The head of a command: everything up to and including the .py file.
    heads = [re.match(r"(?:python\s+)?[\w./\\-]+\.py", c).group(0) for c in commands]
    edits: list[tuple[int, int, str]] = []
    for head in set(heads):
        mine = [c for c, h in zip(commands, heads) if h == head]
        pattern = re.compile(r"(?<![\w/.-])" + r"\s+".join(re.escape(p) for p in head.split()) + r"(?![\w/.-])")
        found = list(pattern.finditer(value))
        # A head the value does not repeat as often as English cannot be paired by order.
        if len(found) != len(mine):
            continue
        for command, hit in zip(mine, found):
            args = command[len(head):].split()
            pos = hit.end()
            local: list[tuple[int, int, str]] = []
            for arg in args:
                nxt = re.compile(r"\s+").match(value, pos)
                if nxt is None:
                    local = []
                    break
                word = _LATIN_WORD.match(value, nxt.end())
                if word is not None and word.group(0) == arg:
                    pos = word.end()
                    continue
                foreign = _FOREIGN_WORD.match(value, nxt.end())
                # A translated word in an English word's slot: put the English word back.
                if foreign is not None and word is None:
                    local.append((foreign.start(), foreign.end(), arg))
                    pos = foreign.end()
                    continue
                # Another Latin word or something else: this is not the damage this rule knows.
                local = []
                break
            edits += local
    if not edits:
        raise NoFix(NO_SAFE_FIX)
    after = value
    for start, end, text in sorted(edits, reverse=True):
        after = after[:start] + text + after[end:]
    # Each English command must now stand in the value as often as in English.
    if any(after.count(c) < Counter(commands)[c] for c in set(commands)):
        raise NoFix(NO_SAFE_FIX)
    return rule_common.diff_fix(COMMAND_WORDS, value, after)
