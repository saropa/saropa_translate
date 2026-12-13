# WS06: config rules on the real projects

**Status: Closed 2026-11-30.** Agent work, not owner work: moved. Remaining agent work is listed in `bugs/human/HUB_ON_REAL_PROJECTS_PC_CHECKS.md`.

Plan: `plans/history/2026.12/2026.12.13/ws06_config_check.md` task 6 and the LOCAL-VERIFY half of task 4.

**Prerequisite:** [HUB_PROJECT_SETUP_PREREQUISITE.md](HUB_PROJECT_SETUP_PREREQUISITE.md).

## 1. Every rule on every project

**Why:** each finding in `docs/CONFIG_AUDIT_2026-11-29.md` should be reported by a rule, or be
listed as "not automatable" with a reason.

```bat
py -3 scripts\translate.py doctor --config <project> --json > %TEMP%\<project>_doctor.json
```

Ask Claude to compare each output with the config audit.

## 2. Real git layouts

**Why:** the hook rule reads `.git/config` as text. Not tested on: a worktree (where `.git` is a
file), a global `core.hooksPath`, and a project with `.githooks/` but no hooks path set.

Include at least one worktree and one project with a global hooks path in the run above.

## Pass

Every audit finding accounted for; no false hook finding on a worktree or a global hooks path.

## Record

Paste the comparison in the project chat.
