# `gates.v1`

`translate.py gates <folder> run [--gate ID ...] --json`
`translate.py gates <folder> accept --gate ID --json`

The project's own checks, run together on a small thread pool (4 workers) and summed into one document. A gate
reads files and nothing else. `catalog_check` (placeholders, ICU) is its own command and is not a gate.

`run` writes nothing. `accept` does the fix action of one gate (today only `literals`: "Accept Current Counts"),
writes only the hub's own folder of the project (`.saropa/translate/literal_baseline.json`, atomically), and needs
the project to be registered and approved for changes; a protected folder is refused even when approved (the same
two gates as `guard`).

Exit code: `0` every gate passed (or the fix was done); `1` a gate failed, or `accept` was refused (document
printed); `2` when `<folder>` is not a folder, a `--gate` id is unknown, `accept` is not given exactly one gate, or
the gate has no fix action (`cdn_drift`).

## Document

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"gates.v1"` | |
| `status` | `"ok"` or `"failed"` | `failed` when any gate failed |
| `summary` | `{total, ok, failed}` | |
| `gates` | list | One entry per gate, in registry order (below) |
| `accepted` | object or null | Only after `accept`: `{gate, files, total, file}`; `file` is project-relative |
| `refused` | list of `{reason_key, reason}` | `gates.refused.protected`, `gates.refused.not_approved`; `[]` when not refused. A refused `accept` has `gates: []` and exits `1` |

### Gate entry

| Field | Type | Meaning |
|---|---|---|
| `id` | string | `literals`, `cdn_drift` |
| `title`, `about` | string | Short title and one plain sentence, in the UI language |
| `status` | `"ok"` or `"failed"` | A gate that crashes is `failed` with its own message and fix; the others still run |
| `message` | string | The verdict in one plain sentence |
| `items` | list | Files behind a failure: `{path, text, ...}`. `path` is project-relative with forward slashes (or null when no project file applies) so the screen can open it |
| `fix` | object or null | Null when `ok`. Always present when `failed` (no warning without its fix): `{kind, action, label, text}`. `kind` is `action` (a button: `action` is its id, `accept_baseline`, `label` its words) or `text` (no button can clear it: `text` says what to do and where). `text` is always set |
| `can_accept` | boolean | The gate has a fix action that `gates accept --gate <id>` runs |
| `data` | object | Gate-specific, below |

### `literals` (hardcoded text ratchet)

Counts user-facing text typed straight into Dart code (`Text('..')`, `title:`, `label:`, `hintText:`, `tooltip:`,
`subtitle:`, `text:`, `semanticLabel:`, `SelectableText`, `CommonText`; the contacts detector). A file fails only
when its count is above its accepted count, or when a file with no accepted count has any. Fewer is always fine.
No accepted counts yet and at least one literal: `failed`, fix `accept_baseline`. An unreadable baseline file also
fails with `accept_baseline`, which replaces it. Item fields: `was`, `now`.

The accepted counts are `<project>/.saropa/translate/literal_baseline.json`
(`{schema: "literal-baseline.v1", snapshot_date, total, files, counts: {path: n}}`).

Files scanned: `gates.literals.include` globs of the project's settings (default `lib/**/*.dart`). Skipped: dev-only
paths (`_developer`, `_designer`, `/debug/`, `_dev/`), generated code (`.g.dart`, `.freezed.dart`, `.gr.dart`,
`.config.dart`, `/generated/`, `lib/l10n/app_localizations_`) and the project's own `gates.literals.exclude` (path
tokens, or globs when they contain `*`, `?` or `[`); the project's list adds to the defaults.

`data`: `total`, `files`, `baseline_total` (null without a baseline) and `ranking`: the backlog, files with the most
literals first (at most 100): `[{path, count, baseline}]`.

### `cdn_drift` (public host consistency)

Reads the files of `gates.cdn_urls.files` (default `scripts/**/*.py`, `lib/**/*.dart`) for each regular expression
of `gates.cdn_urls.patterns` (default the R2 public host `pub-[0-9a-f]+\.r2\.dev`). Each pattern is its own
service: it fails when one pattern matches two different texts. Items are every file with the host it names
(`host`). The fix is a sentence (`kind: "text"`): no button can choose which host is right. One host, or none, passes.
`data`: `scanned` (files read), `hosts` (distinct hosts found).

## UI controls it needs

A "Run checks" button (read only; shows the document: one card per gate with verdict, clickable `items[].path`,
and the `fix`); a button named by `fix.label` when `fix.kind` is `action` (calls `accept --gate <id>`; shown only
when the project is approved, else the card shows "Allow Changes" beside the refusal); for a `text` fix the
sentence is shown in the same card.

## Settings

Optional `gates` block of `.saropa/translate/config.yaml` (`hub.project_config.schema`):
`{"literals": {"include": [...], "exclude": [...]}, "cdn_urls": {"files": [...], "patterns": [...]}}`. Unknown
blocks and keys, globs outside the project and patterns that do not compile are refused. Settings that do not
validate leave the gates on their defaults.

## Fixtures

`gates.run.ok.json`, `.run.failed.json`, `.run.mixed.json`; accept: `gates.accept.ok.json`, `.accept.refused.json`, `.accept.protected.json`.
