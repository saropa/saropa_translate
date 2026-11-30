# `render` requests and replies

A translation filled with sample values, once per plural form its language needs. No model, no files
written.

- `translate.py render --serve`: one JSON request per line on stdin, one JSON reply per line on
  stdout, flushed after each, in request order. End of input ends the process with `0`.
- `translate.py render --json --request FILE`: `FILE` holds one request; one reply on stdout. Exit
  `0` when `ok`, `1` when not (reply printed), `2` when the file cannot be read.

## Request

| Field | Type | Meaning |
|---|---|---|
| `id` | string or integer | Echoed in the reply |
| `op` | `"forms"` | |
| `locale` | string | Language of `value` |
| `english` | string | |
| `value` | string | The translation as typed (may be `""`) |
| `samples` | object | Optional (may be `{}`): placeholder name to sample value (string or number), overriding the tool's samples |

## Reply

| Field | Type | Meaning |
|---|---|---|
| `id` | as sent; `null` when the line could not be read | |
| `ok` | boolean | True when the request was processed, even if the value has problems |
| `forms` | list | Only when `ok` |
| `placeholders` | list | Only when `ok` |
| `findings` | list | Only when `ok` |
| `error` | object | Only when not `ok`: `reason_key` (`render.error.bad_request`, `render.error.english_unreadable`), `line` |

`forms[]`:

| Field | Type | Meaning |
|---|---|---|
| `category` | string | `zero`, `one`, `two`, `few`, `many`, `other`, an exact selector (`=0`), or `""` for a value without a plural |
| `sample` | string | The number used, written as text; `""` without a plural |
| `text` | string | The value filled in. For `missing`, what the app would show instead (the `other` branch) |
| `status` | string | `ok`, `missing` (the language needs this form and the value lacks it), `wrong` (this form fails a check) |

Forms come from the language's own plural rules, in the order `=N`, `zero`, `one`, `two`, `few`,
`many`, `other`. Sample numbers are the rule's own examples. With nested or several plurals, the
first plural block drives the forms.

`placeholders[]`: `{name, status}`, status `ok`, `lost` (in English, not in the value), `renamed`
(replaced by another name), `extra` (only in the value).

`findings[]`: `{check_id, severity, detail}`, severity `hard` or `soft`: the validators' own result
for this value.

## Fixtures

Requests: `render.requests.json` (a list). Replies: `render.ok.json`, `render.arabic.json`,
`render.broken.json`, `render.plain.json`, `render.empty.json`, `render.error.json`.
