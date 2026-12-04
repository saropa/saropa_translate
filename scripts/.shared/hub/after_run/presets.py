"""Ready-made after-run steps a screen offers to add (UI plan 9.6, "Saropa Contacts after-translation upload").

A preset only fills in the step a person would otherwise type: adding it
writes the project's settings through ``projconf change --op add-after-step``
like any hand-written step, and it still runs only after the owner enables it
on this PC. Nothing here runs anything.

The Contacts steps follow ``D:\\src\\contacts\\scripts\\l10n\\README.md`` (plan
9.6): ``regen_l10n.py`` first, because publish reads ``assets/l10n/`` and
does not copy from ``lib/l10n/``; then the publish, which uploads. The
publish's note states what the step card must say (uploads without asking,
deletes server files of removed languages, commits locally even after a
failed upload); its exit codes are the README's.
"""
from __future__ import annotations

from pathlib import Path

from hub.l10n import t

# The Python that runs translation work on the owner's PC (project CLAUDE.md, "Translation Python").
TRANSLATION_PYTHON = r"D:\Tools\Python\Python314\python.exe"
# The file whose presence says a folder is Saropa Contacts (the preset is then suggested first).
_CONTACTS_MARKER = ("scripts", "l10n", "setup_arb_translate.py")


def _contacts_steps() -> list[dict]:
    """The two Contacts steps in run order, each as a settings-file ``after_run`` entry."""
    return [
        {"name": t("after_run.preset.contacts.regen.name"),
         # Relative script path: the step runs in the project folder, wherever Contacts is checked out.
         "command": [TRANSLATION_PYTHON, r"scripts\l10n\regen_l10n.py"],
         "note": t("after_run.preset.contacts.regen.note")},
        {"name": t("after_run.preset.contacts.publish.name"),
         "command": [TRANSLATION_PYTHON, r"scripts\l10n\setup_arb_translate.py", "--run-mode", "publish"],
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
