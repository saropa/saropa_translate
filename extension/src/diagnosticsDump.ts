/*
 * Save Diagnostics: everything the tool knows, in two files for a person or an AI to debug from.
 *
 * Owner (2027-01-02): "need to be able to dump all the information for debugging to JSON or markdown or both. And I
 * mean ALL!"
 *
 *   <data folder>/reports/<day>/<time>_diagnostics.json  everything, complete
 *   <data folder>/reports/<day>/<time>_diagnostics.md    the same sections to read: what failed first, long lists shortened
 *
 * The caller (extension.ts) hands over named parts, each read on its own, and the folders whose files belong in it.
 * A part that throws is written as its error and the rest goes on: a broken tool is when this file is needed.
 *
 * Nothing is left out in silence. What the JSON does not hold (a key store, a model, the middle of a huge file) is
 * listed in it with the reason. Keys and secrets are replaced everywhere (logFile.redact), in names, texts and files.
 *
 * Contacts-size projects hold several hundred thousand rows, so the JSON is written piece by piece: it is never one
 * string, and the editor's extension process gets a turn after every piece.
 *
 * No vscode import, so the unit tests run it on real folders.
 */
import * as fs from "node:fs";
import * as path from "node:path";
import { StringDecoder } from "node:string_decoder";

import { LOG_SUFFIX, logPath, redact, secretVariables, stripAnsi } from "./logFile";

/** The layout version of the JSON file, raised when its shape changes. */
export const DUMP_VERSION = 1;
/** What both file names carry; files with it are never read into a later dump. */
export const DUMP_NAME = "diagnostics";

/** One named section of the dump. `read` may throw or reject: the section then holds the error. */
export interface DumpPart {
  id: string;
  title: string;
  read(): unknown;
}

/** A folder whose files belong in the dump, and what it is. */
export interface DumpFolder {
  role: string;
  folder: string;
}

/** What to save and where. */
export interface DumpRequest {
  /** The reports folder that takes the two files. */
  reports: string;
  now: Date;
  /** The environment, whose secret-named values are removed from every text. */
  env: Record<string, string | undefined>;
  parts: readonly DumpPart[];
  folders: readonly DumpFolder[];
  /** Single files outside the folders (VS Code's own log of the extension process). */
  files?: readonly DumpFolder[];
  /** What is being read now, for the progress line. */
  onStep?(title: string): void;
}

/** What was saved. */
export interface DumpResult {
  json: string;
  markdown: string;
  /** Titles of the sections that could not be read; their errors are in both files. */
  failed: string[];
  /** Files whose text is in the JSON. */
  files: number;
}

/** One file of a folder, as the dump lists it. */
interface FoundFile {
  role: string;
  path: string;
  size: number;
  modified: string;
  /** Why its text is not in the dump; absent when it is. */
  leftOut?: string;
}

/** A folder listed as a whole: models and libraries are thousands of files that explain nothing one by one. */
interface FoundFolder {
  role: string;
  path: string;
  files: number;
  bytes: number;
  leftOut: string;
}

/** Endings of files that hold text a reader can use. */
const TEXT = new Set([".json", ".jsonl", ".ndjson", ".log", ".txt", ".md", ".yaml", ".yml", ".csv", ".tsv", ".toml", ".ini",
  ".cfg", ".lock", ".pid", ".html", ".out", ".err", ""]);
/** Folders with programs, models or copies of the project's own files. */
const BULK = new Set(["models", "nvidia", "llamacpp", "bin", "engines", "backups", "node_modules", "__pycache__", ".git", ".venv", "venv"]);
/** Files that hold secrets: their text is never read, whatever their ending. */
const SECRET_FILE = /(^|[._-])(keys?\.dpapi|credentials?|secrets?)([._-]|$)|\.(dpapi|key|pem|pfx|p12)$|^\.env/i;
/** Names of values that are secrets ("token", "api_key", "apiKey"); "key" alone is the ID of a text and stays. */
const SECRET_VALUE = /(^|[_-])(api[_-]?key|auth[_-]?key|token|secret|password|credentials?|authorization|cookie)$|(ApiKey|AuthKey|Token|Secret|Password)$|^apiKey$/;
/** A user name and password inside an address. */
const URL_LOGIN = /(\b[a-z][a-z0-9+.-]*:\/\/)[^\s/@:"']+(?::[^\s/@"']*)?@/gi;
/** A file up to this size is in the JSON in full; of a longer one its first and last part. */
const FILE_MAX = 64 * 1024 * 1024;
const FILE_HEAD = 8 * 1024 * 1024;
/** Write to the disk, and let the editor work, after this many characters. */
const PIECE = 512 * 1024;
/** A list this long that was already written is written as a pointer to the first place. */
const SHARED_LIST = 20;
/** The Markdown file's limits; each cut says how much is left out and that the JSON has it. */
/** List lengths tried in turn until a section is at most MD_PART characters, so an AI can read the whole file at once. */
const MD_LISTS = [15, 6, 3];
const MD_PART = 8000;
const MD_TEXT = 600;
const MD_DEPTH = 7;
const MD_LOGS = 12;
const MD_LOG_LINES = 80;

/** Remove secrets and color codes from a text of the dump. */
export function cleanText(text: string, env: Record<string, string | undefined> = {}): string {
  return redact(stripAnsi(text), env).replace(URL_LOGIN, "$1[removed]@");
}

/** The words of an error, with its stack: this file is for debugging. */
function errorOf(err: unknown): { error: string; stack?: string } {
  const e = err as { message?: unknown; stack?: unknown } | null | undefined;
  return { error: String(e?.message || err), ...(e?.stack ? { stack: String(e.stack) } : {}) };
}

/** A value as plain data: what JSON has no form for (a Map, an Error, a date) becomes what it holds. */
function plain(value: unknown): unknown {
  if (typeof value === "bigint" || typeof value === "symbol") {
    return String(value);
  }
  if (typeof value === "number" && !Number.isFinite(value)) {
    return String(value);
  }
  if (!value || typeof value !== "object") {
    return value;
  }
  if (value instanceof Error) {
    return { ...value, ...errorOf(value) };
  }
  if (value instanceof Map) {
    return Object.fromEntries([...value].map(([k, v]) => [String(k), v]));
  }
  if (value instanceof Set) {
    return [...value];
  }
  const own = value as { toJSON?: unknown };
  return typeof own.toJSON === "function" ? (own.toJSON as () => unknown)() : value;
}

/** Whether a value has no members of its own. */
function isLeaf(value: unknown): boolean {
  return !value || typeof value !== "object";
}

/**
 * The JSON text of any value, in pieces. Every member of a list or object with members of its own is on its own line,
 * so the file can be searched line by line. `seen` maps each long list and each open object to where it was written:
 * the same rows are in a check's result and on two screens, and a circle would never end.
 */
export function* jsonPieces(raw: unknown, clean: (text: string) => string, at: string, seen: Map<object, string> = new Map(),
  indent = "", open: Set<object> = new Set()): Generator<string> {
  let value: unknown;
  try {
    value = plain(raw);
  } catch (err) {
    value = errorOf(err);
  }
  if (typeof value === "string") {
    yield JSON.stringify(clean(value));
    return;
  }
  if (isLeaf(value)) {
    // undefined and functions have no JSON form; null keeps the file valid.
    yield JSON.stringify(typeof value === "function" || value === undefined ? null : value);
    return;
  }
  const source = raw as object;
  const before = open.has(source) ? seen.get(source) ?? at : Array.isArray(value) && value.length >= SHARED_LIST ? seen.get(source) : undefined;
  if (before !== undefined) {
    yield JSON.stringify({ same_as: before });
    return;
  }
  seen.set(source, at);
  open.add(source);
  const list = Array.isArray(value);
  const entries: [string, unknown][] = [];
  for (const name of Object.keys(value as object)) {
    try {
      const member = (value as Record<string, unknown>)[name];
      if (list || (member !== undefined && typeof member !== "function")) {
        entries.push([name, member]);
      }
    } catch (err) {
      // A getter that throws is a fact about the tool too.
      entries.push([name, errorOf(err)]);
    }
  }
  const flat = entries.every(([, v]) => isLeaf(v));
  const inner = `${indent} `;
  yield list ? "[" : "{";
  for (let i = 0; i < entries.length; i += 1) {
    const [name, member] = entries[i];
    yield `${i ? "," : ""}${flat ? (i ? " " : "") : `\n${inner}`}${list ? "" : `${JSON.stringify(clean(name))}: `}`;
    if (!list && typeof member === "string" && member && SECRET_VALUE.test(name)) {
      yield "\"[removed]\"";
    } else {
      yield* jsonPieces(member, clean, list ? `${at}[${name}]` : `${at}.${name}`, seen, inner, open);
    }
  }
  yield `${flat || !entries.length ? "" : `\n${indent}`}${list ? "]" : "}"}`;
  open.delete(source);
}

/**
 * A short copy of a value for the Markdown file: long lists and texts are cut and say so. Cuts on the way down, so a
 * list of 330,000 rows costs `most`.
 */
export function shorten(raw: unknown, clean: (text: string) => string, most = MD_LISTS[0], depth = 0): unknown {
  let value: unknown;
  try {
    value = plain(raw);
  } catch (err) {
    value = errorOf(err);
  }
  if (typeof value === "string") {
    return value.length > MD_TEXT ? `${clean(value.slice(0, MD_TEXT))}... (${(value.length - MD_TEXT).toLocaleString("en-US")} more characters in the JSON file)` : clean(value);
  }
  if (isLeaf(value)) {
    return value;
  }
  // Also what ends a circle.
  if (depth >= MD_DEPTH) {
    return Array.isArray(value) ? `(a list of ${value.length.toLocaleString("en-US")}, in the JSON file)` : "(more in the JSON file)";
  }
  if (Array.isArray(value)) {
    const rest = value.length - most;
    const shown = value.slice(0, most).map((v) => shorten(v, clean, most, depth + 1));
    return rest > 0 ? [...shown, `... ${rest.toLocaleString("en-US")} more in the JSON file`] : shown;
  }
  const out: Record<string, unknown> = {};
  const names = Object.keys(value as object);
  // An object with one member per text or per file is a list in another form.
  for (const name of names.slice(0, most * 4)) {
    try {
      const member = (value as Record<string, unknown>)[name];
      if (typeof member !== "function") {
        out[clean(name)] = typeof member === "string" && member && SECRET_VALUE.test(name) ? "[removed]" : shorten(member, clean, most, depth + 1);
      }
    } catch (err) {
      out[clean(name)] = errorOf(err);
    }
  }
  if (names.length > most * 4) {
    out["..."] = `${(names.length - most * 4).toLocaleString("en-US")} more in the JSON file`;
  }
  return out;
}

/** A section of the Markdown file: the longest short copy that fits, else the shortest one. */
function summary(data: unknown, clean: (text: string) => string): string {
  let text = "";
  for (const most of MD_LISTS) {
    // The copy is cleaned already.
    text = [...jsonPieces(shorten(data, clean, most), (same) => same, "")].join("");
    if (text.length <= MD_PART) {
      break;
    }
  }
  return text;
}

/** A writer that gathers small pieces and writes big ones. */
class PieceWriter {
  private waiting: string[] = [];
  private length = 0;

  constructor(private readonly handle: fs.promises.FileHandle) {}

  /** Add a piece; true when it is time to flush. */
  add(text: string): boolean {
    this.waiting.push(text);
    this.length += text.length;
    return this.length >= PIECE;
  }

  /** Write what waits. The wait for the disk is also the editor's turn. */
  async flush(): Promise<void> {
    const text = this.waiting.join("");
    this.waiting = [];
    this.length = 0;
    await this.handle.appendFile(text, "utf8");
  }

  /** Write every piece of a generator. */
  async all(pieces: Iterable<string>): Promise<void> {
    for (const piece of pieces) {
      if (this.add(piece)) {
        await this.flush();
      }
    }
  }
}

/** Number and bytes of everything under a folder that is listed as a whole. */
async function measure(folder: string): Promise<{ files: number; bytes: number }> {
  let files = 0;
  let bytes = 0;
  const waiting = [folder];
  while (waiting.length) {
    const dir = waiting.pop()!;
    for (const entry of await fs.promises.readdir(dir, { withFileTypes: true }).catch(() => [])) {
      const file = path.join(dir, entry.name);
      if (entry.isDirectory()) {
        waiting.push(file);
      } else {
        files += 1;
        bytes += await fs.promises.lstat(file).then((s) => s.size, () => 0);
      }
    }
  }
  return { files, bytes };
}

/** Why a file's text stays out, or undefined when it belongs in. */
function whyOut(name: string): string | undefined {
  if (SECRET_FILE.test(name)) {
    return "holds keys or secrets";
  }
  // Each dump would hold all earlier ones.
  if (new RegExp(`_${DUMP_NAME}(_\\d+)?\\.(json|md)$`).test(name)) {
    return "an earlier diagnostics file";
  }
  return TEXT.has(path.extname(name).toLowerCase()) ? undefined : "not a text file";
}

/** Every file under the folders, newest first, and the bulk folders. A link is never followed out of its folder. */
async function findFiles(request: DumpRequest): Promise<{ files: FoundFile[]; bulk: FoundFolder[]; problems: { path: string; error: string }[] }> {
  const files: FoundFile[] = [];
  const bulk: FoundFolder[] = [];
  const problems: { path: string; error: string }[] = [];
  // The project's reports folder can be inside another listed folder; each file is read once.
  const seen = new Set<string>();
  /** List one file, unless it was listed already. */
  async function addFile(role: string, file: string): Promise<void> {
    if (seen.has(file)) {
      return;
    }
    seen.add(file);
    try {
      const stat = await fs.promises.lstat(file);
      const leftOut = stat.isFile() ? whyOut(path.basename(file)) : "not a plain file";
      files.push({ role, path: file, size: stat.size, modified: stat.mtime.toISOString(), ...(leftOut ? { leftOut } : {}) });
    } catch (err) {
      problems.push({ path: file, error: String((err as Error).message) });
    }
  }
  for (const { role, folder } of request.folders) {
    const waiting = [folder];
    while (waiting.length) {
      const dir = waiting.pop()!;
      let entries: fs.Dirent[];
      try {
        entries = await fs.promises.readdir(dir, { withFileTypes: true });
      } catch (err) {
        // A folder that is not there is worth knowing too.
        problems.push({ path: dir, error: String((err as Error).message) });
        continue;
      }
      for (const entry of entries) {
        const file = path.join(dir, entry.name);
        if (!entry.isDirectory()) {
          await addFile(role, file);
        } else if (BULK.has(entry.name.toLowerCase())) {
          if (!seen.has(file)) {
            seen.add(file);
            bulk.push({ role, path: file, ...await measure(file), leftOut: "programs, models or copies; only counted" });
          }
        } else {
          waiting.push(file);
        }
      }
    }
  }
  for (const { role, folder } of request.files ?? []) {
    await addFile(role, folder);
  }
  files.sort((a, b) => (a.modified < b.modified ? 1 : a.modified > b.modified ? -1 : 0));
  return { files, bulk, problems };
}

/** The lines of a part of a file, read in pieces; a line's own end is not part of it. */
async function* linesOf(file: string, start: number, end: number): AsyncGenerator<string> {
  if (end <= start) {
    return;
  }
  const decoder = new StringDecoder("utf8");
  let rest = "";
  for await (const chunk of fs.createReadStream(file, { start, end: end - 1, highWaterMark: PIECE })) {
    const lines = (rest + decoder.write(chunk as Buffer)).split("\n");
    rest = lines.pop()!;
    for (const line of lines) {
      yield line.endsWith("\r") ? line.slice(0, -1) : line;
    }
  }
  rest += decoder.end();
  if (rest) {
    yield rest;
  }
}

/** Write one file's facts and its text, line by line. */
async function writeFileText(out: PieceWriter, file: FoundFile, clean: (text: string) => string): Promise<void> {
  out.add(JSON.stringify({ ...file, path: clean(file.path) }).slice(0, -1));
  if (file.leftOut) {
    out.add("}");
    return;
  }
  const whole = file.size <= FILE_MAX;
  const tail = file.size - (FILE_MAX - FILE_HEAD);
  out.add(whole ? "" : `, "left_out_bytes": ${tail - FILE_HEAD}, "left_out_why": "longer than 64 MB; the first 8 MB and the last 56 MB are here"`);
  out.add(", \"lines\": [");
  let first = true;
  let error: string | null = null;
  try {
    for (const [start, end] of whole ? [[0, file.size]] : [[0, FILE_HEAD], [tail, file.size]]) {
      for await (const line of linesOf(file.path, start, end)) {
        if (out.add(`${first ? "" : ","}\n   ${JSON.stringify(clean(line))}`)) {
          await out.flush();
        }
        first = false;
      }
    }
  } catch (err) {
    // A file another program holds or that went away: its lines so far stay, with the reason they end.
    error = String((err as Error).message);
  }
  out.add(`]${error ? `, "error": ${JSON.stringify(clean(error))}` : ""}}`);
}

/** A block of text in Markdown, with a fence longer than any in the text. */
function block(text: string, kind = ""): string {
  const longest = Math.max(2, ...(text.match(/`+/g) ?? []).map((run) => run.length));
  const fence = "`".repeat(longest + 1);
  return `${fence}${kind}\n${text}\n${fence}\n`;
}

/** The last lines of a file, for the Markdown. */
async function lastLines(file: FoundFile, clean: (text: string) => string): Promise<string> {
  const lines: string[] = [];
  // Long lines are cut, so 256 KB always holds the lines shown.
  for await (const line of linesOf(file.path, Math.max(0, file.size - 256 * 1024), file.size)) {
    lines.push(line);
  }
  return lines.slice(-MD_LOG_LINES).map((line) => clean(line.length > MD_TEXT ? `${line.slice(0, MD_TEXT)}...` : line)).join("\n");
}

/** One thing that went wrong, for the top of the Markdown file. */
export interface DumpTrouble {
  what: string;
  at?: string;
  why: string;
}

/** The part with this id is a list of DumpTrouble and is written first in the Markdown file. */
export const TROUBLE_PART = "what_failed";

/**
 * Save everything. Throws only when a file cannot be written at all (a full disk); a part or file that cannot be read
 * is written as its error.
 */
export async function saveDiagnostics(request: DumpRequest): Promise<DumpResult> {
  // logPath makes the day folder and reserves a free name, so two dumps in one second never share a file.
  const reserved = logPath(request.reports, DUMP_NAME, request.now);
  const stem = reserved.slice(0, -LOG_SUFFIX.length);
  const json = `${stem}.json`;
  const markdown = `${stem}.md`;
  await fs.promises.rm(reserved, { force: true });
  // Measured: with all of process.env read for each of 200,000 texts this took a minute; its secrets alone, and each
  // short text (names, languages, states repeat on every row) cleaned once, take a second or two.
  const secrets = secretVariables(request.env);
  const known = new Map<string, string>();
  const clean = (text: string): string => {
    if (text.length > 40) {
      return cleanText(text, secrets);
    }
    let done = known.get(text);
    if (done === undefined) {
      done = cleanText(text, secrets);
      if (known.size < 50_000) {
        known.set(text, done);
      }
    }
    return done;
  };
  const failed: string[] = [];
  const parts: string[] = [];
  let trouble: DumpTrouble[] = [];
  const handle = await fs.promises.open(json, "w");
  let found: Awaited<ReturnType<typeof findFiles>>;
  try {
    const out = new PieceWriter(handle);
    out.add(`{\n"format": "saropa-translate-diagnostics", "version": ${DUMP_VERSION}, "saved_at": ${JSON.stringify(request.now.toISOString())},\n`
      + `"markdown": ${JSON.stringify(clean(markdown))},\n"parts": {`);
    const seen = new Map<object, string>();
    for (const [i, part] of request.parts.entries()) {
      request.onStep?.(part.title);
      let body: Record<string, unknown>;
      try {
        const data = await part.read();
        body = { title: part.title, data };
        if (part.id === TROUBLE_PART && Array.isArray(data)) {
          trouble = data as DumpTrouble[];
        } else {
          parts.push(`## ${part.title}\n\n${block(summary(data, clean), "json")}`);
        }
      } catch (err) {
        failed.push(part.title);
        body = { title: part.title, ...errorOf(err) };
        parts.push(`## ${part.title}\n\nThis section could not be read.\n\n${block(clean(String(body.stack ?? body.error)))}`);
      }
      out.add(`${i ? "," : ""}\n${JSON.stringify(part.id)}: `);
      await out.all(jsonPieces(body, clean, `parts.${part.id}`, seen));
      await out.flush();
    }
    request.onStep?.("Files");
    found = await findFiles(request);
    out.add("\n},\n\"folders_counted\": ");
    await out.all(jsonPieces(found.bulk, clean, "folders_counted"));
    out.add(",\n\"files_not_read\": ");
    await out.all(jsonPieces(found.problems, clean, "files_not_read"));
    out.add(",\n\"files\": [");
    for (const [i, file] of found.files.entries()) {
      out.add(`${i ? "," : ""}\n  `);
      await writeFileText(out, file, clean);
      await out.flush();
    }
    out.add("\n]\n}\n");
    await out.flush();
  } finally {
    await handle.close();
  }
  const kept = found.files.filter((f) => !f.leftOut);
  const logs: string[] = [];
  // The newest logs are about what just happened; the errors log is always shown.
  const chosen = [...kept.filter((f) => path.basename(f.path) === "errors.log"),
    ...kept.filter((f) => path.extname(f.path) === LOG_SUFFIX && path.basename(f.path) !== "errors.log").slice(0, MD_LOGS)];
  for (const file of chosen) {
    const text = await lastLines(file, clean).catch((err) => `(not read: ${String((err as Error).message)})`);
    logs.push(`### ${clean(file.path)}\n\n${block(text)}`);
  }
  const rows = found.files.slice(0, 200).map((f) => `- ${clean(f.path)} (${f.size.toLocaleString("en-US")} bytes, ${f.modified}${f.leftOut ? `; text not included: ${f.leftOut}` : ""})`);
  const more = found.files.length - rows.length;
  await fs.promises.writeFile(markdown, [
    "# Saropa Translate diagnostics\n",
    `Saved ${request.now.toISOString()}. Keys and secrets are replaced with a marker.\n`,
    `This file is the short form. Everything, complete, is in:\n\n${block(clean(json))}`,
    "## What failed\n",
    trouble.length ? `${trouble.map((x) => `- **${clean(x.what)}**${x.at ? ` (${x.at})` : ""}: ${clean(x.why).replace(/\s*\n\s*/g, " ")}`).join("\n")}\n` : "Nothing the tool knows of.\n",
    ...(failed.length ? [`These sections could not be read: ${failed.join(", ")}.\n`] : []),
    ...parts,
    `## Newest logs\n\nThe last ${MD_LOG_LINES} lines of each. The JSON file has every log in full.\n`,
    ...logs,
    `## Files\n\n${found.files.length.toLocaleString("en-US")} files, ${kept.length.toLocaleString("en-US")} of them with their text in the JSON file.\n`,
    ...(rows.length ? [`${rows.join("\n")}\n`] : []),
    ...(more > 0 ? [`${more.toLocaleString("en-US")} more are listed in the JSON file.\n`] : []),
  ].join("\n"), "utf8");
  return { json, markdown, failed, files: kept.length };
}
