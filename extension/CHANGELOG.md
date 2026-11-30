# Saropa Translate extension changes

## Unreleased

- Added a store rating request: a notification after the 2nd successful run, with Rate on Marketplace,
  Rate on Open VSX, Not now and Don’t ask again. Not now, or closing it, brings it back 10 successful
  runs later; the other three end it for good. Failed and stopped runs, automatic checks and the backup preview a screen reads by itself do
  not count.

## 0.1.0

First private build: audit reports, read only.

- Dashboard and findings pages built from the newest audit of a saropa_translate checkout.
- The checkout is chosen with a folder picker; an unset or wrong folder is reported.
- No translation commands: no job control, setup fix, notifications or live dashboard.
