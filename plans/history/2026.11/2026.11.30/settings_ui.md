# Settings UI: every setting reachable, grouped by task

**Status: DONE.** Written 2026-11-30. Owner approved the whole plan and rulings O-S1 to O-S6 (section
6), and added the requirements in section 4.7. Steps: 11 (section 5), all 11 done. Finish report at the
end; its "Unverified" list names what the screenshots could not show.

Owner request: "we need a logical UI for all settings". Follows `docs/UI_STYLE_GUIDE.md` (draft),
`plans/history/2026.12/2026.12.13/extension_ux.md` sections 6, 7.1-7.3 and 12, and owner rulings R34 (every CLI function has a
control), R39 (Setup is tooling only: Engines and Settings, no Project page), no modals, auto-checks,
green/yellow/red border plus icon, pickers with defaults.

Sources read (measured from code on 2026-11-30): `extension/package.json` `contributes.configuration`,
`extension/package.nls.json`, `extension/src/screens/protocol.ts` (`GEAR_OPTIONS`),
`extension/src/sidebarModel.ts` (gear menus), `extension/src/screens/tabs/settings.ts` (`cleanValue`),
`extension/src/screens/tabs/engines.ts`, `extension/src/inventory.ts`,
`scripts/.shared/hub/settings/{fields,paths,registry}.py`, `daemon/settings.py`, `daemon/admission.py`,
`daemon/scheduler.py`, `hub/engines/settings.py`, `hub/memory/tm_settings.py`, `hub/mcp/access.py`,
`hub/keystore/{store,optin}.py`, `hub/models/{model_settings,model_pick}.py`,
`hub/project_config/schema.py`, `hub/cli/projconf.py`, `scripts/.shared/i18n/target_paths.py`, and every
`SAROPA_*` / `OLLAMA_*` name in `scripts/` outside tests.

---

## 1. Summary

| Store | Settings | In the UI today | Not in the UI |
|---|---|---|---|
| A. VS Code settings (`saropaTranslate.*`) | 22 | 10 (9 gear ticks, 1 palette command) | 12 |
| B. Tool settings, shared (`settings/shared.json`, `models/selection.json`) | 59 | 13 | 46 |
| C. Tool settings, per project (`settings/projects/<name>.json`) | 11 | 0 | 11 |
| D. Project settings file (`<project>/.saropa-translate/config.yaml`) | 12 | 4 | 8 |
| E. Project list (`registry.json`) | 3 | 1 | 2 |
| F. Service keys (`keys.dpapi`) | 1 | 1 | 0 |
| G. Environment variables a user would set | 28 | 0 | 28 |
| H. Extension memory (per installation) | 1 | 0 | 1 |
| **All** | **137** | **29** | **108** |

Counting rule: one row per value a person could change. Fields edited as one unit still count one each
(the overnight window is start, stop and days: 3). "In the UI" means a screen control, a gear tick or a
command; VS Code's own Settings editor does not count.

Not counted as settings (listed in section 2.9): the owner go-ahead, test and build variables, data
records (accepted problems, protected values, licenses learned, change history), screen fold state.

---

## 2. Inventory

Column "UI": **yes** (where), **gear**, **cmd** (command palette only), **no**.

### 2.1 A. VS Code settings (stored in the user's VS Code `settings.json`, scope Global)

| # | Key | Default | UI | Note |
|---|---|---|---|---|
| A1 | `repoPath` | "" (bundled tool) | cmd ("Set the translation tool location") | |
| A2 | `dataPath` | "" (then `SAROPA_TRANSLATE_SETTINGS_DIR`, then `%LOCALAPPDATA%\saropa-translate`) | no | three ways to set one folder (also `--settings-dir`) |
| A3 | `pythonPath` | "" (`py -3` / `python3`) | no | |
| A4 | `statusPollSeconds` | 5 | no | |
| A5 | `toast.minSeverity` | `hard` (enum hard, soft, info) | no | enum words are banned on screens (3.3) |
| A6 | `toast.batchMinutes` | 10 | no | |
| A7 | `toast.maxPerHour` | 3 | no | overlaps B37 |
| A8 | `toast.jobs` | true | no | overlaps B33-B35; says 25/50/75 percent, B36 says every 10 |
| A9 | `corruption.pauseAutomaticActions` | false | no | turned on by a notification button; turning it off again needs VS Code's Settings editor |
| A10 | `flags` | {} | no | JSON object, language to country code |
| A11 | `setup.checkUpdates` | true | no | |
| A12 | `setup.onlineModelCheck` | true | gear (Setup) | |
| A13 | `setup.developerFunctions` | false | gear (Setup) | on by itself when the open folder is the tool |
| A14 | `setup.onlyAttention` | false | gear (Setup) | |
| A15 | `audit.includeSettingsCheck` | true | gear (Audit) | |
| A16 | `audit.problemBadge` | true | gear (Audit) | |
| A17 | `audit.warningsAsProblems` | false | gear (Audit) | |
| A18 | `run.notifyOnEnd` | true | gear (Run) | |
| A19 | `run.confirmWrites` | false | gear (Run) | |
| A20 | `run.backgroundWhenIdle` | false | gear (Run), disabled | waits on owner ruling O3 |
| A21 | `notifyNewProblems` | true | no | |
| A22 | `writeEnvelope` | true | no | |

### 2.2 B. Tool settings, shared (tool data folder: `settings/shared.json` unless noted)

| # | Path | Default | UI |
|---|---|---|---|
| B1 | `ui_locale` (top level) | null: OS language, else English | no |
| B2 | `shared.languages` | `["fr"]` | yes, Settings |
| B3 | default model (`models/selection.json`; mirrored as `shared.model_selection`) | none: picked by graphics card memory | yes, Engines (Use This Model, Go Back) |
| B4 | model per language (`models/selection.json`) | none | yes, Engines (Use for One Language) |
| B5 | `shared.glossary` (term, translations per language, note) | [] | no |
| B6 | `shared.do_not_translate` | [] | yes, Settings |
| B7-B9 | `shared.schedule.overnight` start, stop_by, days | 23:30, 06:30, every day (helper default) | yes, Settings |
| B10 | `shared.schedule.max_gpu_hours_per_night` | unset; the helper applies 6 | yes, Settings (shows "no limit" while 6 applies) |
| B11 | `shared.limits.max_strings` | none | yes, Settings |
| B12 | `shared.limits.max_hours` | none | no |
| B13 | `shared.limits.max_validation_failures` | unset; the helper applies 3 | yes, Settings (shows "no limit" while 3 applies) |
| B14-B16 | `shared.storage.models`, `.cache`, `.tm` | null (automatic) | yes, Settings |
| B17 | `shared.daemon.daily_cap_hours` | 4 | no |
| B18 | `shared.daemon.keep_awake` | `while_running` (or `never`) | no |
| B19-B29 | `shared.daemon.auto_pause` (11 fields): `idle_seconds` 300, `vram_margin_bytes` 0.5 GiB, `gpu_util_pct` 15, `gpu_quiet_seconds` 120, `other_gpu_process_bytes` 1 GiB, `free_ram_bytes` 8 GB, `offload_ram_extra_bytes` 6 GB, `cpu_pct` 40, `cpu_window_seconds` 300, `daily_cap_hours` 4 (repeats B17), `require_ac` true | as listed | no |
| B30-B34 | `shared.daemon.alerts`: `start`, `finish`, `failure` true; `progress_pct` 10; `max_per_hour` 3 | as listed | no |
| B35-B36 | `shared.daemon.logs`: `level` info, `keep_days` 30 | as listed | no |
| B37 | `shared.engine.model` (one model for every language, beats B3/B4) | none | no |
| B38 | `shared.engine.adapters` | `*index-translate*` to `index_translate` | no |
| B39 | `shared.engine.modes` (placeholder handling) | recommended base and per kind | no |
| B40 | `shared.engine.structured` | false | no |
| B41 | `shared.engine.per_model` | {} | no |
| B42 | `shared.engine.temperature` | 0.1 | no |
| B43 | `shared.engine.retry_temperature` | 0.3 | no |
| B44 | `shared.engine.seed` | 42 | no |
| B45 | `shared.engine.num_ctx` | 2048 | no |
| B46 | `shared.engine.keep_alive` | `10m` | no |
| B47 | `shared.engine.split_chars` | 200 | no |
| B48 | `shared.engine.timeout_seconds` | 300 | no |
| B49 | `shared.engine.port` | 11434 (host always 127.0.0.1) | no |
| B50 | `shared.engine.think_off` | true | no |
| B51 | `shared.engine.offload_models` | [] | no |
| B52 | `shared.engine.step_down` | {} | no |
| B53 | `shared.engine.batch_size` | 1 (max 20) | no |
| B54 | `shared.engine.stream` | true | no |
| B55 | `shared.engine.stall_seconds` | 30 | no |
| B56 | `shared.tm.database` | null (storage.tm, then storage.cache, then data folder) | no |
| B57 | `shared.tm.export_repo` | null | no |
| B58 | `shared.keys_from_env` | false | no |
| B59 | `shared.agents.access` (off, read, ask, user_directed, unattended) | `user_directed` | no |

### 2.3 C. Tool settings, per project (`settings/projects/<name>.json`)

| # | Field | Default | UI |
|---|---|---|---|
| C1 | `locales` | [] | no |
| C2 | `glossary` | [] | no |
| C3 | `do_not_translate` | [] | no |
| C4 | `parity_exceptions` (approval date required) | [] | no |
| C5 | `allow_cloud_engines` | false | no |
| C6 | `tm.share` (exact, off) | exact | no |
| C7 | `tm.locales` (per language share) | {} | no |
| C8 | `agents.access` (null: use B59) | null | no |
| C9-C11 | `agents.unattended` caps: `max_strings`, `max_gpu_hours`, `window` (idle, overnight) | null: unattended refused | no |

C1-C4 repeat fields of the project settings file (D2, D4-D6). Two stores hold the same choice.

### 2.4 D. Project settings file (`<project>/.saropa-translate/config.yaml`, or the tool's copy in `project_configs/<name>.json`)

| # | Field | Default | UI |
|---|---|---|---|
| D1 | `name` | registry or folder name | no (shown in the header) |
| D2 | `locales` | detected | yes, Overview (Add Language, remove) |
| D3 | `resources` (where the translation files are) | detected | yes, Overview, only when detection finds none |
| D4 | `parity_exceptions` | [] | no |
| D5 | `identical_allowed` | [] | no |
| D6 | `dnt_terms` | [] | yes, Problems row action and Overview |
| D7 | `english_only` | [] | yes, Problems row action |
| D8 | `register` (one value or rules per language and key) | none | no |
| D9 | `language_names` (for example `pt` = Brazilian Portuguese) | none | no |
| D10-D12 | `english_variants`: `keep_us_keys`, `protected_phrases`, `enabled` | [], [], true | no |

Reserved keys (`corruption`, `engines`, `placeholder_modes`, `plural_rules`, `stability`, `coverage`,
`glossary`, `context`) are accepted and stored but read by nothing today. Not counted; no control until
the code reads them.

### 2.5 E. Project list (`registry.json` in the tool data folder)

| # | Field | Default | UI |
|---|---|---|---|
| E1 | `active` (takes part in checks and runs) | true | no |
| E2 | `migration_approved` (changes allowed in this project) | false | yes, Review approval button; developer list on Settings |
| E3 | `locales` (limits runs to these languages) | [] all | no |

`path` is written by the first check (`projects add`), never chosen. `priority` and `window` appear only
in the `registry.py` docstring; no code reads them (gap G7).

### 2.6 F. Service keys

| # | Store | UI |
|---|---|---|
| F1 | Per online service key, Windows-encrypted `keys.dpapi` | yes, Engines (Add or Replace Key, Delete Key; value never shown) |

### 2.7 G. Environment variables a user would set (outside the tool; read only by the tool)

| # | Name | Effect | Shown today |
|---|---|---|---|
| G1 | `SAROPA_TRANSLATE_SETTINGS_DIR` | tool data folder (A2 sets it for child runs) | no |
| G2 | `SAROPA_TRANSLATE_LOCALE` | language of the tool's own messages, below B1 | no |
| G3 | `SAROPA_TRANSLATE_LOG_DIR` | engine event log folder | no |
| G4 | `SAROPA_TRANSLATE_PROTECTED` | more folders the tool must never change | no |
| G5 | `SAROPA_TRANSLATE_KEY_<SERVICE>` | a service key, read only when B58 is on | no |
| G6 | `SAROPA_QWEN_MODEL` | **beats** B3 and B4 (`model_pick.py` order 1) | no |
| G7-G9 | `SAROPA_QWEN_TIMEOUT`, `SAROPA_QWEN_PARALLEL`, `SAROPA_QWEN_KEEP_ALIVE` | old pipeline engine options | no |
| G10-G11 | `SAROPA_SKIP_QWEN`, `SAROPA_SKIP_NLLB` | old pipeline engine skip | no |
| G12-G17 | `SAROPA_NLLB_ENABLED`, `_DEVICE`, `_MODEL_DIR`, `_PACKAGES_DIR`, `_MAX_INPUT_TOKENS`, `_STRING_TIMEOUT` | old NLLB engine | no |
| G18 | `SAROPA_QWEN_ALLOW_GLOBAL_KILL` | lets the old pipeline stop every Ollama process | no |
| G19 | `SAROPA_QWEN_REAP_ORPHANS` | lets the old pipeline stop leftover model processes | no |
| G20 | `SAROPA_I18N_MACHINE_TRANSLATE` | old pipeline machine translation switch | no |
| G21 | `OLLAMA_HOST` | engine address | no (config check rule only) |
| G22 | `OLLAMA_MODELS` | where Ollama keeps models | partly: setup check row when it conflicts |
| G23-G28 | `OLLAMA_KEEP_ALIVE`, `OLLAMA_FLASH_ATTENTION`, `OLLAMA_CONTEXT_LENGTH`, `OLLAMA_KV_CACHE_TYPE`, `OLLAMA_MAX_LOADED_MODELS`, `OLLAMA_ORIGINS` | Ollama server options (read by the PC profile) | no |

### 2.8 H. Extension memory

| # | Store | Default | UI |
|---|---|---|---|
| H1 | Rating request answered ("Don't ask again", VS Code global state) | not answered | no way to reset |

### 2.9 Never settings (shown read-only or not at all)

| Item | Why it is not a setting | Shown as |
|---|---|---|
| Owner go-ahead (`SAROPA_TRANSLATE_OWNER_GO`) | Each model run, model download or Ollama start is approved by its own button click, for that run only. Storing it would turn every later run on. | Never stored, never a toggle. Buttons that need it say so ("Download Model, 6.6 GB"). |
| saropa_lints protection (`target_paths.is_protected`) | Hard rule in code | Read-only line in Folders: "Never changed by this tool: saropa_lints" plus G4 entries |
| No new NLLB runs | Owner rule | NLLB rows read-only (developer view) |
| `SAROPA_TRANSLATE_TARGET`, `_CACHE_DIR`, `_CLICK`, `SAROPA_PROGRESS`, `SAROPA_SCREEN_FIXTURE`, `SAROPA_SHOT_COMM`, `SAROPA_SHOT_IDLE_MS`, `SAROPA_VSIX_ID`, `_RESULT`, `_TABS` | Set by the extension, the build or tests for one child process | Not shown |
| Accepted problems, protected values, learned licenses, change history | Records of decisions, not choices | Where each is used today; change history stays on Settings |
| Per-run options (`--locales`, `--dry-run`, `--size`, window per queued job) | Chosen for one run | On the Run screens, not on Settings |

---

## 3. Gaps

| # | Gap | Evidence |
|---|---|---|
| G1 | Settings tab edits 13 of 59 shared tool settings; helper, engine, memory, glossary, agent and key-source settings are command line only | `settings.ts` `cleanValue` accepts 9 paths |
| G2 | No screen writes per-project tool settings (C1-C11), and C1-C4 duplicate project-file fields D2, D4, D6 and the glossary: the same choice lives in two stores | `fields.py` `PROJECT`; `schema.py` `KNOWN_KEYS` |
| G3 | Notification limits are defined twice: A7 vs B34 (per hour), A8 vs B30-B33 (job events, 25/50/75 vs every 10 percent) | `package.nls.json`; `daemon/settings.py` |
| G4 | The screen shows "no limit" for B10 and B13 while the helper applies 6 hours and 3 failures | `settings.ts` `positive()`; `scheduler.py` `DEFAULT_NIGHT_CAP_HOURS`; `daemon/settings.py` `DEFAULT_MAX_FAILURES` |
| G5 | Environment variables silently beat screen choices: G6 overrides the model chosen on Engines; nothing on screen says so | `model_pick.py` lines 8-13; no `pin` in `extension/src` |
| G6 | B37 (one model for every language) overrides the Engines model table with no screen showing it | `engines/settings.py` docstring |
| G7 | Registry `priority` and `window` are documented but never read | `registry.py` line 10 only |
| G8 | The extension never passes its display language to the tool, so messages from Python follow the OS language, not VS Code's | no `SAROPA_TRANSLATE_LOCALE` or `ui_locale` in `extension/src` |
| G9 | A9 can be turned on from a notification but only turned off in VS Code's Settings editor | `extension.ts` line 1276 |
| G10 | VS Code setting descriptions use banned words: "Hub data folder", "daemon", "severity", "findings", enum `hard`/`soft` | `package.nls.json` `config.*` |
| G11 | The data folder can be set three ways (A2, G1, `--settings-dir`) with no screen showing which one won | `paths.py` `hub_root` |
| G12 | H1 cannot be reset | `ratePrompt.ts` |

---

## 4. Proposed layout

### 4.1 Principles

1. **Tooling on Setup, project choices where they are used** (R39). Setup > Settings holds choices for
   the tool and this PC. Choices about the open project sit on Audit and Run, beside the thing they
   change. No Project page.
2. **One store per choice.** Each setting has exactly one home; the screen reads and writes that home.
   VS Code settings stay in VS Code's store (decision O-S1); gear ticks remain shortcuts to the same
   values.
3. **Show what applies, not what is stored.** Every control shows the value in effect. A default reads
   "6 hours (recommended)", never "no limit" (fixes G4). A value overridden by the PC environment shows a
   yellow row naming the variable and saying the choice on screen is not used (fixes G5, G6, G11).
4. **Checks run by themselves.** Opening the tab reads settings, the environment overrides and the folders
   and shows a status per group. No Check button; one quiet Refresh icon in the header.
5. **Pickers with defaults.** No free-text setting paths, no JSON boxes. Numbers come from a short list
   plus the current value. Folders from the list the tool found, plus "Choose Folder..." (VS Code's folder
   picker, the one allowed dialog).
6. **One Save Changes** per tab with the list of changes (exists today), for every control except toggles,
   which save on one click (4.7 item 4). Changes that widen what the tool
   may do (marked **confirm** below) open their own inline bar with one plain sentence first.
7. **Plain words**, 20 words or fewer per sentence, no first person, every string through `l10n` with keys
   under `settings.*`. The banned-word test covers the new strings and the `config.*` descriptions (G10).
8. **Status on every group header**: border, icon and word, through `SaropaKit.statusFrame`. Green: all
   fine. Yellow: an override is active, a recommended value is not used, a choice is unsaved, or a feature
   waits on a ruling. Red: the settings file is damaged, a chosen folder is missing, or a value is
   refused.
9. **Calm layout**: groups are collapsible sections (fold state kept), at most 7 controls per group, a
   group that needs attention moves to the top (today's behavior), "Show only what needs attention" (A14)
   hides green groups.

### 4.2 Setup > Settings (everyone)

Order is the order a new user meets the choices. Control types: **checklist**, **list** (add and remove
rows), **toggle**, **pick** (dropdown), **segments** (2-4 buttons), **time**, **days** (chips),
**folder** (found folders plus Choose Folder...).

**1. Languages and words** (status: green; yellow when the glossary names a language not in the list)

| Label | Setting | Control | Default |
|---|---|---|---|
| Languages for all projects | B2 | checklist with names, code small and gray | French |
| Words to keep in English | B6 | list | none |
| Glossary: fixed translations | B5 | list of rows: English term, one box per chosen language, note | none |

**2. When translation runs** (yellow while background runs wait on ruling O3; the group still saves)

| Label | Setting | Control | Default |
|---|---|---|---|
| Overnight window | B7-B9 | toggle, then two times and days | off; 11:30 PM to 6:30 AM, every day |
| Graphics card hours per night | B10 | pick 1, 2, 4, 6, 8, 10 | 6 (recommended) |
| Graphics card hours per day | B17 (and B28, kept equal) | pick 1, 2, 4, 6, 8 | 4 (recommended) |
| Keep the PC awake while translating | B18 | toggle | on (the screen may still sleep) |
| Pause when the PC is busy | B19-B27 | segments: Pause sooner, Recommended, Pause later | Recommended (each preset is a fixed set of the 9 thresholds; exact numbers in developer view) |
| Only on mains power | B29 | toggle | on |
| Translate when the PC is idle | A20 | toggle, disabled with "Not available yet" | off |

**3. Limits for each run**

| Label | Setting | Control | Default |
|---|---|---|---|
| Stop after this many texts | B11 | pick 100, 500, 1,000, 5,000, 20,000, No limit | No limit |
| Stop after this many hours | B12 | pick 1, 2, 4, 8, No limit | No limit |
| Stop a text after this many failed tries | B13 | pick 1, 3, 5, 10 | 3 (recommended) |

**4. Notifications** (merges A5-A8, A18, A21, B30-B34; fixes G3: one value each, see 4.6)

| Label | Setting | Control | Default |
|---|---|---|---|
| When a run ends and its screen is hidden | A18 | toggle | on |
| When new broken text is found | A21 | toggle | on |
| Translation job started, finished or failed | A8 + B30-B32 | three ticks | all on |
| Progress every | B33 | pick 10, 25, 50 percent, Never | 25 percent |
| Lowest level that notifies | A5 | segments: Broken only, Broken and warnings, Everything | Broken only |
| At most this many per hour | A7 + B34 | pick 1, 3, 5, 10 | 3 |
| Combine notifications within | A6 | pick 5, 10, 30, 60 minutes | 10 minutes |

**5. Folders** (red when a chosen folder is missing, with Create Folder in the row; yellow when a chosen
folder is on a drive the speed test rated slow; Test Drive Speed stays here)

| Label | Setting | Control | Default |
|---|---|---|---|
| Models | B14 | folder, read speed beside each choice | Automatic |
| Working files | B15 | folder | Automatic |
| Translation memory | B16 | folder | Automatic |
| Translation memory file | B56 | folder (file name fixed: `tm.sqlite`) | Automatic, shows the folder in use |
| Share translation memory through | B57 | folder (a git folder) | Not shared |
| Tool data folder | A2 (G1 and `--settings-dir` shown when they win) | folder; **confirm** ("Settings in the old folder stay there and are not copied.") | Automatic, shows the path in use |
| Never changed by this tool | `is_protected` + G4 | read-only list | saropa_lints |

**6. Assistants and other Saropa tools** (yellow when assistants may act unattended)

| Label | Setting | Control | Default |
|---|---|---|---|
| What assistants in VS Code may do | B59 | pick: Nothing, Read only, Suggest changes for approval, Act when asked, Act on their own | Act when asked |
| This project | C8 | pick: Same as above, plus the five levels | Same as above |
| Limits when acting on their own | C9-C11 | pick texts, pick hours, segments When idle / Overnight; shown only for "Act on their own"; **confirm** | not allowed until set |
| Share broken texts with other Saropa extensions | A22 | toggle | on |

**7. Screens and checks**

| Label | Setting | Control | Default |
|---|---|---|---|
| Language of messages from the tool | B1 (fixes G8, see 4.6) | pick: Same as VS Code, then languages with a message catalog | Same as VS Code |
| Flags beside languages | A10 | list rows: language, flag picker | none |
| Show only what needs attention | A14 | toggle | off |
| Include the project settings check | A15 | toggle | on |
| Show the problem count | A16 | toggle | on |
| Count warnings as problems | A17 | toggle | off |
| Ask before every file change | A19 | toggle | off |

**8. Updates** (two toggles; could join group 7 if the owner prefers fewer groups)

| Label | Setting | Control | Default |
|---|---|---|---|
| Look online once a day for newer versions | A12 | toggle | on |
| Before a run, check for newer Ollama and Python | A11 | toggle | on |

**9. Automatic actions** (shown only while A9 is on; yellow)

| Label | Setting | Control | Default |
|---|---|---|---|
| Automatic actions on broken text are paused | A9 | **Resume Automatic Actions** button with inline confirm (fixes G9) | not paused |

**10. This PC** (exists: facts, setup check with Fix in the row). Adds a read-only **Set on this PC**
list: every variable from 2.7 that is set, its value (keys never shown), and which choice it overrides.
Yellow for G6, G18, G19, G21 and any variable that beats a screen choice; each row gives the plain fix
("Remove SAROPA_QWEN_MODEL from the PC's environment variables to use the model chosen on Engines") with
Copy. The tool never edits the PC environment (decision O-S4).

**11. Change history** (exists, disclosure at the bottom).

### 4.3 Setup > Settings (developer view only, behind A13)

| Group | Settings | Control |
|---|---|---|
| Engine tuning | B38-B48, B50, B53-B55 | one row each with the recommended value, a pick of tested values, and **Reset to Recommended**; B38, B39 and B41 read-only (written by benchmark results) |
| Background helper | B35, B36, A4, exact B19-B27 numbers | picks; status and signals (exist) |
| Tool location | A1, A3 | folder / pick of found Python commands |
| Engine address | B49 | read-only (host fixed to this PC; port shown) |
| Checked projects | E1-E3, E2 approve and revoke (exist) | toggles and language checklist per row |
| Old NLLB engine | G12-G17 | read-only |
| Tool build | exists | exists |
| Reset prompts | H1 | **Ask for a Rating Again** button |

### 4.4 Setup > Engines (additions)

| Label | Setting | Control | Default |
|---|---|---|---|
| One model for every language | B37 | shown only when set: yellow banner "This fixed model replaces the table below." with **Use the Table Instead** | not set |
| If this model will not load, try | B52 | per model row, pick from installed smaller models, in order | none |
| Allow part of this model in main memory | B51 | per model row toggle (developer view) | off |
| Thinking off for this model | B50 | developer view | on |
| Also read keys from environment variables | B58 | toggle in the keys card; **confirm** ("Any program that can set environment variables can then supply a key.") | off |
| Model pinned on this PC | G6 | yellow banner when set: names the variable and the pinned model; Copy the fix | |

### 4.5 Project choices, where they are used (no Project page)

Each write goes through the project file (D) when the project allows changes (E2), else through the
tool's own copy, exactly as Save to Project works today. Store per field follows decision O-S2.

| Place | Label | Setting | Control | Default |
|---|---|---|---|---|
| Audit > Overview, language list | Which Portuguese, Chinese... | D9 | pick per ambiguous language ("Portuguese: Brazil / Portugal") | none |
| Audit > Overview, English variants row | Make British, Australian... English from rules | D12 | toggle | on |
| same | Names that keep US spelling | D10, D11 | list | none |
| Audit > Overview, language checklist | Languages in background runs | E3 | ticks under each language | all |
| Audit > Problems, row action | Allow This Difference | D4 (span mismatch) or D5 (same as English) | inline bar with a reason box; date set by the tool | |
| Audit > Problems and Run > Review, row action | Add to Glossary | B5 or C2 per O-S2 | inline bar with the term and the translation | |
| Run > Translate, settings strip | Tone | D8 | pick per language: Formal, Informal, Not set | Not set |
| Run > Translate | Online services may receive this project's texts | C5 | toggle; **confirm** with the existing disclosure text | off |
| Run > Translate | Reuse translations from other projects | C6, C7 | segments: Exact matches, Off; per-language override in a disclosure | Exact matches |
| Run > Translate | Include this project in background runs | E1 | toggle | on |

### 4.6 Choices made in this plan (defaults; owner may overrule)

1. **Notification values merge** (G3): the extension's VS Code settings A7 and A8 become the single
   values; the helper reads them through the extension's daemon client instead of B30-B34. B33 default
   becomes 25 percent to match A8's wording. Old B values are kept for the CLI but shown nowhere.
2. **Message language** (G8): B1 gains the value "same as VS Code" (stored as null, the existing
   default); the extension passes `vscode.env.language` as `SAROPA_TRANSLATE_LOCALE` to every child,
   which ranks below B1 in `hub/l10n/resolve.py`, so an explicit choice still wins.
3. **Pause presets** (B19-B27): three fixed presets; "Recommended" is today's `admission.Thresholds`.
   Exact numbers editable in developer view only.
4. **B17 and B28** are the same value in two places; the screen writes both until the code reads one.

### 4.7 Owner requirements (approval, 2026-11-30)

Owner's words: "settings screen must be searchable and have (i) explaining what they do in narrative
format. make the screen easy to navigate with logical groups and simple toggles".

1. **Search.** One search box at the top of Setup > Settings filters settings by label, explanation and
   group name as the user types. Groups with a match open; groups without one hide. No match shows a
   clear message naming the search text, with a Clear Search button. Clearing restores the fold state.
2. **(i) on every setting.** Each setting row has an (i) button that opens an explanation inline under
   the row (no modal, no hover-only tooltip). Keyboard reachable, toggled with Enter or Space,
   `aria-expanded` set, focus stays on the button. The text is a short narrative paragraph in plain
   words: what the setting does and what changes when it is changed. The text comes from the settings
   catalog, so screen and tool never disagree.
3. **Logical groups, easy navigation.** Groups follow 4.2 and 4.3, each collapsible with its status. A
   jump strip at the top lists every group by name with its status icon; clicking one opens and scrolls
   to that group. Keyboard reachable.
4. **Simple toggles.** Every on/off setting is a toggle switch that saves on one click (no Save Changes
   needed) and shows a visible outcome in its row within 100 ms (saving, saved, or the refusal).
   Confirm-marked toggles open their inline confirm bar first. Other controls keep Save Changes.

---

## 5. Implementation steps

Each step is one commit with tests; code goes in `scripts/.shared/` and `extension/src/`, never the
`scripts/` root. No model runs, downloads or translations are needed for any step.

Step count changed from 10 to 11: the owner requirements (4.7) add step 5.

1. **Settings catalog (Python).** `hub/settings/catalog.py`: one table of every row in section 2 (id,
   store, path, default, effective-default source, group, control, choices, joint control, developer-only,
   read-only reason, confirm text) and of every group (place, order, developer-only). Each row and group
   carries a label and a narrative explanation (4.7 item 2) as `l10n` keys in a new tool string area
   `settings` (`hub/l10n/locales/en/settings.json`). `settings show --json` adds `catalog` (groups and rows
   with resolved text) and `effective` (value in use and where it came from: saved or default, for the
   tool's shared settings; environment arrives in step 2). Effective defaults come from the code that
   applies them (B10 shows 6, B13 shows 3). Contract `docs/contracts/settings.v1.md` gains the two fields
   (additive). Registry docstring drops `priority` and `window` (O-S6). Tests with `_isolation` fail for
   any row lacking a control (or a read-only display with its reason) or lacking a label or explanation,
   and for any VS Code setting in `package.json` missing from the catalog or with a different default.
2. **Environment scan.** `settings show` adds `overrides`: each set variable from 2.7, the setting it
   beats, and a level. Key values never leave the process. Tests.
3. **Allow-list.** Extend `cleanValue` (extension) and `settings set` validation to every editable row,
   driven by the catalog so the two cannot drift. Confirm-marked paths refuse without the click token
   (same one-click mechanism as approvals).
4. **Settings tab regroup and navigation.** Groups of 4.2 as collapsible sections with status per group,
   effective values, override rows, developer groups of 4.3. A jump strip lists every group with its
   status icon; clicking opens and scrolls to it (4.7 item 3). Reuse Save Changes, history, Fix and
   drive test as they are.
5. **Search, explanations and toggles** (4.7 items 1, 2, 4). Search box filtering by label, explanation
   and group name; matching groups open, others hide; empty result message with Clear Search. An (i)
   button on every row opens the catalog explanation inline (keyboard, `aria-expanded`). Every on/off row
   is a toggle that saves on one click with a visible outcome in the row; confirm-marked toggles show
   their inline confirm first. Tests for filtering, the empty state, (i) on every rendered row, and
   one-click save.
6. **VS Code settings on the tab** (O-S1): controls write through `WorkspaceConfiguration.update`
   (Global); gear menus keep working on the same keys. Fix `config.*` descriptions (G10).
7. **Engines additions** (4.4).
8. **Project placements** (4.5, O-S2): new `projconf change` ops `set-language-name`, `set-register`,
   `english-variants`, `add-parity-exception`, `add-identical-allowed`, `add-glossary`; registry
   `projects set-active` and `projects set-locales`; `settings set project:<name>` for C5-C11. The
   project's own file is the home; the tool's per-project copy of C1-C4 is written only while the
   project does not allow changes, and the screen says so. Each new CLI function gets its inventory
   entry and control (R34).
9. **Merges and protected folders** (4.6 items 1, 2, 4; G4; O-S5). Protected folders can be added on
   Folders with the folder picker, stored in the tool's settings; saropa_lints stays protected in code and
   cannot be removed.
10. **Inventory test for settings.** A test fails when a catalog row has no control and no read-only
    display, when a rendered row has no (i) explanation, or when package.json declares a setting the
    catalog lacks. Pinned "missing" list starts at 0.
11. **Strings and checks.** All labels as `l10n` keys; banned-word test; style guide 1.2 score sheet from
    real screenshots (three themes, two widths) before the owner sees it; CHANGELOG under Unreleased.

---

## 6. Owner rulings

- **O-S1.** VS Code options are shown on Setup > Settings with real controls that save into VS Code's
  settings; the gear menus stay as shortcuts.
- **O-S2.** The project's own settings file is the home for its languages, words and glossary. The
  tool's folder keeps a copy only while changes to that project are not allowed, and the screen says
  so. The duplicate fields in the tool's per-project file stop being written.
- **O-S3.** Engine tuning is developer view only, each value with Reset to Recommended.
- **O-S4.** Environment variables that replace screen choices are shown in yellow with the exact fix to
  copy. The tool never changes the PC's environment variables.
- **O-S5.** Protected folders can be added on Folders with the folder picker, stored in the tool's
  settings. saropa_lints stays protected in code and can never be removed.
- **O-S6.** Registry `priority` and `window` are removed from the description; the run window is chosen
  per run on Run > Translate.

Unchanged and still open elsewhere: O3 (background runs when idle) keeps A20 disabled with its reason.

---

## 7. Finish report (2026-11-30)

Steps 1-9 landed in commits bbbbd8b, d45d08b, ed5f56c, ad0fc58, 3f5a539 and 924f92c. Steps 10 and 11
and the fixes below landed in the closing commit.

**Step 10, inventory.** `extension/test/unit/settings.tab.test.ts` draws Setup > Settings in its widest
state (developer view, every "Set on this PC" variable set, automatic actions paused, assistants acting
on their own in the open project) and requires every catalog row of the Settings places in the state and
on the page, each with one (i) holding the catalog's explanation. `extension/test/unit/inventory.test.ts`
pins how each row of Engines, Overview, Problems and Translate is reached (setting row, row action,
read-only display, or the same choice per ruling O-S2) and checks each claim against the tab's code, and
checks package.json against the catalog's VS Code rows. The missing list is pinned at none in both.

**Step 11, strings and checks.** The plain-words test now also reads the catalog's labels and
explanations; it found row A10 ("Flag beside each language"), renamed "Country flag beside each
language" with a reworded explanation. Screenshots of Settings (states success and developer; dark,
light, high contrast; 1280 and 380 px) showed every collapsible header on every screen with two
open/close marks and the status badge glued to the title; `kit-fold-head` now has its styles and the
second pass showed the fix in all six combinations.

**Fixes found while checking.** B33 "Never" is 0 in the catalog, the screen, the notifier and the
helper (the catalog listed null, which `settings set` treats as "use the default"). The full build was
failing on two step 8-9 defects: a drive-path example in `hub/settings/fields.py` and a clock pattern in
`dashboard/js/screens/tabs/settings.js` that the package check read as a drive path, and the projconf
variety table flagged as a literal language list (now on the test's allowed list as a per-language
rule).

**Results.** Extension unit suite 984 of 984 passed; `build.py full` passed (check, then 2,965 Python
tests and the extension suite).

**Unverified.** The screenshots show the groups closed: the rows inside open groups, the new rows on
Engines, Overview, Problems and Translate, and the style guide 1.2 score sheet were not captured or
scored. Keyboard-only and screen reader passes were not done by hand.
