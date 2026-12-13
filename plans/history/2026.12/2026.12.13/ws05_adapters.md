# WS05: Catalog format adapters

> **Archived 2026-12-13.** CLOUD tasks done. Remaining PC work is in `bugs/human/HUB_ON_REAL_PROJECTS_PC_CHECKS.md`.

Status: tasks 1-4 and the cloud half of 6 built; task 5 and the LOCAL half of 6 open. Wave 1 (read side), wave 3 (write side). Mode: CLOUD with synthetic fixtures;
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

1. **Branch and PR split (2026-11-29).** The cloud session could push only to its assigned branch
   (`claude/project-thread-jarmbr`, not `ws05-adapters`), so tasks 1-4 and 6 are in one PR. The
   contract (task 1) is its own first commit (`base.py`, `__init__.py`, `test_adapters_contract.py`),
   so it can be cherry-picked and merged alone if the owner wants the contract-first order.
2. **Config keys (needs WS06 agreement).** `discover` reads `source`, `pattern` (with `{file_tag}`),
   `locales`, `file_tags` (hub tag to file tag), `source_tag` (default `en`), plus `catalogs`
   (html_tm) and `registries` (ts_registry), each a glob or list of globs. Absolute paths and drive
   letters are refused (both separators are accepted), so a committed config cannot tie a project to
   one machine; the plan's Windows note says "accept drive letters". Owner: confirm refusing them.
3. **Contract additions.** Beyond the plan's C4 text: `AdapterError` (base), `MissingResourceError`
   (subclass of `AdapterReadError`: a configured file that does not exist), `AdapterConfigError`,
   `AdapterRenderError`, `Entry.meta` defaulting to empty, `FILE_KEY` and `file_key(entry)` (the key
   `render` expects; differs from `Entry.key` only for ts_registry), `PROFILES` (the WS02 names, until
   WS02 merges), and each adapter module exposing `name`, `discover`, `read`, `render` at module level.
4. **Extra keys are not visible through `read`.** `read` returns entries for English keys only, so a
   key that exists only in a locale file (verify_locales "extra", saropa.com orphan TM keys) is not
   reported. WS07 needs it; proposal: a `locale_keys(root, ref)` method in a later contract change.
5. **Insert position.** `render` appends a new key at the end of its parent object (nested parents are
   created). English order would need the source in `render`; owner to decide if appending is fine.
6. **drift web English.** drift has no `web.en.json` (its web English is in TS registries), and
   `web_json` needs an English JSON `source`. Options: read web English with `ts_registry`, or have
   the project generate an English JSON. Decide at drift migration (task 5 evidence first).
7. **static_json ids.** Every string leaf is an entry, ids included (`"id": "a1"`), because `read`
   has no config to name translatable fields. Needs a field list in config bound into the adapter.
8. **Unverified shapes (task 5).** html_tm catalogs are assumed flat `hash -> English`; ts_registry
   assumes object-literal properties after `{` or `,` (nested identifier keys joined with dots; regex
   literals holding quotes and computed keys are not supported). Both stop on anything else rather
   than guess; the LOCAL read of real files (task 5) confirms or corrects them.

## Status log

(Contributor appends dated lines here.)

- 2026-11-29 (cloud, Python 3.13.18, Linux): tasks 1, 2, 3, 4 done; task 6 cloud half done
  (LOCAL-VERIFY: CRLF and BOM cases are built from bytes in tests; real catalogs not read). Evidence:
  `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/test.py tooling bench hub models` exit 0: tooling 23,
  bench 34, hub 106 (75 new in `test_adapters_*.py`, 1 skipped Windows-only storage test), models 24;
  `python3 -B scripts/check.py` passed. Task 5 (LOCAL) not started. Branch based on WS01 PR #1.
- 2026-11-30: checked against code at 347b092. Tasks 1-4 and 6 (cloud half): `hub/adapters/` and
  `test_adapters_*.py` present; hub suite run on Windows (Python 3.14), every test file passed. Open
  item 4 is covered: `locale_keys` exists (`adapters/_catalog.py`) and the audit and baseline use it.
  Open, no recorded result: task 5 and the real-file half of task 6
  (`bugs/human/WS05_REAL_CATALOG_READ_AND_RENDER.md`).
