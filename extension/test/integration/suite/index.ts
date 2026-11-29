/*
 * Checks inside a real Extension Development Host (WS13 tasks 1 and 2). They need VS Code itself,
 * so they are not part of `npm test`; the owner runs them with `npm run test:integration`.
 * No daemon is expected: the extension must start in its read-only state.
 */
import * as assert from "assert";
import * as vscode from "vscode";

/** The test runner VS Code calls: resolves when every check passed. */
export async function run(): Promise<void> {
  const ext = vscode.extensions.getExtension("saropa.saropa-translate");
  assert.ok(ext, "the extension is installed in the development host");
  await ext!.activate();
  const commands = await vscode.commands.getCommands(true);
  for (const id of ["openDashboard", "openFindings", "refresh", "statusMenu", "runJobNow", "pauseJob", "resumeJob",
    "cancelJob", "setJobPriority", "moveJob", "snoozeToasts", "checkSetup", "fixSetupItem", "openInBrowser"]) {
    assert.ok(commands.includes("saropaTranslate." + id), id + " is registered");
  }
  // Opening the dashboard without a daemon must not throw (read-only fallback, task 3).
  await vscode.commands.executeCommand("saropaTranslate.openDashboard");
  console.log("WS13 integration checks passed");
}
