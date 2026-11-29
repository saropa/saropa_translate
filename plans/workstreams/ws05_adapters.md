# WS05: Catalog format adapters

Status: not started. Wave 1 (read side), wave 3 (write side). Mode: CLOUD with synthetic fixtures;
LOCAL for reading real projects. Branch: `ws05-adapters`. Plan phases 1 and 5. Hub plan sections: 2
(formats per project), 3.5 (format-aware parsing), 11 (adapter list), 11.1 invariants 2, 4, 6, 7.

## Goal

One adapter per catalog format that reads English and translated values into uniform entries, and
(later) renders a changed file as bytes without touching anything it was not asked to change. Adapters
never write to disk: the write path (WS09) does.

## Read first

Hub plan 2 (table of formats), 11; `docs/CONFIG_AUDIT_2026-11-29.md` (per project: where catalogs live,
casing of locale tags such as `pt-br`, `zh-hans`, `pt-BR`, concatenated-key extraction bugs);
`docs/PROVENANCE.md`; `scripts/.shared/i18n/json_io.py` and `verify_locales.py` (how the port reads
the lints layout).

## Rulings that bind it

Invariant 6 (preserve bytes: Unicode punctuation, line endings, key order, metadata), invariant 2
(merge per key, never rebuild a whole file from a partial set), invariant 3 (unreadable state stops,
never loads empty). Other projects are not read from the cloud.

## Owns

- `scripts/.shared/hub/adapters/` (new package): `base.py`, `vscode_en_json.py`, `vscode_nls.py`,
  `vscode_l10n_bundle.py`, `arb.py`, `web_json.py`, `html_tm.py`, `static_json.py`, `ts_registry.py`
- `scripts/.shared/hub/tests/test_adapters_*.py`, `scripts/.shared/hub/tests/fixtures/adapters/`
- `changelog.d/ws05.md`

Name note: `bench/adapters/` (model prompt adapters) is a different package. Always import qualified
(`from hub.adapters import arb`); never put `hub/` or `bench/` themselves on `sys.path`. That resolves
the `adapters` collision listed in hub plan 11.

## Interface (contract C4)

```python
@dataclass(frozen=True)
class ResourceRef:
    adapter: str          # adapter name, e.g. "arb"
    path: str             # path relative to the project root, forward slashes
    locale: str           # BCP 47 tag as the hub uses it ("pt-BR", "zh-Hans"); file tag kept in file_tag
    file_tag: str         # tag exactly as it appears in the file name
    is_source: bool       # True for the English file

@dataclass(frozen=True)
class Entry:
    key: str
    english: str
    value: str | None     # None when the locale file lacks the key
    profile: str          # WS02 profile name for this value
    meta: Mapping[str, str]   # description, placeholders metadata, context comments

class Adapter(Protocol):
    name: str
    def discover(self, root: Path, cfg: Mapping) -> list[ResourceRef]   # from config, not disk guessing
    def read(self, root: Path, ref: ResourceRef, source: ResourceRef) -> list[Entry]
    def render(self, original: bytes, changes: Mapping[str, str | None]) -> bytes   # task 6
class AdapterReadError(RuntimeError)   # unreadable or unparsable file: never returns empty
```

`render` returns the full new file bytes; `None` in `changes` removes the key (ruling D14: bad values
are removed so the app shows English). Keys not in `changes` are byte-identical in the output.

Consumers: WS07 (audit), WS09 (write path), WS06 (config check reads locale lists).

## Tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | `base.py` with C4; open a small PR first | CLOUD | `test_adapters_contract.py` |
| 2 | Read side for `vscode_en_json` (nested JSON, lints layout), `vscode_nls` (`package.nls*.json`), `vscode_l10n_bundle` (English value is the key) | CLOUD | Synthetic fixtures per format; unreadable JSON raises `AdapterReadError`; locale discovery uses the configured list, and a configured locale with no file is reported, not skipped (config audit: "locale gates discover locales from disk") |
| 3 | Read side for `arb` (ICU, `@key` metadata, `@@locale`), `web_json`, `static_json` | CLOUD | ARB fixture with plural, select and `$_keyword`; metadata passes into `Entry.meta` |
| 4 | Read side for `html_tm` (saropa.com hash-keyed TM with `.prov.json`) and `ts_registry` (TypeScript string registries, including the concatenated-value case the config audit found truncated) | CLOUD | Fixture with a concatenated TS value reads the full string |
| 5 | Read every catalog of every project on the owner's PC and compare entry counts with plan 2 and the config audit | LOCAL | Counts per project in this plan; every difference explained |
| 6 | Write side: `render` per adapter, byte-preserving (key order, indentation, trailing newline, Unicode escapes as found, CRLF if present) | CLOUD, LOCAL-VERIFY | Round trip `render(original, {}) == original` for every fixture; one-key change alters only that key's bytes (diff test); removal test. LOCAL: same round trip on real files |

## Dependencies and parallelism

Tasks 1-4 depend on nothing (profiles are WS02 names; use the list in WS02). Task 6 is needed by WS09
task 3. Runs in parallel with WS02 and WS04.

## Windows-specific notes

Real catalogs on the owner's PC may hold CRLF or a BOM; `.gitattributes` normalizes tracked fixtures to
LF, so build CRLF and BOM cases in test code from bytes. Paths in configs use backslashes and drive
letters on the owner's PC: accept both separators. Both are LOCAL-VERIFY.

## Open items found

(Contributor appends here.)

## Status log

(Contributor appends dated lines here.)
