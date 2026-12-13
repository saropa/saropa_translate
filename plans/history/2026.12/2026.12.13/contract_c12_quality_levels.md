# Contract C12: Quality level per string and language

> **Archived 2026-12-13.** Every open point decided (points 1-3, 6, 8 by the owner and 9 as a routine call, 2026-12-13). Stays the reference for contract C12; the removal setting and its surfacing (points 1-2) and the Review Reject button are being built in their own thread.

Status: owner ruling R25 recorded 2026-11-29, with two later owner decisions (`outdated` level;
`failed` ships as English); the parts marked **open** below are not decided (checked against the
code on 2026-11-29, see "Open points"). This is a
shared contract, not a workstream: only the owner's session changes it. Workstreams that implement
it: WS03 (validator), WS09 (write path and interim store), WS12 (translation memory), WS11 (job
queue), WS07 (CLI views), WS08 (dashboard), WS13 (extension).

## The ruling (R25)

Each string in each language has one quality level:

| Level | Meaning (owner's words) |
|---|---|
| `missing` | not done |
| `failed` | done but corrupted, for example damaged `{keywords}` |
| `translated` | translated |
| `blind_approved` | blind-model approved |
| `native_approved` | native approved |
| `blocked` | blocked, with a reason |
| `outdated` | English changed after translation or approval (added by the owner, 2026-11-29) |

Owner decisions on these levels (2026-11-29):

1. **`outdated`**: the old translation stays visible and shipped; its approval is dropped; it can be
   queued for retranslation.
2. **`failed` ships as English**: a failed (corrupted) string is removed from the project's language
   file, so the app shows English; the bad text stays in the hub's history.

Granular controls are required: **view, filter and act** (queue, clear, approve, reject, block,
unblock) at the level of a single string, a selection, a key, a language, a project, and a quality
level.

## Unit and scopes

- **String** = (project, resource, key, locale). One level per string.
- **Selection** = an explicit list of strings.
- **Key** = every locale of one key in one project.
- **Language** = every string of one locale in one project, or across projects (a user choice in the scope
  picker, default the current project; point 10).
- **Project** = every string of one project.
- **Level** = every string currently at a given level, combined with any scope above.

Filters (proposal, from fields the plan already stores): project, resource, key pattern, locale, level,
finding check id, actor, engine or model, date range, has open finding, stale.

Every bulk action shows the count of affected strings before it applies (dry run), is recorded as one
`actions` row (plan 8.5) and can be undone.

## Mapping onto the plan's existing statuses

The plan has three status sets: translation memory `translations.status` (plan 7.3: `machine`,
`validated`, `reviewed`, `manual`, `bad`, `parked`), the memory-model status (plan 11: `missing`,
`stale`, `ok`, `parked`, `identical_allowed`, `rejected`), and provenance tiers (plan 11: `reviewed` >
`manual` > `llm_api` > `local_model` > `legacy`). Locale status `auto` / `draft` / `off` (plan 4.4) is per
locale, not per string.

| Level | Existing status it covers | Conflict or gap |
|---|---|---|
| `missing` | memory `missing`; no translation-memory row | `parked` (ladder exhausted, nothing written, plan 3.9) has no value, so it reads as `missing`, but it carries a failure reason. Settled as built: `missing` with the reason in `parked.jsonl` (point 4) |
| `failed` | translation-memory `bad` and memory `rejected` when the cause is a hard finding (plan 3.10) | `bad` and `rejected` also cover values a reviewer rejected for meaning, which are not corrupted. **Open**: where a meaning rejection goes (see "reject" below). Decided: the value is removed from the project file (ships as English) and kept in hub history. Plan 8.2-8.3 now match this decision (default `change_files: remove`) |
| `outdated` | memory `stale` (plan 11, English changed since the translation) | Decided: value stays shipped, approval dropped. Plan 6.3 ordering ("stale keys users see first") carries over |
| `translated` | `machine`, `validated`, memory `ok`; tiers `llm_api`, `local_model`, `legacy` | `machine` (not yet checked) and `validated` (passed checks) both map here. Settled as built: an unrecorded value is `translated` (point 11) |
| `blind_approved` | none | Plan 4.1 says the blind judge "never auto-accepts" and serves sampling and ranking. **Open**: whether `blind_approved` changes anything beyond display (for example locale status `auto`), and whether only G counts or A too |
| `native_approved` | translation-memory and tier `reviewed` (plan 4.3 review import) | Plan 4.3 does not require the reviewer to be a native speaker; D13 names native speakers for de, ar, ja, zh, he, hi. Settled as built: only `native_reviewer` and `owner` approve to `native_approved` (point 7) |
| `blocked` | none | Nearest existing idea is a per-project locale `off` (plan 4.4), which is per locale. New |

Statuses with no level:

- `manual` (owner- or agent-written values, contacts overrides, jupiter Sonnet values) is a provenance
  tier, not a quality level. Settled as built: it starts at `translated` (point 5).
- `stale` is now the level `outdated` (decided). `identical_allowed` stays a flag, not a level.
- Proposal: keep level and provenance tier as two separate fields; the tier order in plan 11 stays as
  is: `reviewed` ranks above `manual` (point 5).

## Transitions

Actors: **validator** (hub validators, C2), **engine** (a translation job writing through
`commit_value`, C6), **model judge** (blind judge, D13), **native reviewer**, **owner**. Agents act only
as the owner directs in that conversation; queueing translation follows D1 (an owner-queued job is the
go-ahead) and contributor rule 1.

| From | To | Trigger | Who | Reason required | Status |
|---|---|---|---|---|---|
| `missing` | `translated` | value passes every hard check at write time | engine, owner (`set`), import | no | follows plan 3.9 and 3.11 |
| `missing` | `failed` | never at write time: `commit_value` refuses damaged values, so they are not written | none | - | follows plan 3.9 |
| `translated` | `failed` | a scan or a newer validator version finds a hard finding in a stored value | validator | finding id | follows plan 8.1 |
| import | `failed` | an imported value fails checks (plan 7.6 imports it as `bad`) | validator | finding id | follows plan 7.6 |
| `failed` | `failed` (value removed from the file) | removal from the project's language file so the app shows English; bad text kept in history | decided that it happens (owner, 2026-11-29); **open**: who or what triggers it and when (automatic on detection, or an owner **clear**), and how it reaches a project whose migration is not approved (standing rule 4: then it is a change set in a bug report, plan 7.5) | yes (finding id) | partly decided; D14 "clear bad translations" agrees with removal |
| `translated`, `blind_approved`, `native_approved` | `outdated` | the English source changed after the translation or approval (source hash differs) | audit or scan (source-change detection) | no (old and new source hash stored) | decided |
| `outdated` | `translated` | a re-translation of the new English passes checks | engine (job queued by the owner, D1) | no | decided that it can be queued |
| `outdated` | **open** | the old value is confirmed still correct for the new English | **open** | yes | **open**: whether approval can be restored without retranslation |
| `failed` | `translated` | a re-translation passes checks | engine (job queued by the owner, D1) | no | follows plan 3.13, D14 |
| `failed` | `translated` | owner override `--accept-finding <id> --reason` (plan 3.11) | owner | yes | follows plan 3.11 |
| `translated` | `blind_approved` | judge verdict G | model judge | judge reason stored | **open**: A verdict, and whether W demotes |
| `translated`, `blind_approved` | `native_approved` | **approve** in review | native reviewer, owner | no | follows plan 4.3 |
| any approved level | lower level | validator finding on a stored `native_approved` or `blind_approved` value | none automatically: plan 8.2 says `reviewed` and `manual` values get a finding for the owner and are never invalidated automatically | - | the level stays; the finding is shown |
| `translated`, `blind_approved`, `native_approved` | **open** | **reject** (meaning wrong, not corrupted) | native reviewer, owner | yes | **open**: target level (`missing` after clearing, or `failed`); the rejected value goes to `known_bad` (plan 4.3 step 4) |
| any | `blocked` | **block** | owner; **open** for native reviewers | yes | new |
| `blocked` | the level held before the block | **unblock** | owner | yes | new |
| `missing`, `failed`, `outdated` | (job queued) | **queue** | owner (D1); `translated` may be queued for an upgrade when the user turns that option on (default off) | no | follows plan 6.9; `outdated` decided |

Invariants that hold for every transition: the machine never overwrites `native_approved` (plan 4.3);
no damaged value is ever written (invariant 12); a `blocked` string is never queued, written or cleared
until unblocked (proposal).

## History and reason

Every transition writes one history record: string identity, `level_from`, `level_to`, action,
actor kind, actor name (reviewer name or engine and model), reason, finding id when one applies, the
`actions` row id for bulk actions, value hash before and after, and time. Append-only. This extends
the translation-memory `events` table (plan 7.3); until that exists (WS12 is blocked on D19-D21), WS09
stores the same records in an append-only per-project file (proposal: `.saropa-translate/levels.jsonl`,
next to `protected.jsonl`). Undo writes a new record; it never deletes one.

## Open points (collected)

Checked against the code on 2026-11-29. Paths are under `scripts/.shared/` unless they start with
`dashboard/`. "Settled as built" means the merged code implements one answer; no separate owner ruling
is recorded for it. Point numbers are unchanged because code and plans cite them.

| # | Point | State | Evidence |
|---|---|---|---|
| 1 | Who triggers removal of a `failed` value, and when; the route into projects whose migration is not approved | **Decided by the owner 2026-12-13**: by default only the owner's click removes a failed value (Remove, Fix N Problems, `levels clear --apply`). The user can turn on a setting to always remove broken values on detection (default off). Every removal, by click or by the setting, is recorded and surfaced (per text and language, with a repeat count) so the tools see repeat issues and can help, for example by offering a different model, a glossary entry or a hand translation. As built only the owner's `levels clear --apply` removes; nothing removes on detection. The `remove_failed` row allows `owner` and `validator`. A project without an approved migration is never written | `hub/memory/levels.py` (`REMOVE_FAILED`), `hub/audit/levels.py` (`apply`), `hub/cli/levels.py` (`_may_write`) |
| 2 | Whether `invalidate` with `change_files: remove` (plan 8.2) may remove without the owner | **Decided by the owner 2026-12-13** (with point 1): removal follows point 1: the owner's click, or the user's always-remove setting when it is on; every removal is recorded and surfaced. `invalidate` and `change_files` are not built; D23 makes the actions a user setting with the plan 8.3 defaults, and OPEN_ITEMS still lists the trigger as open | no match for either name in `hub/` or `daemon/` |
| 3 | Where a meaning rejection goes: `missing` after clearing, `failed`, or a separate level | **Decided by the owner 2026-12-13**: a rejected value is cleared to `missing` (the app shows US English) and the next run translates it again; the rejection and its reason are recorded so a repeat can be seen. Was: `reject` is refused | `hub/memory/levels.py` (`OPEN_ACTIONS`) |
| 4 | Whether `parked` is `missing` with a reason or its own level | Settled as built: not a level. A parked string is not written, keeps its level, and its reason is in `.saropa-translate/parked.jsonl` | `hub/validate/levels.py` (`LEVELS`), `hub/translate/parking.py` |
| 5 | Starting level of a `manual` value, and its order against `native_approved` | Settled as built: starts at `translated`; tiers rank `reviewed` above `manual`; an import never replaces an approved or reviewed value; the owner clears an approved value before writing over it | `hub/memory/levels.py` (`WRITE`), `hub/memory/provenance.py` (`TIERS`), `hub/write/import_overrides.py`, WS09 open item 7 |
| 6 | Whether `blind_approved` affects locale status `auto` (plan 4.4) or anything beyond display; A verdicts; W demotion | **Decided by the owner 2026-12-13**: there are no native speakers, so `blind_approved` counts toward a language being finished (locale status `auto`, when built); problems found later are fixed after a report. A verdicts and W demotion follow the plan as written. Was: As built the machine does not overwrite a `blind_approved` value; no judge writes verdicts and locale status is not built | `hub/write/commit.py` (`is_approved`), `hub/memory/levels.py` (`APPROVE_BLIND`) |
| 7 | Whether a non-native review counts as `native_approved` | Settled as built: only the actor kinds `native_reviewer` and `owner` can approve to `native_approved`; there is no non-native reviewer kind | `hub/memory/levels.py` (`APPROVE_NATIVE`) |
| 8 | Whether an `outdated` value can be re-approved without retranslation; what a source change does to a `blocked` or `failed` string (decided: it makes translated and approved strings `outdated`) | **Decided by the owner 2026-12-13**: no re-approval; an `outdated` value is always translated again before it can be approved (as built: re-approval is refused). As built a source change leaves `blocked` and `failed` as they are | `hub/memory/levels.py` (`RESTORE_APPROVAL`, `OUTDATE`), `hub/audit/levels.py` (`OUTDATE_SOURCES`) |
| 9 | Whether native reviewers may block, and whether their actions are limited to their locales | **Decided 2026-12-13** (routine call, plans tidy-up): a native reviewer's actions apply only to the locales they review, so a review import refuses rows for other locales; review import is not built. Blocking by reviewers is a user choice (picker, default off); as built only the owner blocks | `hub/memory/levels.py` (`BLOCK`) |
| 10 | Scope of a language action; queueing `translated` strings for an upgrade | Settled (owner guidance R32): current project by default with an "all projects" option in the scope picker; upgrade queueing optional, default off. Built: `levels` takes one project and has `--include-translated`. Not built to this: the live dashboard's project filter starts at "all" and has no upgrade control; the CLI has no "all projects" option | `hub/cli/levels.py`, `hub/report/levels.py`, `dashboard/js/pages.js` (`levelActions`) |
| 11 | Whether an unchecked imported value counts as `translated` before its first scan | Settled as built: a value with no history is `translated` in the write path; the level list validates it and shows `failed` on a hard finding. `hub/validate/levels.py` `outcome` still marks a clean import as open | `hub/write/commit.py` (`initial`), `hub/audit/levels.py` (`_row`) |

## Status log

- 2026-12-13: points 1-2 built. Shared setting `always_remove_broken` (catalog row B62, default off);
  `levels remove-broken` removes values failing a hard check (fail, then remove_failed; never approved, outdated,
  blocked or protected values; approved projects only), run by the extension after each project check while
  project-check.v1 `removals.auto_ready`. Every removal (clear, remove_failed, reject) is counted per text and
  language (`hub.memory.removals`, `levels removals`, project-check.v1 `removals`) and shown on Problems. Review's
  Reject Meaning button runs `levels reject` (point 3).
- 2026-12-13: point 9's locale limit decided (reviewers act only on their own locales). Points 1+2, 3, 6
  and 8 were decided by the owner the same day (see each row); `reject` is built (CLI, C12 point 3).
- 2026-11-30: checked against the code on `build/plans`, `docs/OPEN_ITEMS.md` and the 2026-11-29 build
  rulings (suites not re-run). No new ruling on points 1, 2, 3, 6, 8 or 9: they stay open (reject and
  re-approval are still refused; no `invalidate`). Rulings O1 (inline confirm counts as the typed
  "yes") and O2 (translation features on) change no point. Point 10: the dashboard filters now default
  to the current project, which supersedes `starts at "all"` in the table; the dashboard upgrade control
  and a CLI "all projects" option are still not built. The extension Review tab has Approve, Lock,
  Unlock and Use English (clear), each on a click; it has no Reject.
