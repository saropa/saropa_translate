# BUG: OLLAMA_HOST is used as a URL without a scheme

**Status: Open**

<!-- Status values: Open → Investigating → Fix Ready → Closed -->

Created: 2026-11-29
Area: Engine (qwen / nllb / google)
File: `scripts/modules/l10n/qwen_engine.py` in `saropa_drift_advisor`
Locales: all
Severity: Medium

---

## Summary

Fixture report (QA intake tests). The host value is used as is.

Source: `reports/config_audit_2026-11-29.md` section 4 (saropa_drift_advisor), finding #15.

---

## Attribution Evidence

Numbers below are file content, not audit identifiers: #77, line 401.
