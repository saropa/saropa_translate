# run-preview.v1 and run-accept.v1: `run <project> --preview --json`, `run <project> --accept-preview ID --json`

Read by Setup > Compare Models, "This project's texts" (UI plan 4.8). Owner ruling: the preview writes
nothing to the project until the person accepts it. Without `--json` both commands print text lines.

## Preview

`run <project> --preview [--limit N] [--model TAG] [--locale TAG ...] --json` plans the texts as a real run does,
needs the owner's go-ahead for this run (the model runs), and does not need the project's approval (nothing is
written into it). Each answer is judged as the write path would judge it and kept in the tool's data folder
(`<data folder>/previews/<project>/<model>.json`); no translation file, level, provenance or park record changes. One
preview per project and model is kept: a new one replaces that model's older one, so several models can be compared
and any of their previews accepted.

```json
{"schema": "run-preview.v1", "project": "my_app", "preview": "preview-20261204T140500Z-1a2b3c4d",
 "counts": {"ok": 2, "held": 1}, "stopped": null,
 "items": [{"resource": "lib/l10n/app_de.arb", "resource_name": "app", "key": "save", "locale": "de",
            "level": "missing", "english": "Save", "english_hash": "...", "previous": null, "value": "Speichern",
            "status": "ok", "reason": null, "model": "qwen3.5:9b", "model_digest": "sha256:...",
            "prompt_version": "...", "extra": {}}],
 "summary": "Preview: 2 translations ready to use, 1 held back. Nothing was written to the project."}
```

- `preview`: the id `--accept-preview` takes. Null when no answer passed (nothing is kept to accept).
- `items[].status`: `ok` (can be accepted) or `held` (failed the checks; `reason` says which, `value` may be null).
- `stopped`: null when every planned text was answered, else `"stopped"` (a model did not load, the server stopped).
- Exit 0 when the preview finished; 1 when it stopped early (what was answered is still kept); 2 for a usage,
  config or go-ahead refusal (no document).

## Accept

`run <project> --accept-preview ID --json` sends nothing to a model and needs the project's approval. It writes every
`ok` answer of preview `ID` through the write path under a new run id, then removes the kept preview if any text was
written. A preview that wrote nothing (every text stale or refused), or whose writes the run-end check put back, is
kept: it can be accepted after the change that blocked it is undone.

```json
{"schema": "run-accept.v1", "project": "my_app", "preview": "preview-20261204T140500Z-1a2b3c4d",
 "counts": {"written": 2, "unchanged": 0, "refused": 0, "stale": 0},
 "written": [{"resource": "lib/l10n/app_de.arb", "key": "save", "locale": "de", "reason": null}],
 "refused": [], "stale": [], "restored": [], "backup_run": "run-20261204T140700Z-5e6f7a8b",
 "summary": "Accepted: 2 translations written, 0 refused by the checks, 0 skipped because the text changed since the preview."}
```

- `stale`: answers not written because the English (`english_changed`) or the text on disk (`text_changed`) changed
  since the preview. Preview again to get answers for the new text.
- `refused`: answers the write path refused (a protected or approved text, a blocked text, a finding), or `damaged_preview`
  (a kept row whose fields or `extra` keywords are not ones a preview run makes; never written).
- `backup_run`: the run `restore <project> --run ID --apply` undoes (restore.v1). Null when nothing was written or the
  run-end check put a value back.
- Exit 0 when done; 1 when the run-end check put a value back (`restored`); 2 when no preview of that id is kept, the
  project is not approved, or no backup could be made (no document).
- A failure part-way (no backup, a locked or full disk) exits 2 with no document; the run is ended first. When texts
  were already written, stderr names the run that undoes them (`restore <project> --run ID --apply`), and the
  preview is kept so it can be accepted again.
