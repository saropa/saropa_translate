"""Static guard runner: staged-content judging, hunk-only staging and the self-healing repairs.

Why: the pre-commit guard system (scripts/.shared/hooks/static_guards.py) had five defects: a renamed
command lost its README wording, a new config resource landed at an arbitrary position, an unrelated
dirty file could block a commit, a repair staged the user's unstaged edits, and a fixture of a new
family only half self-healed. Each test below reproduces one on a throwaway git repository built from
a copy of this checkout's index (never the real tree, index or .cache) and runs the guard script of
THAT copy, exactly as the pre-commit hook runs it.

Nothing here translates, starts a model or touches the network.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), though the guards started here never touch the cache.
_SHARED = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401

import json  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

sys.path.insert(0, str(_SHARED / "hooks"))
import static_guards  # noqa: E402

REPO = _SHARED.parents[1]
GUARD = "scripts/.shared/hooks/static_guards.py"
HUB_EN = "scripts/.shared/hub/l10n/locales/en"
CONFIG = ".saropa/translate/config.yaml"
README = "scripts/README.md"
TRANSLATE = "scripts/translate.py"
DISPATCH_TEST = "scripts/.shared/tests/test_entry_dispatch.py"


def _env() -> dict[str, str]:
    """A child environment with no GIT_* or SAROPA_* variable.

    GIT_*: the tests may themselves run inside a hook. SAROPA_*: _isolation points the cache, settings and
    log folders at temp folders for THIS process; the guards under test start from a clean environment
    (as the real hook does) and apply their own isolation.
    """
    return {k: v for k, v in dict(os.environ, PYTHONUTF8="1").items() if not k.startswith(("GIT_", "SAROPA_"))}


class PureHelperTests(unittest.TestCase):
    """Problem 1 at function level: which README row a renamed command inherits."""

    class _Cmd:
        """Stand-in for a translate.py Command: only the identity fields the matcher reads."""

        def __init__(self, kind, target):
            self.kind, self.target = kind, target

    def test_rename_found_by_target(self):
        """A new name with no row, whose target an old (gone) name had, takes that old row."""
        current = {"render_x": self._Cmd("hub", "render"), "keys": self._Cmd("i18n", "keys")}
        old_rows = {"render": "| `render` | words | none |", "keys": "| `keys` | k | none |"}
        with mock.patch.object(static_guards, "_committed_command_targets",
                               return_value={"render": ("hub", "render"), "keys": ("i18n", "keys")}):
            self.assertEqual(static_guards._renamed_commands(current, old_rows), {"render_x": "render"})

    def test_no_rename_when_old_name_still_exists_or_target_differs(self):
        """A command that still exists is not a rename source; a different target is a new command."""
        current = {"render": self._Cmd("hub", "render"), "fresh": self._Cmd("hub", "fresh")}
        old_rows = {"render": "| `render` | words | none |"}
        with mock.patch.object(static_guards, "_committed_command_targets",
                               return_value={"render": ("hub", "render")}):
            self.assertEqual(static_guards._renamed_commands(current, old_rows), {})

    def test_one_old_row_is_claimed_once(self):
        """Two new names with the same target cannot both inherit one row."""
        current = {"a": self._Cmd("hub", "t"), "b": self._Cmd("hub", "t")}
        old_rows = {"old": "| `old` | words | none |"}
        with mock.patch.object(static_guards, "_committed_command_targets", return_value={"old": ("hub", "t")}):
            self.assertEqual(len(static_guards._renamed_commands(current, old_rows)), 1)

    def test_merge3_keeps_user_edit_and_repair(self):
        """Disjoint edits merge; overlapping edits report a conflict; CRLF ours gets CRLF back."""
        base = b"a\nb\nc\nd\ne\nf\n"
        repair = b"a\nb\nc\nd\ne\nF\n"
        user = b"A\nb\nc\nd\ne\nf\n"
        self.assertEqual(static_guards._merge3(base, user, repair), b"A\nb\nc\nd\ne\nF\n")
        self.assertIsNone(static_guards._merge3(base, b"a\nb\nc\nd\ne\nother\n", repair))
        self.assertEqual(static_guards._merge3(base, user.replace(b"\n", b"\r\n"), repair),
                         b"A\r\nb\r\nc\r\nd\r\ne\r\nF\r\n")


class RepoCase(unittest.TestCase):
    """Base: one throwaway repository per class, reset to its first commit before each test."""

    @classmethod
    def setUpClass(cls):
        """Export this checkout's index into a temp folder, commit it as a new repo, add the guard script copy."""
        cls._tmp = tempfile.mkdtemp(prefix="saropa_guards_test_")
        cls.root = Path(cls._tmp) / "repo"
        cls.root.mkdir()
        # The export holds tracked files only: never the owner's dirty files, .cache or backups.
        subprocess.run(["git", "checkout-index", "-a", f"--prefix={cls.root.as_posix()}/"], cwd=REPO,
                       env=_env(), check=True, stdin=subprocess.DEVNULL)
        # The guard script and this commit's own tests are overlaid from the working copy so the
        # copy under test is the code being changed, whether or not it is committed yet.
        for name in (GUARD,):
            shutil.copy2(REPO / name, cls.root / name)
        cls.git("init", "-q")
        cls.git("config", "user.email", "t@example.invalid")
        cls.git("config", "user.name", "t")
        cls.git("config", "core.autocrlf", "false")
        # -f: the checkout ignores .saropa/, yet its config.yaml is tracked and the guards read it.
        cls.git("add", "-A", "-f")
        cls.git("commit", "-q", "-m", "baseline")
        # A test may commit; every test starts from this commit, not from whatever the last one left.
        cls.base = cls.git("rev-parse", "HEAD").strip()

    @classmethod
    def tearDownClass(cls):
        """Remove the temp repository (git objects are read-only on Windows)."""
        shutil.rmtree(cls._tmp, onerror=lambda f, p, e: (os.chmod(p, 0o700), f(p)))

    @classmethod
    def git(cls, *args: str, data: bytes | None = None) -> str:
        """Run git in the temp repo; returns stdout text."""
        return subprocess.run(["git", *args], cwd=cls.root, env=_env(), input=data, capture_output=True,
                              check=True, stdin=None if data is not None else subprocess.DEVNULL
                              ).stdout.decode("utf-8", "replace")

    def setUp(self):
        """Back to the baseline commit: no staged, modified or untracked files left by a previous test."""
        self.git("reset", "-q", "--hard", self.base)
        self.git("clean", "-qfd", "-e", ".saropa/translate/hook_backups")

    def read(self, name: str) -> str:
        """Working-tree text of a repo file."""
        return (self.root / name).read_text(encoding="utf-8")

    def write(self, name: str, text: str) -> None:
        """Write a repo file (LF endings, parent folders made)."""
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    def staged(self, name: str) -> str:
        """Text of the file as the index holds it."""
        return self.git("show", f":{name}")

    def guards(self, *paths: str, mode: str = "--staged") -> subprocess.CompletedProcess:
        """Run the temp repo's own guard script the way the hook does; paths are the staged names."""
        args = [mode, *paths] if mode == "--staged" else [mode]
        return subprocess.run([sys.executable, str(self.root / GUARD), *args], cwd=self.root, env=_env(),
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              stdin=subprocess.DEVNULL, timeout=300, check=False)

    def rename_render(self) -> None:
        """Stage the rename of the `render` command to `render_x` (table row and the test's EXPECTED set)."""
        self.write(TRANSLATE, self.read(TRANSLATE).replace('Command("render", "hub", "render",',
                                                           'Command("render_x", "hub", "render",'))
        self.write(DISPATCH_TEST, self.read(DISPATCH_TEST).replace('"repair", "render", "lookup"',
                                                                   '"repair", "render_x", "lookup"'))
        self.git("add", TRANSLATE, DISPATCH_TEST)

    def read_head(self, name: str) -> str:
        """The committed text of a repo file."""
        return self.git("show", f"HEAD:{name}")

    def row(self, text: str, name: str) -> str:
        """The README table row of one command, or ''."""
        return next((ln for ln in text.splitlines() if ln.startswith(f"| `{name}` |")), "")


class ReadmeRenameTests(RepoCase):
    """Problem 1: a renamed command carries its old README wording over."""

    def test_renamed_command_keeps_old_wording(self):
        """The `render` row becomes `render_x` with every other character unchanged."""
        old_row = self.row(self.read(README), "render")
        self.assertTrue(old_row)
        self.rename_render()
        done = self.guards(TRANSLATE, DISPATCH_TEST)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        new = self.staged(README)
        self.assertEqual(self.row(new, "render_x"), old_row.replace("| `render` |", "| `render_x` |", 1))
        # The old name's row is gone (a truly removed name), and only that row changed.
        self.assertEqual(self.row(new, "render"), "")
        old_lines, new_lines = self.read_head(README).splitlines(), new.splitlines()
        self.assertEqual(len(old_lines), len(new_lines))
        self.assertEqual([i for i, (a, b) in enumerate(zip(old_lines, new_lines)) if a != b],
                         [old_lines.index(old_row)])


class ConfigPositionTests(RepoCase):
    """Problem 2: a new config.yaml resource goes where the file's own order puts it."""

    def _add_area(self, stem: str) -> None:
        """Stage a new hub catalog area file."""
        self.write(f"{HUB_EN}/{stem}.json", '{"%s.help": "x"}\n' % stem)
        self.git("add", f"{HUB_EN}/{stem}.json")

    def _sources(self, text: str) -> list[str]:
        """Resource sources of a config text, in file order."""
        return [r["source"] for r in json.loads(text)["resources"]]

    def test_unsorted_family_appends_after_its_last_entry(self):
        """Today's file is chronological: the new area follows the family's last hub entry, once."""
        self._add_area("zeta")
        done = self.guards(f"{HUB_EN}/zeta.json")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        sources = self._sources(self.staged(CONFIG))
        last_hub = max(i for i, s in enumerate(sources) if s.startswith(HUB_EN + "/") and "zeta" not in s)
        self.assertEqual(sources.index(f"{HUB_EN}/zeta.json"), last_hub + 1)
        self.assertEqual(len(sources), len(set(sources)))

    def test_two_new_areas_land_in_alphabetical_order_and_repeat_identically(self):
        """Two new areas added together are ordered by source name; a second run gives the same bytes."""
        self._add_area("zzz")
        self._add_area("aaa")
        self.assertEqual(self.guards(f"{HUB_EN}/zzz.json", f"{HUB_EN}/aaa.json").returncode, 0)
        first = self.staged(CONFIG)
        sources = self._sources(first)
        self.assertEqual(sources.index(f"{HUB_EN}/aaa.json") + 1, sources.index(f"{HUB_EN}/zzz.json"))
        # Same input, same output: reset the config, run again, compare the bytes.
        self.git("reset", "-q", "HEAD", "--", CONFIG)
        self.git("checkout", "--", CONFIG)
        self.git("add", f"{HUB_EN}/zzz.json", f"{HUB_EN}/aaa.json")
        self.assertEqual(self.guards(f"{HUB_EN}/zzz.json", f"{HUB_EN}/aaa.json").returncode, 0)
        self.assertEqual(self.staged(CONFIG), first)

    def test_sorted_family_keeps_sorted(self):
        """A hub family already in alphabetical order gets the new entry at its sorted place."""
        doc = json.loads(self.read(CONFIG))
        hub = sorted((r for r in doc["resources"] if r["source"].startswith(HUB_EN + "/")),
                     key=lambda r: r["source"])
        rest = [r for r in doc["resources"] if not r["source"].startswith(HUB_EN + "/")]
        doc["resources"] = hub + rest
        self.write(CONFIG, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        self.git("commit", "-q", "-am", "sort hub family")
        self._add_area("mmm_new")
        self.assertEqual(self.guards(f"{HUB_EN}/mmm_new.json").returncode, 0)
        sources = [s for s in self._sources(self.staged(CONFIG)) if s.startswith(HUB_EN + "/")]
        self.assertEqual(sources, sorted(sources))
        self.assertIn(f"{HUB_EN}/mmm_new.json", sources)


class StagedContentTests(RepoCase):
    """Problem 3: guards judge the staged content, not the working tree."""

    BAD = "# D:\\Users\\someone\\project\n"

    def test_unrelated_dirty_file_does_not_block_a_clean_commit(self):
        """A working-tree-only drive path (unstaged) leaves the guards green for a clean staged change."""
        self.write("scripts/.shared/hooks/dirty_probe.py", "X = 1\n")
        self.git("add", "scripts/.shared/hooks/dirty_probe.py")
        self.git("commit", "-q", "-m", "probe")
        # Unrelated, UNSTAGED, drive path in shipped code: the old behavior failed the commit on it.
        self.write("scripts/.shared/hooks/dirty_probe.py", "X = 1\n" + self.BAD)
        # The commit itself: a harmless staged comment in another shipped file.
        target = "scripts/.shared/hooks/changelog_guard.py"
        self.write(target, self.read(target) + "\n# staged and clean\n")
        self.git("add", target)
        done = self.guards(target)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("drive_paths: PASS", done.stdout)
        # The same tree judged as the working folder (build.py check) does see the dirty file.
        whole = self.guards(mode="--all")
        self.assertNotEqual(whole.returncode, 0, whole.stdout)
        self.assertIn("drive_paths: FAIL", whole.stdout)

    def test_bad_staged_content_blocks_even_when_the_working_file_is_clean(self):
        """The index is what the commit records: a staged drive path fails although the file was cleaned after."""
        target = "scripts/.shared/hooks/changelog_guard.py"
        self.write(target, self.read(target) + self.BAD)
        self.git("add", target)
        self.write(target, self.git("show", f"HEAD:{target}"))
        done = self.guards(target)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("drive_paths: FAIL", done.stdout)
        # The working tree was only read.
        self.assertEqual(self.read(target), self.git("show", f"HEAD:{target}"))


class HunkOnlyStagingTests(RepoCase):
    """Problem 4: only the repair is staged; the user's own unstaged edits stay unstaged."""

    EDIT = "\nUnrelated unstaged prose line.\n"

    def test_unstaged_edit_in_a_repaired_file_stays_unstaged(self):
        """README has an unrelated working edit: the index gets the repair only, the file on disk gets both."""
        head = self.git("show", f"HEAD:{README}")
        self.rename_render()
        # Unrelated edit at the very end of the README, not staged.
        self.write(README, head + self.EDIT)
        done = self.guards(TRANSLATE, DISPATCH_TEST)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        index_text, work_text = self.staged(README), self.read(README)
        self.assertNotIn("Unrelated unstaged prose line", index_text)
        self.assertIn("`render_x`", index_text)
        self.assertIn("Unrelated unstaged prose line", work_text)
        self.assertIn("`render_x`", work_text)
        # What git still shows as unstaged is exactly the user's line, nothing of the repair.
        unstaged = self.git("diff", "--", README)
        added = [ln for ln in unstaged.splitlines() if ln.startswith("+") and not ln.startswith("+++")]
        self.assertEqual([ln for ln in added if ln.strip("+")], ["+Unrelated unstaged prose line."])
        self.assertEqual([ln for ln in unstaged.splitlines() if ln.startswith("-") and not ln.startswith("---")], [])

    def test_overlapping_edit_is_said_in_words_and_left_alone(self):
        """A working edit on the repaired row itself: the repair is staged, the file on disk is untouched, the report names the path."""
        old_row = self.row(self.read(README), "render")
        self.rename_render()
        mine = self.read(README).replace(old_row, old_row + " (my note)")
        self.write(README, mine)
        done = self.guards(TRANSLATE, DISPATCH_TEST)
        self.assertEqual(self.read(README), mine)
        self.assertIn("`render_x`", self.staged(README))
        self.assertIn(README, done.stdout)
        self.assertIn("working copy has edits on the same lines", done.stdout)


class ContractFixtureTests(RepoCase):
    """Problem 5: a fixture of a new family self-heals; what cannot self-heal names the exact edit."""

    FX = "extension/test/fixtures/screens"
    CT = "docs/contracts"

    def _stage(self, *names: str) -> None:
        """Stage the named repo files."""
        self.git("add", *names)

    def test_new_family_with_contract_but_no_fixtures_section(self):
        """The contract gets a Fixtures paragraph naming the first fixture in full, later ones short."""
        self.write(f"{self.CT}/zork.v1.md", "# Zork\n\nSome contract text.\n")
        self.write(f"{self.FX}/zork.bad.json", "{}\n")
        self.write(f"{self.FX}/zork.ok.json", "{}\n")
        names = [f"{self.CT}/zork.v1.md", f"{self.FX}/zork.bad.json", f"{self.FX}/zork.ok.json"]
        self._stage(*names)
        done = self.guards(*names)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.staged(f"{self.CT}/zork.v1.md"),
                         "# Zork\n\nSome contract text.\n\n## Fixtures\n\n`zork.bad.json`, `.ok.json`.\n")

    def test_new_family_joins_an_existing_fixtures_paragraph(self):
        """A contract that has a Fixtures paragraph without this family gets the full name added to it."""
        self.write(f"{self.CT}/zork.v1.md", "# Zork\n\n## Fixtures\n\n`render.ok.json`.\n")
        self.write(f"{self.FX}/zork.new.json", "{}\n")
        names = [f"{self.CT}/zork.v1.md", f"{self.FX}/zork.new.json"]
        self._stage(*names)
        self.assertEqual(self.guards(*names).returncode, 0)
        self.assertIn("`render.ok.json`, `zork.new.json`.", self.staged(f"{self.CT}/zork.v1.md"))

    def test_new_family_without_a_contract_names_the_file_to_create(self):
        """No contract file: the guard fails and says which file to create and which fixture to name in it."""
        self.write(f"{self.FX}/orphan.ok.json", "{}\n")
        self._stage(f"{self.FX}/orphan.ok.json")
        done = self.guards(f"{self.FX}/orphan.ok.json")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(f"Create {self.CT}/orphan.v1.md", done.stdout)
        self.assertIn("`orphan.ok.json`", done.stdout)

    def test_missing_reason_key_with_text_is_added_to_the_catalog(self):
        """A reason key the fixture carries text for is added to its area file, one line, sorted-stable."""
        self.write(f"{self.FX}/render.keyed.json", json.dumps({"reason_key": "render.brand_new_key",
                                                              "reason": "Fresh English text."}) + "\n")
        # Named in its contract already, so only the catalog is missing.
        contract = f"{self.CT}/render.md"
        self.write(contract, self.read(contract).replace("`render.error.json`.", "`render.error.json`, `.keyed.json`."))
        names = [f"{self.FX}/render.keyed.json", contract]
        self._stage(*names)
        done = self.guards(*names)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        catalog = json.loads(self.staged(f"{HUB_EN}/render.json"))
        self.assertEqual(catalog["render.brand_new_key"], "Fresh English text.")
        old = json.loads(self.git("show", f"HEAD:{HUB_EN}/render.json"))
        self.assertEqual({k: v for k, v in catalog.items() if k != "render.brand_new_key"}, old)

    def test_missing_reason_key_without_text_names_the_exact_edit(self):
        """No text to derive: the guard fails and names the catalog file and the key."""
        self.write(f"{self.FX}/render.keyed.json", json.dumps({"reason_key": "render.no_text"}) + "\n")
        contract = f"{self.CT}/render.md"
        self.write(contract, self.read(contract).replace("`render.error.json`.", "`render.error.json`, `.keyed.json`."))
        names = [f"{self.FX}/render.keyed.json", contract]
        self._stage(*names)
        done = self.guards(*names)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(f'Add "render.no_text": "<English text>" to {HUB_EN}/render.json', done.stdout)


if __name__ == "__main__":
    unittest.main()
