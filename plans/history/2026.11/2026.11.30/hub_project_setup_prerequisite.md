# Register the projects with the hub (prerequisite)

**Status: Closed 2026-11-30.** Obsolete. On build/integ (d55dd81, hub/health/project.py) the project check registers the open folder in the tool's data folder (`project_configs/`) and writes nothing into the project, so no owner command is needed. Registry on 2026-11-30: jupiter-tablet and saropa_lints. Registering the other projects is agent work. Remaining agent work is listed in `bugs/human/HUB_ON_REAL_PROJECTS_PC_CHECKS.md`.

**Why:** `audit`, `doctor`, `keyscan`, `levels` and the reports find a project through the hub's
per-machine registry and read the project's `.saropa-translate/config.yaml`. Every "run on every
project" item in this folder waits on this.

## Step

One command, with every project folder:

```bat
py -3 scripts\translate.py projects add D:\src\saropa_lints D:\src\saropa_workspace D:\src\contacts ...
```

Name every project in `docs/CONFIG_AUDIT_2026-11-29.md`. For each folder it:

- adds the project to `%LOCALAPPDATA%\saropa-translate\registry.yaml` with
  `migration_approved: false`, so nothing can write its catalogs until you approve its migration;
- writes `.saropa-translate\config.yaml` in the project from the catalogs it finds (ARB files,
  `package.nls.*.json`, `l10n/bundle.l10n.*.json`, `locales/<tag>.json` folders), and prints each one.
  An existing config is never overwritten. No catalog is read or changed.

Leave the new `.saropa-translate\` folders uncommitted until each project's migration is approved
(ruling D30). Running the command again is safe.

## When a project says "written by hand"

saropa.com (hash-keyed TM), the TypeScript string registries (saropa_drift_advisor,
saropa_log_capture) and the contacts JSON data packs cannot be found from file names. For those, ask
Claude in the project chat: "write the hub config for <project> from the config audit".

## Pass

`py -3 scripts\translate.py projects list` lists every project, and
`py -3 scripts\translate.py doctor --config saropa_lints` runs (findings are expected; an error
about a missing config is not).

## Record

Paste the `projects add` output in the project chat.
