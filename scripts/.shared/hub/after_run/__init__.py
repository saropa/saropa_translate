"""The project's own steps after a translation run (UI plan 9.6, work item 18).

A project lists its steps in ``after_run`` of its settings file
(``hub.project_config.schema``); this package decides whether a step may run
on this PC and runs it.

* ``steps``: reads a project's steps and keeps, per PC, which of them the
  owner enabled and which run automatically. A settings file is not proof of
  the owner's consent, so a listed step never runs until the owner enables
  it here, and a changed command needs enabling again.
* ``runner``: runs one step in the project folder, streams its output, writes
  its log and words its exit result.
* ``presets``: ready-made steps a screen offers (Saropa Contacts' upload).

The command is ``scripts/translate.py after_run`` (``hub.cli.after_run``).
"""
