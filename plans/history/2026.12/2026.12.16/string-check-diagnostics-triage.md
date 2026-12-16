# String-check diagnostics triage (fr, ar)

The Problems panel showed 275 diagnostics from the string checks on the hub's own French and Arabic strings, mainly `brand_name_changed` and `placeholder_changed`. They covered 91 unique (language, string) pairs; the cause is English source text edited after the translations were written.

## Finish Report (2026-12-16)

- Survey: 24 of 91 pairs were mechanically repairable (6 brand, 18 placeholder); 67 of 91 need retranslation; 0 false positives.
- Applied with the built-in rule repair (`repair --apply --select`, no model run): 27 French and 18 Arabic repairs written, 0 refused. Backups sit under the hub data folder as `repair-20261216T195605Z-f38a117b` (fr) and `repair-20261216T195629Z-6d22a50d` (ar); `restore --run` undoes either.
- The repaired translation files are hub output and are left uncommitted for the owner to commit from Finish.
- Open: the 67 retranslation pairs wait for an owner-approved translation run.
- No code, tests or user-facing behavior changed.
