# Issue Report Guide

How to file, investigate, and close bugs and feature requests in `saropa_translate`.
Adapted from the saropa_lints `bugs/ISSUE_REPORT_GUIDE.md` (commit `77846a46e`); the
lint-rule sections (AST context, fixtures, tiers) were replaced with translation ones.

---

## Scope

In scope: the translation engines (Qwen via Ollama, NLLB, Google fallback), the MT
cache and provenance, validators (`verify_locales`, `bad_translations`,
`check_locale_garbage`, `semantic_check`), curated dictionaries and repair data, path
and run gates (`target_paths.py`), and repo tooling under `scripts/`.

Also in scope: translation and language bugs in consumer projects (see below).

Out of scope: a wrong string in a consumer project's English source, or a bug in a
consumer's own code. Those belong in that project's `bugs/`; the standing permission
below does not cover writing them.

### Translation and language bugs in other projects

Master and stub:

- The full report goes in this repo's `bugs/qa_queue/`.
- A short stub goes in the project's `bugs/`, carrying the hub ID and the path of the
  full report.
- Status lives only here. The stub carries no status.

The owner grants standing permission to write those bug files, and nothing else, into
other projects.

Reports in `bugs/qa_queue/` are input to the tool's QA engine and are resolved by the tool, not by Claude. New project translation reports go there.
Reports of defects in the hub's own code stay at the root of `bugs/`.

The tool keeps each report's QA status (open, closed, reopened) in `bugs/qa_queue/qa_status.json`,
written only by `translate.py findings qa-close`. A report closes only when every audit identifier
it covers has a check, every linked check ran in the project's newest `audit --doctor`, and none
fired. It reopens when a linked check fires again. Report files are never edited, moved or
deleted for this: their `Status` line records what was filed. Lifecycle details:
`plans/history/2026.12/2026.12.13/ws07_cli_audit.md`, "Requirement: QA queue intake".

### Confirm attribution before filing

For a bug in this repo's code, paste the grep that proves the code lives here into the
report's Attribution Evidence field (command in the
[bug report template](#bug-report-template)). Zero matches means the code is not in
this repo; file it where it lives.

---

## File Naming

| Type | Pattern | Example |
|------|---------|---------|
| Bad translation class | `mt_<locale or all>_<description>.md` | `mt_ur_sindhi_letters_in_values.md` |
| Engine / process | `engine_<name>_<description>.md` | `engine_qwen_orphan_model_hosts.md` |
| Validator false positive | `<validator>_false_positive_<description>.md` | `bad_translations_false_positive_cjk_doubling.md` |
| Infrastructure | `infra_<description>.md` | `infra_cache_save_memory_error.md` |
| Feature request | `proposal_<description>.md` | `proposal_shared_translation_memory.md` |

Lowercase with underscores. Check existing files (and `plans/history/`) first.

---

## Templates

Copy the block for the report type into `bugs/<name>.md`, or `bugs/qa_queue/<name>.md` for a
project translation report (see [File Naming](#file-naming)).

### Bug report template

````markdown
# BUG: Short, Specific Title

**Status: Open**

<!-- Status values: Open → Investigating → Fix Ready → Closed -->

Created: YYYY-MM-DD
Area: Engine (qwen / nllb / google) / Cache / Validator / Dictionary / Gate / Tooling
File: `scripts/.shared/i18n/<module>.py` (line ~NNN)
Locales: `xx`, `yy` (or all)
Severity: Critical / High / Medium / Low

---

## Summary

One or two sentences: what happens, what should happen instead.

---

## Attribution Evidence

```bash
grep -rn "<function_or_flag>" scripts/
# Expected: scripts/.shared/i18n/<module>.py:NN: ...
```

---

## Reproducer

Smallest input that shows the defect: an English source, the produced value, the
locale, the engine, and the command. Use cached values or a JSON fixture; no model
run without the owner's "run it".

| English | Locale | Engine | Produced | Expected |
|---|---|---|---|---|
| | | | | |

---

## Root Cause

<!-- The mechanism: which condition evaluates wrong and why. Reference lines. -->

---

## Suggested Fix

---

## Changes Made

---

## Tests Added

<!-- New or updated tests; each must import _isolation first. -->

---

## Commits

- `abcdef0` fix: description

---

## Environment

- saropa_translate commit:
- Python version:
- Ollama version / model tag (if relevant):
- Consumer project and target path (if relevant):
````

### Feature request template

````markdown
# PROPOSAL: Short, Specific Title

**Status: Open**

<!-- Status values: Open → Accepted → In Progress → Closed (or Declined) -->

Created: YYYY-MM-DD
Type: Engine / Validator / Cache / Tooling / Integration

## Summary

## Motivation

## Behavior

## Alternatives Considered

## Decision

## Commits
````

---

## Hard rules during investigation

- **No translation, model run, pull or download without the owner's explicit "run
  it" for that run.** Gated in code by `SAROPA_TRANSLATE_OWNER_GO=run-it`.
  Reproduce with cached values, mocks, or a small JSON fixture instead.
- **Never run translation tests without cache isolation.** Every test imports
  `tests/_isolation.py` first; `scripts/build.py test` adds the same env as a second layer.
- **Other projects are edited only after the owner approves that project's
  migration**, except the bug stubs described under Scope. saropa_lints is read-only:
  `target_paths.is_protected` refuses it as a target.

---

## Lifecycle

Bugs: `Open → Investigating → Fix Ready → Closed`.
Proposals: `Open → Accepted → In Progress → Closed`, or `Declined`.

When closed, `git mv` the file to the shared history root, dated by the close date:

```
bugs/<name>.md → plans/history/YYYY.MM/YYYY.MM.DD/<name>.md
```

Lowercase name, no date prefix, no `_done` suffix. Never `plans/done/`.

---

## Fix Requirements

- Root cause fixed, with a comment saying what was wrong and why the fix holds.
- A unit test that reproduces the defect, using the isolation import.
- `CHANGELOG.md` entry appended to the single open section (`## [X.Y.Z] - Unreleased`).
- Report updated with root cause, changes and commit hashes; status `Closed`.

---

## Severity Guide

| Severity | Meaning | Examples |
|----------|---------|---------|
| Critical | Data loss or a write outside the target | Cache overwritten by a test, write into a protected project |
| High | Wrong translations ship or a gate passes them | Placeholder dropped, prompt leak not flagged |
| Medium | A validator misses or mis-flags a class | False positive on legitimate doubling |
| Low | Cosmetic | Report wording, progress display |

---

## Policy Note

This file is process documentation only. Every concrete bug or request lives in its
own file under `bugs/`.
