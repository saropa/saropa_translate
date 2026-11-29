"""Synthetic l10n menu reproducing the audited pattern (drift advisor #1)."""
import argparse


def parse():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", default="3")
    return parser.parse_args()


def menu(gaps, stale, scope):
    default = "3" if gaps else ("5" if stale else "0")
    choice = prompt_choice("Choose an action", default=default)
    if choice == "1":
        run_audit()
    elif choice in ("3", "4"):
        run_translate_action(scope, confirmed=True)
    elif choice == "5":
        run_translate_action("upgrade", confirmed=True)
