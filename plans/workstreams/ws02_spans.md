# WS02: Span parser and renderer

Status: not started. Wave 1. Mode: CLOUD (one LOCAL acceptance run). Branch: `ws02-spans`.
Plan phase 1. Hub plan sections: 3.2 (every placeholder form), 3.5 (span model), 3.7 items 1-2 (ICU
parse), 11 (layout).

## Goal

One parser that splits every source string into text runs and protected spans, and a renderer with
`render(parse(s)) == s` byte for byte. Every engine, prompt, validator and repair tool in the hub uses
this parser; no other placeholder regex exists in the hub.

## Read first

- Hub plan 3.2 (table of forms and the internal mask forms list), 3.5, 3.7 items 1-2.
- `scripts/.shared/bench/spans.py` and `scripts/.shared/bench/icu.py`: the benchmark's minimal
  tokenizer and ICU parser. Start from them (copy, then extend; note the source in a comment). Do not
  import from `bench`: the benchmark is re-scored later with the hub code (WS15).
- `bench/sets/round1.jsonl` (tracked, 167 rows of real English strings with expected spans): a free
  real-data fixture.

## Rulings that bind it

Plan 3.5 parser contract (byte-identical round trip). D8 (placeholder representation) waits on the
benchmark, so this workstream builds the parse model only, not the raw/tag/sentinel encoders (WS10).

## Owns

- `scripts/.shared/hub/spans/` (new package: `__init__.py`, `model.py`, `parser.py`, `icu.py`,
  `profiles.py`, `render.py`)
- `scripts/.shared/hub/tests/test_spans_*.py`, `scripts/.shared/hub/tests/fixtures/spans/`
- `changelog.d/ws02.md`

## Interface it provides (contract C1; freeze in task 1)

```python
# hub/spans/model.py
SpanKind = Literal["icu", "brace", "dollar", "printf", "codicon", "markup_open", "markup_close",
    "html_open", "html_close", "html_self", "html_entity", "code", "md_link_target", "md_marker",
    "md_bold", "command_uri", "url", "email", "domain", "dnt", "newline", "lead_ws", "trail_ws"]

@dataclass(frozen=True)
class Span:
    id: int                 # 1-based, unique within one Parsed, in source order
    kind: SpanKind
    text: str               # exact source bytes of the span
    start: int; end: int    # offsets into the source string
    partner: int | None     # id of the linked open/close span for paired kinds

@dataclass(frozen=True)
class Run:  text: str; start: int; end: int     # translatable text

@dataclass(frozen=True)
class IcuBranch: selector: str; body: "Parsed"   # body offsets are relative to the source string

@dataclass(frozen=True)
class IcuBlock(Span):   # kind == "icu"
    argument: str; icu_type: Literal["plural", "select", "selectordinal"]
    offset: int | None; branches: tuple[IcuBranch, ...]

@dataclass(frozen=True)
class Parsed: source: str; profile: str; items: tuple[Run | Span, ...]

# hub/spans/__init__.py
def parse(text: str, profile: str = "generic", dnt_terms: Sequence[str] = ()) -> Parsed
def render(parsed: Parsed) -> str                    # == parsed.source
def iter_spans(parsed: Parsed) -> Iterator[tuple[tuple[str, ...], Span]]  # (ICU branch path, span)
class SpanParseError(ValueError)                       # raised on ICU parse failure; never guess
```

Profiles (`profiles.py`): `generic`, `arb` (ICU on, `$_x` dollar vars), `vscode_l10n` (`{0}` positional),
`vscode_json`, `nls`, `web_json`, `html_tm` (`[[x]]...[[/x]]` pairs on), `static_json`. A profile only
switches span kinds on and off; it never changes how a kind is matched.

Consumers: WS03 (validators), WS05 (adapters attach a profile to each entry), WS09, WS10, WS15.

## Tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | Write `model.py` with the contract above, docstrings for every field. Open a small PR first so WS03 can start | CLOUD | Imports cleanly; `test_spans_model.py` checks frozen dataclasses and kind list |
| 2 | Parser for every non-ICU kind in plan 3.5 priority order, including `md_bold` (gap found by the benchmark), URLs ending before trailing `)` `.` `,` `;` `:` `!` `?` quote or closing bracket, spaced and dotted braces, `%1$s`, codicons, `command:` URIs, mark-aware word boundaries for `dnt` terms | CLOUD | `test_spans_forms.py`: at least one positive and one negative case per kind from plan 3.2 (including "`50%ige` is not a token") |
| 3 | ICU structural parser (`icu.py`): plural, select, selectordinal, offsets, `=N` selectors, `#`, nested select inside plural, apostrophe quoting; reject on failure | CLOUD | `test_spans_icu.py`: the plan 3.12 ICU examples, nested cases, malformed cases raise `SpanParseError` |
| 4 | Renderer and round-trip property | CLOUD | `test_spans_roundtrip.py`: every English string in `bench/sets/round1.jsonl` and every English column of plan 3.12 round-trips byte for byte; spans found in round1 rows match the row's expected span list or the difference is listed in the PR |
| 5 | State the boundary in the package docstring: the parser finds spans in English and in translations; residue detection (mask fragments such as `PH0__`) belongs to WS03 | CLOUD | Docstring present; no residue patterns in `hub/spans/` |
| 6 | Full round trip over every English string of every project (about 90,000 strings, plan 3.5) | LOCAL | Run from the corpus WS16 exports, or directly on the owner's PC through WS05 adapters. Zero round-trip failures, or each failure filed in the "Open items found" section |

## Dependencies and parallelism

Needs WS01 task 1 for tests. Task 1 unblocks WS03. Runs in parallel with WS04 and WS05.

## Windows-specific notes

None in code. Line endings: fixtures with `\r\n` must survive `.gitattributes` (`* text=auto eol=lf`):
build CRLF cases in code (`"a\r\nb"`), not in fixture files.

## Open items found

- Plan 3.7 names `hub\validate\icu.py` as the ICU parser. This workstream puts the parser in
  `hub/spans/icu.py` because the span parser needs it; ICU validation stays in `hub/validate/icu.py`
  (WS03). Owner to confirm.

## Status log

(Contributor appends dated lines here.)
