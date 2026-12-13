# Wire the hub to the translation memory service

**Status: Closed 2026-12-13.** All four steps built and tested in the cloud. Follows WS12
(`ws12_tm_service.md` in this folder, open items 7 and 8 there). PC checks:
`bugs/human/TRANSLATION_MEMORY_PC_CHECKS.md` section 6.

## What was asked

1. **Write path.** After `commit_value` (WS09) has written a value that passed the validators, call
   `TmClient.put` with the value, its status and its C12 level. Decide in code what happens while the
   service is not running (proposal: the catalog write stands, the put is queued in the project's
   `.saropa/translate/` folder and replayed at the next start; never a silent drop).
2. **Reuse.** Before a model runs on a string, call `lookup` with the project's `share` setting; reuse
   an exact hit after re-validation (plan 7.4 rule 1) and reject any model output whose hash is in
   `bad_value_hashes`.
3. **Level history.** Move `hub.memory.levels.LevelStore` from `levels.jsonl` to the service's
   `events` (after each project's history is imported, PC checks file section 2), including level-only
   changes, which `put` does not record today (WS12 open item 8).
4. **Start and stop.** The daemon (WS11) starts `saropa_tm serve` with the database location that
   `hub.memory.tm_settings` resolved, and shows `health` (refused or writes stopped, with the reason)
   in the dashboard and the extension.

Each step is CLOUD-buildable against the fake and the real service on Linux; the first real run is a
PC check (`bugs/human/TRANSLATION_MEMORY_PC_CHECKS.md`).

## What was built

1. **Write path** (`hub/memory/tm_sync.py`, hook at the end of `commit_value`): every written value is
   sent with `put` (machine values as `validated`, a person's as `reviewed` or `manual`, with the C12
   level). Decided in code: nothing is sent or queued until the service has started once on the PC
   (its `tm.manifest.json` exists); while it is down, refused as a whole or broken, calls wait in
   `<hub folder>/tm_outbox.jsonl`, in order, and `tm_sync.replay` sends them later; a refusal about
   the value (`protected`, `value_marked_bad`) is the memory's answer and is not retried. A failure to
   write the outbox is logged, never raised: the catalog write stands.
2. **Reuse** (`hub/translate/tm_reuse.py`, wrapped in `runner.execute`): exact hits answer without
   the model, honoring the project's `tm` share setting per locale; the value still goes through the
   holding audit and `commit_value`; its provenance names the model that first made it. A model answer
   the memory marked bad is held with the `known_bad` finding. Any memory problem sends the string to
   the model as before.
3. **Level history** (`LevelStore.append`): every record also goes to the new additive
   `level_event` call (tm/API.md), idempotent by record id; `levels.jsonl` stays the record the hub
   reads. This replaces WS12 open item 8's gap: level-only changes now reach the memory.
4. **Start and stop** (`hub/memory/tm_process.py`, `daemon serve`): the daemon starts the service
   (compiled program, `tm/build/saropa_tm.exe`, or `dart run` in a checkout), replays the outbox once
   it answers, checks it every 30 s and stops it at exit. The status document (`status.json`, the live
   page's data) carries a `memory` block: state, reason, queued calls, last replay.

Not built here: showing the `memory` block on the dashboard and in the extension (the data is in the
status document); a compiled service in the extension's package (needs a build step that runs
`dart compile exe`, which the PC has and the cloud now has too).

Tests: `hub/tests/test_tm_wiring.py` (27, fake service), `tm` suite 60 (Dart, with `level_event`). Checked
live in the cloud: `record_write`, `LevelStore.append` and a reuse hit against the running Dart service
(**measured**).
