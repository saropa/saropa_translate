---
name: saropa-translate-setup
description: Check this PC's Saropa Translate setup (Ollama, models, storage, keys) and explain what is missing. Use when the user asks why translation runs do not start, or whether the PC is ready.
---

# Check the Saropa Translate setup

## Steps

1. `setup_check`: the setup items from the stored PC profile, each with its state and fix. With
   no stored profile, tell the user to run `translate.py pc_profile --write` once.
2. `get_view` with `name: "pc"` for the hardware and `name: "models"` for the chosen model.
3. `jobs_status`: whether the daemon runs and why a job waits (busy GPU, outside the window,
   daily cap reached).
4. For each item that is not ready, `preview_setup_fix` shows the change. Applying a fix is the
   user's click on the Setup screen (it can install or download): say where, do not try to apply it.

## Report

Lead with "ready" or "not ready", then each blocking item with its one-line fix. Never ask the user
for an API key in the chat and never print one; keys are set on the Keys screen.
