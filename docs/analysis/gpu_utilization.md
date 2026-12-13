# GPU utilization during the French run (2026-12-02)

Run `run-20261202T172919Z-24b783b5`: `translate.py run saropa_translate --locale fr`, launched by extension 0.4.1 (`python3.14t.exe`), model `qwen3.5:9b` Q4_K_M, Ollama 0.40.19, RTX 3070 8 GB. Measured read-only while the run was active (12:29 PM to 12:45 PM). Nothing was stopped, loaded or changed.

## Sources

- Ollama server log `%LOCALAPPDATA%\Ollama\server.log` from the runner start (line 688): per-request `prompt eval time` / `eval time` from llama-server, `[GIN]` request latency.
- `GET /api/ps`, `nvidia-smi` sampled every 0.5 s for 163 s (319 samples, 12:40:37 PM to 12:43:20 PM).
- Process CPU time over 20 s.
- The run's own records: `.saropa-translate/provenance/fr.jsonl`, `parked.jsonl`, `levels.jsonl`.
- Code of the running copy: `c:\Users\<user>\.vscode\extensions\saropa.saropa-translate-0.4.1\tool\scripts\.shared\hub\`.

## Configuration (measured)

| Item | Value | Evidence |
|---|---|---|
| Placement | 100% GPU, 33/33 layers offloaded | `ollama ps`; log `offloaded 33/33 layers to GPU` |
| Context | 2048 | `-c 2048`, engine default `num_ctx` 2048 |
| Parallel slots | 1 | `-np 1`, `OLLAMA_NUM_PARALLEL:0` (auto chose 1) |
| Strings per request | 1 | `batch_size` default 1; no override in `settings/shared.json` |
| Thinking | off | `think_off` default true; median answer 7 tokens |
| Requests | one at a time, serial | `runner.execute` loop; one `/api/chat` per string |
| Other models | none | no `/api/embed` calls; one load (`/api/generate`) only; no reloads |
| VRAM | 7156 of 8192 MiB used; model 5.5 GB | nvidia-smi, `/api/ps` |
| Vision projector | loaded (mmproj, 248 MiB compute buffer) | log `loaded multimodal model` |

## Throughput (run's own records)

- 2239 strings committed 12:31:14 PM to 12:42:51 PM (11.6 min): 193 strings per minute. 54 strings parked.
- Per minute: 215 (12:32) falling to 165 (12:41). The decline is the growing client gap below.
- Start-up before the first string: 56 s llama-server start, then 55.6 s for the first request (its 56-token prompt took 42 s). One-time.

## Where the wall time goes (steady state, 12:32 to 12:43 PM, 2361 requests)

| Share | ms per request | Part |
|---|---|---|
| 52.9% | 161 | Decode (answer tokens), on GPU |
| 25.7% | 78 | Prompt processing, on GPU |
| 4.8% | 15 | Ollama proxy overhead (GIN latency minus llama-server time) |
| 16.6% | 51 | Gap: no request at Ollama (run's Python work between strings) |

Total 305 ms per request. The gap grew from 8.5% (12:32) to 21.9% (12:43): about 22 ms to 89 ms per request.

## Causes, ranked

1. **Single-stream decode (53% of wall).** 17.35 ms per token (57.6 tokens/s), fitted over 2657 requests. 4812 MiB of weights per token / 17.35 ms = 277 GB/s, 62% of the card's 448 GB/s. With one sequence the GPU waits on memory; utilization percent counts active kernel time, not throughput. Power 158 W mean of a 224 W limit; SM clock 1920 MHz (1815 minimum); no thermal or hardware slowdown; the software power-cap flag was set in 144 of 319 samples.
2. **Fixed cost per request, because each string is its own request (31% of wall).** Prompt time fits 55 ms fixed + 0.29 ms per token; mean prompt 80 tokens, so about 70% of prompt time is the fixed part. Plus 15 ms Ollama overhead. Batching strings or parallel requests amortize this.
3. **Client gap (17% and growing).** `commit_value` builds a new `LevelStore` for every string (`write/commit.py` line 283), so it re-reads and re-validates the whole `levels.jsonl` each time. Measured on a copy: 22 ms per cold read at 2493 records (about 9 ms per 1000 records), so this grows with every string. The measured growth of the gap is about 29 ms per 1000 strings; the ledger read accounts for about a third of it. The rest (locale file read, render and fsync per string, backup check, progress output) is unverified. Run process CPU: 0.16 cores; llama-server 0.58 cores; total CPU load 22%. Not CPU-bound overall; the gap is serial latency.
4. **No prompt cache reuse (bounded, small).** 2632 requests logged "forcing full prompt re-processing" (hybrid/recurrent model). The shared prefix between requests is 33 to 74 tokens; at 0.29 ms per token the ceiling is about 20 ms per request. Not worth pursuing.

Utilization samples: mean 60.6%, median 72%, max 87%; 72 of 319 samples below 40% (gaps and short prompts).

## Not causes (measured)

- CPU offload: none.
- Model swapping or reloads: none.
- Thinking tokens: none.
- Semantic check or embedding calls: none.
- Thermal throttling: none.

## Recommended changes

| Change | Expected effect | Needs | Benchmark | Quality |
|---|---|---|---|---|
| Reuse one level store per run (or cache by append) and overlap the next request with the commit | Removes most of the 17% gap and stops it growing | Code change in `hub/write/commit.py` and `hub/translate/runner.py`; tests | No | No change |
| `batch_size` above 1 (setting B53, code exists) | Up to the 31% fixed share, minus the per-batch cost; unverified | Owner setting change | Yes: code calls batch answers untested on real models (E1b) | Could change: several strings share one prompt |
| Parallel requests: `OLLAMA_NUM_PARALLEL` 2 to 4 plus concurrent requests from the runner | Decode and prompt time shared across streams; size unverified | Ollama setting and restart (owner); runner code change; about 1 GB VRAM free now, slots fit on paper (unverified) | Yes: `bench run --slots` timing phase | Could change slightly (batched math); validation unchanged |
| Prompt cache | About 20 ms per request at most | Not available for this model | n/a | n/a |

## Notes

- The run's interpreter is `python3.14t.exe`; the owner's rule names 3.14 standard. The ledger read timed the same on both (22 ms vs 21 ms).
- At start the log shows `llama-server GPU discovery watchdog timed out`; free memory used old values. Effect on this run: none measured.
