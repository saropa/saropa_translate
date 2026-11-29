import * as vscode from 'vscode';
import { t, vt } from './l10n';

export function show(mode: string): void {
  t('panel.title');
  vscode.l10n.t('On');
  vt('panel.missing');
  vt(`panel.mode.${mode}`);
}
