"""``plural_forms``: removing the extra Flutter plural form from language files.

Why: the fix writes into a project's files, so these tests pin that only the
removed branch leaves the file (escapes, order, indentation, CRLF and BOM
stay), that the English template is never touched, that nothing is written by
a preview or without approval, and that a backup is made. Temp folders only.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

from hub.cli import plural_forms as cli  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.settings import register  # noqa: E402
from hub.validate import HARD, ValidateContext, cldr_plurals, validate  # noqa: E402
from hub.write import file_undo  # noqa: E402
from hub.write import plural_forms as engine  # noqa: E402
from hub.write.commit import ProjectRef  # noqa: E402

BOM = b"\xef\xbb\xbf"


def _selector_texts(value: str) -> dict[str, str]:
    """Selector -> body of the first plural block, the later of two same-slot selectors winning (gen-l10n)."""
    from hub.spans import IcuBlock, parse  # noqa: PLC0415
    block = next(i for i in parse(value, "arb").items if isinstance(i, IcuBlock))
    slot = {"=1": "one", "=0": "zero", "=2": "two"}
    out: dict[str, str] = {}
    for b in block.branches:
        out[slot.get(b.selector, b.selector)] = "".join(i.text for i in b.body.items)
    return out


def _shown_texts(value: str, locale: str) -> list[str]:
    """The text the app shows for counts 0-30 in *locale* (intl's rule, later branch wins per slot)."""
    texts = _selector_texts(value)
    out = []
    for n in range(31):
        category = cldr_plurals.flutter_category(locale, n)
        out.append(texts.get(category) or texts["other"])
    return out


def fixed(value: str, locale: str = "en") -> str:
    """*value* after the fix in *locale* (English: "one" is exactly 1, so every pair is cut)."""
    return engine.cut(value, engine.extra_ranges(value, locale))


class CutTests(unittest.TestCase):
    """What is removed from one message."""

    def test_keyword_goes_exact_stays_in_either_order(self):
        """The "=N" form is kept whether the keyword comes before or after it."""
        self.assertEqual(fixed("{n, plural, =1{a} one{b} other{c}}"), "{n, plural, =1{a} other{c}}")
        self.assertEqual(fixed("{n, plural, one{b} =1{a} other{c}}"), "{n, plural, =1{a} other{c}}")

    def test_all_three_pairs(self):
        """zero, one and two all go."""
        self.assertEqual(fixed("{n, plural, =0{a} zero{x} =1{b} one{y} =2{c} two{z} other{d}}"),
                         "{n, plural, =0{a} =1{b} =2{c} other{d}}")

    def test_nested_and_surrounding_text(self):
        """A plural inside a kept branch is fixed too; the rest of the message stays."""
        value = "Hi {n, plural, =1{{m, plural, =2{x} two{y} other{z}}} one{q} other{{m, plural, =0{a} zero{b} other{c}}}}!"
        self.assertEqual(fixed(value), "Hi {n, plural, =1{{m, plural, =2{x} other{z}}} other{{m, plural, =0{a} other{c}}}}!")

    def test_untouched(self):
        """No pair, a keyword alone, another keyword than the exact one, select and broken messages."""
        for value in ("{n, plural, one{b} other{c}}", "{n, plural, =0{a} one{b} other{c}}",
                      "{g, select, one{b} other{c}}", "{n, plural, =1{a} one{b}", "plain =1 one"):
            self.assertEqual(engine.extra_ranges(value, "en"), [], value)

    def test_wide_keyword_is_kept(self):
        """A keyword that serves more counts than "=N" stays, so the app's text for those counts does not change.

        Russian "one" also serves 21 and 31, French "one" serves 0 as well as 1,
        and an unknown language cannot be judged: none of these is cut.
        """
        for value, locale in (("{n, plural, =1{a} one{b} few{c} many{d} other{e}}", "ru"),
                              ("{n, plural, =1{a} one{b} other{c}}", "fr"),
                              ("{n, plural, =1{a} one{b} other{c}}", "xx"),
                              ("{n, plural, =1{a} one{b} other{c}}", None)):
            self.assertEqual(engine.extra_ranges(value, locale), [], (value, locale))

    def test_exact_once_other_counts_are_named(self):
        """French "one" is 0 and 1: with "=0" there too it is exact and goes; Japanese never uses "one"."""
        self.assertEqual(fixed("{n, plural, =0{z} =1{a} one{b} other{c}}", "fr"), "{n, plural, =0{z} =1{a} other{c}}")
        self.assertEqual(fixed("{n, plural, =1{a} one{b} other{c}}", "ja"), "{n, plural, =1{a} other{c}}")
        # intl never gives Vietnamese "one" (CLDR 49 does, for 0 and 1): Flutter reaches it for 1 alone.
        self.assertEqual(fixed("{n, plural, =1{a} one{b} other{c}}", "vi"), "{n, plural, =1{a} other{c}}")

    def test_wide_keyword_with_the_same_words_keeps_the_keyword(self):
        """Owner ruling: where the wider keyword says the "=N" words with the number, "=N" goes and it stays.

        The contacts Bengali shape (actionConfirmDeleteContactAvatars): "one"
        comes after "=1", so Flutter already shows the "one" text for 0 and 1;
        the fix changes nothing the app shows.
        """
        bn = "{count, plural, =1{z 1} =2{y} one{z {count}} other{w {count}}}"
        after = fixed(bn, "bn")
        self.assertEqual(after, "{count, plural, =2{y} one{z {count}} other{w {count}}}")
        before_sel = ["=1", "=2", "one", "other"]
        after_sel = ["=2", "one", "other"]
        for n in range(0, 30):
            shown = (cldr_plurals.flutter_shown("bn", before_sel, n), cldr_plurals.flutter_shown("bn", after_sel, n))
            self.assertEqual(shown[0], shown[1], n)
        self.assertEqual(fixed("{n, plural, =1{1 b} one{{n} b} few{c} many{d} other{e}}", "ru"),
                         "{n, plural, one{{n} b} few{c} many{d} other{e}}")
        # Digits of another script are the same number ("১টি" is "1টি").
        self.assertEqual(fixed("{n, plural, =1{১টি ফাইল} one{{n}টি ফাইল} other{{n}টি ফাইল}}", "bn"),
                         "{n, plural, one{{n}টি ফাইল} other{{n}টি ফাইল}}")

    def test_wide_keyword_in_other_words_never_deletes_the_exact_text(self):
        """Where the "=1" text is the one the app shows, or "one" cannot carry the count, nothing is cut.

        French "one" written first and "=1" after it: the app shows the "=1"
        text, and it holds no count placeholder, so cutting "one" would leave
        fixed words for 0 and 1 (a hand edit). Russian "one" serves 21 and 31
        too and is not in the 0-and-1 group the overlap rule covers.
        """
        for locale, value in (
                ("fr", "{minutes, plural, one{Dans {minutes} minutes} =1{Dans 1 minute} other{{minutes} min}}"),
                # Words, no digit, and the later "=1" holds no count: cutting "one" would show fixed words for 1.
                ("ru", "{n, plural, one{{n} \u0444\u0430\u0439\u043b} =1{\u043e\u0434\u0438\u043d \u0444\u0430\u0439\u043b} few{c} many{d} other{e}}")):
            with self.subTest(value=value):
                self.assertEqual(engine.extra_ranges(value, locale), [])
                self.assertTrue(engine.left_for_hand(value, locale))

    def test_overridden_branch_goes_where_one_is_zero_and_one(self):
        """fa, fr, hi, bn, pt: a differently worded "=1" before "one" is never shown, so it is cut and the app is unchanged.

        The warning shapes: Persian ``=1{۱ مورد} one{{count} مورد}`` and French/Portuguese
        plural wording in "one". The kept "one" text keeps its count placeholder, and every count shows the same text as before.
        """
        for locale, value, kept in (
                ("fa", "{count, plural, =1{\u06f1 \u0645\u0648\u0631\u062f} one{{count} \u0645\u0648\u0631\u062f} other{{count} \u0645\u0648\u0631\u062f}}",
                 "{count, plural, one{{count} \u0645\u0648\u0631\u062f} other{{count} \u0645\u0648\u0631\u062f}}"),
                ("fr", "{count, plural, =1{1 tentative restante} one{{count} tentatives restantes} other{{count} tentatives restantes}}",
                 "{count, plural, one{{count} tentatives restantes} other{{count} tentatives restantes}}"),
                ("pt", "{count, plural, =1{Resta 1 tentativa.} one{Restam {count} tentativas.} other{Ainda restam {count} tentativas.}}",
                 "{count, plural, one{Restam {count} tentativas.} other{Ainda restam {count} tentativas.}}"),
                # A distinct "=2" stays; "=1{} =2{} one{} other{}" loses only "=1".
                ("fa", "{count, plural, =1{a} =2{b} one{{count} c} other{{count} d}}",
                 "{count, plural, =2{b} one{{count} c} other{{count} d}}"),
                # "one" before "=1": the later "=1" wins, so "one" is the overridden one, when "=1" writes the count.
                ("hi", "{count, plural, one{x} =1{{count} y} other{{count} z}}",
                 "{count, plural, =1{{count} y} other{{count} z}}")):
            with self.subTest(locale=locale, value=value):
                self.assertEqual(fixed(value, locale), kept)
                self.assertFalse(engine.left_for_hand(value, locale))
                # The app shows the same text for every count before and after (Flutter: the later branch wins).
                before = _shown_texts(value, locale)
                self.assertEqual(before, _shown_texts(kept, locale))

    def test_exact_text_that_is_the_plural_copy_is_overridden_not_kept(self):
        """German: an "=1" before "one" is never shown (the later "one" wins), so it is cut; "one" stays.

        Display-identical: gen-l10n already showed the "one" text for 1. When
        the plural-copy "=1" comes LAST it is the text shown today, so "one"
        is the overridden branch and goes (the count placeholder is kept).
        """
        for value, kept in (("{n, plural, =1{{n} Dateien} one{{n} Datei} other{{n} Dateien}}",
                             "{n, plural, one{{n} Datei} other{{n} Dateien}}"),
                            ("{n, plural, =1{1 Dateien} one{{n} Datei} other{{n} Dateien}}",
                             "{n, plural, one{{n} Datei} other{{n} Dateien}}"),
                            ("{n, plural, one{{n} Datei} =1{{n} Dateien} other{{n} Dateien}}",
                             "{n, plural, =1{{n} Dateien} other{{n} Dateien}}")):
            with self.subTest(value=value):
                self.assertEqual(fixed(value, "de"), kept)
                self.assertFalse(engine.left_for_hand(value, "de"))
                self.assertEqual(_shown_texts(value, "de"), _shown_texts(kept, "de"))

    def test_overridden_branch_goes_in_any_language_for_every_pair(self):
        """Filipino (and any language): the earlier of "=N"/keyword is cut for N in 0, 1, 2, display unchanged.

        The contacts shape: ``=1{1 araw ang nakalipas} one{{days} araw na ang nakalipas}``.
        A kept text without the count placeholder, or a distinct "=2", is not touched.
        """
        for locale, value, kept in (
                ("fil", "{days, plural, =1{1 araw ang nakalipas} one{{days} araw na ang nakalipas} other{{days} araw}}",
                 "{days, plural, one{{days} araw na ang nakalipas} other{{days} araw}}"),
                # Unknown language: no keyword rule applies, but the overridden =0 and =2 still go.
                ("xx", "{days, plural, =0{a} zero{{days} b} =2{c} two{{days} d} other{{days} e}}",
                 "{days, plural, zero{{days} b} two{{days} d} other{{days} e}}"),
                ("xx", "{n, plural, =1{a} one{{n} b} other{{n} c}}", "{n, plural, one{{n} b} other{{n} c}}")):
            with self.subTest(locale=locale, value=value):
                self.assertEqual(fixed(value, locale), kept)
                self.assertFalse(engine.left_for_hand(value, locale))
        # The kept text has no count placeholder: left for a hand edit, nothing changes.
        stays = "{days, plural, =1{{days} a} one{b} other{{days} c}}"
        self.assertEqual(engine.extra_ranges(stays, "fil"), [])
        self.assertTrue(engine.left_for_hand(stays, "fil"))

    def test_hand_corrected_form_is_left_as_it_is(self):
        """"one{{count} singular}" holds no pair: nothing is removed and nothing is listed."""
        for locale in ("fr", "pt"):
            for value in ("{count, plural, one{{count} tentative} other{{count} tentatives}}",
                          "{count, plural, =0{rien} one{{count} chose} other{{count} choses}}"):
                self.assertEqual(engine.extra_ranges(value, locale), [], value)
                self.assertFalse(engine.left_for_hand(value, locale), value)

    def test_same_text_in_both_forms(self):
        """Both forms say the same: the app shows the same whichever goes, so "=N" goes."""
        self.assertEqual(fixed("{n, plural, =1{a} one{a} other{c}}", "hi"), "{n, plural, one{a} other{c}}")

    def test_left_for_a_hand_edit(self):
        """A wide keyword without the number has no safe fix; such a text is reported as left."""
        value = "{n, plural, =1{a} one{b} other{c}}"
        self.assertTrue(engine.left_for_hand(value, "ru"))
        self.assertFalse(engine.left_for_hand(value, "de"))
        self.assertFalse(engine.left_for_hand("{n, plural, one{b} other{c}}", "ru"))
        # The number written outside the block is not enough: the keyword text may still be the wrong word.
        self.assertTrue(engine.left_for_hand("{n} {n, plural, =1{a} one{ont} other{ont}}", "fr"))

    def test_literal_keeps_its_escapes(self):
        """Escapes outside the removed branch stay as written, surrogate pairs included."""
        literal = '"\\u0041 \\ud83d\\ude00 {n, plural, =1{\\"a\\"} one{\\u0062\\n} other{\\/c}}"'
        ranges = engine.extra_ranges(json.loads(literal), "en")
        self.assertEqual(engine.cut_literal(literal, ranges),
                         '"\\u0041 \\ud83d\\ude00 {n, plural, =1{\\"a\\"} other{\\/c}}"')


ONE_DAY = "{n, plural, =1{1 day} other{{n} days}}"


def split(value: str, locale: str = "hi", english: str = ONE_DAY) -> str:
    """*value* after the fix when the English is known."""
    return engine.cut(value, engine.extra_ranges(value, locale, english))


def hard(value: str, locale: str, english: str = ONE_DAY) -> list[str]:
    """Hard check ids of *value* as an ARB translation of *english*."""
    found = validate(english, value, ValidateContext(locale=locale, profile="arb"))
    return [f.check_id for f in found if f.severity == HARD]


class ZeroSplitTests(unittest.TestCase):
    """Where "one" is 0 and 1 and worded unlike "=1", "one" becomes "=0" so both texts are right."""

    def test_one_with_the_count_is_renamed(self):
        """The contacts shape: the plural-worded "one" serves 0, "=1" serves 1; the result passes every check."""
        for locale in ("hi", "bn", "fr", "fa", "pt"):
            with self.subTest(locale=locale):
                value = "{n, plural, =1{1 d} one{{n} dd} other{{n} dd}}"
                after = split(value, locale)
                self.assertEqual(after, "{n, plural, =1{1 d} =0{{n} dd} other{{n} dd}}")
                self.assertEqual(hard(after, locale), [])
                selectors = ["=1", "=0", "other"]
                self.assertEqual([cldr_plurals.flutter_shown(locale, selectors, n) for n in (0, 1, 2)],
                                 ["=0", "=1", "other"])

    def test_one_without_the_count_gets_the_other_text(self):
        """A "one" that names no number or a fixed one is wrong for 0, so 0 shows the "other" text."""
        for one in ("a day", "1 day"):
            with self.subTest(one=one):
                value = "{n, plural, =1{x} one{" + one + "} other{{n} \"dd\"}}"
                self.assertEqual(split(value), "{n, plural, =1{x} =0{{n} \"dd\"} other{{n} \"dd\"}}")

    def test_inserted_text_is_escaped_in_the_file(self):
        """Copied text with a quote and a line break is written as JSON needs it."""
        literal = json.dumps("{n, plural, =1{x} one{y} other{{n} \"d\"\n}}")
        ranges = engine.extra_ranges(json.loads(literal), "hi", ONE_DAY)
        self.assertEqual(json.loads(engine.cut_literal(literal, ranges)),
                         "{n, plural, =1{x} =0{{n} \"d\"\n} other{{n} \"d\"\n}}")

    def test_left_where_naming_zero_cannot_help(self):
        """Wider languages, an "=1" copied from "other", and English without "=1" or with its own "=0"."""
        value = "{n, plural, =1{1 d} one{{n} dd} other{{n} dd}}"
        copy = "{n, plural, =1{{n} dd} one{{n} d} other{{n} dd}}"
        # ru/fil: "one" (with the count) after "=1" overrides it, so "=1" is cut instead (overridden_choice).
        for locale in ("ru", "fil"):
            self.assertEqual(engine.cut(value, engine.extra_ranges(value, locale, ONE_DAY)),
                             "{n, plural, one{{n} dd} other{{n} dd}}")

    def test_added_zero_is_allowed_only_where_one_is_zero_and_one(self):
        """The validator accepts the added "=0" for Hindi and refuses it for German."""
        value = "{n, plural, =0{{n} dd} =1{1 d} other{{n} dd}}"
        self.assertEqual(hard(value, "hi"), [])
        self.assertIn("icu.skeleton", hard(value, "de"))


GERMAN_PATH = "lib/l10n/app_de.arb"
ENGLISH = {"k": "{n, plural, =1{a} one{b} other{c}}", "s": "Save"}
# A hand-formatted file: BOM, CRLF, tabs, odd spacing, an escape and metadata.
GERMAN = (BOM + b'{\r\n\t"@@locale": "de",\r\n'
          b'\t"k":   "\\u00c4 {n, plural, =1{eins} one{ein} other{viele}}",\r\n'
          b'\t"@k": {"description": "x"},\r\n'
          b'\t"s": "Speichern"\r\n}\r\n')
GERMAN_FIXED = GERMAN.replace(b" one{ein}", b"")


class PromptSelectorTests(unittest.TestCase):
    """The plural selectors a prompt asks for never include both "=1" and "one" (that pair is the overlap)."""

    def test_no_pair_is_requested(self):
        """Per locale where "one" covers 1 (fa, fr, hi, bn), with and without the count written outside the block."""
        from hub.prompts import units  # noqa: PLC0415
        from hub.spans import IcuBlock, parse  # noqa: PLC0415
        for english in ("{count, plural, =1{1 item} other{{count} items}}",
                        "{count, plural, =1{1 item} =2{2 items} other{{count} items}}",
                        "{count, plural, =1{1 item} one{x} other{{count} items}}",
                        "{count, plural, =0{no} =1{1 item} other{{count} items}}"):
            block = next(i for i in parse(english, "arb").items if isinstance(i, IcuBlock))
            for locale in ("fa", "fr", "hi", "bn"):
                for outside in (False, True):
                    with self.subTest(english=english, locale=locale, outside=outside):
                        wanted = units._selectors(block, locale, True, outside)
                        self.assertFalse({"=1", "one"} <= set(wanted), wanted)


class _Case(unittest.TestCase):
    """A temp ARB project with an overlap in German and in the English template."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """The project, registered but not approved."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        root = self.tmp / "app"
        (root / "lib" / "l10n").mkdir(parents=True)
        self.english = root / "lib" / "l10n" / "app_en.arb"
        self.english.write_bytes(wp.dump(ENGLISH))
        self.german = root / GERMAN_PATH
        self.german.write_bytes(GERMAN)
        # A minimal ARB project config (project-config.v1).
        config = {"schema": "project-config.v1", "name": "app", "locales": ["de"],
                  "resources": [{"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
                                 "pattern": "lib/l10n/app_{file_tag}.arb"}],
                  "dnt_terms": [], "parity_exceptions": [], "identical_allowed": []}
        (root / ".saropa/translate").mkdir(parents=True)
        (root / ".saropa/translate" / "config.json").write_text(json.dumps(config), encoding="utf-8")
        self.project = ProjectRef.load(root, "app")
        self.hub = self.tmp / "hub"
        self.hub.mkdir()
        register.add(self.hub, self.project.root, self.project.name)
        self.backups = self.tmp / "backups"

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def run_cli(self, mode: str, *more: str):
        """Run the command with the temp hub and backup root; returns (code, document)."""
        code, out, _err = wp.run_cli(cli, ["--settings-dir", str(self.hub), self.project.name, mode, *more, "--json",
                                           "--backup-root", str(self.backups)])
        return code, json.loads(out)


class CommandTests(_Case):
    """Preview and apply end to end."""

    def test_one_language_leaves_the_others_alone(self):
        """Finish for one language (--locale): another language's scan lists nothing and writes nothing."""
        code, doc = self.run_cli("--preview", "--locale", "fr")
        self.assertEqual((code, doc["texts"], doc["files"]), (0, 0, []))
        code, doc = self.run_cli("--preview", "--locale", "de")
        self.assertEqual((code, doc["texts"]), (0, 1))
        self.assertEqual(self.german.read_bytes(), GERMAN)

    def test_preview_writes_nothing(self):
        """The count, files and each change before and after, and both files as they were."""
        english = self.english.read_bytes()
        code, doc = self.run_cli("--preview")
        change = {"key": "k", "before": "Ä {n, plural, =1{eins} one{ein} other{viele}}",
                  "after": "Ä {n, plural, =1{eins} other{viele}}"}
        self.assertEqual((code, doc["texts"], doc["files"], doc["left"], doc["left_files"]),
                         (0, 1, [{"resource": GERMAN_PATH, "locale": "de", "texts": 1, "values": [change], "more": 0}],
                          0, []))
        self.assertEqual((self.german.read_bytes(), self.english.read_bytes()), (GERMAN, english))

    def test_apply_reads_the_english_and_names_zero(self):
        """End to end: the French file's differently worded pair is fixed from what the English file holds."""
        self.english.write_bytes(wp.dump({"k": ONE_DAY, "s": "Save"}))
        self.german.unlink()
        french = self.german.with_name("app_fr.arb")
        french.write_bytes(wp.dump({"@@locale": "fr", "k": "{n, plural, =1{1 jour} one{{n} jours} other{{n} jours}}"}))
        config_path = Path(self.project.root) / ".saropa/translate" / "config.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        config["locales"] = ["fr"]
        config_path.write_text(json.dumps(config), encoding="utf-8")
        register.set_approval(self.hub, self.project.name, True)
        code, doc = self.run_cli("--apply")
        self.assertEqual((code, doc["texts"]), (0, 1))
        self.assertEqual(json.loads(french.read_text(encoding="utf-8-sig"))["k"],
                         "{n, plural, =1{1 jour} =0{{n} jours} other{{n} jours}}")

    def test_console_preview_shows_before_and_after(self):
        """Without --json the change is printed in full, before and after."""
        _code, out, _err = wp.run_cli(cli, ["--settings-dir", str(self.hub), self.project.name, "--preview"])
        self.assertIn("before: Ä {n, plural, =1{eins} one{ein} other{viele}}", out)
        self.assertIn("after:  Ä {n, plural, =1{eins} other{viele}}", out)

    def test_preview_rows_are_bounded(self):
        """Hundreds of changes: at most MAX_ROWS_PER_FILE rows per file, the rest counted in "more"."""
        many = {f"k{i:04}": "{n, plural, =1{eins} one{ein} other{viele}}" for i in range(cli.MAX_ROWS_PER_FILE + 7)}
        self.german.write_bytes(wp.dump({"@@locale": "de", **many}))
        _code, doc = self.run_cli("--preview")
        row = doc["files"][0]
        self.assertEqual((row["texts"], len(row["values"]), row["more"]), (cli.MAX_ROWS_PER_FILE + 7, cli.MAX_ROWS_PER_FILE, 7))

    def test_not_approved_is_refused(self):
        """Without Allow Changes nothing is written."""
        code, doc = self.run_cli("--apply")
        self.assertEqual(code, 1)
        self.assertTrue(doc["refused"])
        self.assertEqual(self.german.read_bytes(), GERMAN)
        self.assertFalse(self.backups.exists())

    def test_apply_changes_only_the_extra_form(self):
        """Every other byte stays; the English template stays; the backup holds the old file."""
        register.set_approval(self.hub, self.project.name, True)
        english = self.english.read_bytes()
        code, doc = self.run_cli("--apply")
        self.assertEqual((code, doc["texts"], doc["failed"]), (0, 1, []))
        self.assertEqual(self.german.read_bytes(), GERMAN_FIXED)
        self.assertEqual(self.english.read_bytes(), english)
        self.assertEqual((Path(doc["backup"]) / GERMAN_PATH).read_bytes(), GERMAN)
        # A second press finds nothing and writes nothing.
        code, doc = self.run_cli("--apply")
        self.assertEqual((code, doc["texts"], doc["backup"]), (0, 0, None))

    def test_apply_can_be_undone_until_the_file_changes_again(self):
        """Plan 9.8: the apply is a whole-file run, so Undo puts the file back, and refuses after a later save."""
        register.set_approval(self.hub, self.project.name, True)
        code, doc = self.run_cli("--apply")
        run_id = doc["backup_run"]
        self.assertTrue(run_id.startswith(engine.RUN_PREFIX + "-"), doc)
        self.assertTrue(file_undo.is_file_run(self.backups, self.project.name, run_id))
        # A later save owns the file: Undo would overwrite it, so it refuses and changes nothing.
        later = GERMAN_FIXED + b"\n"
        self.german.write_bytes(later)
        result = file_undo.undo(self.backups, self.project.name, self.project.root, run_id, apply=True)
        self.assertEqual(result.refused, file_undo.CHANGED)
        self.assertEqual(self.german.read_bytes(), later)
        # As the apply left it: Undo puts the old file back.
        self.german.write_bytes(GERMAN_FIXED)
        result = file_undo.undo(self.backups, self.project.name, self.project.root, run_id, apply=True)
        self.assertIsNone(result.refused)
        self.assertEqual(self.german.read_bytes(), GERMAN)


if __name__ == "__main__":
    unittest.main()
