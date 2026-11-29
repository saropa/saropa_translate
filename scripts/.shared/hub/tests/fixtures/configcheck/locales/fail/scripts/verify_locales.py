"""Synthetic verifier: locales come from the bundle files on disk."""
from pathlib import Path

L10N_DIR = Path("l10n")


def found():
    return [p.stem for p in sorted(L10N_DIR.glob("bundle.l10n.*.json"))]
