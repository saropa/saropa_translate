# Messages link their target

Status: done and pushed to main. TypeScript build clean; focused extension and Python tests pass.

## What changed

### Dashboard
- Link markup `[words](tab:ID)`, `(tab:ID?project=NAME)`, `(here:ID)`, `(log:last)`, `(ref:TOKEN)` is read by `dashboard/js/screens/kit.js` and sent through `host.js`.
- `here:` targets are `data-anchor` nodes (for example `finish-files`, `bench-setup`, `bench-results`, `pr-chips`, `lang-add`); `next` and `prev` mean the nearest visible sibling block; `fold:ID` names a fold.
- Strings in `dashboard/strings/*.en.json` and `dashboard/strings.en.json` carry the markup in their own words.

### Extension
- `extension/src/pathLinks.ts` reads the same markup for notifications, tooltips and Problems-panel entries.
- `causes.ts`, `errorReport.ts`, `notifier.ts`, `problemsPanel.ts`, `statusBar.ts` and the tab models (`engines`, `languages`, `problems`, `settings`, `translate`, `website`, `afterRunSteps` and others) emit links.
- `extension/src/checks/scheduler.ts`: the generic check-failure message no longer shows an exit code ("its command failed", log linked); `extension/l10n/bundle.l10n.json` edited by hand to match (key re-sorted). `node tools/l10n.js` needs `typescript` from `node_modules`, so it was not run.

### Python
- New `scripts/.shared/hub/linkmark.py`: one place that renders the markup per surface (markup, terminal OSC 8, markdown, plain with full address) and emits `vscode://saropa.saropa-translate/openScreen/<id>` and `/openLastLog`; `SAROPA_LINKS` forces a surface.
- Wired in: `entry_log.py` (log line and printed existing paths as hyperlinks), `hub/failed_report/markdown.py`, `hub/mcp/tools.py` (check fix text), `hub/report/text_out.py`, `node_deps.py`.
- English catalogs edited under `scripts/.shared/hub/l10n/locales/en/` (after_run, bench, daemon, engine, engines, handover, issues, llamacpp, mcp, problems_export, projconf, report, settings, setup, site_cli, write); `daemonctl.opt.json` now reads "failures are JSON too, with the reason".

### URI handler
- `extension/src/uriHandler.ts` (pure parser: `/openScreen/<id>`, `/openLastLog`, legacy `/open?tab=`); ids are checked against `screens/protocol.ts` (`tabOfLink`, `isSectionId`), so a new tab needs no change.
- `extension/src/extension.ts` registers one `UriHandler`; an unknown address shows a notice. `extension/package.json` `activationEvents` has `onUri`. `publisher.name` is `saropa.saropa-translate`, equal to `EXTENSION_ID` in `linkmark.py`.

### Tests
- `extension/test/unit/uriHandler.test.ts`: parser cases, plus a drift test that reads `linkmark.py` (`EXTENSION_ID`, the two paths) and `package.json` `publisher.name`.
- `extension/test/unit/errorWords.guards.test.ts`: new "message link targets" tests. Every `(tab:ID)` in the English catalogs (dashboard, extension bundle, Python en) must be a tab or screen id from `protocol.ts`; every `(here:ID)` must be `next`/`prev`, a `fold:` word, a generated family (`step-`, `part-`, `group-`, `python-`, `issue-fix-`, `after:`) whose prefix and words exist in code, a `{ref}` placeholder, or a quoted word on an anchor-setting line in `dashboard/js`.
- `extension/test/unit/finish.checks.test.ts`: the "Open Log" assertion was wrong, not the code. `kit.button({ copyPath: true })` wraps Open Log with its Copy Path twin (commit 43d29a57), so the failure line is the grandparent, not the parent; the test now walks up the ancestors.
- `scripts/.shared/tests/test_linkmark.py` (13 tests).
- Fixtures and tests adjusted by the link work: `after.tab`, `benchmark.ratings`, `benchmark.screen`, `causes`, `engines.blobs`, `engines.screen`, `issues.screen`, `languages.density`, `notifier`, `problems.screen`, `problemsPanel`, `settings.tab`, `statusBar`, `suite`, `scripts/.shared/hub/tests/test_report_text.py`, `fixtures/report/expected_report.md`.

## Tests run

- Python (D:\Tools\Python\Python314\python.exe, free RAM 6.3 GB, each file by path): `test_linkmark.py` 13 OK; `test_entry_log.py` 10 OK; `test_node_deps.py` 14 OK; `test_failed_report.py` 13 OK; `test_report_text.py` 26 OK.
- The new `tab:` / `here:` guard logic was replayed in Python against the 285 links in the English catalogs: 0 unresolved after the `lang:maybe_used` group id fix (the replay is not the TypeScript test).
- Extension `npx tsc -p .` in `extension/`: no errors.
- Extension node tests (`node --test out/test/unit/<name>.test.js`, one file each), pass counts: uriHandler 7, errorWords.guards 27, finish.checks 25, notifier 43, statusBar 42, statusMenu 6, benchmark.screen 47, after.tab 32, engines.screen 104, issues.screen 39, languages.density 20, problems.screen 86, settings.tab 204, causes 28, problemsPanel 34, suite 33, engines.blobs 63, benchmark.ratings 16. 0 failures. benchmark.screen showed 1 failure once while another session rebuilt `out/`; three reruns passed 47 of 47.
- Python rerun: `test_linkmark.py` 13, `test_adapters_render.py` 20, `test_report_text.py` 26, all OK.
- `scripts/build.py check`: static guards pass for this work; the one failing guard (`write_source_scan`) names `hub/issues/ts_fix_list.py`, which this work did not add.

## Remaining gaps

- `mcp.act.proposed` ("Proposal stored. ... click Approve in the dashboard or in VS Code.") carries no link.
- `health.fix.*` strings say "in the file named" and carry no link to the file.
- Terminal path links stop at a space: a path containing a space stays unlinked (its full text is still printed).
- `SAROPA_LINKS=plain` is implemented in `linkmark.py`; no test file other than `test_linkmark.py` was run against it.
- Crash and todo strings (`daemon.cli.crashed`, `daemonctl.todo.*`) carry no `log:last` link; the final output of the second link agent was empty, so nothing beyond the diff could be confirmed for them.
- Other-locale catalogs and bundles keep the previous English keys and the "exit code" wording in `daemonctl.opt.json` and the scheduler message until the translation pipeline runs; not edited by rule.
