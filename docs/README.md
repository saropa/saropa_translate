# Docs index

Start here. Written 2026-11-29 for the owner and for a fresh Claude session opened on this
repo. These files summarize what is known and point into the plan and the inventory for the
detail; they do not repeat them.

## Read in this order

| # | File | What it holds |
|---|---|---|
| 1 | [HAZARDS_AND_SAFETY.md](HAZARDS_AND_SAFETY.md) | What can destroy data or misuse the GPU, and the rules every session follows |
| 2 | [FINDINGS.md](FINDINGS.md) | The research findings in one place, each with its evidence label and source |
| 3 | [DAMAGED_CATALOG_COUNTS.md](DAMAGED_CATALOG_COUNTS.md) | Placeholder damage counts per project and the exact method behind them |
| 4 | [OWNER_REQUIREMENTS.md](OWNER_REQUIREMENTS.md) | Every requirement the owner stated, where the plan covers it, and where the plan is thin |
| 5 | [OPEN_ITEMS.md](OPEN_ITEMS.md) | Unverified facts and open decisions D1 onward |
| 6 | [../plans/PLAN_translation_hub.md](../plans/PLAN_translation_hub.md) | The plan (sections 0-17) |
| 7 | [../plans/SCRIPT_INVENTORY.md](../plans/SCRIPT_INVENTORY.md) | Every translation script found (846 in `d:\src`, 279 in `D:\tmp`) |
| 8 | [PROVENANCE.md](PROVENANCE.md) | Every file copied from saropa_lints, with commit and hash; unadapted entry points |
| 9 | [INTEGRATION_saropa_lints.md](INTEGRATION_saropa_lints.md) | How saropa_lints would consume the hub; no lints change now |
| 10 | [CONTRIBUTOR_RULES.md](CONTRIBUTOR_RULES.md) | Binding rules for every contributor and session, local or cloud |
| 11 | [../plans/README.md](../plans/README.md) | Open plans, work on the owner's PC (`bugs/human/`), contracts between hub areas |
| 12 | [CONFIG_AUDIT_2026-11-29.md](CONFIG_AUDIT_2026-11-29.md) | Translation configuration audit of every project (tracked copy; two identifiers withheld) |
| 13 | [MEASURED_QUALITY.md](MEASURED_QUALITY.md) | Every quality figure measured so far, with test, date, sample size and judge |
| 14 | [SIDEBAR_UNWIRED_FUNCTIONS.md](SIDEBAR_UNWIRED_FUNCTIONS.md) | Command-line functions no screen offers; a test keeps it in step with `extension/src/inventory.ts` |
| 15 | [contracts/README.md](contracts/README.md) and [analysis/README.md](analysis/README.md) | JSON documents the CLI prints; dated research snapshots |
| 16 | [analysis/cli-and-remote-coverage.md](analysis/cli-and-remote-coverage.md) and [analysis/all-language-test-run.md](analysis/all-language-test-run.md) | What the command line and remote control cover; the all-language test run |

## Labels used

Same as the plan: **measured** (read from a file, log or command on this PC), **source**
(vendor or web page), **estimate** (computed, not measured), **unverified** (no confirmation).

## Local-only material

`research\` is git-ignored and exists on this machine only. It holds the evidence the plan
cites: per-project inventories, the history report, the benchmark review, background and model
notes, and copies of the damaged saropa_lints cache. Links into it from these docs work only
on this machine. The handover prompt lives in `docs\handover\` (also git-ignored).

Also local-only (git-ignored because they describe private projects): the hub plan
(`plans/PLAN_translation_hub.md`), the script inventory, the damage counts, the configuration
audit, the QA queue (`bugs/qa_queue/`) and the owner's PC checks (`bugs/human/`). Rows 3, 6, 7
and 12 above, and references to "the plan" or "plan <section>" across the docs, point at these
files; in a public clone they are absent.
