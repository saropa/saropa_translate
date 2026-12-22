"""Tests for the extension release flow (``scripts/publish.py``, ``scripts/.shared/publish_flow.py``).

Pure helpers on literal text; the version edit on copies in a temp folder; the
entry point's mode choice with every step replaced by a fake. Nothing here
runs git, node, vsce, ovsx or gh, and nothing touches the network.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), though the release flow touches no cache.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401

import importlib.util  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import publish_flow as flow  # noqa: E402
import publish_log  # noqa: E402
# On the path through publish_flow, which imports the shared heading pattern from it.
import changelog_guard  # noqa: E402

REPO = Path(__file__).resolve().parents[3]


def _load_entry():
    """Load scripts/publish.py as a module without running its main.

    Bytecode writing is off for the load (as in test_entry_dispatch): a direct
    unittest run without -B would otherwise leave scripts/__pycache__ at the
    scripts/ root.
    """
    spec = importlib.util.spec_from_file_location("publish_entry", REPO / "scripts" / "publish.py")
    module = importlib.util.module_from_spec(spec)
    # Registered before exec so dataclasses in the module can find it.
    sys.modules[spec.name] = module
    saved = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)  # type: ignore[union-attr]
    finally:
        sys.dont_write_bytecode = saved
    # The entry installs extension/node_modules itself when it is missing; a test of the flow must never
    # reach npm, so the install step is a no-op in every test that loads the entry through this loader.
    module._ensure_node_deps = lambda _run: None
    return module


def _logs_in_temp(case: unittest.TestCase) -> None:
    """Send the publish log of *case* to a temporary folder, never the repo's reports/."""
    folder = tempfile.TemporaryDirectory(prefix="publish_logs_")
    case.addCleanup(folder.cleanup)
    patch = mock.patch.object(publish_log, "logs_root", return_value=Path(folder.name))
    patch.start()
    case.addCleanup(patch.stop)


class VersionTests(unittest.TestCase):
    """Version parsing and the default next version."""

    def test_parse_accepts_plain_and_refuses_suffix(self):
        """Only X.Y.Z is a release version: vsce rejects a hyphenated one."""
        self.assertEqual(flow.parse_version("1.2.3"), (1, 2, 3))
        self.assertIsNone(flow.parse_version("1.2.3-beta.1"))
        self.assertIsNone(flow.parse_version("1.2"))

    def test_next_version_bumps_the_highest_recorded(self):
        """The changelog's 0.2.0 beats the manifest's 0.1.0, so the default is 0.2.1."""
        root = "# Changelog\n\n## Unreleased\n\n- x\n\n## [0.2.0] - 2026-11-30\n\n## [0.1.0] - 2026-11-29\n"
        self.assertEqual(flow.next_version("0.1.0", [root]), "0.2.1")

    def test_next_version_without_any_version(self):
        """No usable version anywhere starts at 0.1.0."""
        self.assertEqual(flow.next_version("", ["## Unreleased\n"]), "0.1.0")

    def test_is_newer(self):
        """A requested version must be above the manifest's."""
        self.assertTrue(flow.is_newer("0.2.1", "0.1.0"))
        self.assertFalse(flow.is_newer("0.1.0", "0.1.0"))
        self.assertFalse(flow.is_newer("bad", "0.1.0"))


class ChangelogTests(unittest.TestCase):
    """The Unreleased section: reading its body and renaming its heading."""

    TEXT = "# Changes\n\n## Unreleased\n\n- Fixed a.\n- Added b.\n\n## 0.1.0\n\nFirst.\n"

    def test_body_stops_at_next_heading(self):
        """The release notes are the open section only."""
        self.assertEqual(flow.unreleased_body(self.TEXT), "- Fixed a.\n- Added b.")

    def test_body_none_without_section(self):
        """No open section is reported as None, not as an empty body."""
        self.assertIsNone(flow.unreleased_body("## 0.1.0\n"))

    def test_bracketed_heading_is_found(self):
        """``## [Unreleased]`` counts like ``## Unreleased``."""
        self.assertEqual(flow.unreleased_body("## [Unreleased]\n\n- a\n"), "- a")

    def test_rename_keeps_the_rest(self):
        """Only the heading changes; the entries and older sections stay byte for byte."""
        renamed = flow.rename_unreleased(self.TEXT, "## 0.2.1", "0.2.1")
        self.assertEqual(renamed, self.TEXT.replace("## Unreleased", "## 0.2.1"))

    def test_rename_refuses_recorded_version(self):
        """A second section for one version is refused."""
        with self.assertRaises(ValueError):
            flow.rename_unreleased(self.TEXT, "## 0.1.0", "0.1.0")

    def test_rename_refuses_missing_section(self):
        """Without an open section there is nothing to release."""
        with self.assertRaises(ValueError):
            flow.rename_unreleased("## 0.1.0\n", "## 0.2.0", "0.2.0")

    def test_heading_in_a_bullet_is_ignored(self):
        """A heading quoted inside a bullet is not a section (line-anchored match)."""
        text = "## 0.1.0\n\n- Renames `## Unreleased` on release.\n"
        self.assertIsNone(flow.unreleased_body(text))

    # The published-release format: "---" between sections, and an overview line with a [log] link.
    PUBLISHED = ("# Changes\n\n---\n\n"
                 "## Unreleased\n\nNew things. [log](https://example.com/changelog/0.x/#v0-2-0)\n\n"
                 "### Fixed\n\n- Fixed a.\n\n---\n\n## 0.1.0\n\nFirst. [log](https://example.com/changelog/0.x/#v0-1-0)\n\n"
                 "- b\n\n---\n")

    def test_body_leaves_out_the_section_separator(self):
        """The '---' that closes a section is not part of its release notes."""
        body = flow.unreleased_body(self.PUBLISHED)
        self.assertTrue(body.endswith("- Fixed a."), body)
        # A separator inside a section (not at its end) is kept.
        self.assertIn("---", flow.unreleased_body("## Unreleased\n\n- a\n\n---\n\n- b\n\n## 0.1.0\n"))
        # An open section holding only its separator is empty, so the release is refused as such.
        self.assertEqual(flow.unreleased_body("## Unreleased\n\n---\n\n## 0.1.0\n"), "")


class JsonVersionTests(unittest.TestCase):
    """The manifest and lock file edit keeps the layout and hits the right fields."""

    LOCK = ('{\n  "name": "x",\n  "version": "0.1.0",\n  "packages": {\n    "": {\n'
            '      "name": "x",\n      "version": "0.1.0"\n    },\n'
            '    "node_modules/a": {\n      "version": "9.9.9"\n    }\n  }\n}\n')

    def test_lock_root_fields_only(self):
        """The two root versions change; a dependency's version does not."""
        data = json.loads(flow.set_json_version(self.LOCK, "0.2.1", 2))
        self.assertEqual(data["version"], "0.2.1")
        self.assertEqual(data["packages"][""]["version"], "0.2.1")
        self.assertEqual(data["packages"]["node_modules/a"]["version"], "9.9.9")

    def test_missing_field_is_an_error(self):
        """A file without the expected fields is refused rather than half edited."""
        with self.assertRaises(ValueError):
            flow.set_json_version('{"name": "x"}', "0.2.1", 1)


class PlannedHeadingTests(unittest.TestCase):
    """The open heading may name its planned version: ``## [0.2.3] - Unreleased``."""

    TEXT = "# C\n\n## [0.2.3] - Unreleased\n\n- a\n\n## [0.2.2] - 2026-11-30\n\n- b\n"

    def test_planned_heading_is_the_open_section(self):
        """The planned form is read like ``## Unreleased`` (the pre-commit guard counts it too)."""
        self.assertEqual(flow.unreleased_body(self.TEXT), "- a")
        self.assertEqual(flow.unreleased_version(self.TEXT), "0.2.3")
        self.assertIsNone(flow.unreleased_version("## Unreleased\n\n- a\n"))

    def test_planned_number_is_not_a_release(self):
        """The planned number is not counted as released, so releasing it is not refused."""
        self.assertEqual(flow.changelog_versions(self.TEXT), ["0.2.2"])
        renamed = flow.rename_unreleased(self.TEXT, "## [0.2.3] - 2026-12-01", "0.2.3")
        self.assertIn("## [0.2.3] - 2026-12-01\n\n- a\n", renamed)
        self.assertIsNone(flow.unreleased_body(renamed))


class GuardAgreementTests(unittest.TestCase):
    """The pre-commit guard and the release read the open heading the same way."""

    def test_readable_forms_pass_both(self):
        """Every form the guard accepts is one publish reads."""
        for heading in ("## Unreleased", "## [Unreleased]", "## [0.2.3] - Unreleased",
                        "## [0.2.3] \u2014 Unreleased", "## unreleased  "):
            text = heading + "\n\n- a\n"
            self.assertEqual(changelog_guard.heading_problems(text), [], heading)
            self.assertEqual(flow.unreleased_body(text), "- a", heading)

    def test_forms_publish_cannot_read_are_rejected(self):
        """Fix: the guard counted these as the open section, but publish found none."""
        for heading in ("## [Next] - Unreleased", "## [0.2.3] - Unreleased (draft)", "## 0.2.3 - Unreleased",
                        "## [0.2.3] - Unreleasd, unreleased", "## [0.2] - Unreleased", "##  Unreleased"):
            text = heading + "\n\n- a\n"
            self.assertEqual(changelog_guard.unreadable_headings(text), [heading], heading)
            self.assertIsNone(flow.unreleased_body(text), heading)

    def test_two_open_sections_are_counted_and_subheadings_are_not(self):
        """A second open section is one problem; a ``###`` line naming the word is not a section."""
        two = "## Unreleased\n\n## [0.2.3] - Unreleased\n"
        self.assertEqual(len(changelog_guard.heading_problems(two)), 1)
        self.assertEqual(changelog_guard.heading_problems("## Unreleased\n\n### Unreleased notes\n"), [])


class LogLinkTests(unittest.TestCase):
    """Each section's ``[log]`` link must point at the version its heading names."""

    @staticmethod
    def _section(heading: str, link: str | None) -> str:
        """A one-section changelog under *heading*, with a ``[log]`` link to *link* when given."""
        overview = "Overview." + (f" [log]({link})" if link else "")
        return f"{heading}\n\n{overview}\n\n- a\n\n---\n"

    def test_expected_url_names_the_major_line_and_anchor(self):
        """0.2.3 maps to the 0.x page and the v0-2-3 anchor; 1.10.0 to 1.x and v1-10-0."""
        base = changelog_guard.LOG_URL_BASE
        self.assertEqual(changelog_guard.expected_log_url("0.2.3"), base + "0.x/#v0-2-3")
        self.assertEqual(changelog_guard.expected_log_url("1.10.0"), base + "1.x/#v1-10-0")

    def test_matching_links_and_missing_links_pass(self):
        """Released, planned and bare headings with a matching link, or none, have no problem."""
        url = changelog_guard.expected_log_url
        text = (self._section("## [0.2.3] - Unreleased", url("0.2.3"))
                + self._section("## [0.2.2] - 2026-11-30", url("0.2.2"))
                + self._section("## 0.2.1", url("0.2.1"))
                + self._section("## [0.1.0] - 2026-11-29", None))
        self.assertEqual(changelog_guard.log_link_problems(text), [])
        # The same file saved with CRLF line endings reads the same.
        self.assertEqual(changelog_guard.log_link_problems(text.replace("\n", "\r\n")), [])

    def test_wrong_anchor_major_line_or_host_is_refused(self):
        """A stale anchor, the wrong <major>.x page or another host each fail, named with the fix."""
        base = changelog_guard.LOG_URL_BASE
        for wrong in (base + "0.x/#v0-2-2", base + "1.x/#v0-2-3", base + "0.x/#v0-2-3/",
                      "https://example.com/changelog/0.x/#v0-2-3", "#v0-2-3"):
            problems = changelog_guard.log_link_problems(self._section("## [0.2.3] - 2026-11-30", wrong))
            self.assertEqual(len(problems), 1, wrong)
            self.assertIn(base + "0.x/#v0-2-3", problems[0])

    def test_each_link_is_judged_by_its_own_section(self):
        """A link copied into the next section is caught there, not accepted from the section above."""
        url = changelog_guard.expected_log_url
        text = self._section("## [0.2.3] - 2026-11-30", url("0.2.3")) + self._section("## [0.2.2] - 2026-11-30",
                                                                                     url("0.2.3"))
        problems = changelog_guard.log_link_problems(text)
        self.assertEqual(len(problems), 1)
        self.assertIn("0.2.2", problems[0])

    def test_unversioned_sections_and_comments_are_not_judged(self):
        """A bare Unreleased heading and the maintenance comment's placeholder link are skipped."""
        text = ("# Changelog\n\n<!-- [log](https://saropa.com/x/<major>.x/#vX-Y-Z) -->\n\n"
                + self._section("## Unreleased", "https://saropa.com/anything"))
        self.assertEqual(changelog_guard.log_link_problems(text), [])

    def test_repo_changelog_links_match(self):
        """The repo's own CHANGELOG.md passes, so build.py check passes on it."""
        text = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertEqual(changelog_guard.log_link_problems(text), [])


class ApplyVersionTests(unittest.TestCase):
    """apply_version on copies of the three release files in a temp folder."""

    def test_writes_all_three_files(self):
        """Manifest, lock and the one changelog get the version; no extension changelog is written.

        extension/CHANGELOG.md is a generated copy (git-ignored), made at package time.
        """
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            ext = repo / "extension"
            ext.mkdir()
            (ext / "package.json").write_text('{\n  "name": "x",\n  "version": "0.1.0"\n}\n', encoding="utf-8")
            (ext / "package-lock.json").write_text(JsonVersionTests.LOCK, encoding="utf-8")
            (repo / "CHANGELOG.md").write_text("# C\n\n## Unreleased\n\n- z\n\n## [0.2.0] - 2026-11-30\n",
                                               encoding="utf-8")
            plan = flow.Plan(dry_run=False, skip_open_vsx=False, version="0.2.1", name="x")
            with mock.patch.multiple(flow, REPO=repo, PACKAGE_JSON=ext / "package.json",
                                     PACKAGE_LOCK=ext / "package-lock.json", ROOT_CHANGELOG=repo / "CHANGELOG.md"):
                changed = flow.apply_version(plan)
            self.assertEqual(changed, ["extension/package.json", "extension/package-lock.json", "CHANGELOG.md"])
            self.assertEqual(json.loads((ext / "package.json").read_text(encoding="utf-8"))["version"], "0.2.1")
            self.assertFalse((ext / "CHANGELOG.md").exists())
            self.assertRegex((repo / "CHANGELOG.md").read_text(encoding="utf-8"),
                             r"## \[0\.2\.1\] - \d{4}-\d{2}-\d{2}")

    def test_wrong_log_link_under_a_bare_heading_writes_nothing(self):
        """Fix: a bare "## Unreleased" link was never judged; the renamed heading is checked first."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            ext = repo / "extension"
            ext.mkdir()
            files = {
                ext / "package.json": '{\n  "name": "x",\n  "version": "0.1.0"\n}\n',
                ext / "package-lock.json": JsonVersionTests.LOCK,
                # The link still names the previous release.
                repo / "CHANGELOG.md": "# C\n\n## Unreleased\n\nNew. [log]("
                                       + changelog_guard.expected_log_url("0.2.0") + ")\n\n- z\n",
            }
            for path, text in files.items():
                path.write_text(text, encoding="utf-8")
            plan = flow.Plan(dry_run=False, skip_open_vsx=False, version="0.2.1", name="x")
            with mock.patch.multiple(flow, REPO=repo, PACKAGE_JSON=ext / "package.json",
                                     PACKAGE_LOCK=ext / "package-lock.json", ROOT_CHANGELOG=repo / "CHANGELOG.md"):
                with self.assertRaises(ValueError) as caught:
                    flow.apply_version(plan)
            self.assertIn("#v0-2-1", str(caught.exception))
            for path, text in files.items():
                self.assertEqual(path.read_text(encoding="utf-8"), text, path.name)

    def test_release_files_hold_no_generated_copy(self):
        """The release commit never names the git-ignored extension/CHANGELOG.md."""
        self.assertNotIn(flow.EXTENSION / "CHANGELOG.md", flow.RELEASE_FILES)


class VsixLocationTests(unittest.TestCase):
    """The install file is at the repo root, and every later step names that file."""

    PLAN = flow.Plan(dry_run=True, skip_open_vsx=False, version="0.2.1", publisher="p", name="x")

    def test_plan_vsix_is_in_the_repo_root(self):
        """Not extension/: the package step moves the checked file to the root."""
        self.assertEqual(self.PLAN.vsix, flow.REPO / "x-0.2.1.vsix")

    def test_printed_commands_name_the_root_file(self):
        """Marketplace, Open VSX and GitHub release commands all use the root path."""
        commands = flow.step_commands(self.PLAN)
        for name in ("marketplace", "open vsx", "github release"):
            self.assertIn(f'"{self.PLAN.vsix}"', commands[name], name)
        # The uploads still run from extension/, in this platform's form.
        for name in ("marketplace", "open vsx"):
            self.assertTrue(commands[name].startswith(flow.cd_command(flow.EXTENSION) + " && "), name)

    def test_uploads_and_release_get_the_root_file(self):
        """The commands actually run receive the same path (every command replaced by a fake)."""
        done = mock.Mock(returncode=0, stdout="", stderr="")
        for action in (flow.publish_marketplace, flow.publish_open_vsx, flow.github_release):
            # which is faked so the GitHub path does not depend on gh being installed here.
            with mock.patch.object(flow, "run", return_value=done) as run, \
                    mock.patch.object(flow.shutil, "which", return_value="tool"):
                self.assertTrue(action(self.PLAN))
            self.assertIn(str(self.PLAN.vsix), run.call_args.args[0], action.__name__)

    def test_cd_command_per_platform(self):
        """``cd /d`` is cmd only; elsewhere a plain cd, quoted for a POSIX shell."""
        self.assertEqual(flow.cd_command("C:\\a b", windows=True), 'cd /d "C:\\a b"')
        self.assertEqual(flow.cd_command("/a/plain", windows=False), "cd /a/plain")
        self.assertEqual(flow.cd_command("/a b/$x", windows=False), "cd '/a b/$x'")


class SecretTests(unittest.TestCase):
    """Token values never reach the console."""

    def test_redact_masks_token_values(self):
        """A token value in child output is replaced."""
        env = {"VSCE_PAT": "abcdefghijklmnop", "OVSX_PAT": "zyxwvutsrqponmlk"}
        text = "auth abcdefghijklmnop and zyxwvutsrqponmlk"
        self.assertEqual(flow.redact(text, env), "auth *** and ***")

    def test_step_commands_hold_no_token(self):
        """The printed hand-finish commands never carry a token or a -p flag."""
        plan = flow.Plan(dry_run=True, skip_open_vsx=False, version="0.2.1", publisher="p", name="x")
        with mock.patch.dict("os.environ", {"VSCE_PAT": "abcdefghijklmnop", "OVSX_PAT": "zyxwvutsrqponmlk"}):
            joined = " ".join(flow.step_commands(plan).values())
        self.assertNotIn("abcdefghijklmnop", joined)
        self.assertNotIn("zyxwvutsrqponmlk", joined)
        self.assertNotIn(" -p ", joined)

    def test_skip_open_vsx_drops_its_command(self):
        """--skip-open-vsx leaves Open VSX out of the hand-finish list."""
        plan = flow.Plan(dry_run=True, skip_open_vsx=True, version="0.2.1", publisher="p", name="x")
        self.assertFalse(any("ovsx" in c for c in flow.remaining_commands(plan, "marketplace")))


class CredentialTests(unittest.TestCase):
    """Missing sign-ins become plain blockers."""

    def test_missing_tokens_are_blockers(self):
        """No Marketplace sign-in and no OVSX_PAT each give one blocker naming the fix."""
        plan = flow.Plan(dry_run=True, skip_open_vsx=False, publisher="p")
        # registry_env is faked: the real Windows settings must not decide the test.
        with mock.patch.object(flow, "marketplace_credential", return_value=""), \
                mock.patch.object(flow.shutil, "which", return_value=None), \
                mock.patch.object(flow, "registry_env", return_value=""), \
                mock.patch.dict("os.environ", {"OVSX_PAT": "", "VSCE_PAT": ""}):
            flow._check_credentials(plan)
        self.assertEqual(len(plan.blockers), 2)
        self.assertIn("VSCE_PAT", plan.blockers[0])
        self.assertIn("OVSX_PAT", plan.blockers[1])

    def test_release_workflow_needs_no_token(self):
        """With the release workflow no OVSX_PAT is looked up or needed, and Open VSX is not counted."""
        plan = flow.Plan(dry_run=True, skip_open_vsx=False, open_vsx_by_actions=True)
        with mock.patch.object(flow, "refresh_env") as lookup:
            self.assertEqual(flow.check_open_vsx(plan), [])
        lookup.assert_not_called()
        self.assertFalse(flow.open_vsx_counted(plan))
        self.assertIn("GitHub Actions", plan.notes[0])

    def test_release_workflow_skip_reasons_never_claim_published(self):
        """Each reason says what really happens; no local ovsx command is offered."""
        plan = flow.Plan(dry_run=True, skip_open_vsx=False, version="0.2.5", name="x", open_vsx_by_actions=True)
        self.assertIn("not published by this run", flow.skip_reason(plan, "open vsx"))
        self.assertFalse(any("ovsx" in c for c in flow.remaining_commands(plan, "marketplace")))
        plan.skip_open_vsx = True
        self.assertIn("does not stop", flow.skip_reason(plan, "open vsx"))
        plan.skip_github = True
        self.assertIn("not published", flow.skip_reason(plan, "open vsx"))

    def test_release_workflow_follow_up(self):
        """A new release points at the runs page; an existing one gets the dispatch command; none says not started."""
        plan = flow.Plan(dry_run=False, skip_open_vsx=False, version="0.2.5", name="x")
        self.assertEqual(flow.open_vsx_follow_up(plan), "")
        plan.open_vsx_by_actions = True
        # The answer depends on whether GitHub has the release, read through ``gh``. The test fixes
        # that answer: unpatched, it asked the real GitHub and passed or failed with the machine
        # (it failed in a cloud session, where ``gh`` found no release v0.2.5).
        with mock.patch.object(flow, "github_release_assets", return_value=[]):
            self.assertIn("gh workflow run release.yml -f tag=v0.2.5", flow.open_vsx_follow_up(plan))
        with mock.patch.object(flow, "github_release_assets", return_value=None):
            self.assertIn("no GitHub release v0.2.5 was found", flow.open_vsx_follow_up(plan))
        plan.release_created = True
        self.assertIn("not confirmed", flow.open_vsx_follow_up(plan))

    def test_workflow_is_read_from_head(self):
        """A workflow missing at HEAD, or without trusted publishing, leaves the token path in place."""
        text = (flow.REPO / flow.RELEASE_WORKFLOW).read_text(encoding="utf-8")
        for code, out, expected in ((0, text, True), (128, "", False), (0, "types: [published]", False)):
            answer = mock.Mock(returncode=code, stdout=out)
            with mock.patch.object(flow, "git", return_value=answer) as git:
                self.assertEqual(flow.workflow_handles_open_vsx(), expected)
            git.assert_called_once_with("show", "HEAD:.github/workflows/release.yml")

    def test_release_workflow_file(self):
        """Rules the workflow must keep: the ovsx pin, the flags, no environment, no inline input."""
        text = (flow.REPO / flow.RELEASE_WORKFLOW).read_text(encoding="utf-8")
        self.assertIn(f"ovsx@{flow.OVSX_VERSION} publish", text)
        self.assertIn("--skip-duplicate --trusted-publishing", text)
        self.assertIn("id-token: write", text)
        # The registration names no environment, so the job must not declare one.
        self.assertNotRegex(text, r"(?m)^\s*environment:")
        self.assertNotIn("OVSX_PAT", text)
        # Outside input reaches scripts only through the environment.
        scripts = text.split("run: |\n")[1:]
        self.assertEqual(len(scripts), 2)
        for script in scripts:
            body = script.split("\n\n")[0]
            self.assertNotIn("${{", body)

    def test_skip_open_vsx_needs_no_token(self):
        """With --skip-open-vsx a missing OVSX_PAT is a note, not a blocker."""
        plan = flow.Plan(dry_run=True, skip_open_vsx=True, publisher="p")
        with mock.patch.object(flow, "marketplace_credential", return_value="stored vsce login"), \
                mock.patch.object(flow.shutil, "which", return_value=None), \
                mock.patch.object(flow, "registry_env", return_value=""), \
                mock.patch.dict("os.environ", {"OVSX_PAT": ""}):
            flow._check_credentials(plan)
        self.assertEqual(plan.blockers, [])


class FormatTests(unittest.TestCase):
    """Progress text: 12-hour clock and elapsed time."""

    def test_clock_is_twelve_hour(self):
        """No leading zero, AM or PM."""
        self.assertRegex(flow.clock(), r"^\d{1,2}:\d{2} (AM|PM)$")

    def test_elapsed(self):
        """Seconds, minutes and hours each read plainly."""
        self.assertEqual(flow.elapsed(45), "45s")
        self.assertEqual(flow.elapsed(185), "3m 05s")
        self.assertEqual(flow.elapsed(3720), "1h 02m")


class EntryTests(unittest.TestCase):
    """scripts/publish.py picks the mode; an unattended start never publishes."""

    def setUp(self):
        """A fresh copy of the entry module per test; logs go to a temporary folder."""
        self.entry = _load_entry()
        _logs_in_temp(self)

    def test_no_console_runs_dry_run(self):
        """Without a console and without a mode, the dry run runs, never the full release."""
        with mock.patch.object(self.entry, "stdin_is_console", return_value=False), \
                mock.patch.object(self.entry, "dry_run", return_value=0) as dry, \
                mock.patch.object(self.entry, "full", return_value=0) as full:
            self.assertEqual(self.entry.main([]), 0)
        dry.assert_called_once()
        full.assert_not_called()

    def test_dry_run_flag_beats_full(self):
        """``full --dry-run`` is a dry run."""
        with mock.patch.object(self.entry, "dry_run", return_value=0) as dry, \
                mock.patch.object(self.entry, "full", return_value=0) as full:
            self.entry.main(["full", "--dry-run"])
        dry.assert_called_once()
        full.assert_not_called()

    def test_full_passes_options(self):
        """``full --version --skip-open-vsx`` reaches the full run unchanged."""
        with mock.patch.object(self.entry, "full", return_value=0) as full:
            self.entry.main(["full", "--version", "0.3.0", "--skip-open-vsx"])
        full.assert_called_once_with("0.3.0", True)

    def test_unknown_mode_is_usage_error(self):
        """A mistyped mode with no console to answer the prompt exits 2."""
        with mock.patch.object(self.entry.console, "stdin_is_console", return_value=False), \
                mock.patch("sys.stdout"):
            self.assertEqual(self.entry.main(["publish-now"]), 2)

    def test_full_stops_at_preflight_blocker(self):
        """Without a console a blocker aborts the full run before any file is written or command run."""
        def blocked(plan, _version):
            """Fake preflight that finds one blocker."""
            plan.blockers.append("OVSX_PAT is not set")
            return {**{c.name: [] for c in flow.CHECKS}, "Open VSX token": ["OVSX_PAT is not set"]}
        with mock.patch.object(self.entry.flow, "preflight", side_effect=blocked), \
                mock.patch.object(self.entry.console, "stdin_is_console", return_value=False), \
                mock.patch.object(self.entry.flow, "run_build") as build, \
                mock.patch.object(self.entry.flow, "apply_version") as apply, \
                mock.patch("sys.stdout"):
            self.assertEqual(self.entry.full(None, False), 1)
        build.assert_not_called()
        apply.assert_not_called()


if __name__ == "__main__":
    unittest.main()

class WatchReleaseRunTests(unittest.TestCase):
    """The post-release watch of the release.yml run: gh, the clock and the network are all fakes."""

    def setUp(self):
        self.plan = flow.Plan(dry_run=False, skip_open_vsx=False, version="0.2.5", name="saropa-translate",
                              publisher="saropa")
        self.plan.open_vsx_by_actions = True
        self.plan.release_created = True
        self.lines: list[str] = []
        self.sleeps: list[int] = []
        self.now = 0.0

    def _sleep(self, seconds):
        # Advances the fake clock instead of waiting.
        self.sleeps.append(seconds)
        self.now += seconds

    def _watch(self, runner, listed=True, cap=90):
        """Run the watch with fakes; *listed* is what the Open VSX read answers."""
        with mock.patch.object(flow, "open_vsx_has_version", return_value=listed):
            return flow.watch_release_run(self.plan, runner=runner, sleep=self._sleep,
                                          clock_fn=lambda: self.now, out=self.lines.append,
                                          cap=cap, interval=30)

    @staticmethod
    def _done(stdout="", code=0):
        return mock.Mock(returncode=code, stdout=stdout)

    def _gh(self, runs, view):
        """A fake gh: auth ok, ``run list`` pops from *runs*, ``run view`` answers *view*."""
        def runner(args):
            if args[1] == "auth":
                return self._done()
            # args is ["gh", "run", "list"|"view", ...]: the subcommand is args[2]. The fake used to test
            # args[1] ("run" for both), so every call got the view answer and no run was ever matched.
            if args[2] == "list":
                return self._done(json.dumps(runs.pop(0) if len(runs) > 1 else runs[0]))
            return self._done(json.dumps(view))
        return runner

    def test_success_is_confirmed_and_listed(self):
        runs = [[], [{"databaseId": 7, "headBranch": "v0.2.5", "url": "u"}]]
        view = {"status": "completed", "conclusion": "success", "url": "https://x/7", "jobs": []}
        line = self._watch(self._gh(runs, view))
        self.assertIn("Open VSX confirmed", line)
        self.assertIn("is listed", line)
        self.assertEqual(self.sleeps, [30])
        self.assertIn("check 1 of 3, 0:00 elapsed", self.lines[1])

    def test_failure_names_job_and_step(self):
        runs = [[{"databaseId": 7, "headBranch": "v0.2.5"}]]
        view = {"status": "completed", "conclusion": "failure", "url": "https://x/7",
                "jobs": [{"name": "open-vsx", "conclusion": "failure",
                          "steps": [{"name": "Publish", "conclusion": "failure"}]}]}
        line = self._watch(self._gh(runs, view))
        self.assertIn("open-vsx / Publish", line)
        self.assertIn("https://x/7", line)
        self.assertIn("gh run rerun 7 --failed", line)

    def test_never_started_hits_cap_without_real_sleep(self):
        line = self._watch(self._gh([[{"databaseId": 1, "headBranch": "v0.0.1"}]], {}))
        self.assertIn("started within 1:30", line)
        # Three checks, a sleep between each and none after the last.
        self.assertEqual(self.sleeps, [30, 30])

    def test_still_running_at_cap_gives_url(self):
        runs = [[{"databaseId": 7, "headBranch": "v0.2.5"}]]
        view = {"status": "in_progress", "conclusion": None, "url": "https://x/7", "jobs": []}
        line = self._watch(self._gh(runs, view))
        self.assertIn("still running", line)
        self.assertIn("https://x/7", line)

    def test_ctrl_c_exits_cleanly(self):
        def runner(args):
            if args[1] == "auth":
                return self._done()
            raise KeyboardInterrupt
        self.assertIn("stopped by Ctrl+C", self._watch(runner))

    def test_gh_missing_or_signed_out_keeps_pointer(self):
        def missing(args):
            raise FileNotFoundError
        self.assertIn("not installed", self._watch(missing))
        self.assertIn("not confirmed by this run", self._watch(missing))
        signed_out = lambda args: self._done(code=1)  # noqa: E731
        self.assertIn("not signed in", self._watch(signed_out))
        self.assertEqual(self.sleeps, [])
