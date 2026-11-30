---
description: Audit one project's translations and list what to fix first
argument-hint: <project>
---

Use the saropa-translate tools on project `$ARGUMENTS` (ask for the name if it is empty; list
names with `hub_status`). Run `audit_project`, then `list_findings` for that project. Group the
findings by check id, explain each group in one line with `explain_check`, and list what to fix
first: hard findings before soft, the largest groups first. Change nothing.
