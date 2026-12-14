# Brief for AI Tool: end-to-end hardening

Test: `scripts/.shared/hub/tests/test_handover_e2e.py` (2 tests, fake data, temp hub, temp backup root, run with TMP under `D:\tmp\handover_e2e`). No model, no translation, no `SAROPA_TRANSLATE_OWNER_GO`.

## What ran, through `cli.main` only

1. Fixture project (ARB: en, fr, ru) with a lost placeholder, a missing brand letter, English left in French, Latin letters in Russian. Registered and approved in the temp hub with `register.add` + `register.set_approval` (the sanctioned way of `test_import_overrides` via `write_project.approve`); no real state touched.
2. `handover <p> plan --json`: `handover-plan.v1`, briefs for brand_names, placeholders, untranslated (fr) and wrong_script (ru).
3. `handover <p> make --json`: one distinct backup run per brief, project bytes unchanged.
4. AI edit simulated on the files: brand fixed, placeholder broken, English left, one unlisted key deleted.
5. `check --brief`: brand `all_fixed` (undo available; `other_keys_changed` and `key_removed` warnings, each fix an offered action id), placeholders `some_open` with `followup_brief`, untranslated `nothing_changed`.
6. Second hand edit then `check`: Undo withheld, `edited_after_check` warning (fix `open_file`); `restore --run=ID --apply --json` exits 1 with `kind: files`, `refused_reason: changed`, `restored: 0`, file bytes untouched.
7. English of a listed key changed: `stale` warning, fix `followup_brief` while texts are open.
8. Russian file fixed, `check` arms Undo (`undo.command` = `restore <p> --run <run> --apply`), `restore --apply` puts the original bytes back, next `check` says `undone` with no `undo` action.
9. Unapproved project: `restore --apply` exits 2, nothing written.

## Exact restore --apply answer of a brief run

```
{"schema": "restore.v1", "project": "e2e_app", "run": "<brief backup run>", "kind": "files",
 "files": ["lib/l10n/app_ru.arb"], "restored": 1, "refused_reason": null, "changed": [], "summary": "..."}
```
Matches `restore.v1.md`. Refused: same keys, `restored: 0`, `refused_reason: "changed"`, `changed: [files]`, exit 1.

## Mismatches

- Extension (fixed): `undoBrief` read `reply.files` as `{path}` objects; the hub sends plain strings, so the last-resort link of the refused-Undo warning was always empty. `problemsHandover.ts` now accepts strings or objects and uses only an absolute path (the strings are project-relative; the earlier fallbacks, which hold absolute paths, still come first).
- Hub, observation (not changed): a brief whose texts are all untouched still arms Undo when its listed file changed through another brief's edit (verdict `nothing_changed`, `undo.available` true). Matches the contract wording ("a listed file changed"); the test pins it.
- Hub, wording (not changed): restore summary reads "1 files are back" (no singular form).

## Unverified

- The extension's own handling of the exit-1 refused answer (does `ctx.run` hand over the JSON on a non-zero exit) was not run; only the parser was exercised by `problems.handover.test.js`. No extension test pins the string-array `files` shape.
- Only an ARB adapter fixture; no real registered project was used.
