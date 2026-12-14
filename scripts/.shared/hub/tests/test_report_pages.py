"""Dashboard page sources and the static HTML report (WS08 tasks 3, 4b, 8 and 11; UI rules).

Why these tests: the pages run in a browser and a VS Code webview, which
this suite cannot start (no subprocess, no browser). So the rules that can
be read from the source are checked here: well-formed HTML, colors only as
tokens, data only through ``data.js``, every string from the catalog, no
hard-coded percentages or language lists, and a static report that embeds
its data safely. Rendering in a real browser was checked in the cloud
session with a headless Chromium (recorded in the WS08 status log).
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import json  # noqa: E402
import re  # noqa: E402
import unittest  # noqa: E402
from html.parser import HTMLParser  # noqa: E402

from hub import report  # noqa: E402
from hub.report import bundle, html_out, levels, ops_views  # noqa: E402

FIX = _hub_env.fixture_dir("report")
DASH = html_out.DASHBOARD
JS = sorted((DASH / "js").glob("*.js"))
STRINGS = json.loads((DASH / "strings.en.json").read_text(encoding="utf-8"))
# Elements HTML allows without a closing tag.
VOID = {"meta", "link", "br", "img", "input", "hr", "source", "col", "area", "base", "wbr", "track", "embed", "param"}


def load(name: str):
    """One JSON fixture."""
    return json.loads((FIX / name).read_text(encoding="utf-8"))


class Balance(HTMLParser):
    """Collects nesting errors: a closing tag that does not match the open one."""

    def __init__(self):
        """Start with an empty stack."""
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.errors: list[str] = []

    def handle_starttag(self, tag, attrs):
        """Push every non-void element."""
        if tag not in VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        """Pop the matching element or record the mismatch."""
        if tag in VOID:
            return
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"unexpected </{tag}> with open {self.stack[-3:]}")
            return
        self.stack.pop()


def well_formed(text: str) -> list[str]:
    """Nesting problems of an HTML document (empty when well formed)."""
    parser = Balance()
    parser.feed(text)
    parser.close()
    return parser.errors + [f"unclosed <{t}>" for t in parser.stack]


def js_without_comments(path: Path) -> str:
    """A script's source with comments removed (rules apply to code, not to prose)."""
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"(^|[^:\"'])//[^\n]*", r"\1", text)


def static_page(name="audit_populated.json", **extras) -> str:
    """The static report page for a fixture audit."""
    doc = load(name) if name else None
    return html_out.page(bundle.build(doc, extras=bundle.Extras(**extras), audit_error=None if doc else "broken"))


class HtmlTests(unittest.TestCase):
    """Task 3: the template and every generated report are well formed and self-contained."""

    def test_template_is_well_formed(self):
        self.assertEqual(well_formed((DASH / "index.html").read_text(encoding="utf-8")), [])

    def test_static_reports_are_well_formed(self):
        pages = {"populated": static_page(levels=load("levels.json"), jobs=load("jobs.json"),
                                          profile=load("profile.json"), setup_items=load("setup_items.json")),
                 "empty": static_page("audit_empty.json"), "error": static_page(None)}
        for name, text in pages.items():
            with self.subTest(state=name):
                self.assertEqual(well_formed(text), [])
                # Self-contained: no file reference left for the browser to fetch.
                self.assertNotIn('src="js/', text)
                self.assertNotIn('href="css/', text)

    def test_embedded_data_cannot_close_its_script(self):
        text = static_page()
        # The fixture value holds "</script><b>x</b>"; it must stay inside the JSON block.
        block = text.split(f'id="{html_out.BUNDLE_ID}">', 1)[1].split("</script>", 1)[0]
        data = json.loads(block)
        values = [f["value"] for f in data["views"]["findings"]["findings"]]
        self.assertTrue(any("</script><b>x</b>" in v for v in values))

    def test_static_report_is_never_live(self):
        text = static_page()
        block = text.split(f'id="{html_out.BUNDLE_ID}">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(block)["mode"], bundle.STATIC)
        source = (DASH / "js" / "data.js").read_text(encoding="utf-8")
        self.assertIn('mode: "static"', source)

    def test_missing_page_locale_falls_back_to_english(self):
        used, strings = html_out.load_strings("xx")
        self.assertEqual(used, "en")
        # The English catalog is the main file plus the per-area fragments (strings/*.en.json),
        # so it holds at least every main-file key and equals what no locale gives.
        self.assertEqual(strings, html_out.load_strings(None)[1])
        self.assertEqual({k: strings.get(k) for k in STRINGS}, STRINGS)

    def test_every_inlined_file_exists(self):
        template = (DASH / "index.html").read_text(encoding="utf-8")
        for ref in re.findall(r'(?:href|src)="([^"]+)" data-inline', template):
            self.assertTrue((DASH / ref).is_file(), ref)


class TokenTests(unittest.TestCase):
    """UI rule and task 3: colors only as tokens, both themes defined outside the media query too."""

    HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(")

    def test_no_raw_color_outside_the_token_block(self):
        for path in [DASH / "css" / "dashboard.css", DASH / "css" / "components.css", DASH / "css" / "vscode.css",
                     DASH / "index.html", *JS]:
            with self.subTest(file=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertEqual(self.HEX.findall(text), [])

    def test_both_themes_define_every_token(self):
        css = (DASH / "css" / "tokens.css").read_text(encoding="utf-8")
        # Fix: the editor screens added one more :root block, aliases of VS Code variables that need
        # no theme of their own. Only the --color- palettes have a light and a dark form.
        blocks = [b for b in re.findall(r"(:root[^{]*)\{([^}]*)\}", css) if "--color-" in b[1]]
        names = [set(re.findall(r"(--[a-z-]+):", body)) for _, body in blocks]
        self.assertEqual(len(blocks), 3)
        self.assertTrue(all(n == names[0] for n in names))
        self.assertIn('[data-theme="dark"]', css)

    def test_every_token_used_is_defined(self):
        css = (DASH / "css" / "tokens.css").read_text(encoding="utf-8")
        defined = set(re.findall(r"(--[a-z-]+):", css))
        sheets = "".join((DASH / "css" / n).read_text(encoding="utf-8") for n in ("dashboard.css", "components.css", "vscode.css"))
        used = set(re.findall(r"var\((--[a-z-]+)\)", sheets))
        # --tone is set by the tone classes of components.css, not by the color tokens.
        self.assertEqual(used - defined - {"--tone"}, set())

    def test_motion_can_be_turned_off(self):
        css = (DASH / "css" / "components.css").read_text(encoding="utf-8")
        self.assertIn("@media (prefers-reduced-motion: reduce)", css)
        self.assertIn("body.vscode-reduce-motion", css)

    def test_vscode_themes_set_every_token(self):
        css = (DASH / "css" / "tokens.css").read_text(encoding="utf-8")
        light = set(re.findall(r"(--[a-z-]+):", re.search(r":root \{([^}]*)\}", css).group(1)))
        blocks = re.findall(r"(body\.vscode[a-z.-]*) \{([^}]*)\}", css)
        self.assertEqual(len(blocks), 4)
        for selector, body in blocks:
            with self.subTest(selector=selector):
                self.assertEqual(set(re.findall(r"^\s*(--color-[a-z-]+):", body, flags=re.M)), light)


class DataLayerTests(unittest.TestCase):
    """Task 8: no page calls fetch; every view a page asks for exists in the bundle."""

    def test_fetch_only_in_data_js(self):
        for path in JS:
            with self.subTest(file=path.name):
                calls = re.findall(r"\bfetch\s*\(|XMLHttpRequest|\.fetch\b", js_without_comments(path))
                if path.name == "data.js":
                    self.assertTrue(calls)
                else:
                    self.assertEqual(calls, [])

    def test_views_named_by_pages_exist(self):
        data_js = (DASH / "js" / "data.js").read_text(encoding="utf-8")
        listed = set(re.findall(r'"([a-z]+)"', re.search(r"const VIEWS = \[([^\]]*)\]", data_js).group(1)))
        asked = set(re.findall(r'layer\.view\("([a-z]+)"', (DASH / "js" / "pages.js").read_text(encoding="utf-8")))
        self.assertLessEqual(asked, listed)
        views = bundle.build(load("audit_populated.json"))["views"]
        # meta, project and language are built from the bundle by data.js; logs and log are live only
        # (the background helper reads the log files), so a static bundle never holds them.
        for name in listed - {"meta", "project", "language", "logs", "log"}:
            self.assertIn(name, views)


class NoEstimateTests(unittest.TestCase):
    """The report pages show past and queued work only, so no time estimate or time remaining.

    The expected end of a running translation is the editor run bar's (style guide 6.2), measured from
    the run's own speed; these static pages have no live speed to measure.
    """

    def test_no_estimate_in_pages_or_strings(self):
        for path in JS:
            self.assertIsNone(re.search(r"\beta\b|remaining|time left", js_without_comments(path), re.I), path.name)
        for key, value in STRINGS.items():
            with self.subTest(key=key):
                self.assertIsNone(re.search(r"\beta\b|remaining|time left|estimat", f"{key} {value}", re.I))


class CatalogTests(unittest.TestCase):
    """UI rules: every string from the catalog; no first person; no fixed percentages or language lists."""

    def test_every_static_key_exists(self):
        keys = set()
        for path in JS:
            keys |= set(re.findall(r'\bt\("([a-z][a-z0-9_.]*[a-z0-9_])"', path.read_text(encoding="utf-8")))
        self.assertEqual(sorted(keys - set(STRINGS)), [])

    def test_every_dynamic_key_family_is_complete(self):
        families = {
            "level.": levels.LEVELS, "action.": levels.ACTIONS, "job.": ops_views.JOB_STATES,
            "alert.": ops_views.ALERT_SEVERITIES, "severity.": ("hard", "soft"), "mode.": bundle.MODES,
            "theme.": ("system", "light", "dark"), "keys.status.": ("present", "absent"),
            "jobs.step.": ("queued", "running", "finished"),
            "jobs.step_state.": ("done", "current", "pending", "failed", "warning"),
            "keys.action.": ("set", "replace", "delete"),
            # The translation memory line of the Activity page (ops_views.memory_view).
            "memory.state.": (*ops_views.MEMORY_STATES, "unknown"),
            "models.status.": ("measured", "vendor_only", "not_tested"),
            "metric.": (*report.quality.RATE_METRICS, *report.quality.COUNT_METRICS, "median_s_per_string"),
            "keyscan.kind.": report.c5_views.KEY_SCAN_KINDS, "keyscan.kind_name.": report.c5_views.KEY_SCAN_KINDS,
            # The R-P12 lists of the Findings page, named by t("other.list." + name).
            "other.list.": report.c5_views.OTHER_LISTS,
            "settings.result.": ("applied", "unchanged", "invalid", "refused", "change_set", "failed"),
            "pc.section.": __import__("hub.pc_profile.schema", fromlist=["SECTIONS"]).SECTIONS,
            "setting.": ("glossary", "do_not_translate", "schedule", "limits", "storage", "locales",
                         "parity_exceptions", "allow_cloud_engines"),
        }
        nav = re.search(r"nav: \[([^\]]*)\]", (DASH / "js" / "pages.js").read_text(encoding="utf-8")).group(1)
        families["nav."] = re.findall(r'"([a-z]+)"', nav)
        for prefix, members in families.items():
            for member in members:
                self.assertIn(prefix + member, STRINGS)

    def test_column_keys_exist(self):
        doc = load("audit_populated.json")
        scan = doc["projects"][1]["key_scan"]
        fields = {k for kind in report.c5_views.KEY_SCAN_KINDS for row in scan[kind] for k in row}
        pages = (DASH / "js" / "pages.js").read_text(encoding="utf-8")
        # Column id lists are arrays mapped straight into {key, label: t("col." + k)}.
        arrays = re.findall(r'\[((?:"[a-z_]+",?\s*)+)\]\.map\(function \(k\) \{\s*return \{ key: k, label: t\("col\."',
                            pages)
        listed = set(re.findall(r'"([a-z_]+)"', " ".join(arrays)))
        self.assertGreater(len(listed), 10)
        for name in fields | listed:
            self.assertIn("col." + name, STRINGS, name)

    def test_no_hard_coded_text_in_scripts(self):
        # A string literal with two words is UI text; it belongs in the catalog.
        literal = re.compile(r'"((?:[^"\\\n]|\\.)*)"')
        words = re.compile(r"[A-Za-z]{2,} [A-Za-z]{2,}")
        # Class name prefixes such as "badge badge-" are code, not text.
        css_prefix = re.compile(r"^[a-z]+ [a-z]+-$")
        # Fix: the dashboard's failure trap (commit 4ef991bf) added English context labels such as
        # "levels: apply the action". They are developer log labels (console and host error hook), never drawn
        # to a person, so they are not catalog text. A literal counts as a label only when it is the context
        # argument of one of the trap's own calls; any other two-word literal is still UI text and still fails.
        label_call = re.compile(
            r"(?:\b(?:reportFailure|reportError|guard|failed)\([^\n\"]*?"
            r"|\blisten\(\w+, \"[a-z]+\", "
            r"|\|\| )$")
        # The only two-word English literals allowed as text, each with its reason. The first two run before the
        # catalog can load (or are the technical reason inside an error the catalog card wraps), so t() is
        # unavailable there; app.js falls back to English only when the catalog is missing.
        pre_catalog = ("The dashboard could not start.", ". Reload the page to try again.",
                       "The embedded data block ", " is not valid JSON.", "unknown error")
        for path in JS:
            with self.subTest(file=path.name):
                source = js_without_comments(path)
                found = [m.group(1) for m in re.finditer(literal, source)
                         if words.search(m.group(1)) and m.group(1) != "use strict"
                         and not css_prefix.match(m.group(1))
                         and m.group(1) not in pre_catalog
                         and not label_call.search(source[max(0, m.start() - 80):m.start()])]
                self.assertEqual(found, [])

    def test_no_percentages_or_language_lists_in_templates(self):
        tags = ("fr", "de", "ja", "zh", "ar", "es", "it", "pt", "ko", "ru")
        for path in [DASH / "index.html", *JS]:
            with self.subTest(file=path.name):
                code = js_without_comments(path) if path.suffix == ".js" else path.read_text(encoding="utf-8")
                self.assertEqual(re.findall(r"\d+(?:\.\d+)?\s*%", code), [])
                self.assertEqual([t for t in tags if re.search(rf"[\"']{t}[\"']", code)], [])
        # Catalog texts may name 100% as a rule, never as a measured figure such as 80%.
        figures = {v for v in STRINGS.values() for m in re.findall(r"(\d+)%", v) if m != "100"}
        self.assertEqual(figures, set())

    def test_no_first_person_in_strings(self):
        for key, value in STRINGS.items():
            with self.subTest(key=key):
                self.assertIsNone(re.search(r"\b(I|I'm|we|We|our|Our|my|My|me)\b", value))

    def test_no_inner_html(self):
        for path in JS:
            self.assertNotIn("innerHTML", path.read_text(encoding="utf-8"), path.name)


if __name__ == "__main__":
    unittest.main()
