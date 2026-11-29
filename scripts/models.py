#!/usr/bin/env python3
"""Entry point: model licenses, preference table and model choice (plan 5.11).

Runs ``scripts/.shared/hub/models/models_cli.py``. Library code lives in
``scripts/.shared/`` per the Saropa ``.shared`` convention; a dot-prefixed
folder is not an importable package, so the module folder goes on sys.path
and its modules import flat.

Usage:
    py -3 scripts/models.py table [--use commercial] [--territory EU] [--json] [--wide]
    py -3 scripts/models.py learn [--models-dir D:\\path\\to\\ollama\\models]
    py -3 scripts/models.py learn --license-file LICENSE.txt --model hy-mt2-7b
    py -3 scripts/models.py fetch-license --model hy-mt2-7b --url https://...   (network, explicit only)
    py -3 scripts/models.py choose index-translate-9b [--version Q4_K_M]
    py -3 scripts/models.py selection

Starts, calls and pulls no model; reads the Ollama store as files only.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / ".shared" / "hub" / "models"))
from models_cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
