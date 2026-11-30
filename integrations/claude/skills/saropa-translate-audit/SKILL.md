---
name: saropa-translate-audit
description: Audit a project's translations with the Saropa Translate hub and explain what is wrong. Use when the user asks how good a project's translations are, what is broken, or what to fix first.
---

# Audit translations with Saropa Translate

The hub manages the translations of the user's registered projects. US English is the source
language: it is never translated, changed or audited as a translation. Other English variants
(en-GB and so on) are translations.

## Steps

1. `hub_status`: the registered projects (by name; never by folder), the newest audit and the
   user's agent access level. Use only registered names.
2. `audit_project` for the project. It writes only the audit file in the hub folder.
3. `list_findings` for the project (add `severity: "hard"` first; hard findings block a write and
   mean a broken string in the app).
4. Group the findings by `check_id` and call `explain_check` once per id: it says what the check
   means and how a finding of it is fixed.
5. `key_scan` for keys the code uses that no catalog has, and keys nobody uses.
6. `doctor` when the audit reports config findings.

## Report

Lead with the answer: how many hard findings, in how many languages, and the three groups to fix
first (the most strings first). Then the soft findings in one line. Name the next step: the
`saropa-translate-fix-findings` skill fixes them.

## Never

- Never edit a translation file by hand, even to fix one character: a hand edit skips every check.
  The plugin's guard refuses it; use the tools.
- Never run or ask for a translation run here; auditing reads only.
