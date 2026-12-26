"""Every message that points elsewhere carries a real link (owner rule), drawn by one helper: hub.linkmark.

Why: the catalog marks a place with ``[words](tab:id)`` / ``[words](log:last)``; each Python surface must draw it
its own way (terminal hyperlink, Markdown link, full address in plain text) and leave it alone where the dashboard
or the extension draws it. These tests pin each surface, the surface choice, the path links, the Markdown/terminal
sinks that were changed (entry_log, the reports) and that every catalog markup targets a real screen id.
"""
from __future__ import annotations

import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

SHARED = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401 - first: temp cache, settings and log folders
sys.path.insert(0, str(SHARED))
from hub import linkmark  # noqa: E402

TEXT = "Check it on [Problems](tab:problems) or open [the log](log:last)."


class _Tty(io.StringIO):
    """A console stream: isatty is true."""

    def isatty(self) -> bool:
        """Pretend to be a terminal."""
        return True


class RenderTests(unittest.TestCase):
    """One text, four surfaces."""

    def test_markup_is_left_alone(self) -> None:
        """The dashboard and the extension draw the markup, so it must come through unchanged."""
        self.assertEqual(linkmark.render(TEXT, linkmark.MARKUP), TEXT)

    def test_terminal_is_osc8(self) -> None:
        """A terminal gets a hyperlink whose words are the string's own."""
        out = linkmark.render(TEXT, linkmark.TERMINAL)
        self.assertIn("\x1b]8;;vscode://saropa.saropa-translate/openScreen/problems\x1b\\Problems\x1b]8;;\x1b\\", out)
        self.assertIn("openLastLog\x1b\\the log\x1b]8;;", out)
        self.assertNotIn("](", out)

    def test_markdown_is_a_link(self) -> None:
        """A written report gets Markdown links."""
        out = linkmark.render(TEXT, linkmark.MARKDOWN)
        self.assertIn("[Problems](vscode://saropa.saropa-translate/openScreen/problems)", out)
        self.assertIn("[the log](vscode://saropa.saropa-translate/openLastLog)", out)

    def test_plain_prints_the_full_address(self) -> None:
        """Without hyperlinks the whole address is printed after the words."""
        out = linkmark.render(TEXT, linkmark.PLAIN)
        self.assertIn("Problems (vscode://saropa.saropa-translate/openScreen/problems)", out)
        self.assertNotIn("\x1b", out)

    def test_plain_words(self) -> None:
        """A surface that cannot link keeps only the words."""
        self.assertEqual(linkmark.plain_words(TEXT), "Check it on Problems or open the log.")


class SectionTests(unittest.TestCase):
    """A link that names a section of a screen."""

    def test_section_is_carried_in_the_address_and_dropped_from_words(self) -> None:
        """"#files" never shows as markup on a surface that draws links or words."""
        text = "Add it on [Languages](tab:languages#files)."
        self.assertIn("openScreen/languages?section=files)", linkmark.render(text, linkmark.MARKDOWN))
        self.assertEqual(linkmark.plain_words(text), "Add it on Languages.")


class SurfaceTests(unittest.TestCase):
    """Which surface a stream gets."""

    def test_pipe_keeps_markup(self) -> None:
        """Output that is not a terminal is read by the screens, which draw the markup."""
        self.assertEqual(linkmark.surface_for(io.StringIO(), {}), linkmark.MARKUP)

    def test_forced_surface_wins(self) -> None:
        """SAROPA_LINKS=plain gives a redirected log full addresses."""
        self.assertEqual(linkmark.surface_for(io.StringIO(), {"SAROPA_LINKS": "plain"}), linkmark.PLAIN)

    def test_terminal_with_and_without_hyperlinks(self) -> None:
        """A terminal that draws OSC 8 gets hyperlinks; a bare one gets the plain fallback."""
        self.assertEqual(linkmark.surface_for(_Tty(), {"WT_SESSION": "1"}), linkmark.TERMINAL)
        self.assertEqual(linkmark.surface_for(_Tty(), {"TERM_PROGRAM": "vscode"}), linkmark.TERMINAL)
        self.assertEqual(linkmark.surface_for(_Tty(), {}), linkmark.PLAIN)
        self.assertEqual(linkmark.surface_for(_Tty(), {"TERM": "dumb", "WT_SESSION": "1"}), linkmark.PLAIN)


class PathTests(unittest.TestCase):
    """A path named in a message."""

    def test_path_surfaces(self) -> None:
        """Terminal: hyperlink; Markdown: link; plain and markup: the full path itself."""
        folder = tempfile.mkdtemp()
        self.addCleanup(lambda: Path(folder).rmdir())
        self.assertIn("\x1b]8;;file:///", linkmark.path_text(folder, linkmark.TERMINAL))
        self.assertTrue(linkmark.path_text(folder, linkmark.MARKDOWN).startswith("[" + folder.replace("\\", "\\\\") + "](file:///"))
        self.assertEqual(linkmark.path_text(folder, linkmark.PLAIN), folder)
        self.assertEqual(linkmark.path_text(folder, linkmark.MARKUP), folder)

    def test_link_paths_only_existing(self) -> None:
        """An existing path in a sentence is linked, with its sentence punctuation outside; a made-up one is not."""
        with tempfile.TemporaryDirectory() as folder:
            line = f"Saved to {folder}. Also {folder}-missing-nothing."
            out = linkmark.link_paths(line)
            self.assertIn(f"\x1b\\{folder}\x1b]8;;\x1b\\.", out)
            self.assertNotIn(f"{folder}-missing-nothing\x1b", out)
            # Running it again never links inside a link already made.
            self.assertEqual(linkmark.link_paths(out), out)


class SinkTests(unittest.TestCase):
    """The places that print or write the strings."""

    def test_entry_log_tee_draws_links(self) -> None:
        """A terminal gets hyperlinks; the run log keeps the full address."""
        import entry_log  # noqa: PLC0415
        written: list[str] = []

        class Log:
            """A run log that keeps what it is given."""

            def write(self, text: str) -> None:
                """Keep the line."""
                written.append(text)

        console = _Tty()
        tee = entry_log._Tee(console, Log(), linkmark)
        tee.surface = linkmark.TERMINAL
        tee.write("See [Problems](tab:problems)\n")
        self.assertIn("\x1b]8;;vscode://saropa.saropa-translate/openScreen/problems", console.getvalue())
        self.assertEqual(written, ["See Problems (vscode://saropa.saropa-translate/openScreen/problems)\n"])

    def test_failed_report_markdown_links(self) -> None:
        """The failed-translations report names the Problems screen as a Markdown link."""
        from hub.failed_report import markdown as md  # noqa: PLC0415
        from hub.l10n import t  # noqa: PLC0415
        text = linkmark.render(t("problems_export.failed.md.answer_how"), linkmark.MARKDOWN)
        self.assertIn("(vscode://saropa.saropa-translate/openScreen/problems)", text)
        self.assertTrue(hasattr(md, "linkmark"))

    def test_catalog_targets_are_real_screens(self) -> None:
        """Every markup in the English catalogs targets a screen id the extension knows, or the last log."""
        protocol = (SHARED.parent.parent / "extension" / "src" / "screens" / "protocol.ts").read_text(encoding="utf-8")
        ids = set(re.findall(r'"(\w+)"', re.search(r"TAB_IDS = \[(.*?)\]", protocol, re.S).group(1)))
        folder = SHARED / "hub" / "l10n" / "locales" / "en"
        found = 0
        for file in folder.glob("*.json"):
            for key, value in json.loads(file.read_text(encoding="utf-8")).items():
                for kind, ident in re.findall(r"\]\((tab|log):([\w-]*)\)", value):
                    found += 1
                    self.assertTrue(ident == "last" if kind == "log" else ident in ids, f"{file.name}:{key} -> {kind}:{ident}")
        self.assertGreater(found, 30)


if __name__ == "__main__":
    unittest.main()
