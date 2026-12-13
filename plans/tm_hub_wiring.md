# Wire the hub to the translation memory service

Status: open, not started (2026-12-13). Follows WS12, closed in
`plans/history/2026.12/2026.12.13/ws12_tm_service.md` (open items 7 and 8 there).

The service `saropa_tm` (`tm/`) and the Python client (`hub.memory.tm_client`) both exist and were
checked against each other, but nothing in the hub calls them yet. What is left:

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
