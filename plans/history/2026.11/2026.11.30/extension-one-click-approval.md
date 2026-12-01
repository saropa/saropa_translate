# Extension one-click approval: review and hardening

Allow Changes took two clicks, and the owner's own click was refused as an agent session because the extension host inherited agent-session environment markers; a refused approval also showed "The run did not finish" twice with no reason. Commit 7bb2112 made Allow Changes and a new Disallow Changes one click each through host-issued one-click tokens, removed the inherited markers for a clicked `projects approve|revoke` only, and showed the tool's own refusal line once; this review found gaps in that work and in the changelog format of b6b8188, fixed below.

## Scope

- 7bb2112: one-click Allow / Disallow Changes (OneClickStore, approvalSwitch, changeApproval), click-only removal of agent markers for the approval commands (`pageGate.childEnvFor`), single result display (`RunRequest.resultInTab`, `RunOutcome.message`).
- b6b8188: changelog published-release format (`---` section separators, overview line with a log link).
- Only the hunks of that work were reviewed; other edits swept into the same commits were not.

## Findings and changes

1. **Double click ran the approval twice.** After a token was redeemed, the controller's redraw issued a fresh token for the same action, and the screen cleared the busy look, so a second click started a second run (refused only as "Another run is under way" on the same screen, not across screens). `OneClickStore` now marks a redeemed token spent: it stays the standing token, a second redeem returns `busy` and acts on nothing, and `settle()` retires it when the action ends (in a `finally`, so a throwing action cannot leave the button busy). `TabContext.oneClickStatus(key)` exposes `busy`; `approvalSwitch` carries `busy: true`, and `kit.approvalLine`, the Problems notice (button left out while busy) and the developer project rows (`disabled`) show the button waiting.
2. **Stale token gave a dead button.** A click with a token replaced by a redraw (approval flipped, other direction) or already used only redrew the tab. The store now remembers retired tokens per tab (bounded to 64) and returns `stale` for them; the tab is flagged and shows "The screen was out of date, so nothing changed. Check the button and click again." (Overview result line, Translate approval line, Review notice, Problems notice, Settings notice). The flag clears on the next real click or when the action changes. A token never issued for the tab (forged) still only redraws.
3. **Allow Changes on an unregistered folder was dead.** With no registered name there is no token, so the button fell back to the `approveProject` op, which only redrew. The op now shows `approvalOpLine`: "This folder is not known to the tool yet. Open Overview once, then try again." when there is no name, else the stale line. The op still never changes an approval.
4. **Go-ahead leak by letter case (adjacent hardening).** `childEnvFor` dropped `SAROPA_TRANSLATE_OWNER_GO`, the click signal and the agent-only target by exact name. On Windows a lowercase copy is the same variable to Python, so it reached every child. Names are now compared in upper case, and the leaked `CLAUDE_AGENT_SDK_VERSION` is removed in any case from a clicked run. Marker removal is unchanged in scope: only a clicked `projects approve|revoke`; it never touches the go-ahead.
5. **Parity test gap.** The TypeScript/Python marker parity test compared names and prefixes but not `USER_CONFIG_ENV_NAMES`; `USER_CONFIG_NAMES` is now exported and compared too.
6. **Dead code.** Overview's `confirmFor(state, "approval", ...)` could no longer render (approval never opens a confirm bar) and was removed.
7. **Changelog format (b6b8188).** Each section now ends with a `---` line before the next heading, so `unreleased_body` and the GitHub release notes included a trailing horizontal rule, and an open section holding only the separator was not empty. A shared `_section_body` in `scripts/.shared/publish_flow.py` strips the trailing separator; a separator inside a section is kept.

8. **Two screens could change the approval at once.** Overview and Translate are on different screens, and the one-run-per-screen rule did not stop both from starting `projects approve|revoke` together. `RunService` now marks approval runs and refuses a second one while one is running on any screen: "A change to a project's approval is already under way on another screen. Wait for it to end, then try again." The refusal comes back as the run's outcome, so each tab shows it on its approval line. Other runs on other screens are not held up.
9. **Translate's frame update freed a waiting button.** Translate's `frame` handler set Allow Changes' `disabled` from the run bar alone (`busy()`), re-enabling the button while its own click was still being acted on. It now also waits while `approvalSwitch.busy` is set. Review: no other screen sets a button's `disabled` outside a full redraw (Overview's frame-time `disabled` is a suggestion card's button, not the approval button).
10. **Stale line names the button (feature).** `approvalStaleLine(ctx, label)` now says "The screen was out of date, so nothing changed. The button now says {label}." with the label as the screen draws it (`approvalLabel`): Allow Changes, Disallow Changes, or Stop Allowing Changes on the developer list. Applied on Overview, Translate, Review, the Problems notice and Settings. The op fallback (no token) keeps the line without a label. The labels are repeated in the extension's l10n bundle because the screen draws the button and the extension writes the line.

Reviewed without change: the token is per tab and per action key, rotated when the action data changes and cleared on a project change; `switchClick` refuses `event.isTrusted === false`; keyboard activation of a `<button>` (Enter, Space) dispatches a trusted click, so it counts as a real click; marker matching is case-insensitive with `CLAUDE_CODE_TMPDIR` kept, matching `target_paths.agent_variables`; the Python guard is unchanged.

## Files

- `extension/src/screens/confirm.ts`, `screenPanel.ts`, `tab.ts`, `approval.ts`
- `extension/src/screens/tabs/overview.ts`, `translate.ts`, `review.ts`, `problems.ts`, `settings.ts`
- `extension/src/pageGate.ts`, `extension/src/screens/runService.ts`
- `dashboard/js/screens/kit.js`, `dashboard/js/screens/tabs/overview.js`, `dashboard/js/screens/tabs/settings.js`, `dashboard/js/screens/tabs/translate.js`
- `extension/l10n/bundle.l10n.json` (new strings)
- `scripts/.shared/publish_flow.py`
- Tests: `extension/test/unit/screens.host.test.ts`, `translate.controller.test.ts`, `sidebar.test.ts`, `screens.kit.test.ts`, `review.controller.test.ts`, `problems.controller.test.ts`, `settings.tab.test.ts`; `scripts/.shared/tests/test_publish_flow.py`
- `CHANGELOG.md` (open section, Fixed)

## Tests

- `tsc -p .` in `extension/`: clean; `out/` current.
- `node --test` over sidebar, screens.host, translate/overview/review/problems controllers, settings.tab, screens.kit, overview/review/translate/problems screens and contract: 378 of 378 pass.
- Added in the second pass: one approval change at a time across screens (second refused with its line, other runs unaffected, next one runs after the first ends); Translate frame update keeps a busy Allow Changes disabled; stale line with the current label on Review (both directions), Translate (Disallow Changes) and Settings (Stop Allowing Changes, Allow Changes); developer rows report busy.
- New: OneClickStore act/busy/stale/forged/other tab/clear; host-level double click runs once, settled button free, stale click shows the line, fresh token still acts; token-less Allow Changes says the folder is unknown; busy switch disables both buttons; token-less button still calls its op; lowercase go-ahead and click signal dropped, lowercase SDK marker dropped only from clicked runs; user-config parity; op fallbacks show a line on Review, Problems and Settings; changelog body without the trailing separator.
- `test_publish_flow` (`D:\Tools\Python\Python314\python.exe -B -m unittest test_publish_flow`, from `scripts/.shared/tests`): the changelog tests pass; one version-edit test errors on a file being changed outside this scope.
- No approval command was run against a real project or the real `.cache/`; no translation or model pipeline was run.

## Limits

- A script running inside the webview can read a token from the tab state and post a confirm directly; `isTrusted` only stops synthetic DOM clicks. The webview's CSP keeps foreign scripts out; that is the real boundary.
- Tokens live in memory: after an extension reload the webviews are recreated with new tokens, so no stale-click line appears for that case.
- Approval changes are serialized inside one extension host only; a second VS Code window, or a terminal, can still run `projects approve` at the same moment.
- The approval button labels exist in both the screen strings and the extension l10n bundle; a relabel must change both.
- The stale line stays until the next click on that button or a change of its action.
- Not verified in a running VS Code window; all checks are unit tests over fakes.
