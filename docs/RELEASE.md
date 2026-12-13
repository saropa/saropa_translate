# Public release

Workstream WS19 (`plans/workstreams/ws19_public_release.md`). This file records the repository
preparation for a public release (tasks 1-3) and what is left. Nothing here changes who can see
the repository, the saropa_suite package or saropa.com; those steps (tasks 5-7) are the owner's.

## 1. License and third-party notice review (task 1, 2026-12-13)

### This repository's license

`LICENSE` is the MIT license, "Copyright (c) 2024 Saropa", copied verbatim from saropa_lints
(`docs/PROVENANCE.md`). `extension/package.json` declares `"license": "MIT"`, and
`build.py package` copies the root `LICENSE` beside the manifest, so the install file carries it.
GitHub reads the license as MIT (source: the repository API, `license.spdx_id`, 2026-12-13).

The owner approved the text as is on 2026-12-13 (WS19 task 1 acceptance). Points checked:

| Point | Finding |
|---|---|
| License kind | MIT, the same as saropa_lints and the other Saropa extensions it was copied from |
| Copyright year | 2024, the first year of the saropa_lints code this repository started from. Many files are from 2026; MIT does not require a year range, so the line stays valid as written |
| Copyright holder | "Saropa", matching the extension's publisher id (`saropa`) |
| Files copied or adapted from other Saropa projects | All first-party Saropa code (saropa_lints, Saropa Contacts, saropa.com; patterns read from Saropa Workspace and Saropa Drift Advisor). `docs/PROVENANCE.md` lists each with source commit and hash. No outside copyright |

### Third-party material in the repository and the install file

| Material | Where | License | Notice | State |
|---|---|---|---|---|
| CLDR plural categories (cardinal and ordinal) | `scripts/.shared/hub/validate/cldr_plurals.py` | Unicode License v3 | Full notice in the file | Complete |
| CLDR and ICU ordinal spellings (RBNF rules) | `scripts/.shared/hub/validate/ordinal_forms.py` | Unicode License v3 | Was missing; the file now points to the full notice in `cldr_plurals.py`, which it imports and which always ships beside it | Fixed in this review |
| `@vscode/codicons` 0.0.46-24 | npm dependency; `dist/codicon.css`, `dist/codicon.ttf` in the install file | CC BY 4.0 (Microsoft) | Its `LICENSE` ships beside the files (`extension/.vscodeignore`, `cmd_package.ALLOWED`) | Complete |
| `flag-icons` 7.6.0 | `dashboard/flags/` (49 SVG files) | MIT | `dashboard/flags/LICENSE` ships with them (`cmd_package.TOOL_NOTICES`) | Complete |
| `deep-translator` (optional) | `scripts/.shared/i18n/requirements.txt` | MIT | Not shipped: installed by a person with pip for the old pipeline's fallback only | No notice needed |
| Build and test tools (TypeScript, ESLint, vsce, test-electron) | `extension/package.json` dev dependencies | MIT / Apache 2.0 | Not shipped in the install file | No notice needed |

The README files (root and `extension/README.md`) now name all three shipped notices.

### Translation models

No model file is in the repository or the install file. Models are downloaded on the person's
click from Ollama, Hugging Face or the publisher, under the publisher's license. The hub keeps a
license record per model family in `scripts/.shared/hub/models/model_registry.json`, shows it on
Setup > Engines, and reads the downloaded license files on **Read Model Licenses** (owner ruling
D12: licenses are handled by the app, not by per-model owner decisions).

| Model family | Recorded license | Verification |
|---|---|---|
| Qwen4 | Apache 2.0 | verified: full text read 2026-12-04 |
| Qwen3.5, Qwen3, Qwen2.5, Index-Translate-9B, QingQiu-MT-9B | Apache 2.0 | unverified: from the plan's table, license file not read |
| NLLB-200 | CC BY-NC 4.0, no commercial use | unverified: from the Meta model card |
| Hy-MT2-7B, Gemma 4 | conflicting sources | recorded as conflicting; the app shows it so |
| TranslateGemma | Gemma terms | unverified |
| Qwen3.6, Qwen3.8 | unknown | license not read |

The root README tells outside users that licenses differ, that NLLB-200 forbids commercial use,
and to check a model's license before shipping its translations. Only Qwen4 is verified; reading
the other license files is a model-registry task, not a release blocker, because no model ships.

## 2. README for outside users (task 2)

The root `README.md` was rewritten for people outside the project: what the tool does, status,
requirements, install from source, safety gates, folder settings, model licenses, how reports,
bugs and plans are kept, a contributor section and the license with its third-party table.
The owner reviews it.

## 3. Machine folders are settings (task 3)

Drive-letter folders of the development PC were in code and in command examples. They are now
in one file, `scripts/.shared/machine_defaults.py`, each as the default of a setting:

| Setting | Default | Used by |
|---|---|---|
| `SAROPA_TRANSLATE_SCRATCH_DIR` | the development PC's scratch folder when it exists on Windows, else the system temp folder | `--out` defaults of `bad_translations.py` and `semantic_check.py` |
| `SAROPA_TRANSLATE_PYTHON_ROOTS` | extra folders first, then the usual Windows install folders | the Python list of project scripts (`hub/after_run/python.py`) |
| `%SystemRoot%` | the usual Windows folder when unset | nvidia-smi (`bench/gpu.py`, `hub/pc_profile/gaps.py`) and taskkill (`hub/after_run/runner.py`) |

The development PC keeps working with no setting added. Usage lines of the benchmark commands
now read `py -3 scripts/translate.py ... --in <scratch>/...` instead of one PC's interpreter
and checkout paths. Ollama's location was already found by Setup (no fixed path in code).

Enforced by:

- `build.py package`: a drive path in any shipped file refuses the package, except the generic
  examples in `cmd_package.TOOL_PATH_EXAMPLES` and the one file `TOOL_PATH_DEFAULTS_FILE`. The
  development PC's own folders were removed from the accepted examples.
- `scripts/.shared/tests/test_no_drive_paths.py` (tooling suite): the same rule over every tracked
  product-code file, and none of the development PC's folders outside the defaults file.

Docs, plans and test fixtures keep drive paths as examples, as the WS19 plan allows. Every
Windows-only part is marked LOCAL-VERIFY in the pull request.

## Left for later

| Task | State |
|---|---|
| 4. Scan the full history for personal data and secrets | Not started (cloud task, not in this round) |
| 5. Add the hub to the saropa_suite package | Owner-gated |
| 6. Publish a page on saropa.com | Owner-gated |
| 7. Change repository visibility | Owner's action. The GitHub API reported the repository as public on 2026-12-13 |
