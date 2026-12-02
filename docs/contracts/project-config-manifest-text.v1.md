# `project-config-manifest-text.v1`

`translate.py projconf <folder> manifest-text --preview | --apply --expect DIGEST --json`

Moves the literal user-facing text of a VS Code extension's `package.json` (`contributes.*`, the texts the
audit rule `manifest.literal_string` names) into `package.nls.json`: each text becomes a `%key%` reference
and the English text is added under that key. Writing needs the project's write approval.

Key names are derived from the place of the text (`command.<id>`, `config.<setting>`, `view.<container>.<id>`,
`<enum value>` for enum texts) and are the same on every run. A key that already holds the same text is reused;
a key that holds other text is never changed, the new key gets `.2`, `.3`.

Exit code: `0` previewed, written, or nothing to write; `1` `--apply` refused (document printed); `2` usage.
A preview exits `0` even when applying would be refused. `--apply` without a (non-empty) `--expect` is always refused with `projconf.refused.no_digest`, even when there is nothing to write.

## Document

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"project-config-manifest-text.v1"` | |
| `digest` | string | Names exactly the planned keys; `--apply` requires `--expect DIGEST` and writes only when it still matches |
| `keys` | list of `{file, where, key, text, line, reused}` | One per text that is fixed. `where` is the place in `package.json`; `reused` is true when the key already held the text |
| `changes` | list of `{file, line, before, after}` | Each changed line of `package.json` (before and after) and each line added to `package.nls.json` (`before` empty). A `package.json` line longer than `LONG_LINE_LIMIT` (160, `hub.project_config.manifest_text`) holds only the changed fragments: each changed text with 24 characters of context, `…` at every cut, fragments joined by ` … `; shorter lines are whole |
| `skipped` | list of `{file, where, text, reason}` | Texts left as they are: the files cannot be read, or the text cannot be placed without guessing |
| `written` | list of strings | Project-relative files written, `package.nls.json` first; `[]` for a preview, a refusal or nothing to write |
| `refused` | list of `{reason_key, reason}` | `projconf.refused.not_approved`, `projconf.refused.protected`, `projconf.refused.changed`, `projconf.refused.no_digest`. In a preview: why applying would be refused |
