# Output contracts of the Python tool

What `scripts/translate.py` prints for the extension's screens. Frozen at the end of wave 1: a change
here changes the screens and the fixtures with it. Fixtures are in
`extension/test/fixtures/screens/`; each holds exactly what a command prints.

## Common rules

| Rule | Detail |
|---|---|
| Call | `python -B <tool>/scripts/translate.py <command> ...`. The working directory does not matter. |
| Encoding | The caller sets `PYTHONIOENCODING=utf-8` (the extension's `childEnvFor` does). stdout is UTF-8. |
| stdout | With `--json` (or `--format json`): exactly one JSON document and nothing else. In serve mode: one JSON document per line. |
| stderr | Progress lines ([saropa-progress.md](saropa-progress.md)) and human error text. Never JSON a caller must parse, except the progress lines. |
| Exit code | `0` done. `1` ran and found a failure or refused something; the JSON document is still printed. `2` used wrongly or cannot run; nothing on stdout. Exceptions are stated per file. |
| Times | UTC, `YYYY-MM-DDTHH:MM:SSZ`, unless a field says `date` (`YYYY-MM-DD`). |
| `resource` | A project-relative path with forward slashes. In problems, repairs and strings it is the **language's** file (the value `set --resource` takes). In `source.files` it is the English file. |
| `key` | The text's ID in the file. |
| `locale` | The tag as the project writes it (`de`, `pt-BR`, `zh-TW`). Language names are English (`German`). |
| Shares | Text with one decimal, floored, never rounded up (`"99.9"`); `null` when the whole is 0. |
| Missing knowledge | `null`, never `0` or `""`. |
| Keys present | Every field listed in a schema is always present unless the schema says "only when". |
| Unknown fields | Readers ignore fields they do not know. |
| `reason_key` | A stable id from the command's catalog (`hub/l10n/locales/en/<area>.json`). `reason` beside it is that text in the UI language. Code branches on `reason_key`; a screen may show `reason`. |
| Project argument | `<folder>` is a folder path. `<project>` is a registered name or a folder holding `.saropa/translate/`. |

## New in the screen rebuild

| File | Command | Built by |
|---|---|---|
| [saropa-progress.md](saropa-progress.md) | any command with `SAROPA_PROGRESS=json` | W1-D (helper) |
| [project-check.v1.md](project-check.v1.md) | `health <folder> --json` | W2-13 |
| [repair.v1.md](repair.v1.md) | `repair <project> --preview --json` | W2-12 |
| [repair-apply.v1.md](repair-apply.v1.md) | `repair <project> --apply --select FILE --json` | W2-12 |
| [backups.v1.md](backups.v1.md) | `backups [--apply] --json` | Setup > Settings > Backups |
| [format-json.v1.md](format-json.v1.md) | `format_json <project> [--check-only] --json` | Setup > Languages (Format Files) |
| [duplicate-keys.v1.md](duplicate-keys.v1.md) | `duplicate_keys <project> --file PATH [--apply] --json` | Translate and Problems screens |
| [resolve-conflict.v1.md](resolve-conflict.v1.md) | `resolve_conflict <project> --file PATH [--apply] --json` | Problems screen |
| [plural-forms.v1.md](plural-forms.v1.md) | `plural_forms <project> --preview\|--apply --json` | Problems screen |
| [problems-export.v1.md](problems-export.v1.md) | `problems_export <project> [--out FILE] [filters] --json` | Problems screen (Export for AI) |
| [open-texts.v1.md](open-texts.v1.md) | `failed_report <project> --export [--locale TAG] --json` | Status screen, Export for AI and Import Filled File |
| [failed-translations.v1.md](failed-translations.v1.md) | `failed_report <project> [--no-save] --json` | Problems screen (Failed translations card), after every check |
| [render.md](render.md) | `render --serve`, `render --json --request FILE` | W2-11 |
| [lookup.md](lookup.md) | `lookup --serve --project <folder>` | W2-19 |
| [project-config.v1.md](project-config.v1.md) | `projconf <folder> show --json` | W2-16 |
| [project-config-change.v1.md](project-config-change.v1.md) | `projconf <folder> change ... --json` | W2-16 |
| [project-config-save.v1.md](project-config-save.v1.md) | `projconf <folder> save --preview\|--apply --json` | W2-16 |
| [project-config-manifest-text.v1.md](project-config-manifest-text.v1.md) | `projconf <folder> manifest-text --preview\|--apply --json` | Overview note fix |
| [holding.v1.md](holding.v1.md) | `holding <project> [--write\|--set-aside] --json` | Translate home's holding card |
| [guard.v1.md](guard.v1.md) | `guard <folder> status\|install\|remove --json` | W2-17 |
| [issues.v1.md](issues.v1.md) | `issues list\|sync\|add\|note\|close <folder> --json` | Issues page (backend) |
| [engines-status.v1.md](engines-status.v1.md) | `engines status --format json` | engine package; adapted by W2-8 |
| [brand-list-view.v1.md](brand-list-view.v1.md) | `brands list <project> --json` | Brand words page |
| [brand-suggestions.v1.md](brand-suggestions.v1.md) | `brands suggest <project> --json` | Brand words page |
| [brand-change.v1.md](brand-change.v1.md) | `brands accept\|reject\|switch-off\|switch-on\|forget <project> WORD --json` | Brand words page |
| [brand-list.v1.md](brand-list.v1.md) | the stored decisions file `settings/brand_list.json` (no command prints it) | Brand words page |

## New JSON flags on existing commands

| File | Command | Built by |
|---|---|---|
| [settings.v1.md](settings.v1.md) | `settings show --json`, `settings history --json` | W2-15 |
| [projects-list.v1.md](projects-list.v1.md) | `projects list --json` | W2-15 |
| [projects-status.v1.md](projects-status.v1.md) | `projects status --json` | Status page |
| [keys-list.md](keys-list.md) | `keys list --json` | W2-15 |
| [daemon-status.v1.md](daemon-status.v1.md) | `daemon status --json` | W2-15 |
| [jobs.v2.md](jobs.v2.md) | the helper's status document and job record (`GET /api/status`, `status.json`) | Activity plan Step 2 |
| [catalog-check.v1.md](catalog-check.v1.md) | `catalog_check <project> --format json` | W2-15 |
| [manifest-check.v1.md](manifest-check.v1.md) | `manifest <project> --check --json` | W2-15 |
| [profile-storage.md](profile-storage.md) | `profile_storage <folder>... --json` | W2-15 |
| [bench-report.v1.md](bench-report.v1.md) | `bench_report --in DIR --json` | W2-15 |
| [bench-rating.v1.md](bench-rating.v1.md) | `ratings` field of `bench_report --json`; `rating.v1.json` with `--out` | Compare Models ratings |
| [variants-dry.v1.md](variants-dry.v1.md) | `variants <project> --dry-run --json` | W2-15 |
| [variants-run.v1.md](variants-run.v1.md) | `variants <project> --json` (a real run; names the backup run Undo restores) | 9.8 |
| [dismiss.v1.md](dismiss.v1.md) | `findings accept\|unaccept <folder> --format json` | Problems screen |
| [restore.v1.md](restore.v1.md) | `restore <project> [--run ID [--apply]] --json` | Review screen |
| [import.v1.md](import.v1.md) | `import_overrides <project> <file> --dry-run --json` | exists |
| [bad-translations.v1.md](bad-translations.v1.md) | `bad_translations --check --project PATH --json` | W2-14 |
| [coverage-readme.v1.md](coverage-readme.v1.md) | `coverage_report --readme --preview --project PATH --json` | W2-14 |

## Existing outputs the screens read

| File | Command |
|---|---|
| [progress-view.v1.md](progress-view.v1.md) | `status progress <name> --json` |
| [redo-attention.v1.md](redo-attention.v1.md) | `redo attention <project> --format json` |
| [levels-list.md](levels-list.md) | `levels list <project> --format json` |
| [run-dry.v1.md](run-dry.v1.md) | `run <project> --dry-run --json` |
| [run-preview.v1.md](run-preview.v1.md) | `run <project> --preview --json`, `run <project> --accept-preview ID --json` (run-accept.v1) |
| [pc-profile.md](pc-profile.md) | `pc_profile --json`, `pc_profile --live --json` |
| [setup-check.md](setup-check.md) | `setup check --json` |
| [qa-queue.v1.md](qa-queue.v1.md) | `findings qa --format json` |
| [try-texts.v1.md](try-texts.v1.md) | `try <project> --json` |

## Without JSON output

These keep their text output. A screen judges them by the exit code, shows its own summary, and puts
the text in the log: `set` (including `--remove`, `--accept-finding`, `--unaccept-finding`),
`levels <action>`, `redo` actions other than `attention`, `keyscan remove`, `settings set`,
`projects add|approve|revoke`, `models`, `keys set|delete`, `report`, `bench_run`,
`bench_blind_export`, `bench_rescore`, and the real (not preview) forms of `variants`,
`import_overrides` and `manifest`.

The `reports` check kind has no command: it lists the files in the project's `reports` folder, and
release readiness comes from `release` in [project-check.v1.md](project-check.v1.md). The `prereq`
kind is built in the extension.
