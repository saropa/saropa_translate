# WS10: Engines, prompt adapters and the retry ladder

> **Archived 2026-12-13.** CLOUD tasks done. Remaining model run is in `bugs/human/FIRST_REAL_MODEL_RUNS.md`.

Status: CLOUD tasks 1-6 built (2026-11-29) on fakes, with D7 and D8 as settings; task 7 LOCAL open
(`bugs/human/WS10_PILOT_RUN.md`). Wave 4: the E1 benchmark result sets the D7 default model and
the D8 placeholder representation through the `engine` settings. Mode: CLOUD with a fake engine and mocked HTTP; LOCAL for any real run (owner's "run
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
- `scripts/.shared/hub/cli/translate.py` (the plan's `run.py`; see open item 1)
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

1. **Command name.** Done (follow-up PR): the disabled legacy port (`cmd_translate.py`) is
   retired and removed; the hub module is `hub/cli/run.py` and the command is `translate.py run`,
   with `translate.py translate` kept as an alias (`Command.aliases` in `scripts/translate.py`).
2. **Added CLDR categories get number examples.** Done (follow-up PR): `cldr_plurals`
   holds the CLDR 49 `@integer` samples per locale and category (`CARDINAL_EXAMPLES`,
   `ORDINAL_EXAMPLES`, `examples()`; fractions-only categories have none), and the hint of an added
   branch says "In Russian this form is used for numbers such as 2-4, 22-24, 32-34."
   `PROMPT_VERSION` is 2. The samples were written from the CLDR lists, not read from the file in
   this session; the pilot checklist has a one-time comparison with `plurals.xml`.
3. **Stall detection.** Done (follow-up PR): chat answers are streamed (`engine.stream`, default
   on); no first token within `timeout_seconds` is transient, no token for `stall_seconds` (30)
   mid-answer parks the string as `stalled`, and reading stops once an answer passes the runaway
   limit. `stream: false` turns it off if the pilot shows a problem with streaming.
4. **Step-down to a smaller model.** Done (follow-up PR): `engine.step_down` maps a model to the
   smaller models to try, in order, when its load is refused (`hub.translate.loading`). Only tags
   the owner wrote there are ever tried; with no entry a refused load stops that model's strings as
   before. Provenance names the model that answered. The owner fills the list after E1b.
5. **Batches.** Done (follow-up PR): `engine.batch_size` (default 1, off) sends up to that many
   short single-unit strings of one locale and model in one request with `{"items": [...]}` output
   (`LadderEngine.translate_many`, `builder.batch_messages`). Each answer is checked exactly like a
   single answer; any string whose batch answer fails climbs the single ladder, so a batch never
   lowers the bar. Default stays 1 until the pilot or E1b shows batches keep quality (D9).
6. **Daemon model unload.** Done (follow-up PR): `RunParts.end` is called whenever a job stops
   running (done, yielded, failed), and `JobRunner.end` unloads the job's model. A job whose
   project cannot be read now fails with the GPU lock released instead of raising out of the poll.
7. **Agent variable list.** Done (follow-up PR): the list lives in `i18n/target_paths.py`
   (`agent_variables`, the repository's gate module); `bench.gates`, the daemon and the engine gate
   read it there, and the hub no longer imports `bench` at run time.
8. **Glossary.** Done (follow-up PR): the project's `glossary` block (C15 project settings) is
   merged over the shared glossary, per term and locale (`runner.merged_glossary`), for both the
   CLI and daemon jobs; the project's settings also feed the cloud opt-in check.
9. **Cross-workstream lines in this PR** (each one line or a test expectation): `hub/settings/fields.py`
   (WS07, the C15 `engine` section, as WS11 added `daemon`), `hub/tests/test_cli_settings.py`
   (WS07, the section list), `scripts/translate.py` and `tests/test_entry_dispatch.py` (WS01, the
   `translate` row), `commands/cmd_daemon.py` (WS11, `serve` passes the WS10 run parts),
   `.saropa-translate/config.yaml` (the `hub_engine` catalog resource), `bugs/human/README.md`.
10. **WS22 setup fixes** use `OllamaClient.pull`, `version` and `is_up` with
    `GoAhead.owner_action(owner_record)` (owner ruling R30); WS10 itself never pulls.

## Status log

- 2026-11-29 (cloud, Python 3.13.18, Linux): tasks 1-6 built on fakes.
  - Task 1: `hub/prompts/builder.py` (plan 3.6 contract, `default` and `index_translate` adapters
    ported from the benchmark, retry defect lines, answer parsing), `PROMPT_VERSION` 1; snapshot
    files `fixtures/engine/prompts/` for 6 cases x raw, tag, sentinel; T11 test.
  - Task 2: `hub/prompts/encode.py`, `modes.py` (D8 as `ModeConfig`), `units.py` (edges kept by
    code, ICU branches as separate units with CLDR categories added and dropped, sentence split).
    Round trip for all 25 C1 span kinds in all 4 modes; bad decode leaves residue, a C2 finding.
  - Task 3: `hub/engines/fake.py` (ok, echo, drop, duplicate, residue, preamble, empty, runaway,
    truncated, bad_json, timeout, down).
  - Task 4: `hub/translate/ladder.py` (`LadderEngine`, the C7 engine; steps 1-5), `parking.py`.
  - Task 5: `hub/engines/ollama.py` (127.0.0.1 only, `num_ctx` and `keep_alive` required,
    `size_vram == size`, explicit unload, half-`num_ctx` retry, WS18 live VRAM check),
    `gate.py` (owner run, owner job D1, owner action R30; agent variables refuse),
    `engines/__init__.py` (allowed engines, WS20 cloud opt-in), `settings.py` (C15 `engine`:
    model D7, modes D8, adapters, options).
  - Task 6: `translate.py translate` (`hub/cli/translate.py`, open item 1): estimate first,
    `--dry-run` opens nothing (file tree compared before and after), real run behind the go-ahead,
    writes only through `commit_value`; `hub/translate/runner.py`; daemon run parts
    `hub/translate/jobs.py`, wired into `daemon serve`.
  - Evidence: `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/build.py test hub daemon tooling models
    bench` and `python3 -B scripts/build.py check`, counts in the PR. New engine tests: prompts 20,
    encode 24, ladder 28, ollama 26, run 18.
  - Unverified: any real model answer, real Ollama behavior on Windows, real VRAM readings; task 7
    in `bugs/human/WS10_PILOT_RUN.md`.
- 2026-11-29 (cloud, Python 3.13.18, Linux): follow-up PR for open items 3-8 (stall detection by
  streaming, step-down list, batches, daemon unload hook, one agent list, project glossary).
  Items 1 and 2 stay open: the command name waits for the legacy port's retirement, and CLDR
  sample numbers are a new data asset that needs the owner's permission (contributor rule 3.6).
  New tests: `hub/tests/test_engine_followups.py` (34) and 2 daemon service tests.
- 2026-11-29 (cloud): open items 1 and 2 closed. The legacy `run` port was retired and the hub
  command renamed `run` (alias `translate`), and CLDR integer samples were added to the hints of
  added plural branches (`PROMPT_VERSION` 2). No WS10 open item is left; task 7 stays LOCAL.
- 2026-11-30: status checked against the code (files and git history; tests not run). Tasks 1-6:
  `hub/engines/`, `hub/prompts/`, `hub/translate/`, `hub/cli/run.py` and `test_engine_*.py` present.
  Task 7 open: no pilot run is recorded. Benchmark round 1 is recorded (`docs/MEASURED_QUALITY.md`,
  test B1), but D7 and D8 are still undecided (`hub/engines/settings.py`, `docs/OPEN_ITEMS.md`).
  Unverified: the CLDR sample numbers against `plurals.xml`.
