/*
 * Every file, folder and log a message mentions can be clicked (UI style guide 7.15).
 *
 * The one place that finds paths in words. Screens: screenPanel.ts runs findPathLinks over each state it
 * sends and adds a token per path, and kit.linkPaths turns that text into a link wherever a screen drew
 * it, so no card has to build its own link. Notifications: linkNotification turns a path in the sentence
 * into a command link. Why one place: paths were printed as plain text on cards, log lines and notices,
 * one by one, and each new message forgot the link again.
 *
 * Only a path that exists is linked: a link that opens nothing is worse than plain text.
 *
 * No vscode import: used by the screen host, the extension and their tests.
 */
import * as fs from "fs";
import * as path from "path";

import { OPEN_LAST_LOG_COMMAND, OPEN_SCREEN_COMMAND } from "./screens/protocol";

/** The command a notification's link runs: it opens a file, or shows a folder in the file manager. */
export const OPEN_PATH_COMMAND = "saropaTranslate.openPath";

/** A path as the message spells it, and the full path it opens. */
export interface PathLink {
  text: string;
  file: string;
}

/** Tells whether a full path exists, and as what; injected so tests need no disk. */
export type PathKind = (file: string) => "file" | "folder" | null;

/** The disk's own answer. A path that cannot be read counts as absent, so it stays plain text. */
export const diskKind: PathKind = (file) => {
  try {
    return fs.statSync(file).isDirectory() ? "folder" : "file";
  } catch {
    return null;
  }
};

/** Upper bounds, so a screen with thousands of rows never stalls on disk lookups. */
const MAX_LOOKUPS = 2000;
const MAX_LINKS = 300;
/** A longer string is a document or translated text, not a sentence naming a file. */
const MAX_TEXT = 2000;

/** A full Windows or POSIX path; it may run on into the sentence, which trimming below cuts off. */
const ABSOLUTE = /(?<![A-Za-z0-9])[A-Za-z]:[\\/][^<>"|?*\r\n\t]*|(?<![\w.:\\/~}-])\/(?=[\w.])[^<>"|?*\r\n\t]*/g;
/** A path inside the project ("lib/l10n/app_de.arb"), or a bare file name with a known file type. */
const RELATIVE = new RegExp(
  "(?<![\\w\\\\/:.@-])(?:(?:[\\w.@-]+[\\\\/])+[\\w.@-]+"
  + "|[\\w@-]+(?:\\.[\\w@-]+)*\\.(?:arb|json|jsonc|ya?ml|ts|js|dart|py|log|txt|md|xml|strings|po|html|csv|xliff|xlf|properties|toml|gguf))"
  + "(?![\\w\\\\/@-])", "g");
/** Cheap test before any pattern runs: no separator and no dot means no path. */
const MAYBE = /[\\/]|\w\.\w/;

/** Punctuation a sentence puts after a path. */
const TRAILING = /[\s.,;:!?'")\]}…·]+$/;

/** A string that is nothing but a drive root (letter, colon, one separator): a folder shown as a value, not a piece of a sentence. */
const DRIVE_ROOT = /^[A-Za-z]:[\\/]$/;

/**
 * The longest start of *candidate* that exists. Why shrink it word by word: a path may hold spaces
 * (a "Program Files" folder), so its end cannot be told from the words alone; the disk decides.
 */
function longestExisting(candidate: string, exists: (p: string) => boolean): string | null {
  // The whole of it first. Fix: trimming punctuation cut the ")" of a "Program Files (x86)" folder, and the link
  // then opened "Program Files", a different folder. (No drive-letter sample here: the packaging
  // check refuses one in any shipped file.)
  const whole = candidate.trimEnd();
  if (whole.length > 3 && whole.endsWith(")") && exists(whole)) {
    return whole;
  }
  let text = candidate;
  while (text) {
    const trimmed = text.replace(TRAILING, "");
    // A drive root or "/" alone is not worth a link, and matches almost any sentence.
    if (trimmed.length > 3 && exists(trimmed)) {
      return trimmed;
    }
    const space = trimmed.lastIndexOf(" ");
    if (space <= 0) {
      return null;
    }
    text = trimmed.slice(0, space);
  }
  return null;
}

/** Every string inside a value, keys left out: what a screen or a notice can show. */
function strings(value: unknown, out: string[], seen: Set<unknown>): void {
  if (typeof value === "string") {
    out.push(value);
    return;
  }
  // Seen objects are skipped, so a view that refers back to itself cannot loop.
  if (!value || typeof value !== "object" || seen.has(value)) {
    return;
  }
  seen.add(value);
  Object.values(value as Record<string, unknown>).forEach((v) => strings(v, out, seen));
}

/**
 * The existing paths named anywhere in *value*. Relative ones are looked up inside *folder* (the open
 * project); with no folder only full paths are found.
 */
export function findPathLinks(value: unknown, folder: string | null, kind: PathKind = diskKind): PathLink[] {
  const all: string[] = [];
  strings(value, all, new Set());
  const cache = new Map<string, boolean>();
  let lookups = 0;
  /** One disk lookup per distinct path, and none past the bound. */
  const exists = (full: string): boolean => {
    let known = cache.get(full);
    if (known === undefined) {
      if (lookups >= MAX_LOOKUPS) {
        return false;
      }
      lookups++;
      known = kind(full) !== null;
      cache.set(full, known);
    }
    return known;
  };
  const found = new Map<string, string>();
  for (const text of new Set(all)) {
    if (found.size >= MAX_LINKS) {
      break;
    }
    if (text.length > MAX_TEXT || !MAYBE.test(text)) {
      continue;
    }
    // A drive shown as a value (a free-space figure) is a path to open; inside a sentence a root is not linked.
    if (DRIVE_ROOT.test(text)) {
      if (exists(text)) {
        found.set(text, text);
      }
      continue;
    }
    // Full paths first; they are blanked out so their tail is not read again as a project path.
    let rest = text;
    for (const m of text.matchAll(ABSOLUTE)) {
      // A web address is not a file ("https://..." starts like a POSIX path after its colon).
      const hit = longestExisting(m[0], (p) => !p.startsWith("//") && exists(p));
      if (hit) {
        found.set(hit, hit);
        rest = rest.replace(hit, " ");
      }
    }
    if (!folder) {
      continue;
    }
    for (const m of rest.matchAll(RELATIVE)) {
      const name = m[0].replace(TRAILING, "");
      // "." and ".." name no file a person would click.
      if (!name || /^\.+$/.test(name) || path.isAbsolute(name)) {
        continue;
      }
      const full = path.join(folder, name);
      if (exists(full)) {
        found.set(name, full);
      }
    }
  }
  return [...found].slice(0, MAX_LINKS).map(([text, file]) => ({ text, file }));
}

/** A path as the argument of a command link. */
function commandArg(file: string): string {
  // Parentheses must be escaped too, or the link ends at the first one inside the path.
  return encodeURIComponent(JSON.stringify([file])).replace(/\(/g, "%28").replace(/\)/g, "%29");
}

/**
 * Link markup a message may carry (owner rule: a message that points elsewhere links to that place):
 *   - "[words](tab:id)" opens that screen; "[words](tab:id?project=NAME)" opens it for that project (NAME is
 *     URI-encoded: a project's name or folder, as the deep link openPage takes it);
 *   - "[words](log:last)" opens the last run log; "[words](ref:TOKEN)" opens the exact file a screen issued a token for
 *     (a failing job's own log, see pinLog);
 *   - "[words](tab:id#section)" opens that screen at one collapsed section (after "?project=" when both are given);
 *   - "[words](here:ID)" scrolls to and highlights that part of the same screen (a screen only; a notification has no
 *     screen to scroll, so it shows the words);
 *   - "[words](https://...)" is an ordinary web link.
 * The words are the string's own, so a translation keeps its own wording; only the target is fixed. The screens draw
 * the same markup (kit.linkPaths).
 */
const TARGET_MARK = /\[([^\]\n]+)\]\((?:(tab|log|ref|here):([\w.:-]*)(?:\?project=([\w%.~-]*))?(?:#([\w-]*))?|(https?:\/\/[^)\s]+))\)/g;

/** Same as the screens' kit.enc: a project's name or folder as one safe word of link markup (no ")" or space). */
export function encodeProject(project: string): string {
  // encodeURIComponent leaves ! ' ( ) * alone; ")" would end the markup, so all five are escaped.
  return encodeURIComponent(project).replace(/[!'()*]/g, (c) => `%${c.charCodeAt(0).toString(16).toUpperCase()}`);
}

/** The arguments of a command link: the list as JSON, URI-encoded with parentheses escaped. */
function commandArgList(args: unknown[]): string {
  return encodeURIComponent(JSON.stringify(args)).replace(/\(/g, "%28").replace(/\)/g, "%29");
}

/** The project of a markup target, decoded; null when it is absent or not decodable. */
function decodeProject(project: string | undefined): string | null {
  if (!project) {
    return null;
  }
  try {
    return decodeURIComponent(project);
  } catch {
    // A malformed escape (a hand-written string): the target opens the screen without a project rather than nothing.
    return null;
  }
}

/**
 * The command URI (without "command:") a markup target runs, or null when a notification cannot run it (a "here"
 * target needs the screen; a "ref" target's token belongs to a screen's store).
 */
function targetCommand(kind: string, id: string, project?: string, log?: string | null, section?: string): string | null {
  if (kind === "log") {
    // Fix: log:last always opened the newest log, even when the message came from a job whose own log is known. The
    // exact file wins when the caller has it.
    return log ? `${OPEN_PATH_COMMAND}?${commandArg(log)}` : OPEN_LAST_LOG_COMMAND;
  }
  if (kind !== "tab") {
    return null;
  }
  // openScreen's focus carries the project (extension.ts routes it) and the section to open.
  const inProject = decodeProject(project);
  const focus = { ...(inProject ? { inProject } : {}), ...(section ? { section } : {}) };
  return inProject || section ? `${OPEN_SCREEN_COMMAND}?${commandArgList([id, focus])}` : `${OPEN_SCREEN_COMMAND}?${commandArg(id)}`;
}

/**
 * The sentence with its link to screen *tab* naming *section*. Applied to a translated string, so naming a section
 * needs no new string and the existing translations keep working.
 */
export function atSection(text: string, tab: string, section: string): string {
  return text.replace(new RegExp(`(\\]\\(tab:${tab}(?:\\?project=[\\w%.~-]*)?)\\)`, "g"), `$1#${section})`);
}

/**
 * The message with each link markup as a Markdown command link (a notification or a tooltip draws it). *log* is the
 * exact log of the job the message is about: when given, "(log:last)" opens that file instead of the newest log.
 */
export function linkTargets(message: string, log: string | null = null): string {
  return message.replace(TARGET_MARK, (_all, words: string, kind: string | undefined, id: string, project: string | undefined, section: string | undefined, url: string | undefined) => {
    // A web link is already Markdown.
    if (url) {
      return `[${words}](${url})`;
    }
    const command = targetCommand(kind as string, id, project, log, section);
    // No command to run (see targetCommand): the words stay, so the sentence still reads.
    return command ? `[${words}](command:${command})` : words;
  });
}

/** The message with each link markup reduced to its words, for a surface that cannot hold a link (a log line, a test). */
export function plainTargets(message: string): string {
  return message.replace(TARGET_MARK, "$1");
}

/**
 * The text with its "(log:last)" targets pinned to one exact file: a screen's message about a failed job whose own log
 * is known (the token is ctx.ref(log)). The link then opens that job's log, never whichever log is newest.
 */
export function pinLog(text: string, token: string | null | undefined): string {
  return token ? text.replace(/\]\(log:last\)/g, `](ref:${token})`) : text;
}

/**
 * The commands a link made by linkTargets or tooltipMarkdown may run (a trusted Markdown string enables exactly these).
 * A function, not a constant: protocol.ts may still be loading when this module is (an import cycle through errorReport),
 * so the ids are read at the moment of use.
 */
export function targetCommands(): string[] {
  return [OPEN_SCREEN_COMMAND, OPEN_LAST_LOG_COMMAND, OPEN_PATH_COMMAND];
}

/**
 * A notification's sentence with each path it names as a link (VS Code draws "[words](command:...)" in a
 * notice). The path stays the link's words, so the sentence reads the same.
 */
export function linkNotification(message: string, folder: string | null = null, kind: PathKind = diskKind, log: string | null = null): string {
  // Longest first, so a folder's link never lands inside a longer file path that starts with it.
  const links = findPathLinks(message, folder, kind).sort((a, b) => b.text.length - a.text.length);
  const done: string[] = [];
  let out = message;
  links.forEach(({ text, file }) => {
    // A "]" would end the link's words early; such a path stays plain.
    if (text.includes("]")) {
      return;
    }
    const at = out.indexOf(text);
    if (at < 0) {
      return;
    }
    // A placeholder keeps a shorter path from being matched inside a link already made.
    out = out.slice(0, at) + `\u0000${done.length}\u0000` + out.slice(at + text.length);
    done.push(`[${text}](command:${OPEN_PATH_COMMAND}?${commandArg(file)})`);
  });
  // The screen and log targets are turned into links last, so a path search never reads inside a link already made.
  return linkTargets(done.reduce((s, link, i) => s.replace(`\u0000${i}\u0000`, () => link), out), log);
}

/** Every character Markdown could read as formatting, so a tooltip's words stay as written. */
const MARKDOWN = /[\\`*_{}[\]()<>#+\-.!|~]/g;

/**
 * A tooltip's lines as Markdown with each existing path as a command link, for the surfaces VS Code draws
 * tooltips on (status bar, sidebar rows). Null when no path is named, so the tooltip stays the plain string.
 */
export function tooltipMarkdown(text: string, folder: string | null = null, kind: PathKind = diskKind): string | null {
  const escape = (s: string) => s.replace(MARKDOWN, "\\$&");
  const made: string[] = [];
  // Screen and log targets first: each becomes a placeholder, so the escaping below leaves the finished link alone.
  let targets = 0;
  let out = text.replace(TARGET_MARK, (_all, words: string, targetKind: string | undefined, id: string, project: string | undefined, section: string | undefined, url: string | undefined) => {
    const command = url ? null : targetCommand(targetKind as string, id, project, null, section);
    // A screen-only target (here, ref) cannot be run from a tooltip: its words stay as plain text.
    if (!url && !command) {
      // Counted as a target too, so the tooltip still goes through the Markdown path and the markup never shows raw.
      targets += 1;
      return words;
    }
    made.push(`[${escape(words)}](${url ? url : `command:${command}`})`);
    targets += 1;
    return `\u0000${made.length - 1}\u0000`;
  });
  // Longest first, as in linkNotification, so a folder never matches inside a longer file path.
  const links = findPathLinks(out, folder, kind).sort((a, b) => b.text.length - a.text.length);
  for (const link of links) {
    const at = out.indexOf(link.text);
    if (at < 0) {
      continue;
    }
    // A placeholder keeps the finished link out of the escaping below and of any shorter path's search.
    out = out.slice(0, at) + `\u0000${made.length}\u0000` + out.slice(at + link.text.length);
    made.push(`[${escape(link.text)}](command:${OPEN_PATH_COMMAND}?${commandArg(link.file)})`);
  }
  if (!made.length && !targets) {
    return null;
  }
  // Two spaces before the newline: Markdown would otherwise run the tooltip's lines together.
  const escaped = escape(out).split("\n").join("  \n");
  return made.reduce((s, link, i) => s.replace(`\u0000${i}\u0000`, () => link), escaped);
}
