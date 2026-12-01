# Extension README: setup screenshot

The extension README had no screenshot of the Setup screen, which is the first screen new users reach. A screenshot of the unfinished Setup screen now appears under "Getting started" in the README.

## Finish Report (2026-12-01)

- Objective: the extension README lacked a screenshot of the unfinished Setup screen.
- Change (commit 6ecfd70):
  - `bugs/image.png` moved and renamed to `docs/images/screen-setup-download.png`, matching the existing `screen-*` naming.
  - `extension/README.md` embeds the image under "Getting started" after step 3, via a `raw.githubusercontent.com` URL, with alt text and a one-line caption.
  - `CHANGELOG.md` gained an entry under `### Updated` in `[0.2.5] - Unreleased`.
- Follow-up: a copy is placed at `d:\src\saropa.com\assets\images\screenshots\screen_setup_download.png` (snake_case to match that folder's 137 files). It is uncommitted and unreferenced.
- Scope: docs only. Code review, tests and l10n are not applicable.
- Known issue observed in the screenshot: the progress bar downloads `qwen3.5:9b` (6.6 GB), while the Model card recommends "Qwen 3, 8B" (5.2 GB). Not investigated; no bug filed.
- Unverified:
  - Rendering of the image on GitHub.
  - Marketplace and Open VSX listings, which update only at the next release.
