"""Synthetic publish script: locale check must pass, only written files staged."""
import subprocess
import sys


def step_locales():
    subprocess.run([sys.executable, "scripts/verify_locales.py"], check=True)


def commit_translations(written):
    # Never git add -A or -u here: that stages unrelated work.
    subprocess.run(["git", "add", "--", *written], check=True)
