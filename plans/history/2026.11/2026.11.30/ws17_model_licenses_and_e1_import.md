# WS17: model licenses from the real store, and the E1 import

**Status: Closed 2026-11-30.** Obsolete for the owner. Owner ruling: licenses are the app's job (no license questions; the registry prefers, the user picks from a table). `models table` runs against the real store (2026-11-30). The E1 import is part of `bugs/human/WS15_BENCH_PC_CHECKS.md`; the key column is part of `bugs/human/WS20_DPAPI_KEY_STORE.md`.

Plan: `plans/history/2026.12/2026.12.13/ws17_model_table.md` tasks 4, 5, 6, 9 and a LOCAL-VERIFY item.

## 1. Learn licenses from the real model store (task 4)

```bat
py -3 scripts\translate.py models learn
py -3 scripts\translate.py models table
```

**Pass:** each installed model shows a license; you agree with the table.

## 2. Gemma 4 license conflict (task 5)

Plan 5.3 says Apache 2.0, plan 5.10 says Gemma terms. Say which is right, or ask Claude to run
step 3 for Gemma 4 and decide from the fetched text. The answer goes into `docs/OPEN_ITEMS.md`.

## 3. Fetch each license once (task 6, uses the network, downloads no model)

For each registry model with a license URL:

```bat
py -3 scripts\translate.py models fetch-license --model <name> --url <https url>
```

**Pass:** each license text is stored and named in the table.

## 4. Import the E1 results (task 9)

After WS15 E1b (see [WS15_BENCH_PC_CHECKS.md](WS15_BENCH_PC_CHECKS.md), item 4), approve each
import commit of `quality.v1.json`.

## 5. Key column against the real DPAPI store

`models table` shows each cloud engine's key status from the real store; see
[WS20_DPAPI_KEY_STORE.md](WS20_DPAPI_KEY_STORE.md).

## Record

Paste the table and fetch results in the project chat.
