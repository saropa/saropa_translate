"""PC setup profile (contract C14, workstream WS18): read-only machine check.

Why a package: the profile has several independent parts (platform probes,
model store reader, gap rules, file location) and the web and VS Code
configuration screens read its JSON. Every module here only reads: no
command changes a setting, nothing talks to Ollama, no model is loaded.
"""
