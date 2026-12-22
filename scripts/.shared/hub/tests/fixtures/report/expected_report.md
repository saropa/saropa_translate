# Translation report

Audit generated 2026-12-01T10:00:00Z (UTC); hub 0.0.0-dev; validators 1.

Clean means present and flagged by no check. A share is rounded down, so 100% appears only when every key is present and clean. Machine output is never called correct.

## Overview

| Project | Languages | Total | Present | Missing | Clean | Clean share | Hard findings | Soft findings | Same as English (allowed) | Configuration findings |
|---|---|---|---|---|---|---|---|---|---|---|
| app_one | 3 | 7281 | 7280 | 1 | 7278 | 99.9% | 1 | 2 | 3 | 0 |
| web_two | 1 | 3 | 2 | 1 | 1 | 33.3% | 1 | 0 | 1 | 1 |
| All projects | 3 | 7284 | 7282 | 2 | 7279 | 99.9% | 2 | 2 | 4 |  |

## Project: app_one

| Language | Total | Present | Missing | Clean | Clean share | Hard findings | Soft findings | Same as English (allowed) |
|---|---|---|---|---|---|---|---|---|
| de | 2427 | 2426 | 1 | 2426 | 99.9% | 0 | 0 | 3 |
| fr | 2427 | 2427 | 0 | 2425 | 99.9% | 1 | 2 | 0 |
| ja | 2427 | 2427 | 0 | 2427 | 100.0% | 0 | 0 | 0 |

### Findings by check

| Check | Severity | Count |
|---|---|---|
| parity.count | hard | 1 |
| length.ratio | soft | 2 |

### Configuration check findings

No configuration check findings.

### Quality levels

| Language | Missing | Failed | Outdated | Translated | Blind approved | Native approved | Blocked |
|---|---|---|---|---|---|---|---|
| de | 0 | 0 | 0 | 1 | 0 | 0 | 0 |
| fr | 1 | 1 | 1 | 1 | 1 | 1 | 1 |

## Project: web_two

| Language | Total | Present | Missing | Clean | Clean share | Hard findings | Soft findings | Same as English (allowed) |
|---|---|---|---|---|---|---|---|---|
| de | 3 | 2 | 1 | 1 | 33.3% | 1 | 0 | 1 |

### Findings by check

| Check | Severity | Count |
|---|---|---|
| residue.qmark | hard | 1 |

### Configuration check findings

| Rule | Severity | Evidence | Detail |
|---|---|---|---|
| audit.locale_file_missing | high | web/i18n/fr.json | resource web: configured locale fr has no file |

### Quality levels

| Language | Missing | Failed | Outdated | Translated | Blind approved | Native approved | Blocked |
|---|---|---|---|---|---|---|---|
| de | 0 | 1 | 0 | 0 | 0 | 0 | 0 |

## Findings

| Project | Resource | Key | Language | Check | Severity | English | Value | Detail |
|---|---|---|---|---|---|---|---|---|
| app_one | lib/l10n/app_fr.arb | greeting | fr | length.ratio | soft | Hello {name} | Bonjour | length ratio 0.58 below 0.6 |
| app_one | lib/l10n/app_fr.arb | greeting | fr | parity.count | hard | Hello {name} | Bonjour | '{name}' (brace): English 1, value 0 |
| app_one | lib/l10n/app_fr.arb | save | fr | length.ratio | soft | Save | Enregistrer les modifications | length ratio 5.80 above 3.0 |
| web_two | web/i18n/de.json | nav.home | de | residue.qmark | hard | Home \| Start | Start ⁇ </script><b>x</b>\nzwei | '⁇': English 0, value 1 |

4 finding(s).

## Also on the [Problems screen](vscode://saropa.saropa-translate/openScreen/problems)

Problems the checks found that are not in the list above. The [Problems screen](vscode://saropa.saropa-translate/openScreen/problems) in Saropa Translate counts them too.

### Warnings from the older checks

Not listed for app_one: the check this report was made from did not record them. See the [Problems screen](vscode://saropa.saropa-translate/openScreen/problems) in Saropa Translate.

Not listed for web_two: the check this report was made from did not record them. See the [Problems screen](vscode://saropa.saropa-translate/openScreen/problems) in Saropa Translate.

### Texts not translated yet

Not listed for app_one: the check this report was made from did not record them. See the [Problems screen](vscode://saropa.saropa-translate/openScreen/problems) in Saropa Translate.

Not listed for web_two: the check this report was made from did not record them. See the [Problems screen](vscode://saropa.saropa-translate/openScreen/problems) in Saropa Translate.

### Texts the code does not use

| Project | Resource | Key |
|---|---|---|
| web_two | web/i18n/en.json | nav.legacy |
| web_two | web/i18n/en.json | nav.old |

2 row(s).

Not listed for app_one: the check this report was made from did not record them. See the [Problems screen](vscode://saropa.saropa-translate/openScreen/problems) in Saropa Translate.

### Texts the code uses that the English file lacks

| Project | Resource | Key | Detail |
|---|---|---|---|
| web_two |  | nav.about | web/index.html:12 |

1 row(s).

Not listed for app_one: the check this report was made from did not record them. See the [Problems screen](vscode://saropa.saropa-translate/openScreen/problems) in Saropa Translate.
