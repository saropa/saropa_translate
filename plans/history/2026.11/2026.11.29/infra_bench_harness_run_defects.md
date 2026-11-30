# BUG: Benchmark harness cannot be run short, followed or resumed

**Status: Closed**

Created: 2026-11-29
Area: Tooling
File: `scripts/.shared/bench/runner.py`, `scripts/.shared/bench/ollama_client.py`, `scripts/.shared/commands/cmd_bench_run.py`
Locales: all
Severity: Medium

---

## Summary

1. The default run was the full matrix, not a small comparison.
2. No request counts were shown before a real run.
3. No progress during a run; the dry run printed a duration estimate.
4. An interrupted run could not be resumed.
5. One request timeout aborted the whole run.
6. HTTP errors on load, `/api/tags` and `/api/ps` surfaced as tracebacks.
7. A rerun into the same folder appended duplicate rows.

Also: 2 and 4 slot timings measure only queueing with one parallel slot (`-np 1`).

---

## Attribution Evidence

```bash
grep -rn "EST_SECONDS_PER_REQUEST\|OllamaUnavailable" scripts/.shared/bench/
# scripts/.shared/bench/runner.py and scripts/.shared/bench/ollama_client.py
```

---

## Reproducer

Fake engine only: `scripts/.shared/bench/tests/test_resume.py`.

---

## Root Cause

- `TimeoutError` was mapped to `OllamaUnavailable`, which stops the run.
- `OllamaError` was caught only around chat requests.
- Result files were opened for append without reading what they held.
- Defaults named every phase, locale and slot count.

---

## Changes Made

- `--size small` (default): A and B, `de`, 40 strings each. `--size full`: the round-1 protocol.
- Request counts before start; progress as done of total, percent, time elapsed; no estimate.
- `bench/resume.py`: the same `--out` and flags resume; other flags or prompts are refused.
- `OllamaTimeout` is a failed request; 3 in a row stop the run.
- A load error skips that candidate; tags and ps errors stop with a message.
- `--slots` defaults to 1; multi-slot report rows are never labeled plain throughput.

---

## Tests Added

`scripts/.shared/bench/tests/test_resume.py` (16 tests, imports `_isolation` first).

Not verified against a real Ollama server or GPU.

---

## Commits

- `fix: make the benchmark harness short by default, resumable and error-safe`
