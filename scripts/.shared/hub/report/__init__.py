"""Reports and dashboard data from the audit JSON (WS08; hub plan 10; contracts C5, C11-C17).

``render(audit, fmt, out)`` writes Markdown, CSV, JSON or the static HTML
report. The view models (``c5_views``, ``levels``, ``quality``,
``config_views``, ``ops_views``) and the ``report-data.v1`` bundle
(``bundle``) are what the dashboard pages in ``dashboard/`` render, in the
static report now and from the daemon (WS11) and the VS Code webview (WS13)
later. Number rules (plan 4.4: never rounded up to 100%) are in ``numbers``.

Import it qualified (``from hub import report``): ``scripts/bench_report.py``
is the benchmark's report and is a different thing.
"""
from __future__ import annotations

from . import (
           bundle,
           c5_views,
           config_views,
           html_out,
           levels,
           numbers,
           ops_views,
           quality,
           text_out,
)
from .bundle import Extras
from .render import FILES, FORMATS, RenderError, render

__all__ = ["FILES", "FORMATS", "Extras", "RenderError", "bundle", "c5_views", "config_views", "html_out", "levels",
           "numbers", "ops_views", "quality", "render", "text_out"]
