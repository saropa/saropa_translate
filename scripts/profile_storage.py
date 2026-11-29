#!/usr/bin/env python3
"""Entry point: profile candidate folders and recommend where engines and the cache go.

Measures sequential read/write, small random read and fsync latency with
temporary files in a new probe folder per candidate (always removed), then
prints a table and one recommendation for engine model files and one for the
cache / translation memory, and saves a JSON report under ``reports/``.
``--list`` and ``--dry-run`` write nothing. Moves nothing, changes no setting.
Library code: ``scripts/.shared/hub/storage.py``. ``scripts/.shared`` goes on
sys.path because a dot-prefixed folder is not an importable package.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / ".shared"))
from hub import storage  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(storage.main(sys.argv[1:]))
