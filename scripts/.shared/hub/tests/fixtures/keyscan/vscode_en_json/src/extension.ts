import { l10n } from './i18n';

export function activate(state: string, other: string): void {
  show(l10n('cmd.run'));
  show(l10n("cmd." +
    "stop"));
  show(l10n('cmd.missing'));
  show(l10n(`status.${state}`));
  const picked = pick();
  show(l10n(picked)); // l10n:passthrough
  show(l10n(other, 'x'));
  // show(l10n('old.gone'));
  const re = /l10n\('old.gone'\)/;
  const note = 'l10n("old.gone")';
  show(re, note);
}

export function l10n(key: string, ...args: string[]): string {
  return key;
}
