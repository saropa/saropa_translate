"""The catalog key: the one place the hash scheme lives.

saropa.com keys every catalog segment by ``md5`` of its whitespace-collapsed
English text, first 12 hex digits. Every translation memory entry on disk is
filed under such a key, so this function must stay byte-identical to the
site's own ``make_key`` (``scripts/modules/i18n/i18n_extract.py``): a single
changed key orphans the stored translation and forces a re-translation.
``test_site_keys.py`` pins it against the site's own function.
"""
from __future__ import annotations

import hashlib

# Hex digits kept from the digest; the site's catalogs and TM files use exactly this many.
KEY_LENGTH = 12


def normalize(text: str) -> str:
    """Collapse every whitespace run to one space and trim: the text the key is made from.

    HTML renders whitespace runs as one space, so spacing differences must not fork keys.
    """
    return " ".join(text.split())


def make_key(text: str) -> str:
    """The catalog key of *text*: ``md5(normalize(text))[:12]``.

    ``md5`` is used as an identifier hash, not for security; the scheme is fixed by the existing TM files.
    """
    return hashlib.md5(normalize(text).encode("utf-8")).hexdigest()[:KEY_LENGTH]  # noqa: S324 - identifier, not security
