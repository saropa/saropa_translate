# VS Code button standard

Every button in the extension screens and the standalone dashboard now uses one of three looks defined once in a shared stylesheet: blue primary, gray secondary, or text-only link. List-like and toggle-like controls use VS Code's native list and option tokens instead of a button fill, and a guard test fails on any deviation.

## What changed

- New `dashboard/css/buttons.css`: the only definition of `.btn` (blue), `.btn-secondary` (gray) and `.btn-link` (text only). Loaded by `dashboard/screens.html` and `dashboard/index.html`, so the link kind no longer renders as a blue button on the standalone page.
- `dashboard/css/screens.css`: removed the old gray default `.btn`, `.btn-primary`, `.btn-link`, `.icon-btn`, `.kit-chip`, `.kit-group-toggle`, `.kit-filter-remove` rules. Added `.pick` (toggle choice: chip, Translate segment, progress legend key), `.list-btn` (issue row, group toggle, filter remove x) and `.btn.is-icon` (icon-only action).
- `dashboard/css/tokens.css`: new `--list-active-*` and `--toggle-on-*` tokens (VS Code list and inputOption variables).
- `dashboard/css/dashboard.css`, `components.css`, `vscode.css`: dropped the second copy of button colors, hover rings and danger/theme-toggle looks; the standalone page keeps spacing only and maps the accent variables to its palette outside VS Code.
- `dashboard/css/progress.css`, `tabs/issues.css`, `tabs/translate.css`, `tabs/settings.css`: layout-only rules on top of `.pick`, `.list-btn`, `.btn`.
- `dashboard/js/screens/kit.js`: kinds `primary` (blue plus per-tab marker), `action` (blue, no marker), `secondary` (gray, default), `link` (text only). Allow Changes and Stop Allowing Changes are blue; Open log and empty-state actions are gray. Icon buttons are `.btn.is-icon`. Chips, group toggles and filter remove buttons use `.pick` / `.list-btn`.
- `dashboard/js/ui.js`, `pages.js`, `app.js`, `progress.js` and the tab scripts for benchmark, engines, issues, overview, problems, reports, review and translate: moved to the new kinds and classes. The two remaining `"danger"` arguments in `pages.js` were removed (that kind has no look).
- `docs/UI_STYLE_GUIDE.md` section 5.2 rewritten for the three looks, `.pick`, `.list-btn`.
- `CHANGELOG.md` 0.3.1 Unreleased, Updated group: one single-line bullet.
- `extension/test/unit/style.guards.test.ts`: guards for a fourth look, a second rule for one look, raw colors, a button on the wrong base class, non-gray Cancel-type buttons, link kinds that are not inline toggles, and two blue primaries in one button row. `overview.screen.test.ts` asserts `is-icon` instead of `icon-btn`.

## Tests

- `npx tsc -p .` in `extension`: clean.
- `node --test` on style.guards, screens.kit, overview, issues, engines, benchmark, problems, review, translate, reports, pages, markers, project.settings and settings.tab: 559 tests, 559 pass, 0 fail.

## Unverified

- No visual check in a running VS Code window across light, dark and high-contrast themes; contrast and hover states are asserted by tests and token review only.
- The standalone dashboard page (`index.html`) was not opened in a browser after the shared stylesheet change.
