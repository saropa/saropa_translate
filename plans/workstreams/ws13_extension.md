# WS13: VS Code extension (thin client)

Status: not started. Wave 5 (after WS11 task 1 defines the daemon API). Mode: CLOUD for TypeScript code
and unit tests if Node is available in the session (not stated; unverified); visual checks in the
Extension Development Host are LOCAL. Branch: `ws13-extension`. Plan phase 8. Hub plan sections: 6.8,
6.9, 8.2-8.4, 10.3, D3.

## Goal

Status bar, sidebar (project, locale, counts), review queue, Findings tree, job controls, toasts and
settings UI, all talking to the daemon; no translation logic in the extension.

## Read first

Hub plan 6.8, 6.9, 8.2-8.4; WS11 task 1 API schema.

## Rulings that bind it

D3: TypeScript extension. Every string through `l10n()`; no first-person voice; every click gives a
visible outcome; done only when seen in the Extension Development Host in both themes at about 380 px.
Toast limits from plan 8.2.

## Owns

- `extension/` (new)
- `changelog.d/ws13.md`

## Interfaces

Consumes the daemon loopback API (WS11) and opens the live dashboard (WS08, WS11) in the browser.

## Tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | Extension skeleton with `l10n` bundles and a mocked daemon client | CLOUD if Node present | Unit tests against the mock |
| 2 | Status bar states: idle, waiting (naming the blocking signal), translating n of m, paused, error | CLOUD if Node present | Tests per state |
| 3 | Sidebar, review queue, Findings tree, job controls, settings UI (8.3) | CLOUD if Node present | Tests per view against the mock |
| 4 | Screenshots of every state, both themes, about 380 px | LOCAL | Owner sees them in the Extension Development Host |
| 5 | Quality levels (contract C12): sidebar counts per level and the same actions as the dashboard, through the daemon API | CLOUD if Node present | Tests against the mock daemon |

## Dependencies and parallelism

Needs WS11 task 1. Independent of WS12.

## Windows-specific notes

Named-pipe transport (if chosen in WS11) is Windows-specific: LOCAL-VERIFY.

## Open items found

(Contributor appends here.)

## Status log

(Contributor appends dated lines here.)
