"""Synthetic verifier: disk listing compared with the expected list."""
from pathlib import Path

L10N_DIR = Path("l10n")
EXPECTED_LOCALES = ("de", "fr", "pt-br", "zh-tw")


def missing():
    found = {p.stem.split(".")[-1] for p in L10N_DIR.glob("bundle.l10n.*.json")}
    return sorted(set(EXPECTED_LOCALES) - found)
