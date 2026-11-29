# Contract C12: Quality level per string and language

Status: owner ruling R25 recorded 2026-11-29, with two later owner decisions (`outdated` level;
`failed` ships as English); the parts marked **open** below are not decided. This is a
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
- **Language** = every string of one locale in one project, or across projects (**open**: whether a
  language action may span projects).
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
| `missing` | memory `missing`; no translation-memory row | `parked` (ladder exhausted, nothing written, plan 3.9) has no value, so it reads as `missing`, but it carries a failure reason. **Open**: `missing` with a parked reason, or its own level |
| `failed` | translation-memory `bad` and memory `rejected` when the cause is a hard finding (plan 3.10) | `bad` and `rejected` also cover values a reviewer rejected for meaning, which are not corrupted. **Open**: where a meaning rejection goes (see "reject" below). Decided: the value is removed from the project file (ships as English) and kept in hub history. Plan 8.2 default `change_files: never` (file untouched until a replacement exists) conflicts with this decision and needs the owner's session to update plan 8.2-8.3 |
| `outdated` | memory `stale` (plan 11, English changed since the translation) | Decided: value stays shipped, approval dropped. Plan 6.3 ordering ("stale keys users see first") carries over |
| `translated` | `machine`, `validated`, memory `ok`; tiers `llm_api`, `local_model`, `legacy` | `machine` (not yet checked) and `validated` (passed checks) both map here. **Open**: whether an unchecked imported value is `translated` before its first scan |
| `blind_approved` | none | Plan 4.1 says the blind judge "never auto-accepts" and serves sampling and ranking. **Open**: whether `blind_approved` changes anything beyond display (for example locale status `auto`), and whether only G counts or A too |
| `native_approved` | translation-memory and tier `reviewed` (plan 4.3 review import) | Plan 4.3 does not require the reviewer to be a native speaker; D13 names native speakers for de, ar, ja, zh, he, hi. **Open**: whether a non-native review maps to `native_approved` |
| `blocked` | none | Nearest existing idea is a per-project locale `off` (plan 4.4), which is per locale. New |

Statuses with no level:

- `manual` (owner- or agent-written values, contacts overrides, jupiter Sonnet values) is a provenance
  tier, not a quality level. **Open**: which level a manual value starts at.
- `stale` is now the level `outdated` (decided). `identical_allowed` stays a flag, not a level.
- Proposal: keep level and provenance tier as two separate fields; the tier order in plan 11 stays as
  is, which leaves the order between `manual` and `native_approved` **open**.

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

1. Removal of a `failed` value is decided; who triggers it and when (automatic on detection, or an
   owner **clear**) is open, and so is the route into projects whose migration is not approved.
2. Whether `invalidate` with `remove_damaged` (plan 8.2) may remove without the owner (D23 open); plan
   8.2-8.3 defaults conflict with the removal decision and need updating by the owner's session.
3. Where a meaning rejection goes: `missing` after clearing, `failed`, or a separate level.
4. Whether `parked` is `missing` with a reason or its own level.
5. Which level a `manual` value starts at, and its order against `native_approved`.
6. Whether `blind_approved` affects locale status `auto` (plan 4.4) or anything beyond display; A
   verdicts; W demotion.
7. Whether a non-native review counts as `native_approved`.
8. Decided: a source change makes the string `outdated` and drops approval. Open: whether an
   `outdated` value can be re-approved without retranslation; what a source change does to a
   `blocked` or `failed` string.
9. Whether native reviewers may block, and whether their actions are limited to their locales.
10. (Converted to user choices, owner guidance R32.) A language action applies to the current project by
    default, with an "all projects" option in the scope picker; queueing `translated` strings for an
    upgrade is offered as an option, default off.
11. Whether an unchecked imported value counts as `translated` before its first scan.
