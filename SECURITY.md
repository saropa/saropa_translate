# Security Policy

Adapted from the saropa_lints `SECURITY.md`.

## Supported Versions

Nothing is released yet. Only the current `main` branch is supported.

## Scope

saropa_translate is local developer tooling. It:

- Runs translation engines on the developer's machine (Ollama/Qwen, NLLB) and can
  call Google Translate as a fallback, which sends source strings over the network.
- Keeps a machine-local MT cache (`scripts/.shared/i18n/.cache/`, git-ignored).
- Writes locale files only into a configured target project, and refuses
  protected projects (saropa_lints) as targets.

It does not collect telemetry. Secrets (`.env`, keys, credentials) are git-ignored and
must never be committed.

## Reporting a Vulnerability

**For security issues:** Email [security@saropa.com](mailto:security@saropa.com)

Please include a description, steps to reproduce, and the potential impact.
We appreciate responsible disclosure.
