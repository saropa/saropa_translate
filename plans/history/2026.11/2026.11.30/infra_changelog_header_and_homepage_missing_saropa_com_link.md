# BUG: Changelog header and package homepage carry no link to saropa.com

**Status: Closed**

<!-- Status values: Open → Investigating → Fix Ready → Closed -->

Created: 2026-11-30
Area: Tooling
File: `CHANGELOG.md` (header, lines 1-8); `extension/package.json` (line 18)
Locales: all
Severity: Low

---

## Summary

The per-release `[log]` links in `CHANGELOG.md` already point to saropa.com, but two backlinks are missing: the changelog has no "Full Release History" header line, and the extension's `"homepage"` still points to GitHub. The changelog text is mirrored on GitHub, the VS Code Marketplace and Open VSX, which do not allow a canonical pointing elsewhere. Without a header link and a homepage link, those mirror copies give search engines no signal that saropa.com is the original. Background: `D:\src\saropa.com\plans\PLAN_DEVELOPER_CHANGELOGS.md`, section "Being treated as the original source".

---

## Attribution Evidence

```bash
grep -n "saropa.com/developers" CHANGELOG.md extension/CHANGELOG.md
# Expected: per-release links at CHANGELOG.md lines 27, 40, 208, 251; no header line before line 9
grep -n '"homepage"' extension/package.json
# Expected: extension/package.json:18: "homepage": "https://github.com/saropa/saropa_translate/blob/main/extension/README.md",
grep -rn "changelog.js" extension/package.json
# Expected: vscode:prepublish runs extension/tools/changelog.js, which writes extension/CHANGELOG.md
```

---

## Reproducer

Findings on 2026-11-30:

| Check | Result |
|---|---|
| `CHANGELOG.md` header (lines 1-8) | Marketplace and Source lines only; no saropa.com line |
| `extension/package.json` line 18 | `"homepage"` is the GitHub README URL |
| `https://saropa.com/developers/saropa-translate/changelog/` | HTTP 200 |
| Per-release `[log]` links | Already present on 0.2.3, 0.2.2 and 0.2.1, in the form `.../changelog/0.x/#v0-2-3`; not part of this report |

---

## Root Cause

The per-release link convention was adopted (maintenance comment, `CHANGELOG.md` lines 26-28), but the header line and the package metadata were not part of that change.

---

## Suggested Fix

### a. Header line

Add one line to the root `CHANGELOG.md`, below the `**Source**` line (line 7) and above the maintenance comment (line 9). Use the wording the saropa-log-capture changelog header shipped with, in the same style as the other header lines:

```markdown
**Full Release History** — [saropa.com/developers/saropa-translate/changelog](https://saropa.com/developers/saropa-translate/changelog/)
```

Only the root file is edited. `extension/CHANGELOG.md` is generated from the root file by `extension/tools/changelog.js` (run by `vscode:prepublish`) and is git-ignored, so it picks the line up on the next package or publish. Never edit the copy.

### b. Package metadata

In `extension/package.json` line 18, change `"homepage"` to `https://saropa.com/developers/`. Keep `repository` and `bugs` as they are.

### c. Optional: guard check

If the repo wants the header line enforced, add the check next to the existing changelog checks:

- `scripts/.shared/hooks/changelog_guard.py:111` (the per-section `[log]` link check)
- `scripts/.shared/commands/cmd_check.py:12` (item 5 of the `build.py check` list)

Tests for any new check go beside the existing ones in `scripts/.shared/tests/test_publish_flow.py` (see line 244, "The repo's own CHANGELOG.md passes"), importing `_isolation` first.

---

## Changes Made

- `CHANGELOG.md`: added the **Full Release History** header line below the **Source** line (fix a), and an entry under `## [0.2.3] - Unreleased`.
- `extension/package.json`: `"homepage"` is now `https://saropa.com/developers/` (fix b); `repository` and `bugs` unchanged.
- Optional fix c (guard check for the header line) was not applied.
- `extension/CHANGELOG.md` not edited.

---

## Tests Added

<!-- New or updated tests; each must import _isolation first. -->

None added: the change is documentation and package metadata. Existing checks run on 2026-11-30:

- `scripts/.shared/tests/test_publish_flow.py` (imports `_isolation`): 40 tests passed.
- `changelog_guard` `heading_problems` and `log_link_problems` on the root `CHANGELOG.md`: no problems.
- `extension/package.json` parses as JSON.

---

## Commits

- `41fc50b` docs: link the changelog header and extension homepage to saropa.com

---

## Environment

- saropa_translate commit: 41fc50b (fix; base 3f5a539)
- Python version: 3.14.5
- Ollama version / model tag (if relevant): not relevant
- Consumer project and target path (if relevant): none

---

## Finish Report (2026-11-30)

**Defect.** The mirrored copies of the changelog and the extension package metadata carried no backlink to saropa.com.

**Change.** The root `CHANGELOG.md` header gained a "Full Release History" line, and `extension/package.json` `homepage` now points to `https://saropa.com/developers/`. `repository` and `bugs` are unchanged. The generated `extension/CHANGELOG.md` was not edited.

**Verification.**
- `test_publish_flow`: 40 of 40 passed.
- `test_package_check`: 32 of 33 passed. The failing assertion is a drive-path scan reporting `scripts/.shared/hub/settings/fields.py` and `dashboard/js/screens/tabs/settings.js`, neither part of this change.
- Both saropa.com URLs returned HTTP 200.
- No test asserts the header line or `homepage`.
- Not verified: how the packaged extension and the mirror sites render the links.

**Not done.** The optional guard that would require the header line (suggested fix c).
