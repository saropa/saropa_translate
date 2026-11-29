#!/usr/bin/env python3
"""Build the extension's test bundles from the hub's own report fixtures (WS13 tasks 2-4, 7).

Why: the extension tests must feed the dashboard pages the exact
``report-data.v1`` shape the Python core builds, without running Python in
the Node tests. This script runs the real ``hub.report.bundle.build`` over the
synthetic WS08 fixtures (``scripts/.shared/hub/tests/fixtures/report``) and
writes two files next to the tests:

* ``test/fixtures/report-static.json``: the read-only bundle (task 3 fallback);
* ``test/fixtures/report-live.json``: the same data in live mode (level
  actions and the per-string list are present only in live mode);
* ``media/error-bundle.json``: the error-state bundle the extension shows
  when no report can be read at all (shipped with the extension).

Run it after a change to the hub report views (from the repository root):

    python3 extension/test/make_fixtures.py

It reads only tracked fixtures and the tracked model table; it writes only
the three files above. No model, network or project is touched.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SHARED = REPO / "scripts" / ".shared"
FIXTURES = SHARED / "hub" / "tests" / "fixtures" / "report"
OUT = REPO / "extension" / "test" / "fixtures"
MEDIA = REPO / "extension" / "media"
# Guarded so running twice in one interpreter does not stack path entries.
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))

from hub.models import model_registry  # noqa: E402
from hub.report import bundle, config_views, quality  # noqa: E402

# A fixed time so the generated files do not change between runs.
GENERATED_AT = "2026-11-29T12:00:00Z"


def load(name: str):
    """One WS08 report fixture."""
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def extras() -> bundle.Extras:
    """Every optional page input, so each reporting and configuration page has data."""
    config = config_views.config_view(load("settings_view.json"), ui_locales=["en", "fr"])
    models = quality.models_view(model_registry.load_registry(), quality.default_source(),
                                 config.get("model_selection"))
    return bundle.Extras(levels=load("levels.json"), models=models, config=config, jobs=load("jobs.json"),
                         profile=load("profile.json"), setup_items=load("setup_items.json"))


def write(path: Path, data: dict) -> None:
    """One JSON file, sorted and LF-terminated so a rerun gives the same bytes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8",
                    newline="\n")
    print(f"wrote {path.relative_to(REPO)}")


def main() -> int:
    """Write the bundles; 0 on success."""
    audit = load("audit_populated.json")
    for mode in (bundle.STATIC, bundle.LIVE):
        data = bundle.build(audit, mode=mode, extras=extras())
        # The fixture audit has a time; the fixed one only fills a gap so reruns match.
        data["generated_at"] = data["generated_at"] or GENERATED_AT
        write(OUT / f"report-{mode}.json", data)
    # The error text is filled in by the extension (fallback.errorBundle) with the real reason.
    write(MEDIA / "error-bundle.json", bundle.build(None, audit_error=""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
