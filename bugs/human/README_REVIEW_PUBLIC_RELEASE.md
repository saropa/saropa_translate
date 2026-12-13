# Owner review: the README for outside users

Plan: `plans/workstreams/ws19_public_release.md` task 2 ("Owner reviews"). Record: `docs/RELEASE.md`.
The root `README.md` was rewritten for people outside the project (PR #16, 2026-12-13). The repository
is already public, so outside readers see it now. Needs the owner only: no PC, no model run.

Where to record: tick each box, and write a correction under it (or just edit `README.md`). When every
box is ticked, move this file to `plans/history/` with the date.

## What to read

- [ ] **Opening lines and "What it does"**: the tool is described as you want outsiders to see it.
- [ ] **Status**: "not yet listed on the VS Code Marketplace or Open VSX" is still true, and the
      level of readiness reads right.
- [ ] **Requirements table**: Windows 10 or 11 only; VS Code 1.101+; Python 3.11+; an NVIDIA card with
      8 GB or more for translation runs; 16 GB memory and 20 GB free disk (the Setup gap thresholds in
      `hub/pc_profile/gaps.py`); Ollama or the hub-run llama.cpp server. Change anything you would
      state differently to the public (for example whether to promise anything about AMD or no GPU).
- [ ] **Install**: building the `.vsix` from source is the right advice until the store listing exists.
- [ ] **Safety gates**: each line is a promise you are happy to make in public.
- [ ] **Folders and settings**: the table names every setting a user should know; nothing private.
- [ ] **Models and their licenses**: the warning that NLLB-200 is non-commercial and that users must
      check a model's license is worded as you want. Only Qwen4's license is verified so far.
- [ ] **Reports, bugs and plans**: you are content to say that bug reports and plans are kept in the
      repository in public ("transparency is good", ruling R23).
- [ ] **License**: MIT (approved 2026-12-13) and the third-party table.

## Expected result

Every box ticked; corrections either made in `README.md` or written here for the next cloud session.
