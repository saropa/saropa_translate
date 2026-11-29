/*
 * Extension Development Host test launcher (WS13; LOCAL on the owner's PC, see
 * bugs/human/WS13_EXTENSION_HOST_CHECKS.md). @vscode/test-electron downloads a VS Code build into
 * extension/.vscode-test/ (git-ignored) on the first run, starts it with this extension, and runs
 * the suite in ./suite.
 *
 *     cd extension && npm run test:integration
 */
import * as path from "path";

import { runTests } from "@vscode/test-electron";

async function main(): Promise<void> {
  const extensionDevelopmentPath = path.resolve(__dirname, "..", "..", "..");
  const extensionTestsPath = path.resolve(__dirname, "suite");
  // --disable-extensions: only this extension loads, so other extensions cannot change the result.
  await runTests({ extensionDevelopmentPath, extensionTestsPath, launchArgs: ["--disable-extensions"] });
}

main().catch((err) => {
  console.error(String(err));
  process.exit(1);
});
