"""Fixture for test_l10n_hardcoded: a module that prints raw UI text (never imported)."""
import argparse
import sys

from hub.l10n import t


def main(name):
    """Each call below is one case of the check."""
    parser = argparse.ArgumentParser(description="Measure the folders")
    parser.add_argument("--out", help="where the report goes")
    print("Scan finished for", name)
    print(f"Found {name} problems")
    sys.stderr.write("could not read the file\n")
    print(t("cli.done", name=name))
    print("-" * 40)
    print(f"{name}: {name}")
    print("{}".format(name))
    print('{"schema": "x"}')  # l10n-ignore: machine-readable JSON for scripts
    raise SystemExit("stopped by the user")
