// Fixture for test_l10n_hardcoded: extension code (never compiled).
import * as vscode from "vscode";

export function run(count: number) {
  vscode.window.showInformationMessage("Audit finished");
  vscode.window.showWarningMessage(vscode.l10n.t("Audit finished"));
  vscode.window.showErrorMessage(`Found ${count} problems`);
  element.textContent = 'Loading data';
  element.textContent = `${count}`;
  // vscode.window.showInformationMessage("commented out");
}
