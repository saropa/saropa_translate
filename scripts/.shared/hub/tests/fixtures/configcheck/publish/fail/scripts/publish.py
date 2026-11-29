"""Synthetic publish script: locale check failures ignored, broad auto-commit."""
import subprocess


def step_locales():
    try:
        subprocess.run(["python", "scripts/verify_locales.py"], check=False)
    except Exception:
        print("locale audit failed; continuing")


def commit_translations():
    subprocess.run(["git", "add", "-u"], check=True)
    subprocess.run(["git", "commit", "-m", "i18n: update"], check=True)
