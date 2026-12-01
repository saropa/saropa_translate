# Changelog fragments

Workstream branches do not edit `CHANGELOG.md`. Each workstream writes its entries as bullets in its
own fragment, `changelog.d/<ws-id>.md` (for example `changelog.d/ws01.md`), created by that
workstream. One file per workstream means no two pull requests touch the same file.

The owner's local session folds the fragments into the single open section (`## [X.Y.Z] - Unreleased`) of
`CHANGELOG.md` after merging and empties them.

## Format

- Plain `- ` bullets, one per change, no headings.
- The `CHANGELOG.md` style: past tense, what changed and why.
- American English, no personal data, no keys.

The changelog guard (`scripts/.shared/hooks/changelog_guard.py`, run by `.githooks/pre-commit` and
`scripts/build.py check`) reads `CHANGELOG.md` only, so fragments here are never counted as Unreleased
sections.

Source: `docs/CONTRIBUTOR_RULES.md`, section 7 (shared files).
