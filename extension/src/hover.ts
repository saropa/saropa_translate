/*
 * Hover in code (WOW 9): English, every language and problems for the text under the cursor in Dart
 * and TypeScript files.
 *
 * Nothing runs while typing: VS Code asks only when the pointer rests on a word, the request waits a
 * moment and is dropped when the pointer moved on, and the files are read by a child process.
 *
 * Which text: the content of the string literal under the pointer, or in Dart the getter read from the
 * localizations object (l10n.greeting). A word that is no text gets no hover.
 *
 * No vscode import at load time: hoverProviders() requires it, so the tests load this file under node.
 */
import { REAL_TIMERS, Timers } from "./checks/watch";
import { LookupContext, LookupReply, LookupValue, MAX_KEY, sharedClient, vscodeContext } from "./services/lookup";
import { reportError } from "./errorReport";
import { diagnostic } from "./logFile";
import { Translate } from "./types";

/** Something extension.ts disposes on deactivation. */
export interface HoverRegistration {
  dispose(): void;
}

/** The languages that get the hover. */
export const HOVER_LANGUAGES = ["dart", "typescript", "typescriptreact"];
/** Wait before asking, so a pointer passing over code starts nothing. */
export const HOVER_DELAY_MS = 200;
/** Longest English and longest translation shown; a hover is a glance, not an editor. */
const MAX_ENGLISH = 300;
const MAX_VALUE = 120;
/** Lines longer than this are generated or minified code. */
const MAX_LINE = 5000;

/** The command a problem's link runs; the hover trusts no other. */
export const PROBLEMS_COMMAND = "saropaTranslate.openScreen";

/** A text ID found under the pointer, with its range on the line. */
export interface Found {
  id: string;
  start: number;
  end: number;
}

// ---- which text is under the pointer ----------------------------------------

/** The string literal around `character`, or "comment" when it sits in a comment, else null. */
function literalAt(line: string, character: number): Found | "comment" | null {
  let i = 0;
  while (i < line.length) {
    const ch = line[i];
    // The rest of the line is a comment.
    if (line.startsWith("//", i)) {
      return character >= i ? "comment" : null;
    }
    if (line.startsWith("/*", i)) {
      const close = line.indexOf("*/", i + 2);
      const end = close < 0 ? line.length : close + 2;
      if (character >= i && character < end) {
        return "comment";
      }
      i = end;
      continue;
    }
    if (ch !== "'" && ch !== "\"" && ch !== "`") {
      i += 1;
      continue;
    }
    let text = "";
    let j = i + 1;
    while (j < line.length && line[j] !== ch) {
      // An escape stands for one character of the text.
      if (line[j] === "\\" && j + 1 < line.length) {
        const next = line[j + 1];
        text += next === "n" ? "\n" : next === "t" ? "\t" : next;
        j += 2;
        continue;
      }
      text += line[j];
      j += 1;
    }
    // No closing quote: a multi-line string or an apostrophe in JSX text.
    if (j >= line.length) {
      return null;
    }
    if (character >= i && character <= j) {
      // A template with a substitution is built at run time and names no single text.
      return text && !(ch === "`" && text.includes("${")) ? { id: text, start: i, end: j + 1 } : null;
    }
    i = j + 1;
  }
  return null;
}

/** The localizations object a Dart getter is read from (hub/keyscan/dart.py DEFAULT_ACCESSORS). */
const ACCESSOR = /(?:\b(?:AppLocalizations|S)\s*\.\s*of\s*\((?:[^()]|\([^()]*\))*\)|\bS\s*\.\s*current|\b_?l10n|\bloc|\blocalizations)\s*[!?]?\s*\.\s*$/;
/** Members of the generated class that are not texts (dart.py NOT_KEYS). */
const NOT_TEXTS = new Set(["localeName", "of", "delegate", "supportedLocales", "localizationsDelegates",
  "toString", "hashCode", "runtimeType", "noSuchMethod"]);

/**
 * The text ID under the pointer, or null. `lineAt(n)` returns line n; the two lines above are read
 * because formatters often break `AppLocalizations.of(context)!` before the getter.
 */
export function textIdAt(lineAt: (n: number) => string, line: number, character: number, language: string): Found | null {
  const text = lineAt(line);
  // Import paths are strings but never texts.
  if (text.length > MAX_LINE || /^\s*(import|export|part)\b.*['"]/.test(text)) {
    return null;
  }
  const literal = literalAt(text, character);
  if (literal === "comment") {
    return null;
  }
  if (literal) {
    return literal.id.length <= MAX_KEY ? literal : null;
  }
  // TypeScript names texts by string only.
  if (language !== "dart") {
    return null;
  }
  const word = /[A-Za-z0-9_$]/;
  let start = character;
  let end = character;
  while (start > 0 && word.test(text[start - 1] || "")) {
    start -= 1;
  }
  while (end < text.length && word.test(text[end])) {
    end += 1;
  }
  const id = text.slice(start, end);
  if (!/^[A-Za-z_$]/.test(id) || NOT_TEXTS.has(id)) {
    return null;
  }
  const above = [line - 2, line - 1].filter((n) => n >= 0).map(lineAt);
  const before = [...above, text.slice(0, start)].join(" ");
  return ACCESSOR.test(before) ? { id, start, end } : null;
}

// ---- what the hover says -----------------------------------------------------

/**
 * Plain text as Markdown that shows it literally. Translations come from files, and the hover trusts
 * one command, so no value may form a link, an icon or any markup.
 */
export function escapeMarkdown(text: string): string {
  return text.replace(/\s+/g, " ").replace(/&/g, "&amp;").replace(/[\\`*_{}[\]()<>#+\-.!|~$:]/g, "\\$&");
}

/** Text cut to `max` characters, never inside a surrogate pair. */
function cut(text: string, max: number): string {
  const chars = Array.from(text);
  return chars.length > max ? chars.slice(0, max).join("") + "…" : text;
}

/** The plain words of each problem kind (style guide 3.3); also the reasons named in the new-broken notice. */
export function kindWords(kind: string, t: Translate): string {
  const words: Record<string, string> = {
    placeholder_changed: t("Placeholder changed"),
    plural_broken: t("Plural form broken"),
    markup_broken: t("Formatting changed"),
    english_left: t("English left in the text"),
    garbage: t("Damaged text"),
    short_label: t("Suspicious short label"),
    brand_changed: t("A name that must stay was changed"),
    script_wrong: t("Wrong writing system"),
    outdated: t("English changed since translated"),
    missing: t("Not translated"),
  };
  return words[kind] || t("Problem");
}

/** The link that opens the Problems tab; the second argument names the row. */
export function problemsLink(id: string, language: string, problemId: string): string {
  const args = encodeURIComponent(JSON.stringify(["problems", { problemId, key: id, locale: language }]));
  // encodeURIComponent leaves parentheses, which would end the Markdown link early.
  return `command:${PROBLEMS_COMMAND}?${args.replace(/\(/g, "%28").replace(/\)/g, "%29")}`;
}

/** One language as a list line: icon, name, value, then each problem in words with its link. */
function row(id: string, value: LookupValue, t: Translate): string {
  const worst = value.problems.some((p) => p.severity === "broken") ? "error"
    : value.problems.some((p) => p.severity === "warning") ? "warning"
      : value.problems.length || value.value === null ? "circle-outline" : "pass";
  const label = escapeMarkdown(t("{name} ({code})", { name: value.name, code: value.locale }));
  let shown: string;
  if (value.value !== null) {
    shown = escapeMarkdown(cut(value.value, MAX_VALUE));
  } else if (value.note === "unreadable") {
    shown = `*${escapeMarkdown(t("The file could not be read"))}*`;
  } else if (value.note === "english_only") {
    shown = `*${escapeMarkdown(t("Stays in English"))}*`;
  } else {
    shown = "";
  }
  const notes = value.problems.map((p) => {
    const words = escapeMarkdown(kindWords(p.kind, t));
    return `${words} ([${escapeMarkdown(t("Open in Problems"))}](${problemsLink(id, value.locale, p.id)}))`;
  });
  return `- $(${worst}) **${label}**: ${[shown, ...notes].filter((s) => s).join(" · ")}`;
}

/** The whole hover for an answered reply, as Markdown with codicons. */
export function hoverMarkdown(reply: LookupReply, t: Translate): string {
  const values = reply.values || [];
  const bad = values.filter((v) => v.problems.length).length;
  const unreadable = values.some((v) => v.note === "unreadable");
  let verdict: string;
  if (!values.length) {
    verdict = `$(circle-outline) ${escapeMarkdown(t("No other languages yet"))}`;
  } else if (bad) {
    verdict = `$(warning) ${escapeMarkdown(t("Languages needing attention: {count}", { count: bad }))}`;
  } else if (unreadable) {
    // An unread file must never be summed up as clean.
    verdict = `$(warning) ${escapeMarkdown(t("Some files could not be read"))}`;
  } else {
    verdict = `$(pass) ${escapeMarkdown(t("No problems found"))}`;
  }
  const parts = [
    `**Saropa Translate** · ${escapeMarkdown(cut(reply.key, MAX_VALUE))}`,
    `${escapeMarkdown(t("English"))}: ${escapeMarkdown(cut(reply.english || "", MAX_ENGLISH))}`,
    verdict,
    values.map((v) => row(reply.key, v, t)).join("\n"),
  ];
  const where = reply.defined_in;
  if (where) {
    parts.push(escapeMarkdown(t("English is in {file}, line {line}", { file: where.file, line: where.line })));
  }
  return parts.filter((p) => p).join("\n\n");
}

// ---- asking ------------------------------------------------------------------

/** The part of a cancellation token the hover uses. */
export interface Cancel {
  isCancellationRequested: boolean;
}

/** What one hover needs; tests pass fakes. */
export interface HoverDeps {
  context(file: unknown): LookupContext | null;
  lookup(context: LookupContext, id: string): Promise<LookupReply>;
  timers: Timers;
  log(line: string): void;
}

/** The answered reply for `id`, or null when there is nothing to show or the pointer moved on. */
export async function hoverReply(deps: HoverDeps, file: unknown, id: string, cancel: Cancel): Promise<LookupReply | null> {
  // A bare delay: the callback only resolves, so there is nothing in it that can throw.
  await new Promise<void>((resolve) => { deps.timers.setTimeout(() => resolve(), HOVER_DELAY_MS); });
  if (cancel.isCancellationRequested) {
    return null;
  }
  const context = deps.context(file);
  if (!context) {
    return null;
  }
  try {
    const reply = await deps.lookup(context, id);
    // "No file has this text" is the normal answer for an ordinary string: no hover.
    return reply.ok && !cancel.isCancellationRequested ? reply : null;
  } catch (err) {
    // A pointer over code must not raise messages; the reason goes to the developer console.
    deps.log(`hover: ${String((err as Error)?.message || err)}`);
    // Log file only (quiet): a hover fires on every pointer rest, so a notification each time would be a flood.
    reportError("hover lookup", err, { what: "A text lookup for the hover failed." /* log only (quiet), never shown */, severity: "warning", quiet: true });
    return null;
  }
}

/** The hover provider for Dart and TypeScript files; empty outside VS Code. */
export function hoverProviders(): HoverRegistration[] {
  // Required here, not at the top: plain node has no "vscode" module.
  const vscode = require("vscode") as typeof import("vscode");
  const t: Translate = (message, args) => (args ? vscode.l10n.t(message, args) : vscode.l10n.t(message));
  const client = sharedClient();
  const deps: HoverDeps = {
    context: (file) => vscodeContext(file),
    lookup: (context, id) => client.lookup(context, id),
    timers: REAL_TIMERS,
    // The extension's Output panel channel (logFile.diagnostic), not the developer console nobody sees.
    log: (line) => diagnostic(line),
  };
  const selector = HOVER_LANGUAGES.map((language) => ({ language, scheme: "file" }));
  // Built apart from the provider so the provider can trap it: a throw would show VS Code's generic "hover provider
  // failed" and no cause. The failure goes to the log (quiet) and the hover simply shows nothing.
  const build = async (document: import("vscode").TextDocument, position: import("vscode").Position,
    token: import("vscode").CancellationToken) => {
    const found = textIdAt((n) => document.lineAt(n).text, position.line, position.character, document.languageId);
    if (!found) {
      return null;
    }
    const reply = await hoverReply(deps, document.uri, found.id, token);
    if (!reply) {
      return null;
    }
    const body = new vscode.MarkdownString(hoverMarkdown(reply, t), true);
    // Only the one command of the Problems link may run from the hover.
    body.isTrusted = { enabledCommands: [PROBLEMS_COMMAND] };
    return new vscode.Hover(body, new vscode.Range(position.line, found.start, position.line, found.end));
  };
  const registration = vscode.languages.registerHoverProvider(selector, {
    async provideHover(document, position, token) {
      try {
        return await build(document, position, token);
      } catch (err) {
        reportError("hover provider", err, { what: t("The hover could not be built."), severity: "warning", quiet: true });
        return null;
      }
    },
  });
  // The children stop with the extension, whether or not a screen was ever opened.
  return [registration, { dispose: () => client.dispose() }];
}
