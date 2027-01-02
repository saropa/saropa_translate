/*
 * Which languages can ship, which cannot, and why (Translate > Status). A percent does not tell a person what is
 * ready, so this reads the language rows of the project check and sorts them into two lists.
 *
 * Nothing is counted again: "left" is the row's own number, so the languages that are not ready add up to the
 * project's left (coverage.ts). A text with only a warning is done.
 *
 * No vscode import.
 */
import { ProjectCheck } from "../checks/types";
import { Translate } from "../types";

/** One language that cannot ship yet. */
export interface NotReadyLanguage {
  locale: string;
  name: string;
  /** One plain sentence from the language's own counts. */
  reason: string;
  /** Texts still to close; null when the check gives no number. */
  left: number | null;
  /** A file of this language cannot be read, so the fix is that file, not Finish. */
  unreadable: boolean;
}

/** The view model: the ready names, the others with their reasons, and one line about both. */
export interface ReadyLanguages {
  ready: string[];
  notReady: NotReadyLanguage[];
  summary: string;
}

/** True for a number the check really gave; an absent or damaged count is never read as zero. */
function known(n: unknown): n is number {
  return typeof n === "number" && Number.isFinite(n) && n >= 0;
}

/** The fewest left first, so what is nearest to shipping is on top; languages with no number go last. */
function byLeft(a: NotReadyLanguage, b: NotReadyLanguage): number {
  const x = a.left ?? Number.MAX_SAFE_INTEGER;
  const y = b.left ?? Number.MAX_SAFE_INTEGER;
  // The name breaks a tie, so a redraw never reorders equal rows.
  return x - y || a.name.localeCompare(b.name);
}

/** The line above the lists. */
function summaryOf(t: Translate, number: (n: number) => string, ready: number, all: number): string {
  if (ready === all) {
    return t("Every language is ready to ship");
  }
  // One language alone would read "0 of 1 languages".
  if (all === 1) {
    return t("The language of this project is not ready to ship");
  }
  return t("{ready} of {all} languages are ready to ship", { ready: number(ready), all: number(all) });
}

/** The two lists of a project check, or null before a check exists or with no language to translate into. */
export function readyLanguages(t: Translate, number: (n: number) => string, check: ProjectCheck | null | undefined): ReadyLanguages | null {
  // A failed check, or one with no translation files, says nothing about any language.
  if (!check || check.state !== "ok") {
    return null;
  }
  // A file that cannot be read is in no count, so its language is not ready whatever its row says.
  const broken = new Map((check.broken_files ?? []).filter((f) => f.locale !== check.source?.locale).map((f) => [f.locale, f]));
  const ready: string[] = [];
  const notReady: NotReadyLanguage[] = [];
  const cannotRead = t("The file cannot be read");
  for (const row of check.languages ?? []) {
    const name = row.name || row.locale;
    const counted = known(row.broken) && known(row.missing);
    // An older tool gives no `left`: the same sum the Translate tab uses (tabs/overview.ts).
    const left = known(row.left) ? row.left : counted ? row.broken + row.missing + (row.rules_pending || 0) : null;
    const unreadable = broken.delete(row.locale);
    if (unreadable) {
      notReady.push({ locale: row.locale, name, reason: cannotRead, left, unreadable });
    } else if (left === null) {
      // No number is never "ready".
      notReady.push({ locale: row.locale, name, reason: t("Not checked"), left, unreadable });
    } else if (left === 0) {
      ready.push(name);
    } else {
      // The two parts add up to `left`: what is not wrong has no translation yet (regional English included).
      const wrong = known(row.broken) ? Math.min(row.broken, left) : 0;
      const reason = [
        wrong ? t("{count} translated wrongly", { count: number(wrong) }) : "",
        left - wrong ? t("{count} not translated", { count: number(left - wrong) }) : ""
      ].filter(Boolean).join(", ");
      notReady.push({ locale: row.locale, name, reason, left, unreadable });
    }
  }
  // A language whose only file cannot be read has no row at all, and would otherwise vanish from both lists.
  for (const file of broken.values()) {
    notReady.push({ locale: file.locale, name: file.name || file.locale, reason: cannotRead, left: null, unreadable: true });
  }
  const all = ready.length + notReady.length;
  // No target language: there is nothing to say.
  if (!all) {
    return null;
  }
  notReady.sort(byLeft);
  return { ready, notReady, summary: summaryOf(t, number, ready.length, all) };
}
