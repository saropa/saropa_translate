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
    contacts = Path(folder).joinpath(*_CONTACTS_MARKER).is_file()
    site = Path(folder).joinpath(*_SITE_MARKER).is_file()
    contacts_steps = _contacts_steps()
    site_steps = _site_steps()
    return [{"id": "saropa_contacts_upload", "name": t("after_run.preset.contacts.name"),
             "suggested": contacts, "steps": contacts_steps,
             "about": _about(contacts_steps, ["after_run.preset.contacts.regen.about", "after_run.preset.contacts.baseline.about",
                                                      "after_run.preset.contacts.publish.about"])},
            {"id": "saropa_com_pages", "name": t("after_run.preset.site.name"),
             "suggested": site, "steps": site_steps,
             "about": _about(site_steps, ["after_run.preset.site.refresh.about", "after_run.preset.site.build.about"])}]
