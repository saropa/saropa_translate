# Contributor rules

Binding for every contributor and every session, local or in the cloud. The owner's private agent
instructions are not tracked; this file carries every rule from them that applies to this repository.
Where this file and `CONTRIBUTING.md` differ, this file wins for workstream branches.

## 1. Runs, models and downloads

1. **No translation run, model run or start, `ollama serve`, `ollama pull`, download, benchmark,
   embedding run (bge-m3) or NLLB `--setup`/`--probe` without the owner saying "run it" for that
   specific run.** When blocked, hand over a ready-to-run command with absolute paths and stop.
2. **Never set `SAROPA_TRANSLATE_OWNER_GO`** (the code gate, value `run-it`), in a shell, a test, a
   script, CI or a config file. Only the owner sets it, for one run.
3. **In the product, a job the owner queues or schedules is the owner's go-ahead**, including pause
   and resume (ruling D1). This covers jobs the owner creates through the hub's own controls. It does
   not cover anything a hook, CI or publish step creates. An agent job counts only when the user
   directed it and the user's agent access setting allows it (ruling D36, WS25); agents developing
   this repository still need "run it". How the
   code tells the two apart is an open design detail (`docs/OPEN_ITEMS.md`, "Design details left open
   by D1").
4. No new NLLB runs (D4).
5. Cloud sessions have no GPU and no Ollama. Code that talks to Ollama is tested only against a fake
   engine or a mocked HTTP layer; tests block sockets and subprocesses.

## 2. Tests

1. **Every test imports `_isolation` first**, before any pipeline or hub module:
   `scripts/.shared/i18n/tests/_isolation.py` (points the cache at a temp folder, removes the owner
   go-ahead and target variables). Hub tests reach it the way `scripts/.shared/hub/tests/test_storage.py`
   does. A test without it is a defect.
2. Hub tests also import `_hub_env` (workstream WS01) right after `_isolation`: no sockets, no
   subprocesses, `scripts/.shared` on `sys.path`.
3. Never point a test at a real `.cache/`, a real catalog, another project or a real drive.
4. Run tests through `scripts/build.py test` (suites `tooling`, `i18n`, `bench`, `hub`, `models`). Scope runs to the
   suites you touched; say which suites ran and their counts in the PR.

## 3. Other projects and data

1. **Other projects are never edited from this repository**, with two exceptions, both decided by the
   owner: (a) bug stubs in another project's `bugs/` (ruling D35: full report in this repo's `bugs/qa_queue/`,
   stub with hub ID and path there, status only here), and (b) a project's migration after the owner
   approves that project's migration. saropa_lints is read-only: `target_paths.is_protected` refuses
   it as a target or output.
2. Other projects are not available online. Cloud sessions see only the files tracked here.
3. No content copied from another project is committed without the owner's approval of that export
   (fixtures included). Synthetic fixtures are fine.
4. **No personal data** in commits, fixtures, plans or PR text: no names, e-mail addresses, user-profile
   paths, machine names, tokens, keys or credential file names.
5. **API keys never appear** in the repository, logs, reports, audit JSON, error messages or
   command-line arguments; tests use fake keys only (owner ruling R26, `plans/history/2026.12/2026.12.13/ws20_api_keys.md`).
6. No new dependency, asset folder or shared infrastructure (CI workflow, hook, repo-wide config)
   without the owner's permission. Propose it in the PR description.

## 4. Code

1. **Comment every class, function, conditional, fix and non-obvious block with the reason**: the
   intent, the constraint or the bug it fixes. Missing comments are a defect.
2. American English everywhere (the pre-commit hook checks `.py`, `.md`, `.yaml`).
3. Durable scripts are Python. Throwaway scripts live outside the repo (`D:\tmp\` locally, the system
   temp folder in the cloud).
4. Each literal in one place. Nullable-safe collection access.
5. Python version: the owner runs `D:\Tools\Python\Python314\python.exe` (3.14, not 3.14t). The cloud
   interpreter is a different version (run `python3 --version`). Write code that runs on both; record `python --version` in the
   PR; flag any feature newer than 3.11 in a comment.
6. Windows is the only target platform. Code that depends on Windows (paths with drive letters, file
   locking, `os.replace` over an open file, CRLF, named mutexes, ctypes, PowerShell) may be written in
   the cloud but is verified only on the owner's PC: mark it `LOCAL-VERIFY` in the PR.
7. UI copy (extension, dashboard): no first-person voice, strings through `l10n()` or a string
   catalog, design tokens instead of raw colors, every click gives a visible outcome.

## 5. Writing

1. No speculation words ("presumably", "probably", "likely", "I think", "appears to be"). No
   "almost", "mostly", "nearly": give the number.
2. Label claims as in the plan: **measured**, **source**, **estimate**, **unverified**. Without
   positive evidence, write "unverified".
3. Never mark a task done unless it is; never hide remaining work under a checked parent.

## 6. Git

1. Once per clone: `git config core.hooksPath .githooks`. The hooks reject AI attribution, block
   staged agent material (`.claude/`, `CLAUDE*.md`, handovers, `research/`), enforce US spelling and a
   single open changelog section (`## [X.Y.Z] - Unreleased`).
2. Commit message: `type: description` (feat, fix, refactor, docs, test, chore, perf, style) plus a
   body that says what changed and why. No Co-Authored-By, no AI attribution, no emojis.
3. Stage by explicit path; never `git add -A` or `git add .`.
4. One branch per workstream (`ws<NN>-<short-name>`), one PR per task or small group of tasks, opened
   against `main`. Never push to `main`, never force-push a shared branch, never rewrite history. The
   owner manages remotes and merges.
5. Commit only files your workstream owns (its plan lists them). Touching another workstream's file
   needs that file's owner to agree in the PR.

## 7. Shared files (merge-conflict rules)

| File | Rule |
|---|---|
| `CHANGELOG.md` | Workstream branches do not edit it. Each workstream writes its entries as bullets in its own fragment `changelog.d/<ws-id>.md` (created by the workstream; one file per workstream, so no two PRs touch the same file). The owner's local session folds fragments into the single open section (`## [X.Y.Z] - Unreleased`) after merging and empties them. |
| `docs/OPEN_ITEMS.md`, `docs/OWNER_REQUIREMENTS.md`, `plans/PLAN_translation_hub.md` | Read-only for workstreams. Record a new open item, decision request or plan correction in the "Open items found" section of your own workstream plan; the owner's session moves it. |
| Your own workstream plan | Only its workstream edits it: status log, task ticks, open items found. |
| `scripts/.shared/commands/cmd_test.py`, `scripts/.shared/commands/cmd_check.py`, `.gitattributes`, `.githooks/` | Owned by WS01. A one-line suite registration by another workstream is allowed when its plan says so. |
| `scripts/.shared/hub/__init__.py` | Frozen. New hub areas are subpackages with their own `__init__.py`. |
| `bugs/` | New bug files are fine (one file per bug, unique name). Do not edit a bug file another workstream or session is working; put the fix reference in your PR and the owner's session updates the bug. |

## 8. Finished work

Finished plans and closed bugs move to `plans/history/YYYY.MM/YYYY.MM.DD/<name>.md`, dated by the
completion date, lowercase name, no date prefix, no `_done` suffix. Never `plans/done/`.

## 9. CLOUD and LOCAL

- **CLOUD**: buildable and testable from this repository alone, with fixtures, no GPU, no Ollama, no
  other project, no download from Hugging Face or ollama.com. Claude Code on the web: about 4 vCPU,
  16 GB RAM, 30 GB disk, no GPU stated, Python 3 with pytest and ruff, only tracked files present.
  Cloud sessions draw on the same usage limits as local ones, so run few in parallel.
- **LOCAL**: needs the owner's Windows PC: GPU, Ollama, real drives, other projects, git-ignored
  material (`research/`, `reports/`, caches), or a "run it".
