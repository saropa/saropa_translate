"""Shared launcher for the i18n commands of ``scripts/translate.py``.

Layout rule (Saropa ``.shared`` convention, same as contacts/scripts/.shared):
``scripts/`` holds only the ``translate.py`` and ``build.py`` entry points and a README;
library modules and command files live in ``scripts/.shared/``. A dot-prefixed folder is not an importable package name,
so callers put the folder on ``sys.path`` and import modules flat.

``run_i18n(name)`` runs ``scripts/.shared/i18n/<name>.py`` exactly as if it
had been started directly (``__name__ == "__main__"``), so each module's own
CLI, flags and gates (target_paths) apply unchanged.
"""
from __future__ import annotations

import runpy
import sys
from pathlib import Path

SHARED_DIR = Path(__file__).resolve().parent
I18N_DIR = SHARED_DIR / "i18n"


def run_i18n(name: str) -> int:
    """Run one i18n module as ``__main__``; returns its exit code."""
    path = I18N_DIR / f"{name}.py"
    if not path.is_file():
        sys.stderr.write(f"launch: {path} not found\n")
        return 1
    # The modules import their siblings by bare name.
    if str(I18N_DIR) not in sys.path:
        sys.path.insert(0, str(I18N_DIR))
    # argparse reads sys.argv; keep the caller's flags, name the real module.
    sys.argv = [str(path), *sys.argv[1:]]
    try:
        runpy.run_path(str(path), run_name="__main__")
    except SystemExit as exc:
        # Modules end with sys.exit(main()); translate that into a return code.
        code = exc.code
        return code if isinstance(code, int) else (0 if code is None else 1)
    return 0
