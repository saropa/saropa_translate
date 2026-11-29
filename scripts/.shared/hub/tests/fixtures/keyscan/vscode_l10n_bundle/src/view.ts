import * as vscode from 'vscode';
import { l10n } from 'vscode';

export function render(count: number, code: string, msg: string): void {
  vscode.l10n.t('Hello');
  vscode.l10n.t({ message: 'Saved {0} files', comment: ['{0} is a count'] }, count);
  vscode.l10n.t('Long text ' +
    'joined');
  l10n.t('Missing text');
  vscode.l10n.t('Error: ' + code);
  vscode.l10n.t(msg);
  t('not.a.registry.key');
}
