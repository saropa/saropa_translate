/*
 * Checks inside a real Extension Development Host (WS13 tasks 1 and 2). They need VS Code itself,
 * so they are not part of `npm test`; the owner runs them with `npm run test:integration`.
 * No daemon is expected: the extension must start in its read-only state.
 */
import * as assert from "assert";
import * as vscode from "vscode";

import { TRANSLATION_COMMANDS, TRANSLATION_FEATURES } from "../../../src/features";

/** The test runner VS Code calls: resolves when every check passed. */
export async function run(): Promise<void> {
  const ext = vscode.extensions.getExtension("saropa.saropa-translate");
  assert.ok(ext, "the extension is installed in the development host");
  await ext!.activate();
  const commands = await vscode.commands.getCommands(true);
  // The report commands exist in every build; the translation ones only with the flag on (features.ts).
  for (const id of ["openDashboard", "openFindings", "refresh", "statusMenu", "chooseRepoFolder"]) {
    assert.ok(commands.includes("saropaTranslate." + id), id + " is registered");
  }
  for (const id of TRANSLATION_COMMANDS) {
    assert.equal(commands.includes("saropaTranslate." + id), TRANSLATION_FEATURES, id + " follows the flag");
  }
  // The old dashboard command id now opens Audit > Overview; running it must not throw.
  await vscode.commands.executeCommand("saropaTranslate.openDashboard");
  console.log("WS13 integration checks passed");
}
