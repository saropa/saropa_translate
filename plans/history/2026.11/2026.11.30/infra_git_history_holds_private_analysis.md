# BUG: Git history holds an ignored analysis document with other-project details

**Status: Closed** (2026-11-30)

Resolved by publishing a cleaned history: the public `saropa/saropa_translate` has one branch
(`main`) and no tags before the release, and `git log origin/main -- docs/analysis/l10n_errors_cross_project_2026.11.30.md`
returns nothing. The old history stays only in the private archive repository. The local branches
that still held `e8b8de8` were removed after their commits were cherry-picked onto the new `main`.


Created: 2026-11-30
Area: Tooling
File: `docs/analysis/l10n_errors_cross_project_2026.11.30.md` (git history, `e8b8de8`)
Locales: all
Severity: High

---

## Summary

An earlier version of the now git-ignored `docs/analysis/l10n_errors_cross_project_2026.11.30.md` remains in history at `e8b8de8`. It holds details of other projects and must be removed before any public release that includes history.

---

## Attribution Evidence

```
$ git log --all --oneline -- docs/analysis/l10n_errors_cross_project_2026.11.30.md
84c3512 chore: keep the cross-project error analysis out of the repository
e8b8de8 docs: add cross-project translation error analysis

$ git branch -a --contains e8b8de8
* main
  remotes/origin/main
```

---

## Reproducer

`git show e8b8de8 --stat` lists the file. Its content is not repeated here.

---

## Root Cause

The document entered history before it was ignored. `84c3512` took it out of the tree, not out of history. `e8b8de8` is also on `origin/main`.

---

## Suggested Fix

Rewrite `main` to drop the file from all history, then force-push. This needs the owner's go-ahead and has not been run.

---

## Changes Made

`main` was rebuilt without the file and pushed to a new public repository; the old repository was
made private and renamed. No force-push to the public repository.

---

## Tests Added

None.

---

## Commits

None.

---

## Environment

- saropa_translate commit: `cdd15f7`
- Python version: not used
- Ollama version / model tag (if relevant): not used
- Consumer project and target path (if relevant): not applicable
