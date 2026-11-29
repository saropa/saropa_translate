#!/usr/bin/env python3
"""Entry point: Scan a target's catalogs for garbage values. Needs SAROPA_TRANSLATE_TARGET or --root.

Runs ``scripts/.shared/i18n/check_locale_garbage.py`` as ``__main__`` (flags are that
module's). Library code lives in ``scripts/.shared/`` per the Saropa
``.shared`` convention; that folder goes on sys.path because a dot-prefixed
folder is not an importable package.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / ".shared"))
from launch import run_i18n  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(run_i18n("check_locale_garbage"))
