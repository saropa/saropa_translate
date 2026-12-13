# Saropa Translate

Check, translate and review the translation files of your app or VS Code extension, with a
model that runs on your own computer.

Saropa Translate is a VS Code extension with a translation hub behind it: engines, settings,
prompts, validators, reports, a background scheduler and a web dashboard. Above all it protects
what must not change in a translated text: placeholders, ICU plural and select structure,
markup, code spans and brand names. Every translated value is checked before it is written, and
a damaged value is refused rather than saved.

![The VS Code extension's Audit overview, from test data](docs/images/screen-overview.png)

## What it does

- **Setup** checks Python, the local model engine (Ollama, or a llama.cpp server the hub runs)
  and a translation model, with their versions. Anything missing has its own button; nothing is
  downloaded, installed or started without a click.
- **Audit** lists the languages of the open project, how complete each one is, and the problems
  found: missing texts, damaged placeholders, texts no longer used, and project settings worth a
  look. The checks change nothing in the project.
- **Translate** fills the missing texts with the local model. A run starts only after a click on
  its confirm button, shows done of total and the time elapsed, and can be stopped.
- **Review** lists the translated texts that wait for a decision: approve, edit, or redo.
- **Reports** keep a history per project, so a change in quality is visible over time.

The source language is US English. Source files are read, never edited; other English
varieties (en-GB, en-AU and so on) are made from US English by spelling rules, as translations.

Supported files: Flutter ARB files, the `package.nls.*.json` and `l10n` bundle files of VS Code
extensions, and several JSON and HTML layouts used by web projects.

## Status

In development, and not yet listed on the VS Code Marketplace or Open VSX. The checks, the write
path, the engine client, the dashboard and the extension are built and covered by unit tests
with fake engines; runs on real projects and the model benchmark are still being verified. The
change history is in [CHANGELOG.md](CHANGELOG.md).

## Requirements

| Need | For | Notes |
|---|---|---|
| Windows 10 or 11 | everything | The only platform the hub is verified on. Parts run elsewhere, untested. |
| VS Code 1.101 or newer | the extension | |
| Python 3.11 or newer | everything | The extension uses `py -3` on Windows, or `saropaTranslate.pythonPath`. Setup offers a newer Python when the one found is too old. |
| An NVIDIA graphics card, 8 GB or more | translation runs | Audit and Review need no graphics card. Setup measures the card and picks a model that fits. |
| 16 GB of memory, 20 GB free disk | translation runs | Models are several gigabytes each. |
| Ollama, or the llama.cpp server | translation runs | Setup finds, installs or upgrades it after a click. |

## Install

Until the store listings exist, build the install file from this repository:

```bat
git clone https://github.com/saropa/saropa_translate
cd saropa_translate\extension
npm ci
cd ..
py -3 scripts/build.py package
```

`build.py package` compiles and tests the extension and writes `saropa-translate-<version>.vsix`
in the repository root. In VS Code, run **Extensions: Install from VSIX...** and pick that file.
The translation tool is bundled inside the extension; nothing else is needed to audit a project.

Then open the folder of a project that has translation files, open **Saropa Translate** in the
activity bar, follow **Setup**, and look at **Audit**. The **Get Started** walkthrough has the
same steps. The extension's own guide is [extension/README.md](extension/README.md).

## Safety gates

- Nothing is downloaded, installed, started or translated without a click in the extension, or,
  on the command line, `SAROPA_TRANSLATE_OWNER_GO=run-it` set for that one run.
- Every value is checked against its US English source before it is written; a value that loses
  a placeholder, breaks ICU structure or comes back as garbage is refused, and the file keeps its
  old text.
- Translated files are written into your project and left for you to review and commit; the
  extension never commits or pushes unless you turn on its automatic commit.
- Folders you list under Settings > Folders, and any folder in `SAROPA_TRANSLATE_PROTECTED`, are
  never written to.
- API keys for online engines are stored with Windows data protection, never in settings files,
  logs or reports. Online engines are off by default.

More detail: [docs/HAZARDS_AND_SAFETY.md](docs/HAZARDS_AND_SAFETY.md).

## Folders and settings

Every folder the tool uses can be moved with a setting; none is tied to one PC.

| Setting | What it moves | Default |
|---|---|---|
| `saropaTranslate.dataPath` (VS Code) or `SAROPA_TRANSLATE_SETTINGS_DIR` | Settings, project list, audits, model choice | `%LOCALAPPDATA%\saropa-translate` |
| `SAROPA_TRANSLATE_CACHE_DIR` | The machine-translation cache | `.cache` beside the tool, or the data folder for the installed extension |
| `SAROPA_TRANSLATE_LOG_DIR` | Engine and run logs | `reports/` of the tool, or the data folder |
| `SAROPA_TRANSLATE_SCRATCH_DIR` | Throwaway output of the command-line checks and benchmark | The system temp folder |
| `SAROPA_TRANSLATE_PYTHON_ROOTS` | Extra folders that hold Python installs, separated by `;` | The usual Windows install folders |
| `saropaTranslate.pythonPath` (VS Code) | The Python the tool runs with | `py -3` |

## Models and their licenses

No model is included. Models are downloaded on your click from their publishers, under their
own licenses, which differ: the Qwen models are Apache 2.0, while NLLB-200 is CC BY-NC 4.0 (no
commercial use). The Setup screen shows each model's license as the hub has recorded it, and
**Read Model Licenses** reads the license files of the models you downloaded. Check a model's
license before you ship its translations in a commercial product.

## Reports, bugs and plans

- **Issues:** report problems at <https://github.com/saropa/saropa_translate/issues>.
- **`bugs/`:** the project's own bug reports, one file per bug, written to the guide in
  [bugs/ISSUE_REPORT_GUIDE.md](bugs/ISSUE_REPORT_GUIDE.md). Closed reports move to
  `plans/history/`. Reports are kept in the repository on purpose: transparency is good.
- **`plans/`:** open work plans, indexed in [plans/README.md](plans/README.md); finished plans
  move to `plans/history/<year>.<month>/<date>/`.
- **`reports/`** (not in git): run logs, audits and benchmark results written on your PC.

## For contributors

Read [CONTRIBUTING.md](CONTRIBUTING.md) and [docs/CONTRIBUTOR_RULES.md](docs/CONTRIBUTOR_RULES.md)
first. The docs index is [docs/README.md](docs/README.md); the command line, the daemon API and
the agent (MCP) API are in [API.md](API.md).

| Path | Content |
|---|---|
| `extension/` | The VS Code extension (TypeScript) |
| `dashboard/` | The screens the extension shows (also served as a web dashboard) |
| `scripts/` | `translate.py` (translation tools), `build.py` (checks, tests, `package`) and `publish.py` (extension release; a dry run by default) |
| `scripts/.shared/` | The hub: validators, adapters, engines, write path, daemon, settings, and the pipeline ported from saropa_lints |
| `bench/` | Benchmark test set |
| `tests/` | Golden placeholder corpus and incident fixtures shared by the test suites |
| `integrations/` | Agent integrations (Claude Code commands, hooks and skills) |
| `docs/` | Hazards, findings, contracts, provenance of copied files |

Run the checks and every test suite with:

```
py -3 scripts/build.py full
```

The extension suites need Node.js and `npm ci` in `extension/`.

## License

MIT, see [LICENSE](LICENSE). Third-party material shipped with the extension keeps its own
license, and each notice ships with it:

| Material | License | Where |
|---|---|---|
| CLDR plural and ordinal data (derived tables) | Unicode License v3 | `scripts/.shared/hub/validate/cldr_plurals.py`, `ordinal_forms.py` |
| `@vscode/codicons` icon font | CC BY 4.0 | bundled from npm with its `LICENSE` |
| `flag-icons` flag pictures | MIT | `dashboard/flags/`, with `LICENSE` |

Files copied from other Saropa projects, with their source and hash, are listed in
[docs/PROVENANCE.md](docs/PROVENANCE.md).
