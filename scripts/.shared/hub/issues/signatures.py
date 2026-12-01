"""The identity of an issue: which check found what, where.

An issue's signature is the first 16 hex characters of SHA-256 over the
UTF-8 bytes of ``source``, ``rule``, ``locale``, ``resource`` and ``key``
joined with U+001F (the separator ``project-check.v1`` uses for problem ids,
chosen because it cannot appear in a path, a key or a language tag, so two
different issues can never join to the same text). A part that does not
apply is the empty string. The same finding gives the same signature on
every check, which is what lets the tool recognize it instead of raising a
new issue.
"""
from __future__ import annotations

import hashlib

# Where an issue comes from (the ``source`` column). One place, so the sync,
# the CLI and the tests agree on the ids.
TEXTS = "texts"        # translation problems, one issue per (check kind, language)
SETTINGS = "settings"  # project settings rules (configcheck rule ids, ``--doctor``)
UNUSED = "unused"      # English texts no code uses, one issue per English file
EXTRA = "extra"        # keys a language file holds that English lacks, one issue per language
SAVED = "saved"        # the old tool's bad saved translations, one issue per project
MANUAL = "manual"      # added by a person, naming one text
AUTO_SOURCES = (TEXTS, SETTINGS, UNUSED, EXTRA, SAVED)
SOURCES = (*AUTO_SOURCES, MANUAL)

# Fixed rule ids of the sources that have no rule of their own.
RULE_UNUSED = "unused"
RULE_EXTRA = "extra_key"
RULE_SAVED = "bad_saved"
RULE_MANUAL = "manual"

# U+001F: the problem-id separator of project-check.v1 (see the module text).
SEP = "\x1f"
HEX = 16


def signature(source: str, rule: str, locale: str = "", resource: str = "", key: str = "") -> str:
    """16 hex of SHA-256 over the five parts joined with U+001F (see the module text)."""
    text = SEP.join((source, rule, locale or "", resource or "", key or ""))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:HEX]
