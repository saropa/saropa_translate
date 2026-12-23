# Models tab: "Test for broken output" section is a wall of text

Status: open
Logged: 2026-12-23
Seen in: sample-data render at 360 px, after `be3a9278` and `39620dc0`

## Problem

Opened, the section is one long wall of text, with two different ways to compare models.

## What it shows, top to bottom

1. Texts, Language, "Tick Compare in a model's row in the list above", Compare Models, Count Requests
2. A second comparison: Other model, Sample texts, Compare with Hy-MT3-7B
3. Results: no difference found, Rate meaning with judging sheets, Numbers, Add Results to Models, Earlier fixed limits
4. Full-size test: Rate Models in Every Language, a second Count Requests
5. Rate meaning yourself: Make Judging Sheets, Write Report, Score Results Again

## Files

- `dashboard/js/screens/tabs/benchmark.js`
- `dashboard/js/screens/benchParts.js`
- `dashboard/strings/benchmark.en.json`

Screenshot (temporary folder): `D:\tmp\models_harness\open_360.png`
