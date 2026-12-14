"""Ready-made after-run steps a screen offers to add (UI plan 9.6, "Saropa Contacts after-translation upload").

A preset only fills in the step a person would otherwise type: adding it
writes the project's settings through ``projconf change --op add-after-step``
like any hand-written step, and it still runs only after the owner enables it
on this PC. Nothing here runs anything.

The Contacts steps follow Saropa Contacts' own ``scripts/l10n/README.md``
(plan 9.6): ``regen_l10n.py`` first, before any commit, because the project's
commit check needs its cleanup and publish reads ``assets/l10n/`` and does
not copy from ``lib/l10n/``; then the publish, which uploads. The
publish's note states what the step card must say (uploads without asking,
deletes server files of removed languages, commits locally even after a
failed upload); its exit codes are the README's.

The saropa.com steps (owner decision 5 of ``docs/analysis/saropa_com_support.md``):
the site's text refresh before a run (so the tool translates the current
English) and its page build after. Both pass ``--no-git``: commits go
through the tool's Commit tab, never the site's own branch-and-commit. The
tool never publishes or deploys the site.
"""
from __future__ import annotations

import sys
import sysconfig
from pathlib import Path

from hub.l10n import t

# The file whose presence says a folder is Saropa Contacts (the preset is then suggested first).
_CONTACTS_MARKER = ("scripts", "l10n", "setup_arb_translate.py")
# saropa.com's page tool, inside the project (forward slashes: the step runs wherever the site is checked out).
_SITE_SCRIPT = "scripts/setup_arb_translate.py"
# The site's page-text extractor: present only in saropa.com, so its presence suggests the site's preset.
_SITE_MARKER = ("scripts", "modules", "i18n", "i18n_extract.py")
# Contacts' CI guard on the generated Dart entry file: present only where the lookup split exists, so its presence
# suggests the Dart checks preset. The other Dart tools of the project (split, strip, remote class) are run by its
# regen script, which the first Contacts preset already wires; they are not offered a second time.
_CONTACTS_DART_MARKER = ("scripts", "audit", "ci", "ci_guard_l10n_orchestrator_not_en_only.py")
# Contacts' static JSON bundle audit; its presence suggests the bundle checks preset.
_CONTACTS_BUNDLE_MARKER = ("scripts", "l10n", "tools", "audit_static_bundles.py")
# A Flutter project's own generator settings: its presence suggests the plain gen-l10n step.
_FLUTTER_MARKER = "l10n.yaml"
# The site's own switch that skips its branch-and-commit, so the tool's Commit tab commits instead.
_SITE_NO_GIT = "--no-git"


def _translation_python() -> str:
    """The default Python of a project script: the one running this tool, in its standard (not free-threaded) build.

    Taken from the running interpreter, never a fixed install folder: this file ships in the install package,
    and the path must exist on the PC that adds the step.
    """
    # The Windows launcher's "py -3" (the extension's default) can pick a free-threaded build such as
    # python3.14t.exe, which translation work must not use; the standard python.exe is installed beside it.
    if sysconfig.get_config_var("Py_GIL_DISABLED"):
        standard = Path(sys.executable).with_name("python.exe")
        # Only a free-threaded-only install lacks the sibling; its own interpreter is then all there is.
        if standard.is_file():
            return str(standard)
    return sys.executable


def _contacts_steps() -> list[dict]:
    """The three Contacts steps in run order, each as a settings-file ``after_run`` entry.

    Fix (UI plan 9.6b): the steps used to be commands holding the full path of the Python that added them, so
    the settings file carried one PC's install folder and the card offered no Python list. They are now
    project scripts: the Python is chosen on each PC in the step's card (default: the tool's own standard
    build, ``_translation_python``), and the settings hold only paths inside the project.
    """
    return [
        {"name": t("after_run.preset.contacts.regen.name"),
         # Inside the project, forward slashes: the step runs wherever Contacts is checked out, on any PC.
         "script": "scripts/l10n/regen_l10n.py",
         # Before the commit: Contacts' pre-commit check refuses the files until this cleanup has run (it removes
         # looped machine output and fixes placeholders). Fix: as an "after" step it ran only after the commit,
         # which the check had already refused, so it never ran at all.
         "when": "before_commit",
         "note": t("after_run.preset.contacts.regen.note")},
        # Also before the commit: new suppressions from generated code make the pre-commit lint-baseline check
        # refuse the commit ("N new, M missing rationale") unless the baseline is rebuilt first. The automatic
        # commit then takes the rebuilt lint_baseline.yaml along with the language files (it recognizes this
        # step by "lint_baseline" in the script path, extension/src/git/commitPrep.ts).
        {"name": t("after_run.preset.contacts.baseline.name"),
         "script": "scripts/audit/lint/lint_baseline_generate.py", "when": "before_commit",
         "note": t("after_run.preset.contacts.baseline.note")},
        {"name": t("after_run.preset.contacts.publish.name"),
         "script": "scripts/l10n/setup_arb_translate.py", "args": ["--run-mode", "publish"],
         # Uploads to the server and deletes server files: a manual run confirms inline first.
         "irreversible": True,
         "note": t("after_run.preset.contacts.publish.note"),
         "exit_codes": {"1": t("after_run.preset.contacts.code1"), "2": t("after_run.preset.contacts.code2"),
                        "3": t("after_run.preset.contacts.code3"), "4": t("after_run.preset.contacts.code4"),
                        "130": t("after_run.preset.contacts.code130")}},
    ]


def _site_steps() -> list[dict]:
    """saropa.com's two steps: refresh the English page texts before a run, build the language pages after.

    Each is a project script like the Contacts steps, so the Python is chosen
    per PC. Neither is irreversible: the refresh rewrites only the site's
    English text files and the build only its generated pages, both inside
    the project, both undone with Git. Each runs only after the owner allows
    it on this PC (owner decision 5: opt-in).
    """
    return [
        {"name": t("after_run.preset.site.refresh.name"), "script": _SITE_SCRIPT,
         "args": ["--dry-run", _SITE_NO_GIT],
         # Before: the run must translate the English the pages hold now.
         "when": "before", "note": t("after_run.preset.site.refresh.note")},
        {"name": t("after_run.preset.site.build.name"), "script": _SITE_SCRIPT,
         "args": ["--generate", _SITE_NO_GIT],
         "when": "after", "note": t("after_run.preset.site.build.note")},
    ]


def _contacts_dart_steps() -> list[dict]:
    """Contacts' two Dart commit guards, each a project script run before the commit (its own exit 1 refuses)."""
    return [
        {"name": t("after_run.preset.contactsdart.orchestrator.name"),
         "script": "scripts/audit/ci/ci_guard_l10n_orchestrator_not_en_only.py", "when": "before_commit",
         "note": t("after_run.preset.contactsdart.orchestrator.note"),
         "exit_codes": {"1": t("after_run.preset.contactsdart.code1")}},
        {"name": t("after_run.preset.contactsdart.overrides.name"),
         "script": "scripts/audit/ci/ci_guard_dependency_overrides_sync.py", "when": "before_commit",
         "note": t("after_run.preset.contactsdart.overrides.note"),
         "exit_codes": {"1": t("after_run.preset.contactsdart.code1")}},
    ]


def _contacts_bundle_steps() -> list[dict]:
    """Contacts' static JSON bundle value gate: the audit before a commit, and the strip as a button-only step."""
    return [
        {"name": t("after_run.preset.bundles.audit.name"), "script": "scripts/l10n/tools/audit_static_bundles.py",
         "args": ["--fail-on-hard"], "when": "before_commit", "note": t("after_run.preset.bundles.audit.note"),
         "exit_codes": {"1": t("after_run.preset.contactsdart.code1")}},
        # Writes the bundles and the ledger: only when the owner presses Run, never by itself around a run.
        {"name": t("after_run.preset.bundles.strip.name"), "script": "scripts/l10n/tools/strip_static_bundle_rejects.py",
         "args": ["--apply"], "when": "manual", "note": t("after_run.preset.bundles.strip.note")},
    ]


def _flutter_steps() -> list[dict]:
    """``flutter gen-l10n`` as a plain command: the Dart files the app reads are rebuilt from the new translations.

    A command, not a script: it is Flutter's own tool, so there is no project script to wire. The runner checks
    that Flutter exists before starting and says what to do when it does not (``toolchain``).
    """
    return [{"name": t("after_run.preset.flutter.gen.name"), "command": "flutter gen-l10n", "when": "after",
             "note": t("after_run.preset.flutter.gen.note")}]


def _about(steps: list[dict], keys: list[str]) -> dict[str, str]:
    """One plain sentence per step, keyed by the step's name: what it does and why it is offered.

    The sentences are kept beside the steps, never inside them: a step is written verbatim into the project's
    settings, which accept only their own fields. The screen "After Translating" looks a listed step up here by
    name, so a project whose settings already hold the step (added before these sentences existed) gets the
    sentence too, instead of the first line of a long technical note.
    """
    return {step["name"]: t(key) for step, key in zip(steps, keys)}


def presets(folder: Path) -> list[dict]:
    """Every preset: ``{"id", "name", "suggested", "steps", "about"}``; ``suggested`` when *folder* looks like its project."""
    root = Path(folder)
    contacts = root.joinpath(*_CONTACTS_MARKER).is_file()
    site = root.joinpath(*_SITE_MARKER).is_file()
    contacts_steps = _contacts_steps()
    site_steps = _site_steps()
    dart_steps = _contacts_dart_steps()
    bundle_steps = _contacts_bundle_steps()
    flutter_steps = _flutter_steps()
    # A project whose own regen script already runs gen-l10n (with its staging folder) must not also get a bare
    # gen-l10n: Contacts' l10n.yaml sends the output to a staging folder on purpose.
    plain_flutter = root.joinpath(_FLUTTER_MARKER).is_file() and not contacts
    return [{"id": "saropa_contacts_upload", "name": t("after_run.preset.contacts.name"),
             "suggested": contacts, "steps": contacts_steps,
             "about": _about(contacts_steps, ["after_run.preset.contacts.regen.about", "after_run.preset.contacts.baseline.about",
                                                      "after_run.preset.contacts.publish.about"])},
            {"id": "saropa_com_pages", "name": t("after_run.preset.site.name"),
             "suggested": site, "steps": site_steps,
             "about": _about(site_steps, ["after_run.preset.site.refresh.about", "after_run.preset.site.build.about"])},
            {"id": "saropa_contacts_dart_checks", "name": t("after_run.preset.contactsdart.name"),
             "suggested": root.joinpath(*_CONTACTS_DART_MARKER).is_file(), "steps": dart_steps,
             "about": _about(dart_steps, ["after_run.preset.contactsdart.orchestrator.about",
                                          "after_run.preset.contactsdart.overrides.about"])},
            {"id": "saropa_contacts_static_bundles", "name": t("after_run.preset.bundles.name"),
             "suggested": root.joinpath(*_CONTACTS_BUNDLE_MARKER).is_file(), "steps": bundle_steps,
             "about": _about(bundle_steps, ["after_run.preset.bundles.audit.about", "after_run.preset.bundles.strip.about"])},
            {"id": "flutter_gen_l10n", "name": t("after_run.preset.flutter.name"),
             "suggested": plain_flutter, "steps": flutter_steps,
             "about": _about(flutter_steps, ["after_run.preset.flutter.gen.about"])}]
