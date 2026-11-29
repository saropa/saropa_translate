#!/usr/bin/env python3
"""Entry point: the ``saropa-translate`` hub command (WS07; hub plan 6.8).

No subcommand prints read-only status (owner ruling R3). Subcommands come
from ``scripts/.shared/hub/cli/`` (``status``, ``audit``, ``scan``,
``findings``, ``doctor``, ``settings`` and those other workstreams add).
Audit, scan and doctor are read only and need no daemon, model or Ollama.

Usage:
    py -3 scripts/saropa_translate.py
    py -3 scripts/saropa_translate.py audit <project>
    py -3 scripts/saropa_translate.py findings list --format md
"""
from __future__ import annotations

import sys
from pathlib import Path

# Library code lives in scripts/.shared (repo convention, scripts/README.md).
sys.path.insert(0, str(Path(__file__).resolve().parent / ".shared"))

from hub.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
