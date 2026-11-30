"""The live plural and placeholder preview: ``hub.ui_render`` and ``translate.py render`` (contract C-D, WOW 5).

Why these tests: the Problems and Review screens draw a translation's plural
forms from this reply while the user types. A wrong sample number, a form
marked fine that the language needs, or a server that stops answering after
one bad line would each show the user a false picture or freeze the preview.
The screen fixtures must also be the real output, since the screens are
built and screenshot-tested from them.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import cli, ui_render  # noqa: E402
from hub.cli import render as render_cli  # noqa: E402
from hub.ui_render import placeholders, samples  # noqa: E402

FIXTURES = _hub_env.REPO / "extension" / "test" / "fixtures" / "screens"
# Request id -> the reply fixture that documents it (docs/contracts/render.md).
REPLIES = {1: "render.ok.json", 2: "render.arabic.json", 3: "render.broken.json", 4: "render.plain.json",
           5: "render.empty.json"}


def request(value: str, english: str, locale: str = "de", **extra) -> dict:
    """A forms request with id 1."""
    return {"id": 1, "op": "forms", "locale": locale, "english": english, "value": value, **extra}


def forms(reply: dict) -> list[tuple[str, str, str, str]]:
    """``(category, sample, text, status)`` per form, for short assertions."""
    return [(f["category"], f["sample"], f["text"], f["status"]) for f in reply["forms"]]


class FixtureTests(unittest.TestCase):
    """The contract's fixtures are what the command really answers."""

    def test_each_fixture_request_gets_its_fixture_reply(self):
        """Every request in render.requests.json produces its reply fixture exactly."""
        requests = json.loads((FIXTURES / "render.requests.json").read_text(encoding="utf-8"))
        for item in requests:
            with self.subTest(id=item["id"]):
                want = json.loads((FIXTURES / REPLIES[item["id"]]).read_text(encoding="utf-8"))
                self.assertEqual(ui_render.answer(item), want)

    def test_error_fixture_is_the_reply_to_an_unreadable_line(self):
        """A line that is not JSON gets render.error.json."""
        want = json.loads((FIXTURES / "render.error.json").read_text(encoding="utf-8"))
        self.assertEqual(json.loads(render_cli.reply_line("{not json")), want)


class FormTests(unittest.TestCase):
    """Forms follow the language's own plural rules and sample numbers."""

    def test_arabic_lists_six_forms_and_marks_the_missing_ones(self):
        """Arabic needs zero to other; a value with only one and other has four missing forms."""
        reply = ui_render.answer(request("{n, plural, one{# ملف} other{# ملفات}}", "{n, plural, one{# file} other{# files}}",
                                         "ar"))
        self.assertEqual([f[0] for f in forms(reply)], ["zero", "one", "two", "few", "many", "other"])
        self.assertEqual([f[3] for f in forms(reply)], ["missing", "ok", "missing", "missing", "missing", "ok"])
        # A missing form shows what the app would show: the "other" branch with that number.
        self.assertEqual(forms(reply)[0][2], "0 ملفات")

    def test_exact_selectors_come_first_and_take_their_numbers(self):
        """=0 is its own form; Russian "one" then skips nothing, "other" is the fraction sample."""
        reply = ui_render.answer(request(
            "{n, plural, =0{Нет файлов} one{# файл} few{# файла} many{# файлов} other{# файла}}",
            "{n, plural, =0{No files} one{# file} other{# files}}", "ru"))
        self.assertEqual(forms(reply), [
            ("=0", "0", "Нет файлов", "ok"), ("one", "1", "1 файл", "ok"), ("few", "2", "2 файла", "ok"),
            ("many", "5", "5 файлов", "ok"), ("other", "1.5", "1.5 файла", "ok")])

    def test_a_form_covered_by_exact_selectors_is_left_out(self):
        """German "one" is exactly 1: with =1 written it can never show, so no "one" row."""
        reply = ui_render.answer(request("{n, plural, =1{Eine Datei} other{# Dateien}}",
                                         "{n, plural, =1{One file} other{# files}}"))
        self.assertEqual([f[0] for f in forms(reply)], ["=1", "other"])

    def test_a_branch_with_a_hard_problem_is_wrong(self):
        """A branch that drops "#" fails icu.hash_count and shows as broken; the other stays fine."""
        reply = ui_render.answer(request("{n, plural, one{# Datei} other{Dateien}}", "{n, plural, one{# file} other{# files}}"))
        self.assertEqual([f[3] for f in forms(reply)], ["ok", "wrong"])

    def test_samples_fill_placeholders_and_request_samples_win(self):
        """The tool's word list fills {name}; a request sample replaces it."""
        english, value = "Hello {name}", "Hallo {name}"
        self.assertEqual(forms(ui_render.answer(request(value, english)))[0][2], "Hallo Alex")
        reply = ui_render.answer(request(value, english, samples={"name": "Mia"}))
        self.assertEqual(forms(reply)[0][2], "Hallo Mia")

    def test_numeric_samples_and_unknown_names(self):
        """A number sample is shown as written; a name nothing knows stays as the placeholder."""
        reply = ui_render.answer(request("{city}: {n} Tage", "{city}: {n} days", samples={"n": 3}))
        self.assertEqual(forms(reply)[0][2], "{city}: 3 Tage")

    def test_a_value_that_does_not_parse_is_one_wrong_form(self):
        """A translated keyword: shown as written, broken, and the placeholder list still reads it."""
        reply = ui_render.answer(request("{n, plurale, one{# Datei} other{# Dateien}}",
                                         "{n, plural, one{# file} other{# files}}"))
        self.assertEqual(forms(reply), [("", "", "{n, plurale, one{# Datei} other{# Dateien}}", "wrong")])
        self.assertEqual(reply["placeholders"], [{"name": "n", "status": "ok"}])
        self.assertEqual(reply["findings"][0]["check_id"], "icu.keyword_translated")

    def test_a_plural_inside_a_select_drives_the_forms(self):
        """The first plural at any depth drives; "#" inside it is the form's number."""
        reply = ui_render.answer(request(
            "{g, select, male{Er hat {n, plural, one{# Datei} other{# Dateien}}} other{Sie haben {n, plural, one{# Datei} other{# Dateien}}}}",
            "{g, select, male{He has {n, plural, one{# file} other{# files}}} other{They have {n, plural, one{# file} other{# files}}}}",
            samples={"g": "male"}))
        self.assertEqual([f[2] for f in forms(reply)], ["Er hat 1 Datei", "Er hat 2 Dateien"])

    def test_an_unknown_language_shows_its_own_forms_and_none_missing(self):
        """A language the tables do not know: the forms written plus other, nothing marked missing."""
        reply = ui_render.answer(request("{n, plural, one{# a} other{# b}}", "{n, plural, one{# f} other{# fs}}", "xx"))
        self.assertEqual([(f[0], f[3]) for f in forms(reply)], [("one", "ok"), ("other", "ok")])

    def test_ordinal_uses_the_ordinal_rules(self):
        """selectordinal in English uses one, two, few and other with their own numbers."""
        text = "{n, selectordinal, one{#st} two{#nd} few{#rd} other{#th}}"
        reply = ui_render.answer(request(text, text, "en"))
        self.assertEqual(forms(reply), [("one", "1", "1st", "ok"), ("two", "2", "2nd", "ok"), ("few", "3", "3rd", "ok"),
                                        ("other", "4", "4th", "ok")])


class PlaceholderTests(unittest.TestCase):
    """What happened to each placeholder."""

    def test_lost_renamed_and_extra(self):
        """Pairs in order: the first lost name with the first new name is a rename; the rest stay."""
        self.assertEqual(placeholders.compare(["a", "b", "c"], ["a", "x"]), [
            {"name": "a", "status": "ok"}, {"name": "b", "status": "renamed"}, {"name": "c", "status": "lost"}])
        self.assertEqual(placeholders.compare(["a"], ["a", "z"]), [
            {"name": "a", "status": "ok"}, {"name": "z", "status": "extra"}])

    def test_dollar_and_printf_names(self):
        """$name and ${name} name the same value; %s is its own token."""
        reply = ui_render.answer(request("${user} hat %s", "$user has %s"))
        self.assertEqual(reply["placeholders"], [{"name": "user", "status": "ok"}, {"name": "%s", "status": "ok"}])
        self.assertEqual(forms(reply)[0][2], "Alex hat %s")


class SampleTests(unittest.TestCase):
    """Sample numbers come from the CLDR example lists."""

    def test_zero_is_avoided_unless_it_is_the_form(self):
        """German other starts "0, 2~16": 2 is shown. Arabic zero is 0."""
        self.assertEqual(samples.number_for("de", "other", frozenset()), "2")
        self.assertEqual(samples.number_for("ar", "zero", frozenset()), "0")

    def test_taken_numbers_are_skipped(self):
        """French one is 0 and 1; with =1 written the one form shows for 0."""
        self.assertEqual(samples.number_for("fr", "one", frozenset({"1"})), "0")
        self.assertIsNone(samples.number_for("de", "one", frozenset({"1"})))

    def test_word_list(self):
        """Camel case and underscores both split into words."""
        self.assertEqual(samples.value_for("userName"), "Alex")
        self.assertEqual(samples.value_for("file_count"), "12")
        self.assertIsNone(samples.value_for("zork"))


class RequestTests(unittest.TestCase):
    """Bad requests get a reply, never an exception."""

    def test_bad_shapes(self):
        """Each broken request is ok:false with bad_request; the id is echoed when it was readable."""
        cases = [("nope", None), ({"id": True, "op": "forms"}, None), ({"id": 4, "op": "other"}, 4),
                 (request("x", "y", samples={"a": [1]}), 1), (request("x", "y", profile="nope"), 1),
                 ({"id": "a", "op": "forms", "locale": "", "english": "", "value": ""}, "a")]
        for item, want_id in cases:
            with self.subTest(item=item):
                reply = ui_render.answer(item)
                self.assertEqual((reply["ok"], reply["id"], reply["error"]["reason_key"]),
                                 (False, want_id, "render.error.bad_request"))

    def test_unreadable_english(self):
        """English that does not parse is its own reason."""
        reply = ui_render.answer(request("x", "{a"))
        self.assertEqual(reply["error"]["reason_key"], "render.error.english_unreadable")

    def test_an_internal_defect_is_still_answered(self):
        """A bug inside the preview becomes ok:false, so the server keeps answering."""
        with mock.patch.object(ui_render.forms, "build", side_effect=RuntimeError("boom")):
            reply = ui_render.answer(request("Hallo", "Hello"))
        self.assertEqual(reply["error"]["reason_key"], "render.error.failed")


class CommandTests(unittest.TestCase):
    """``translate.py render`` through the hub dispatcher."""

    def setUp(self):
        """An empty hub folder, so no real settings are read."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_render_test_")
        self.folder = Path(self._tmp.name)

    def tearDown(self):
        """Remove it."""
        self._tmp.cleanup()

    def run_cli(self, *argv: str, stdin: str = "") -> tuple[int, str, str]:
        """``(exit code, stdout, stderr)`` of one command line, in English, with *stdin* as input."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                mock.patch.object(sys, "stdin", io.StringIO(stdin)):
            code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.folder), *argv])
        return code, out.getvalue(), err.getvalue()

    def test_serve_answers_every_line_in_order(self):
        """Three lines in (one broken, one blank): two replies, in order, ids kept, exit 0."""
        lines = [json.dumps(request("Hallo", "Hello")), "", "{broken", json.dumps({**request("Ja", "Yes"), "id": "b"})]
        code, out, _err = self.run_cli("render", "--serve", stdin="\n".join(lines) + "\n")
        replies = [json.loads(line) for line in out.splitlines()]
        self.assertEqual(code, 0)
        self.assertEqual([(r["id"], r["ok"]) for r in replies], [(1, True), (None, False), ("b", True)])

    def test_serve_replies_are_ascii_lines(self):
        """Non-Latin text is escaped, so no console code page can garble the line."""
        _code, out, _err = self.run_cli("render", "--serve", stdin=json.dumps(request("Привет", "Hello", "ru")) + "\n")
        self.assertTrue(out.isascii())
        self.assertEqual(json.loads(out)["forms"][0]["text"], "Привет")

    def test_request_file_exit_codes(self):
        """0 for ok, 1 for a request that cannot be read (reply printed), 2 for a missing file."""
        good = self.folder / "good.json"
        good.write_text(json.dumps(request("Hallo", "Hello")), encoding="utf-8")
        bad = self.folder / "bad.json"
        bad.write_text("[]", encoding="utf-8")
        code, out, _err = self.run_cli("render", "--json", "--request", str(good))
        self.assertEqual((code, json.loads(out)["ok"]), (0, True))
        code, out, _err = self.run_cli("render", "--json", "--request", str(bad))
        self.assertEqual((code, json.loads(out)["ok"]), (1, False))
        code, out, err = self.run_cli("render", "--json", "--request", str(self.folder / "none.json"))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("Cannot read the request file", err)

    def test_request_file_as_text(self):
        """Without --json a person reads one line per form."""
        path = self.folder / "r.json"
        path.write_text(json.dumps(request("{n, plural, one{# Datei} other{# Dateien}}",
                                           "{n, plural, one{# file} other{# files}}")), encoding="utf-8")
        code, out, _err = self.run_cli("render", "--request", str(path))
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines()[:2], ["one (1): 1 Datei  [fine]", "other (2): 2 Dateien  [fine]"])


if __name__ == "__main__":
    unittest.main()
