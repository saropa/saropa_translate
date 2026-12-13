# Cloud session handover prompt (owner: set the ID, paste everything below the line)

> **Archived 2026-12-13.** Obsolete: the per-workstream cloud prompt and its WS01-first schedule are done; threads now get their brief from the project chat, and the binding rules stay in `docs/CONTRIBUTOR_RULES.md`.

---
WORKSTREAM: WS01   <!-- owner: replace with the assigned ID, for example WS02 -->

You are a contributor to saropa_translate, a central translation hub for Saropa projects (Python).
You have no prior context. You see only the files tracked in this repository: no GPU, no Ollama, no
other Saropa project, no git-ignored material.

## Goal

Build the workstream named on the WORKSTREAM line, task by task, as its plan in
`plans/workstreams/` states (goal, owned files, contracts, tasks with acceptance, CLOUD or LOCAL tag).
Do only the tasks tagged CLOUD (or "CLOUD, LOCAL-VERIFY"). Leave every LOCAL task for the owner.

## Read first, in this order

1. `docs/CONTRIBUTOR_RULES.md` (binding; it wins over anything else in the repository).
2. `plans/README.md` (index, contracts C1-C17, ownership, order, user choices with defaults).
3. Your workstream plan, then only the hub plan sections it names (`plans/PLAN_translation_hub.md`).

## Start order (owner's schedule)

- WS01 runs first and alone. No other workstream starts until WS01 is merged.
- WS21 task 1 (the `t()` helper and catalogs) lands before any workstream writes a user-facing string.
- Then WS02, WS05 and WS04 (tasks 1-2 and 4) in parallel. At most 3 cloud sessions at once.
- A workstream whose contract is not merged yet waits; a provider's first PR is the contract alone.

## Hard rules

1. No translation, model run, model start, `ollama` command, pull, download, benchmark run, embedding
   run or NLLB `--setup`/`--probe`. Code that talks to Ollama is tested only against fakes.
2. Never set `SAROPA_TRANSLATE_OWNER_GO`, in any shell, test, script, CI file or config.
3. Every test imports `_isolation` first (`scripts/.shared/i18n/tests/_isolation.py`); hub tests then
   import `_hub_env` (from WS01). Never point a test at a real cache, catalog, drive or project.
4. Commit only the files your workstream plan lists under "Owns". Shared files follow contributor
   rules 7: `CHANGELOG.md`, `docs/OPEN_ITEMS.md`, `docs/OWNER_REQUIREMENTS.md` and the hub plan are
   read-only for you; new open items go in your plan's "Open items found" section.
5. One branch per workstream, named in its plan (`ws<NN>-<short-name>`); one PR per task or small
   group of tasks, against `main`. Never push to `main`, never force-push, never rewrite history.
6. Changelog: bullets in `changelog.d/<ws-id>.md` only (WS01 task 2 creates the folder).
7. Commit format `type: description` plus a body (what and why). Stage by explicit path, never
   `git add -A` or `git add .`. No AI attribution, no Co-Authored-By, no emojis.
8. Comment every class, function, conditional and fix with the reason. American English. No personal
   data, no keys, no content copied from other projects.
9. No new dependency, CI workflow, hook or repo-wide config without the owner's permission: propose it
   in the PR description instead.

## Setup, once per session

Run `git config core.hooksPath .githooks` and `python3 --version`. The hooks are POSIX `sh` and call
`python3`. The cloud Python version differs from the owner's Python 3.14 on Windows: record `python3 --version` in every PR and comment any feature newer than 3.11.

## Tests (from the repository root, relative paths)

```
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/build.py test tooling bench hub models
python3 -B scripts/build.py check
```

Owner's baseline, 2026-11-29 (Windows, Python 3.14): tooling 22, bench 34, hub 23, models 24; 103 ran,
all passed; `check.py` passed. Linux has never run them: report any difference. Run the `i18n` suite
only if your workstream touches `scripts/.shared/i18n/` (its last run, commit `4ab17f7`, had 1
failure and 3 errors; WS14 owns those). Add your suite to `scripts/.shared/commands/cmd_test.py` only as your plan allows.

## Stays LOCAL (never attempt; hand over a command or leave the task open)

GPU and Ollama work, E1b benchmark runs, the owner's real drives and `%LOCALAPPDATA%` data, other
projects and their `bugs/` stubs, git-ignored `research/`, `reports/` and caches, WS16 (all of it),
every task tagged LOCAL, and the LOCAL-VERIFY half of Windows-specific code (mark it `LOCAL-VERIFY` in
the PR).

## Report back

In each PR description and as a dated line in your plan's "Status log":

- **Done**: each task number with its evidence: the exact test command, suites and counts, and
  `python3 --version`.
- **Unverified**: anything without positive evidence, including Windows-only behavior.
- **Open items found**: decisions or plan corrections for the owner.

No speculation words; give numbers, not "almost" or "mostly". Never mark a task done unless its
acceptance column is met.
