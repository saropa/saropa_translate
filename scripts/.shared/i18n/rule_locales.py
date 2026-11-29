"""Keep rule-made English locales out of machine translation runs (WS24).

en-GB, en-AU, en-NZ, en-IE and en-CA are made from the US English source by
fixed spelling rules (``translate.py variants``, ``hub.variants.english``).
A model must never translate them: it would rewrite wording the rules keep,
and it would spend a run on text that costs nothing to make. Every
translation entry point passes its locale list through ``drop_rule_locales``.

The hub lives in ``scripts/.shared/hub``; this folder is ``scripts/.shared/i18n``,
so ``scripts/.shared`` goes on ``sys.path`` to import it (dot-prefixed folders
are not packages; see the hooks and commands folders for the same pattern).
"""
from __future__ import annotations

import sys
from collections.abc import Iterable
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[1]
# Added at the end so the i18n folder's own flat modules keep priority.
if str(_SHARED) not in sys.path:
    sys.path.append(str(_SHARED))

from hub.variants.english import is_rule_locale  # noqa: E402  (after sys.path setup)


def drop_rule_locales(locales: Iterable[str]) -> tuple[list[str], list[str]]:
    """Split *locales* into (to translate, skipped because the rules make them), order kept."""
    keep: list[str] = []
    skipped: list[str] = []
    for tag in locales:
        # Any casing or separator (en-gb, en_GB) is the same rule-made locale.
        (skipped if is_rule_locale(tag) else keep).append(tag)
    return keep, skipped
