/*
 * The stylesheet of the sidebar pages (pageRender.ts puts it in a nonce <style>; the pages load no
 * file). It follows the VS Code UX guidelines for webviews: only theme variables for colors, VS
 * Code's own button, input, checkbox and focus metrics, and the editor's font. VS Code sets the
 * --vscode-* variables for every theme, including both high contrast kinds, so no per-theme block
 * is needed; the fallbacks after each comma are for a viewer without them (a test render).
 */
export const PAGE_CSS = `
body {
  max-width: 720px;
  margin: 0;
  padding: 0 20px 32px;
  color: var(--vscode-foreground, CanvasText);
  background: var(--vscode-editor-background, Canvas);
  font-family: var(--vscode-font-family, system-ui, sans-serif);
  font-size: var(--vscode-font-size, 13px);
  line-height: 1.4;
}
.brand { margin: 16px 0 0; font-weight: 600; color: var(--vscode-descriptionForeground, GrayText); }
h1 { font-size: 2em; font-weight: 600; margin: 20px 0 8px; }
h2 { font-size: 1.15em; font-weight: 600; margin: 0 0 12px; }
section { padding: 20px 0 4px; border-top: 1px solid var(--vscode-widget-border, var(--vscode-contrastBorder, #8884)); }
.note { color: var(--vscode-descriptionForeground, GrayText); }

/* Fields: label above the control, as in the Settings editor. */
.field { margin: 0 0 12px; }
.field > label { display: block; margin-bottom: 4px; font-weight: 600; }
input[type="text"], select {
  box-sizing: border-box;
  width: 100%;
  max-width: 420px;
  height: 26px;
  padding: 3px 6px;
  border-radius: 2px;
  font: inherit;
}
input[type="text"] {
  color: var(--vscode-input-foreground, CanvasText);
  background: var(--vscode-input-background, Canvas);
  border: 1px solid var(--vscode-input-border, var(--vscode-contrastBorder, transparent));
}
input::placeholder { color: var(--vscode-input-placeholderForeground, GrayText); }
select {
  color: var(--vscode-dropdown-foreground, CanvasText);
  background: var(--vscode-dropdown-background, Canvas);
  border: 1px solid var(--vscode-dropdown-border, var(--vscode-contrastBorder, transparent));
}

/* Checkboxes drawn like VS Code's: a bordered box with a tick. */
.check label { display: flex; align-items: center; gap: 8px; cursor: pointer; }
input[type="checkbox"] {
  appearance: none;
  display: inline-grid;
  place-content: center;
  flex: none;
  width: 18px;
  height: 18px;
  margin: 0;
  border-radius: 3px;
  color: var(--vscode-checkbox-foreground, CanvasText);
  background: var(--vscode-checkbox-background, Canvas);
  border: 1px solid var(--vscode-checkbox-border, GrayText);
  cursor: pointer;
}
input[type="checkbox"]:checked::after {
  content: "";
  width: 4px;
  height: 9px;
  margin-top: -2px;
  border: solid currentColor;
  border-width: 0 2px 2px 0;
  transform: rotate(45deg);
}

/* Buttons: secondary unless marked primary (one per page, chosen in pageRender.ts). */
.actions { display: flex; flex-wrap: wrap; gap: 8px; margin: 4px 0 12px; }
button {
  min-height: 26px;
  padding: 3px 14px;
  border-radius: 2px;
  border: 1px solid var(--vscode-button-border, transparent);
  color: var(--vscode-button-secondaryForeground, ButtonText);
  background: var(--vscode-button-secondaryBackground, ButtonFace);
  font: inherit;
  line-height: 18px;
  cursor: pointer;
}
button:hover:enabled { background: var(--vscode-button-secondaryHoverBackground, ButtonFace); }
button.primary { color: var(--vscode-button-foreground, #fff); background: var(--vscode-button-background, #005fb8); }
button.primary:hover:enabled { background: var(--vscode-button-hoverBackground, #0258a8); }
button:disabled { opacity: 0.4; cursor: default; }

/* Keyboard focus: VS Code's one pixel focus border. */
:focus-visible { outline: 1px solid var(--vscode-focusBorder, Highlight); outline-offset: -1px; }
button:focus-visible, input[type="checkbox"]:focus-visible { outline-offset: 2px; }

pre {
  max-height: 24em;
  overflow: auto;
  padding: 10px 12px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  background: var(--vscode-textCodeBlock-background, #8881);
  border: 1px solid var(--vscode-widget-border, var(--vscode-contrastBorder, transparent));
  border-radius: 2px;
  font-family: var(--vscode-editor-font-family, ui-monospace, Consolas, monospace);
  font-size: var(--vscode-editor-font-size, 12px);
}

/* Status lines: color and motion, always together with a mark and words. */
.status { margin: 8px 0; font-weight: 600; animation: rise 0.25s ease-out; overflow-wrap: anywhere; }
.status::before { display: inline-block; width: 1.6em; }
.status-ok { color: var(--vscode-testing-iconPassed, #388a34); }
.status-ok::before { content: "\\2713"; animation: pop 0.3s ease-out; }
.status-problem { color: var(--vscode-editorWarning-foreground, #bf8803); }
.status-problem::before { content: "!"; animation: pop 0.3s ease-out; }
.status-busy { color: var(--vscode-textLink-foreground, #005fb8); }
.status-busy::before {
  content: "";
  width: 0.8em;
  height: 0.8em;
  margin-right: 0.6em;
  border: 2px solid currentColor;
  border-right-color: transparent;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}
/* A running command reports no share, so the bar is the indeterminate one VS Code uses. */
.progress { height: 2px; overflow: hidden; margin-bottom: 8px; }
.progress::before {
  content: "";
  display: block;
  width: 30%;
  height: 100%;
  background: var(--vscode-progressBar-background, #005fb8);
  animation: slide 1.4s ease-in-out infinite;
}
@keyframes rise { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: none; } }
@keyframes pop { from { opacity: 0; transform: scale(0.8); } to { opacity: 1; transform: none; } }
@keyframes spin { to { transform: rotate(360deg); } }
@keyframes slide { from { transform: translateX(-100%); } to { transform: translateX(340%); } }

/* A page run: verdict first and large, step marks, spinner and bar. */
.verdict { margin: 8px 0; font-size: 1.5em; font-weight: 600; }
.ok { color: var(--vscode-testing-iconPassed, #388a34); }
.warn { color: var(--vscode-editorWarning-foreground, #bf8803); }
.bad { color: var(--vscode-testing-iconFailed, #c72e0f); }
.steps { list-style: none; padding: 0; }
.confirm { padding: 10px 12px; border: 1px solid var(--vscode-inputValidation-warningBorder, #bf8803); border-radius: 2px; }
progress { width: 100%; max-width: 420px; accent-color: var(--vscode-progressBar-background, #005fb8); }
a { color: var(--vscode-textLink-foreground, #005fb8); overflow-wrap: anywhere; }
.spin { display: inline-block; width: 0.8em; height: 0.8em; border: 2px solid var(--vscode-progressBar-background, #005fb8); border-right-color: transparent; border-radius: 50%; animation: spin 0.8s linear infinite; }

/* Motion stops for the system preference and for the VS Code setting. */
@media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation: none !important; } }
body.vscode-reduce-motion *, body.vscode-reduce-motion *::before, body.vscode-reduce-motion *::after { animation: none !important; }

/* High contrast: every control keeps an edge, and hover shows VS Code's dashed outline. */
body.vscode-high-contrast button { border-color: var(--vscode-contrastBorder, currentColor); }
body.vscode-high-contrast button:hover:enabled { outline: 1px dashed var(--vscode-contrastActiveBorder, currentColor); }
`;
