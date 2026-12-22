# scripts

Three entry points plus this README; everything else lives in `.shared/` (Saropa convention, as in
`contacts/scripts/.shared`). `.shared` is not a package name, so the entry points add the folder to
`sys.path` and modules import flat.

| Entry point | For |
|---|---|
| `translate.py` | The translation tools: validators, engine status, models, storage profiling, benchmark, engine API keys, PC setup check, daemon, hub status, audit, scan, findings, doctor, settings, setup, key scan, reports, quality levels, catalog gate, manual set, restore from a run backup, project registration, English variants and the translation run |
| `build.py` | The project build: static checks, then unit tests |
| `publish.py` | The VS Code extension release: Marketplace, Open VSX, git tag and GitHub release |

## build.py

```
py -3 scripts/build.py                    # numbered menu on a console; full build otherwise
py -3 scripts/build.py full [suite ...]   # checks, then tests (default)
py -3 scripts/build.py check              # static checks only
py -3 scripts/build.py test [suite ...]   # unit tests only
py -3 scripts/build.py package            # private VS Code install file (.vsix) from extension/
py -3 scripts/build.py --help
```

| Step | Does | Gate |
|---|---|---|
| `check` | Parse all scripts, US spelling scan, changelog section count, then the fast static guards (also run by the pre-commit hook; a mechanical fix is applied and staged) | none (static) |
| `test` | Unit tests (suites `tooling`, `i18n`, `bench`, `hub`, `models`, `daemon`, `extension`; default all; the names come from `.shared/suite_table.py`) with cache isolation; `extension` is `npm test`, skipped when `extension/node_modules` is absent | isolation env |
| `package` | Compile and test the extension, write the `.vsix`, check its content and put it in the repo root; never part of `full`; needs `npm install` in `extension/` | none |

Each step shows step N of M, percent done, its 12-hour start time and the time so far, in color on a
terminal (plain with `NO_COLOR` or a pipe). On a console a failed step asks `[I]gnore [R]etry [A]bort`:
Retry runs the real step again, Ignore goes on and lists the step under "ignored failures" with a
non-zero exit, Abort stops and marks the rest NOT RUN. Ignoring a failed `package` never puts a `.vsix`
in the repo root. A menu typo asks again. A suite skip (`extension` without `node_modules`) is shown as
PASS with the skip named, never plain PASS. Without a console, with `CI` set, or with `--no-prompt`
(for a parent process that asks its own question about the whole build) nothing is asked and the build
stops at the first failing step. It prints a summary (pass, fail, ignored or not run per step,
time). Exit codes: 0 passed, 1 checks failed, 2 usage error (an unknown suite name included, checked
before any step runs), 3 tests failed, 4 packaging failed. With no arguments and
no interactive console the full build runs without asking. It publishes nothing, commits nothing and
runs no translation or model.

## publish.py

```
py -3 scripts/publish.py                  # numbered menu on a console; dry run otherwise
py -3 scripts/publish.py dry-run          # checks, tests, package; nothing written or uploaded
py -3 scripts/publish.py full             # the whole release
py -3 scripts/publish.py full --version 0.3.0 --skip-open-vsx
```

Every failure asks `[I]gnore  [R]etry  [A]bort`, after saying what failed, how to fix it and what
Ignore would do. This covers preflight problems, tests, package, uploads, commit, tag, GitHub release
and bad arguments. Retry runs the real check or step again. Ignore goes on and is listed under
"ignored failures" in the summary. A missing sign-in that is ignored skips that target (the
Marketplace, Open VSX or the GitHub release) and the summary says so. There is no default answer.
End of input and Ctrl+C abort cleanly with the summary. Without a console a full run aborts at the
first failure; a dry run records each failure as ignored, goes on and exits 1, so one unattended
run lists every problem. The menu asks again on a typo and leaves on `q`.

No release package, no release: when the package step failed and was ignored, or this version's
`.vsix` is missing, the uploads, commit and push, tag and GitHub release are shown as `BLOCKED`
with no Ignore that gets around it, and the run ends `NOT RELEASED` (exit 1). A `.vsix` from an
earlier build does not count. Fix the package step and run `full` again: the uncommitted version
edits are kept and the version is not bumped twice (a changelog line for the fix goes under that
version's heading; preflight reports a new open section). The `gh workflow run` hint for Open VSX
appears only when the GitHub release exists.

The tag and the GitHub release run only when HEAD is the release commit (`release: v<version>`)
and it is pushed (asked of `origin` with `git ls-remote`, not read from the local remote-tracking
ref); otherwise both are skipped with the reason (for example after an ignored commit failure). The
GitHub release uses `--verify-tag`, so it never creates the tag itself; with an older `gh` that lacks
the flag, the release is created only when the remote tag is on the release commit. A GitHub
release that already has the `.vsix` keeps it. npx runs `ovsx` at the version pinned in
`.shared/publish_flow.py` (`OVSX_VERSION`); vsce is the release locked in
`extension/package-lock.json`, and its upload uses `--skip-duplicate`. The commit is
refused on a detached HEAD. A `.vsix` left from an earlier package run is deleted before packaging,
and the package step fails when package.json does not carry the release version. A run that ignored
any failure ends with `NOT FULLY RELEASED`, the steps that were done, and exit code 1; the release
commit body names only the stores that really have the version.

Steps, each printed in color as step N of total with percent done, its start time (12-hour clock)
and the elapsed time; uploads, pushes and sign-in checks show a running timer on a terminal: preflight (tools,
sign-ins, branch `main`, clean tree, not behind `origin`, tag free, changelog has entries), checks
and tests (`build.py full`), version and changelog (package.json, package-lock.json, the Unreleased
heading of `CHANGELOG.md`), package (`build.py package`), VS Code Marketplace, Open VSX, commit and
push (the three files by path), tag `v<version>`, GitHub release with the changelog section and the
`.vsix`. The default version is the one the open heading names (`## [0.2.3] - Unreleased`), else one
patch above the highest version in package.json and `CHANGELOG.md`.

`CHANGELOG.md` at the repo root is the only changelog edited by hand. `extension/CHANGELOG.md` is a
git-ignored copy written by `extension/tools/changelog.js` (`npm run changelog`), which npm's
`vscode:prepublish` runs before every `vsce package`, so `build.py package` and `publish.py` always
ship the current text; `build.py package` refuses a `.vsix` without it.

Open VSX is published by `.github/workflows/release.yml`, not from this PC, when the committed
workflow is present: it takes the `.vsix` from the published GitHub release and signs in with
trusted publishing (OIDC), so no `OVSX_PAT` is needed. The Open VSX step is skipped and says
"handled by GitHub Actions"; the run does not confirm the result and does not count Open VSX toward
a finished release. `--skip-open-vsx` does not stop the workflow. Attaching a `.vsix` to an
existing release starts nothing; run `gh workflow run release.yml -f tag=vX.Y.Z` (also the way to
retry a failed run; a version Open VSX already has counts as success). The trusted publisher
registration at open-vsx.org names `saropa/saropa_translate`, `release.yml` and no environment.
The `OVSX_PAT` notes below apply only without the workflow.

Sign-ins: the Marketplace uses `VSCE_PAT` or a stored `vsce login`; Open VSX needs `OVSX_PAT` (or
`--skip-open-vsx`); GitHub needs `gh auth login`. A token missing from the terminal is also read
from the Windows environment settings, so `setx OVSX_PAT <token>` in another window followed by R
works without restarting; this also replaces a token that was rejected or expired. When the
settings hold nothing new, R offers a hidden paste, kept in memory for this run only (Enter keeps
the current one). R on a failed upload re-reads the token the same way. Token values are never
printed or stored.

Dirty tree: preflight lists the changed files. If you ignore them, only `extension/package.json`,
`extension/package-lock.json` and `CHANGELOG.md` are committed, named on the commit itself. The
prompt warns when one of those three already has uncommitted edits, and when changed files under
`extension/` will go into the `.vsix`.

Running again is safe: an upload the store already has (its own message naming this extension
and version), a release commit already made, a tag already on the release commit and an existing
GitHub release all count as done. After a partial release, `full` again resumes it: when
package.json's version already has a dated `CHANGELOG.md` section, there is no open section with
entries, and HEAD is that release commit (or the version edit is not committed yet), the run keeps
that version instead of planning the next patch. When HEAD is the release commit and every part is
confirmed done (pushed, tag on `origin`, GitHub release with the `.vsix`, the Marketplace and Open VSX
listing the version), the release is finished: preflight says there is nothing new to release and
asks Ignore, Retry or Abort. A part that cannot be read counts as not done, so the run resumes. After Abort the
script prints how to undo the version edits (before any upload) or the commands that finish the
release by hand. Code: `.shared/publish_flow.py` (steps) and `.shared/publish_console.py` (prompt,
colors, progress). Colors follow `NO_COLOR` and are off when output is not a terminal. Exit codes:
0 done with no ignored failure, 1 aborted or any failure ignored (dry run or release), 2 usage error.

## translate.py

`translate.py status progress [project] [--json]` reads the progress history that audits, scans and
translation runs record in the hub folder (read only).

Global `--json`: every subcommand, the `daemon` group included, takes `--json` and prints exactly one
document on stdout while the text for people goes to stderr. The document is the `saropa-cli.v1`
envelope: `schema`, `ok`, `command`, `exit_code`, `data` (null on failure) and `error` (`what`, `why`,
`fix`, absolute `paths`; null on success). Commands that already had their own `--json` shape keep it.
One exit-code table (`scripts/.shared/hub/envelope.py`) serves all of them:

| Code | Meaning |
|---|---|
| 0 | Done |
| 1 | The command ran and refused, or hit an error |
| 2 | Wrong command line (usage) |
| 3 | `daemon serve` found another helper holding the lock |
| 4 | No background helper answers |
| 5 | The job, proposal, log or project asked for does not exist |
| 6 | An irreversible action was asked without `--yes`; nothing changed |
| 7 | The owner's go-ahead is missing for this run; nothing changed |
| 130 | Stopped by the person (Ctrl+C) |

```
py -3 scripts/translate.py                      # numbered menu (interactive console only)
py -3 scripts/translate.py <command> [args...]  # run one command
py -3 scripts/translate.py <command> --help     # that command's own flags
py -3 scripts/translate.py --help               # list the commands
```

Arguments after the command name reach the command unchanged, and its exit code is the entry point's
exit code. With no arguments and no interactive console (a pipe, a scheduler, CI), the usage text is
printed and the exit code is 2. The menu sets no environment variable and opens no gate. Owner ruling
R3: `translate.py` with no command opens this menu; the read-only status is `translate.py status`.

### Checks

| Command | Does | Gate |
|---|---|---|
| `verify_locales` | Catalog audit of a target | target |
| `check_locale_garbage` | Garbage-value scan of a target | target |
| `readiness` | Check each link of the Translate path without translating: `readiness PROJECT [--extension-version X] --json` reports the agent-session gate, the project resolved to its queue name, the graphics card lock and the tool and extension versions | checks |
| `bad_translations` | Mechanically wrong translations; `--check`, `--purge` | target |
| `coverage_report` | Per-locale coverage; `--readme` writes the target's README | target |
| `semantic_check` | Embedding-based meaning drift (Ollama bge-m3) | owner go-ahead + target |
| `catalog_check` | Catalog gate (WS09): hard findings not in the baseline; a key two TypeScript registry files of one bundle define always fails; `--fail-on-missing` also fails on absent keys (config `english_only` keys excepted); `--fail-on-orphans` also fails on locale keys the English lacks; `--staged` for pre-commit; `--init-baseline` writes the baseline and still fails on repeated or asked-for missing or orphan keys; `--shrink-baseline` removes fixed entries; `--fail-on any` fails on every hard finding | none; no model, no daemon |
| `doctor` | Config check of a project (WS06 rules); exits 1 on any finding | none (read only) |
| `health` | One check of a project (broken, missing and unused text) as `project-check.v1` JSON; contract in `../docs/contracts/` (stub: exits 2) | none; no model; writes only the tool's data folder |
| `render` | A translation filled with sample values for every plural form (`--serve` or `--request FILE`) (stub: exits 2) | none (read only) |

`audit` and its reports count values the project records as English fallback (saropa.com provenance)
apart from present ones, and list repeated registry keys (`audit.duplicate_key`) and keys a locale file
holds that no English source has (`audit.orphan_key`). `doctor` includes `manifest.literal_string`:
literal user-facing text under `contributes` in a VS Code extension's `package.json`.

Optional keys of a project's `.saropa/translate/config` (full schema: `.shared/hub/project_config/schema.py`):

- `english_only`: key patterns that stay English; `catalog_check --fail-on-missing` skips them.
- `register`: one text, or a list of `{value, locales, key, resource}` rules; the last match wins.
- `language_names`: the English language name the prompt uses for a locale tag.
- `dnt_terms`: words this project keeps in English, added to the shared list (for example `Marketplace`).

### Engines and models

| Command | Does | Gate |
|---|---|---|
| `qwen_status` | Read-only Qwen/Ollama status and orphan report | none |
| `nllb_status` | NLLB status; `--setup`/`--probe` | owner go-ahead for setup/probe |
| `models` | Model license table, `learn` (local files), `fetch-license` (explicit network), `choose`/`selection`/`clear-locale`, `quality`/`quality-import` (C11) | none; runs no model |
| `profile_storage` | Profile candidate folders; recommend where engines and the cache go | none; moves nothing |
| `engines` | Engine upgrade: `status`, `online` (ollama.com, public tag names), `pull`, `trial`, `make-default`, `go-back`, `remove`, `old-strings`, `model-folder --set FOLDER | --default | --undo CURRENT PREVIOUS` (user's `OLLAMA_MODELS`, Windows, exact Undo); JSON shapes in `docs/CLI_REFERENCE.md` | pull, trial and remove: owner go-ahead; make-default/go-back write the model choice; the rest read only |
| `llamacpp` | llama.cpp runner for `@llama.cpp` models (Qwen4-35B-A3B on 8 GB): `status` (card, memory, quant that fits, build, files, drive, next step), `install` (llama.cpp from its latest release), `download` (model files from Hugging Face, resumable and checked) | install and download: owner go-ahead; status read only |

### Benchmarks

| Command | Does | Gate |
|---|---|---|
| `bench_run` | Benchmark E1 (plan 5.7, 5.9): small comparison by default (A and B, de, 40 strings each), `--size full` for the matrix; `--quant ID=SIZE` (repeatable, e.g. `Q4=UD-IQ1_S`) fixes one llama.cpp size for that run only and records it in the run; same `--out` resumes; `--dry-run` prints every request and contacts nothing | real run: no agent env vars + `--i-said-run-it` + owner go-ahead |
| `bench_speed` | Compare requests at once (1, 2, 4) and texts per request (1, 4) on `qwen3.5:9b`: texts per minute, failed and changed texts; `--dry-run` contacts nothing, `--report DIR` reports offline | real run: no agent env vars + `--i-said-run-it` + owner go-ahead |
| `bench_blind_export` | Blind judge and native-review CSVs from a run folder | none (offline) |
| `bench_report` | Report against the E1 pass criteria | none (offline) |
| `bench_rescore` | Re-score a run folder with the hub validators into a new run folder; `rescore_changes.jsonl` lists flipped verdicts (WS15 task 7) | none (offline) |

### Keys and setup

| Command | Does | Gate |
|---|---|---|
| `keys` | Engine API keys: `list`, `set ENGINE` (hidden prompt, typed twice), `delete ENGINE`, `--file PATH`; a key on the command line is refused unechoed (the former `scripts/keys.py`) | none; never prints a key |
| `pc_profile` | Read-only PC setup check (C14): hardware, Ollama, model stores and setup gaps; `--json`, `--gaps`, `--show`, `--live` (free GPU memory and RAM now), `--write` saves `profile.json` in the per-user app data folder; exit 1 on an error gap, 2 with no stored profile for `--show` (the former `scripts/pc_profile.py`) | none; never runs or contacts Ollama |
| `setup` | Setup check from the stored PC profile (WS22): `check [--json]`, `fix ITEM --preview`, `fix ITEM` | `fix` applies only after a typed `yes` on a console |

### Projects and audits

| Command | Does | Gate |
|---|---|---|
| `status` | Hub status: registered projects and the last audit | none (read only) |
| `projects` | Register projects: `add PATH...` writes the registry and a first hub config; `list`; `approve NAME` records the owner's approval to change the project's files (typed `yes`, or `--yes` after the page's confirmation; refused in an agent session and for protected projects); `revoke NAME` takes it back | `add` writes the registry and a new `.saropa/translate/config.yaml` only; `approve`/`revoke` write the registry only |
| `audit` | Read-only audit of a project; writes the C5 audit JSON | none; no model, no daemon |
| `scan` | On-demand scan of a project's values | none; no model, no daemon |
| `findings` | List audit findings (`list`) and the QA queue (`qa`); `qa-close` closes QA reports whose linked checks all ran and passed, and reopens ones whose check fires again; `accept` and `unaccept` dismiss or restore suspicious short label warnings | `qa-close` writes `bugs/qa_queue/qa_status.json` only; never a report or a project; `accept` writes the dismissal records (the tool's data folder for a read-only project) |
| `issues` | The tool's own issue list per project (`issues.v1`): `list`, `sync` (runs the project check, or reads `--check FILE`), `add` a hand-made issue about one text, `note`, and `close` (hand-added issues only; the tool closes and reopens the others as their checks pass or fire); contract in `../docs/contracts/` | writes only the tool's data folder (`issues/issues.db`); never a project |
| `report` | Report from an audit file: `--format` html, md, csv or json into `--out` (WS08) | none; writes into `--out` only |
| `problems_export` | Every translation problem of a project in one file for an AI: rows uncut, suggested fixes, skip reasons, instructions, glossary and register (`problems-export.v1`); `--out FILE`, filters `--severity`, `--kind`, `--locale`, `--search`, `--include-known`, `--select FILE` | none; no model; writes only the export file (default `<project>/reports/`) |
| `handover` | Briefs for an AI coding tool (`handover.v1`): `handover PROJECT plan` lists the briefs (one per language and group, at most 40 texts) and how many texts a rule fixes first; `make` backs up the listed files, then saves each brief (JSON, Markdown, manifest) in the tool's data folder (`--locale`, `--group`, `--part`, `--from-brief ID`, `--backup-root`); `check --brief ID` says per text fixed, still open, other problem, untouched or removed and arms the Undo (`restore PROJECT --run ID --apply`); `list` | none; no model; writes only the tool's data and backup folders, never the project |
| `failed_report` | The failed translations of a project (broken now, held back by a run, or removed) as a report for an AI or a translator: US English, failed value, reasons, placeholders, glossary (`failed-translations.v1`) with a Markdown page; the extension runs it after every check; `--no-save`, `--json` | none; no model; writes only the report in the tool's data folder (`failed_reports/`), never the project |
| `site` | Website pages (saropa.com migration): extract page texts, build localized pages, publish gate, sitemap, generators, scope and the German test run (hands over its command; never starts a translation) | none; no model; `--apply` writes the site's own pages and catalogs in an approved project |
| `keyscan` | Two-way key scan: `scan` (md, csv, json) and `remove` (preview, then a typed yes) (C17) | `remove` writes translated values through the C6 write path, approved projects only |
| `levels` | Quality level per string (C12): `list`, `queue`, `clear`, `approve`, `reject`, `block`, `unblock`, `detect`; `--all-projects` in place of a project covers every active registered one. `levels preview` lists stored translations a stricter hard check fails (`--since VERSION`, `--check ID`; md, csv, json; exit 1 when any would fail) | dry run unless `--apply`; `--apply` needs an approved project; `preview`: none (read only) |
| `projconf` | Translation settings of a project: `show`, `change` (the tool's copy), `save` (`--preview`, `--apply`) (stub: exits 2) | `save --apply` needs an approved project |
| `after_run` | The project's own steps after a translation run (UI plan 9.6): `list`, `presets`, `enable`, `disable`, `auto STEP on\|off`, `run STEP`, `run-auto` | `enable`, `auto on` and `run`: the owner's click or typed yes, never an agent; only steps enabled on this PC run; a step marked irreversible also needs `--confirm-irreversible` |
| `lookup` | One text in every language of a project, for hover in code (`--serve`) (stub: exits 2) | none (read only) |
| `brands` | Brand and do-not-translate words: `suggest PROJECT [--json]` ranks candidates from the English texts (read only); `list PROJECT [--json]` shows the effective list; `accept PROJECT WORD...` and `reject PROJECT WORD...` record the decision; switch-off, switch-on and forget change one word | `suggest` read only; `accept` and `reject` write the tool's data folder only |

### Translation and writes

| Command | Does | Gate |
|---|---|---|
| `try` | Try a few texts in every language of a project and report a verdict per language; nothing is saved | a model run: owner go-ahead for this run (exit 7 without it); writes nothing |
| `run` (alias `translate`) | Translate a project's strings through the local model (WS10): estimate first, `--dry-run` contacts nothing; replaces the retired legacy `run` port; a `--locale` the config does not list is refused | real run: owner go-ahead, no agent env vars; writes through `commit_value` with a backup |
| `redo` | Old translations (hub records first, then the old `i18n/.cache` files, read only): `find` lists each shipped value with its engine (`--engine`, `--source`, `--old-model`; old records cannot tell qwen2.5 from qwen3), `check` reports an old generator that would put its saved values back, `preview` (no model), `run` re-translates in place (each old value stays until the new one passes), `review` old and new side by side, `keep`, `restore` (after `--preview`) | `run`: owner go-ahead and an approved project; `restore`: approved project; the rest read only (`keep` writes the hub journal) |
| `holding` | Translated texts waiting to be saved or held back (staged translation, `docs/contracts/holding.v1.md`): `holding PROJECT` shows them; `--write` saves what a stopped run left unsaved (no model; backup, Undo); `--set-aside` moves an unreadable holding file aside; `--json` | `--write` writes translation files with a backup into an approved project; `--set-aside` renames the tool's own file; the rest read only |
| `set` | Write one value by hand through `commit_value`; damaged values are refused (WS09); `--remove` (with `--reason`) shows English | writes one catalog value, with a backup |
| `restore` | Undo a run from its backup (WS09, plan 8.5): without `--run` lists the runs; `--run ID` previews; `--apply` puts back only the values that run wrote, through `commit_value`; a value changed since is left alone; a protected value needs `--include-protected` | `--apply` writes catalog values with a backup into an approved project; the rest read only |
| `import_overrides` (alias `import`) | Import a correction file (a filled Problems export works as it is) as `manual` values, or as machine values with `--origin ai`; optional `resource` per row; `--dry-run` writes nothing and `--json` lists refused rows by text ID with a reason; orphan keys are reported; locale or file tags in any case; an error part-way reports what was done | writes catalog values through `commit_value`, with a backup |
| `manifest` | Rebuild a project's ARB translation manifest locally; `--check` reports a stale one; never uploads | writes `manifest.json` only |
| `variants` | English variant locales (en-GB, en-AU, en-NZ, en-IE, en-CA) from US English by spelling rules (WS24); `--dry-run` reports only | writes variant values through `commit_value`, with a backup; no model |
| `variety_preview` | Regional varieties side by side: base text, current text and what `variants` would write, per text (WS27) | none (read only); no model |
| `repair` | Safe mechanical repairs of broken translations: `--preview`, then `--apply --select FILE` (stub: exits 2) | `--apply` writes through `commit_value`, with a backup, approved projects only; no model |
| `plural_forms` | Remove Flutter ARB plural forms that replace each other (`=0` and `zero`, `=1` and `one`, `=2` and `two`): `--preview`, then `--apply` | `--apply` writes language files with a backup, approved projects only; no model |
| `backups` | Keep the newest backups of each project (default 5) and remove older ones; without `--apply` nothing is removed | `--apply` removes whole older backup folders the tool made, never the newest; no model |
| `format_json` | Check the JSON language files now and format the ones that differ in the tool's one layout (also with the setting off); `--check-only` writes nothing | writes language files with a backup (Undo: `restore --run`), approved projects only; never the English file; no model |
| `duplicate_keys` | Fix a JSON language file that lists a text more than once: copies that agree are kept once, a text whose copies differ is removed with its `@` entry and translated again; `--apply` to write | `--apply` writes the language file with a backup (Undo: `restore --run`), approved projects only; no model |
| `resolve_conflict` | Fix a JSON language file left with git conflict markers: one side of each conflict is kept by rule, the texts a person must still decide are listed with both versions; `--apply` to write | `--apply` writes the language file with a backup (Undo: `restore --run`), approved projects only; no model |
| `guard` | The check before every commit of a project: `status`, `install`, `remove`, `--preview` (stub: exits 2) | `install` and `remove` write a git hook, approved projects only |
| `gates` | The project's own checks run together: hardcoded text and download addresses (`run`, `accept`; contract `docs/contracts/gates.v1.md`) | `run` only reads; `accept` writes the accepted counts into the hub's folder of an approved project |
| `legacy_import` | Bring an old project's known-bad list, corrections, glossary, brand names and allowed lists into the hub: `list`, `preview`, `apply` (contract `docs/contracts/legacy_import.v1.md`) | `list` and `preview` write nothing; `apply` writes the settings copy (backed up, undoable) and, in an approved project, its known-bad list; the old project is never changed; no model |

### Hub settings and daemon

| Command | Does | Gate |
|---|---|---|
| `settings` | Hub settings: `show`, `set`, `history` (C15) | `set` writes hub settings files only |
| `daemon` | Background daemon (WS11): `serve` runs the job queue, writes `status.json` and serves the live dashboard on 127.0.0.1 only with a per-session token; `open` gives a new one-time dashboard link; `status` prints the status file; `signals` prints each Windows signal once; `jobs list|show|pause|resume|cancel|kill|set-priority|run-now|reorder|cancel-stuck|cancel-idle|resume-line`, `logs list|show|helper` and `proposals list|accept|reject` drive the running helper headless (actions that end a job or proposal for good need `--yes`; `proposals accept` needs the owner's go-ahead) | jobs run only from an owner record (D1); refuses model requests in an agent session |
| `mcp` | MCP server for LLM agents (WS25) on stdio: Claude Code, Claude desktop, VS Code agents, Codex and Cursor read the hub, preview changes and, as far as the `agents.access` setting allows (off, read, ask, user_directed by default, unattended; ruling D36), queue translation jobs for the daemon and write values through `commit_value`; `--list-tools` prints what the setting allows | `agents.access` (D36); runs no model and opens no port |

The command list, its groups, its order and the help text come from the `GROUPS` and `COMMANDS`
tables in `translate.py`; `test_entry_dispatch` fails when the tables above differ from them (same
headings, same commands, same order). Menu numbers are the row positions in `COMMANDS`, and a
command can also be picked by name. The menu's "Running:" line names the command and how many
arguments it got, never their text: anything typed (a key included) is not printed again.

The hub rows (kind `hub`) run `.shared/hub/cli/` through `hub.cli.main`; their global options
`--settings-dir DIR` and `--ui-locale TAG` may follow the command name. A hub subcommand with its own
hub-root option (setup's `--root`) declares it as `HUB_ROOT_DEST`, and the dispatcher copies
`--settings-dir` into it when it is not given; a hub test fails for an undeclared root-style option.

## Where the code is

- `.shared/commands/cmd_<name>.py`: commands with their own code (`cmd_check.py`, `cmd_test.py` for
  `build.py`; `cmd_keys.py` for `keys`, `cmd_pc_profile.py` for `pc_profile`, `cmd_daemon.py` for `daemon`, and the three `cmd_bench_*.py`). The `cmd_` prefix keeps
  them from shadowing a library module of the same name.
- `.shared/entry_console.py`: console detection and argument splitting shared by both menus.
- `.shared/suite_table.py`: the test suite table (data only), read by `cmd_test.py` and `build.py`.
- `.shared/i18n/`: the pipeline modules the target commands run (`qwen_status` runs `qwen_engine.py`,
  `nllb_status` runs `nllb_engine.py`).
- `.shared/hub/models/models_cli.py` (`models`) and `.shared/hub/storage.py` (`profile_storage`).
- `.shared/hub/cli/`: the hub subcommand modules (`status`, `audit`, `scan`, `findings`, `doctor`, `settings`, `setup`, `keyscan`, `report`, `levels`, `catalog_check`, `set`, `restore`, `projects`, `variants`, `run`, `import_overrides`, `manifest`, `redo`, `engines`, `health`, `render`, `lookup`, `projconf`, `repair`, `plural_forms`, `duplicate_keys`, `format_json`, `resolve_conflict`, `guard`, `mcp`, `issues`, `problems_export`, `handover`, `failed_report`, `after_run`, `llamacpp`); a new module there also needs a row in `translate.py`.
- `.shared/hub/pc_profile/`: the probes and gap rules behind `pc_profile`.
- `.shared/hooks/`: git hook helpers (spelling, secret scan, changelog), run by `../.githooks/pre-commit`.

Tests load `translate.py` and `build.py` with bytecode writing off, and `build.py` runs its steps with
`-B`, so no `__pycache__` folder appears at the `scripts/` root.

## Environment

- `SAROPA_TRANSLATE_TARGET`: consumer extension root (holds `package.nls.json`).
- `SAROPA_TRANSLATE_OWNER_GO=run-it`: owner's per-run go-ahead for model/MT actions.
- `SAROPA_TRANSLATE_CACHE_DIR`: MT cache folder override.
- `SAROPA_TRANSLATE_SETTINGS_DIR`: per-machine settings root for the model choice and learned licenses (default `%LOCALAPPDATA%\saropa-translate`).
- `SAROPA_TRANSLATE_PROTECTED`: extra protected roots (saropa_lints is always protected).

Details: `.shared/i18n/target_paths.py`, `../docs/PROVENANCE.md`.
