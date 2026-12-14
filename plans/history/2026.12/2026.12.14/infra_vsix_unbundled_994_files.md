# BUG: VS Code extension package ships 994 files, 176 of them JavaScript, and vsce warns to bundle

**Status: Closed**

Created: 2026-12-14
Area: Tooling
File: `extension/.vscodeignore`, `extension/package.json` (`main`, `scripts`), `scripts/.shared/commands/cmd_package.py` (`unresolved_requires`, `activation_problems`)
Locales: all (not locale-specific)
Severity: Low

---

## Summary

`vsce package` warns that the extension "consists of 994 files, out of which 176 are JavaScript files" and should be bundled for performance. The extension's own code ships as about 147 separate compiled files under `out/src`, each loaded with its own `require`. It should ship as one bundled file; the Python tool payload under `tool/` is not bundleable and stays as is.

---

## Attribution Evidence

```bash
grep -n "bundle your extension" reports/20261214/20261214_044634_publish.log
# Expected: line 17448:  WARNING  This extension consists of 994 files, out of which 176 are JavaScript files. For performance reasons, you should bundle your extension ...
grep -n '"main"' extension/package.json
# Expected: 46:  "main": "./out/src/extension.js"
grep -n "out/src" extension/.vscodeignore
# Expected: the allowlist lines (!out/src/*.js, !out/src/screens/**/*.js, ...)
grep -n "REQUIRE = \|COMPILED_PREFIX" scripts/.shared/commands/cmd_package.py
# Expected: the relative-require check that assumes one file per module
```

---

## Reproducer

No model run. Run the package step (`publish.py` full run, or the package step of `build.py`). Log of the v0.9.0 run: `reports/20261214/20261214_044634_publish.log`.

| Item | Value |
|---|---|
| Warning (log line 17448) | `This extension consists of 994 files, out of which 176 are JavaScript files. For performance reasons, you should bundle your extension` |
| Result (log line 17482) | `saropa-translate-0.9.0.vsix (994 files, 9.08 MB)` |
| Files under `extension/tool/` (log line 17486) | 825 |
| Files outside `tool/` | 169, of which about 147 are the compiled extension code in `extension/out/src` and the rest are manifest, l10n, media, license and codicon files |

---

## Root Cause

What the 176 JavaScript files are, by origin:

- The extension's code: about 147 files compiled by `tsc` (`extension/tsconfig.json`: `module` commonjs, `outDir` out, `rootDir` ".") into `out/src` and its subfolders (`screens`, `checks`, `services`, `siblings`, `git`). `package.json` `main` is `./out/src/extension.js`, and `.vscodeignore` lists these folders one by one. Each file is read and parsed separately at activation. This is what the vsce warning is about, and it is bundleable.
- The tool payload: about 825 files under `extension/tool/` (Python tool, dashboard, translation memory service). The JavaScript among them (dashboard scripts that run in a webview) is not loaded by the extension host, and the Python and compiled Dart service are not JavaScript at all. None of this is bundleable and none of it needs to change.

The only runtime dependency is `@vscode/codicons`, shipped as CSS and a font file, not JavaScript.

The package check in `cmd_package.py` is written for the unbundled layout:

- `unresolved_requires` scans every `extension/out/*.js` file in the .vsix with the `REQUIRE` regex and confirms each `require("./x")` or `require("../y")` names a file inside the package. In a bundle there are no relative requires left, so the check passes with nothing to verify and no longer protects against the failure it was written for (0.2.1 shipped without `out/src/siblings` and did not activate).
- The activation smoke test (`activation_problems`: install into a throwaway profile, activate, compare registered commands with `package.json`, open every tab through `saropaTranslate.openScreen`) does not depend on file layout and keeps its value unchanged.

---

## Suggested Fix

1. Add a bundler as an `extension` dev dependency (needs owner approval, see below). Bundle only the extension code: entry `src/extension.ts`, output one file such as `out/extension.js`, platform node, format commonjs, `vscode` marked external, minify off or on per owner preference, source map written but not packaged.
2. Point `package.json` `main` at the bundle and add the bundle step to `vscode:prepublish` and to the `compile` path used by `build.py package`. Keep `tsc` for type checking and for the unit tests, which load `out/test`.
3. Leave `tool/` exactly as is.
4. Narrow `.vscodeignore`: replace the five `out/src/**` allowlist groups with the single bundle file, and keep sources, maps and `out/test` excluded.
5. Update the package check in `cmd_package.py`:
   - `unresolved_requires` keeps the `main` file-exists check and keeps scanning, but must also fail when the bundle still contains a relative require that points outside itself (a file the bundler left external by mistake).
   - Add a check that `main` resolves to the single bundle and that the .vsix holds no stray `out/src` files.
   - Update `COMPILED_PREFIX` and the file-list expectations in `shippable` and the "listed in .vscodeignore" content check to the new layout.
6. Check that anything loading modules by computed path or reading files next to the compiled code (webview assets, `l10n`, `media`, `tool/`) resolves relative to the extension root (`context.extensionUri` or `extensionPath`), not `__dirname`, since `__dirname` changes meaning in a bundle.

---

## Cost

- A bundler dev dependency. Installing it needs owner approval before any install.
- Edits to `extension/package.json`, `extension/.vscodeignore`, and `cmd_package.py` with its tests, plus a changelog entry under Internal.
- A one-time audit for `__dirname` and dynamic `require` use in `extension/src`.
- Smaller gain than the warning suggests: the 825 `tool/` files stay, so the file count drops from 994 to about 850 and the size changes little; the gain is faster extension host activation and the warning going away.

---

## Acceptance Criteria

- The vsce warning "consists of N files ... bundle your extension" no longer appears in the package log.
- The .vsix holds one extension JavaScript file (the bundle) outside `tool/`, no `out/src` tree, no sources, no maps.
- The package activation smoke test passes: install, activate, no command listed in `package.json` missing, and every tab opens.
- The package check is updated for the bundle: `main` resolves to the bundle, no relative require escapes the package, and the content check lists the new layout. A deliberate break (an external relative require, a missing bundle) is refused by it.
- The focused unit tests for the package check pass.

---

## Needs owner decision

Approve adding a bundler dev dependency. No install happens until approved.

---

## Changes Made

esbuild dev dependency; `npm run bundle` writes `out/extension.js`; `main` and `.vscodeignore` point at it; `build.py package` runs the bundle after the unit tests; the package check in `cmd_package.py` is bundle-aware; `lookup.ts` finds the extension folder with `extensionFolder`. Result: 848 files (was 994), one extension JavaScript file outside `tool/`, no vsce bundle warning, activation smoke test passed.

---

## Tests Added

`scripts/.shared/tests/test_package_check.py` (bundle layout, missing bundle, main on another file, stray out/src file, external relative require); `extension/test/unit/lookup.service.test.ts` (`extensionFolder`).

---

## Commits

- `ed9c56ff` build: bundle the extension code into one esbuild file for the .vsix (`out/extension.js`, `main`, `.vscodeignore`, bundle-aware package check)
- `94be745e` docs: changelog entry for the bundled extension package

Verified in code on 2026-12-14: `extension/package.json` has `main` `./out/extension.js`, the `bundle` script (esbuild) and the esbuild dev dependency; `cmd_package.py` documents the bundle layout checks.

---

## Environment

- saropa_translate commit: f84c679f (release v0.9.0)
- Python version: 3.14 (`D:\Tools\Python\Python314\python.exe`)
- Ollama version / model tag (if relevant): not relevant
- Consumer project and target path (if relevant): not relevant
