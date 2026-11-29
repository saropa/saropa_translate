# WS10: Engines, prompt adapters and the retry ladder

Status: not started. Wave 4: starts after the E1 benchmark result (D7 default model, D8 placeholder
representation). Mode: CLOUD with a fake engine and mocked HTTP; LOCAL for any real run (owner's "run
it"). Branch: `ws10-engine`. Plan phase 6. Hub plan sections: 3.6 (prompt contract, raw/tag/sentinel,
structured output), 3.9 (attempt ladder), 5.6 (`num_ctx`, slots, `keep_alive`), 6.7 (out-of-memory
recovery), 4.2 (glossary and context in prompts).

## Goal

Translate one string or a batch through a configured model with the exact span list in the prompt,
validate every answer (C2), retry by the ladder, and park what fails; never write (that is WS09).

## Read first

Hub plan 3.6, 3.9, 5.6; `scripts/.shared/bench/adapters/` (`qwen_chat.py`, `index_translate.py`) and
`bench/ollama_client.py`: the benchmark's prompt formats and Ollama client. Port the winning adapters
from there after E1; do not import `bench` at run time.

## Rulings that bind it

Contributor rule 1 (no run without "run it"; never set `SAROPA_TRANSLATE_OWNER_GO`). D1 (owner-queued
jobs are the go-ahead; how the code proves it is open). D4 (no NLLB). D12 (model choice through the
model table: `hub.models`, done). Ollama only on `127.0.0.1` (D9). Plan 3.9 "never": no appended
token, no stripped token, no English written as a translation, no transient failure counted as an
attempt.

## Owns

- `scripts/.shared/hub/engines/` (new: `base.py`, `ollama.py`, `fake.py`)
- `scripts/.shared/hub/prompts/` (new: versioned templates, `PROMPT_VERSION`, encoders for raw, tag,
  sentinel, native modes)
- `scripts/.shared/hub/translate/` (new: ladder, parking)
- `scripts/.shared/hub/cli/run.py`
- `scripts/.shared/hub/tests/test_engine_*.py`, `fixtures/engine/`
- `changelog.d/ws10.md`

## Interface (contract C7)

```python
@dataclass(frozen=True)
class TranslateRequest:
    english: str; parsed: Parsed; locale: str; context: Mapping[str, str]
    mode: Literal["raw", "tag", "sentinel", "native"]; structured: bool
    model: str; options: Mapping[str, object]    # num_ctx always set

@dataclass(frozen=True)
class TranslateResult:
    value: str | None; findings: list[Finding]; attempts: int
    status: Literal["ok", "parked", "transient"]; reason: str | None; timings: Mapping[str, int]

class Engine(Protocol):
    def translate(self, req: TranslateRequest) -> TranslateResult
```

Model list and license preference come from `hub.models` (model table stream, done; see its
placeholder in the index for the exact interface).

## Tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | Prompt contract builder from plan 3.6: lists each span with its count in the form the model sees; no element block when there are no spans; no example names; retry prompt names the exact defect | CLOUD | Snapshot tests per mode; a string with only `$_keyword` never gets "add none" (T11) |
| 2 | Encoders and decoders for raw, tag and sentinel modes | CLOUD | `decode(encode(x)) == x` for every span kind; residue on bad decode becomes a C2 finding, never a silent repair |
| 3 | Fake engine with scripted answers (drop, duplicate, residue, preamble, timeout) | CLOUD | Used by every ladder test |
| 4 | Ladder (3.9 steps 1-5) with parking; transient failures not counted | CLOUD | Fake-engine scenarios reach the expected step and status |
| 5 | Ollama client: `127.0.0.1` only, `num_ctx` always sent, `keep_alive` per request, `/api/ps` `size_vram == size` check, explicit unload; refuses without the owner go-ahead and when agent environment variables are present | CLOUD (mocked HTTP), LOCAL to run | Tests with a mocked transport; no socket opens (`_hub_env`) |
| 6 | `run` subcommand: estimate first, then dispatch; writes through WS09 only | CLOUD | Dry-run test prints the request list and opens nothing |
| 7 | Pilot run on saropa_workspace for 2 locales (plan phase 6 acceptance) | LOCAL | Owner says "run it"; zero hard findings written; owner reviews samples |

## Dependencies and parallelism

Tasks 1-4 can start after WS02 and WS03 (C1, C2) land; defaults wait for E1 (D7, D8), so build the
mode as configuration, not a constant. Task 6 needs WS07 and WS09.

## Windows-specific notes

None in code beyond HTTP; real Ollama behavior (Windows build at `D:\Ollama`) is LOCAL.

## Open items found

(Contributor appends here.)

## Status log

(Contributor appends dated lines here.)
