"""Ready-made after-run steps a screen offers to add (UI plan 9.6, "Saropa Contacts after-translation upload").

A preset only fills in the step a person would otherwise type: adding it
writes the project's settings through ``projconf change --op add-after-step``
like any hand-written step, and it still runs only after the owner enables it
on this PC. Nothing here runs anything.

The Contacts steps follow Saropa Contacts' own ``scripts/l10n/README.md``
(plan 9.6): ``regen_l10n.py`` first, because publish reads ``assets/l10n/``
and does not copy from ``lib/l10n/``; then the publish, which uploads. The
publish's note states what the step card must say (uploads without asking,
deletes server files of removed languages, commits locally even after a
failed upload); its exit codes are the README's.
"""
from __future__ import annotations

import sys
import sysconfig
from pathlib import Path

from hub.l10n import t

# The file whose presence says a folder is Saropa Contacts (the preset is then suggested first).
_CONTACTS_MARKER = ("scripts", "l10n", "setup_arb_translate.py")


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
    """The two Contacts steps in run order, each as a settings-file ``after_run`` entry.

    Fix (UI plan 9.6b): the steps used to be commands holding the full path of the Python that added them, so
    the settings file carried one PC's install folder and the card offered no Python list. They are now
    project scripts: the Python is chosen on each PC in the step's card (default: the tool's own standard
    build, ``_translation_python``), and the settings hold only paths inside the project.
    """
    return [
        {"name": t("after_run.preset.contacts.regen.name"),
         # Inside the project, forward slashes: the step runs wherever Contacts is checked out, on any PC.
         "script": "scripts/l10n/regen_l10n.py",
         "note": t("after_run.preset.contacts.regen.note")},
        {"name": t("after_run.preset.contacts.publish.name"),
         "script": "scripts/l10n/setup_arb_translate.py", "args": ["--run-mode", "publish"],
         # Uploads to the server and deletes server files: a manual run confirms inline first.
         "irreversible": True,
         "note": t("after_run.preset.contacts.publish.note"),
         "exit_codes": {"1": t("after_run.preset.contacts.code1"), "2": t("after_run.preset.contacts.code2"),
                        "3": t("after_run.preset.contacts.code3"), "4": t("after_run.preset.contacts.code4"),
                        "130": t("after_run.preset.contacts.code130")}},
    ]


def presets(folder: Path) -> list[dict]:
    """Every preset: ``{"id", "name", "suggested", "steps"}``; ``suggested`` when *folder* looks like its project."""
    contacts = Path(folder).joinpath(*_CONTACTS_MARKER).is_file()
    return [{"id": "saropa_contacts_upload", "name": t("after_run.preset.contacts.name"),
             "suggested": contacts, "steps": _contacts_steps()}]
