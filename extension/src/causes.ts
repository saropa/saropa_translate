/*
 * The words and the fix of every failure cause (contract C-A, "Failure cause"; codes from
 * scripts/.shared/hub/causes.py, catalog in docs/analysis/run_failure_causes.md).
 *
 * The one place a cause is turned into a plain statement, a fix sentence and, where a screen can help,
 * one button. Why one place: a failed run showed only "The run did not finish" and a log path; each
 * screen now gets the same words for the same cause from the run service or its check result.
 *
 * No vscode import: used by the run service, the screen host, tab controllers and their tests.
 */
import * as fs from "fs";
import * as path from "path";

import { CheckKind, CheckResult } from "./checks/types";
import { redact } from "./logFile";
import { Cause, Refusal } from "./progressLine";
import { START_OLLAMA_OP, StartOllamaData, canStartOllama, startOllamaKey } from "./screens/ollamaStart";
import { TabId } from "./screens/protocol";
import { Translate } from "./types";

/** The one button that helps with a cause. `file` is a path the screen never sees (it gets a token). */
export interface Fix {
  /** The button's own label, verb first. */
  label: string;
  /** Open this Saropa tab. */
  tab?: TabId;
  /** Or run this allowed screen command (protocol.SCREEN_COMMANDS). */
  command?: string;
  /** Or open this file; relative paths are inside the open project. */
  file?: string;
  line?: number;
  /** Or put this command on the clipboard: a shell command is never part of a failure's sentence (guide 7.15). */
  copy?: string;
  /** The copied text is a file's path: the screen draws the icon-only Copy Path button, never a text label (owner rule). */
  isPath?: true;
  /**
   * Or act in place (screens/ollamaStart.ts START_OLLAMA_OP): the screen gets a one-click token, so the
   * fix runs where the cause is shown instead of sending the person to another tab (owner bug report).
   */
  op?: string;
  /** The button used instead when the screen cannot act in place (no token store, no start command). */
  fallback?: Fix;
  /** The language whose file `file` is (Remove Duplicate Texts): its row shows the result and Undo. */
  locale?: string;
  /** The languages a run left out (Fix and Translate). */
  locales?: string[];
}

/**
 * The op of Remove Duplicate Texts (owner bug report, contacts): `duplicate_keys <project> --file F --apply`, run in
 * place by the tab that shows the problem, whose confirm() handles the token (screens/duplicates.ts). Translate puts
 * the result and Undo on the language's row; Problems in the Repairs needed card or its action bar. Anywhere else
 * the fix falls back to Open File.
 */
export const REMOVE_DUPLICATES_OP = "removeDuplicates";

/** The tabs that act on a Remove Duplicate Texts token themselves; elsewhere the fallback stands in. */
export const REMOVE_DUPLICATES_TABS: ReadonlySet<TabId> = new Set<TabId>(["translate", "problems"]);

/** What a Remove Duplicate Texts token carries back to the Translate tab's confirm(): the file and its language. */
export interface RemoveDuplicatesData {
  kind: "removeDuplicates";
  file: string;
  locale: string | null;
}

/** True for the data of a Remove Duplicate Texts token. */
export function isRemoveDuplicates(data: unknown): data is RemoveDuplicatesData {
  return !!data && typeof data === "object" && (data as { kind?: unknown }).kind === REMOVE_DUPLICATES_OP
    && typeof (data as { file?: unknown }).file === "string";
}

/** Prefix of the one-click keys of Remove Duplicate Texts; the Translate tab maps it to the language's row. */
export const REMOVE_DUPLICATES_KEY_PREFIX = `${REMOVE_DUPLICATES_OP}:`;

/**
 * The one-click key of a Remove Duplicate Texts button: one per file, so two buttons for one file (the row and the
 * failure card) share one token and never make each other's click stale. The language rides along for the anchor.
 */
export function removeDuplicatesKey(file: string, locale: string | null): string {
  return `${REMOVE_DUPLICATES_KEY_PREFIX}${locale ?? ""}:${file}`;
}

/** The language a Remove Duplicate Texts key names ("" when unknown), for the run slot of its row. */
export function removeDuplicatesLocale(key: string): string {
  const rest = key.slice(REMOVE_DUPLICATES_KEY_PREFIX.length);
  return rest.slice(0, Math.max(0, rest.indexOf(":")));
}

/**
 * The op of Resolve Conflict (owner bug report, contacts' app_bn.arb): `resolve_conflict <project> --file F --apply`,
 * run in place by a tab whose confirm() handles the token (screens/conflicts.ts). The key and data live here, not in
 * conflicts.ts, so the cause's button on a skipped language's row (Translate) and the file's own card (Problems)
 * issue and redeem the same token.
 */
export const RESOLVE_CONFLICT_OP = "resolveConflict";

/** The tabs that act on a Resolve Conflict token themselves; elsewhere Open File stands in. */
export const RESOLVE_CONFLICT_TABS: ReadonlySet<TabId> = new Set<TabId>(["translate", "problems"]);

/** The one-click key prefix of a Resolve Conflict button: one per file, so the token names the file it fixes. */
export const RESOLVE_CONFLICT_KEY_PREFIX = `${RESOLVE_CONFLICT_OP}:`;

/** What a Resolve Conflict token carries back to the controller's confirm(). */
export interface ResolveConflictData {
  kind: "resolveConflict";
  file: string;
  locale: string | null;
}

/** True for the data of a Resolve Conflict token. */
export function isResolveConflict(data: unknown): data is ResolveConflictData {
  return !!data && typeof data === "object" && (data as { kind?: unknown }).kind === RESOLVE_CONFLICT_OP
    && typeof (data as { file?: unknown }).file === "string";
}

/**
 * The one-click key of one file's button: one per file, so the row and the file's card share one token. The language
 * rides along (like Remove Duplicate Texts) so Translate can open the result on that language's row.
 */
export function resolveConflictKey(file: string, locale: string | null): string {
  return `${RESOLVE_CONFLICT_KEY_PREFIX}${locale ?? ""}:${file}`;
}

/** The file a Resolve Conflict key names (a path may hold colons; the language never does), for the file's own card. */
export function resolveConflictFile(key: string): string {
  const rest = key.slice(RESOLVE_CONFLICT_KEY_PREFIX.length);
  return rest.slice(rest.indexOf(":") + 1);
}

/** The language a Resolve Conflict key names ("" when unknown), for the run slot of its row. */
export function resolveConflictLocale(key: string): string {
  const rest = key.slice(RESOLVE_CONFLICT_KEY_PREFIX.length);
  return rest.slice(0, Math.max(0, rest.indexOf(":")));
}

/** The op of Fix and Translate: settle the project's language lists, then translate the languages a run left out. */
export const FIX_LISTS_OP = "fixLists";
/** The one-click key prefix of a Fix and Translate button; the languages (or the job) follow. */
export const FIX_LISTS_KEY_PREFIX = `${FIX_LISTS_OP}:`;

/** What a Fix and Translate token carries back to the controller's confirm(); `jobId` only from an Activity row. */
export interface FixListsData {
  kind: "fixLists";
  locales: string[];
  jobId?: string;
}

/** True for the data of a Fix and Translate token. */
export function isFixLists(data: unknown): data is FixListsData {
  const d = data as Partial<FixListsData> | null;
  return !!d && typeof d === "object" && d.kind === FIX_LISTS_OP && Array.isArray(d.locales) && d.locales.length > 0;
}

/** A cause as a card says it. */
export interface CauseText {
  code: string;
  /** What happened, one plain sentence. */
  line: string;
  /** What clears it, one plain sentence; never empty. */
  fix: string;
  action?: Fix;
}

/** The button a screen draws: a file has become a token (Fix without its path). */
export interface ScreenFix {
  label: string;
  tab?: TabId;
  command?: string;
  ref?: string;
  /** A command the button copies. */
  copy?: string;
  /** The copied text is a file's path (Fix.isPath): drawn as the icon-only Copy Path button. */
  isPath?: true;
  /** A one-click token: the screen sends it back as a confirm from a real click (Start Ollama in place). */
  token?: string;
  /** Why the last click on this button started nothing, shown under it; absent otherwise. */
  note?: string;
  /** The run slot (data-anchor) the screen draws under this button, for a card that has none of its own. */
  slot?: string;
}

/** Causes that explain a run that ended well: shown with a successful run too. */
// languages_skipped (owner bug report, contacts): a run that left out a language whose file cannot be read ended well
// for the others; the notice names the skipped languages and the fix, so the error is never hidden behind "done".
export const NOTICE_CODES: ReadonlySet<string> = new Set(["all_held", "writes_refused", "plural_number_held", "plural_singular_held", "repeated_words_held", "second_tries_held", "second_tries",
  "none_included", "none_registered", "languages_skipped", "run_cleanup", "files_checked"]);

/**
 * Notices of a run that ended well and did none of its work (`scan` with no project chosen). Why: the exit code
 * is 0, so the screens said "Every project was checked." and drew a green bar; these are shown as attention.
 */
export const NOTHING_DONE_CODES: ReadonlySet<string> = new Set(["none_included", "none_registered"]);

/**
 * Notices that say something about a run that ended well and nothing about why a run failed. Fix (owner-approved
 * hardening): a failed run with no cause of its own (a crash, a killed child) showed "texts were not sent again"
 * as the reason it failed, because that notice was the last cause the tool had sent. A failure never picks these.
 */
// duplicates_fixed (owner decision): a file a run fixed before translating; the tab places it on its language with Undo
// (duplicates.ts fixedFromCauses), and it is never the reason a run failed.
// placeholders_cleaned (owner ruling D5): a run removed placeholders the English text no longer uses from the ARB language
// files, at its start or end; the tab places it on the first cleaned language with the one Undo of the pass
// (duplicates.ts cleanedFromCauses), and it is never the reason a run failed.
// files_checked (owner request): a run or Repair checked the JSON language files and formatted some
// (hub.write.json_format); the tab places the formatted files on the first language with the pass's one Undo
// (duplicates.ts formattedFromCauses), and it is never the reason a run failed.
// locales_registered (owner ruling): a run added new languages to the project's own language lists before translating
// (hub.write.locale_register), with one backup for the pass; it is never the reason a run failed.
// run_tally (TALLY_CODE): counts of a run that finished or paused, never a reason; NOTICE_CODES leaves it out too, so a
// clean run never shows it as a notice either.
export const SUCCESS_ONLY_CODES: ReadonlySet<string> = new Set(["plural_number_held", "plural_singular_held", "repeated_words_held", "second_tries_held", "second_tries", "none_included", "none_registered",
  "languages_skipped", "duplicates_fixed", "placeholders_cleaned", "locales_registered", "rules_written", "run_tally", "run_cleanup", "files_checked"]);

/**
 * The cause line of one language's counts in a translation run or redo that finished or paused (hub cli.run
 * _report_tally): facts `locale`, `written`, `held`, `failed`. The run service adds them up per language over every
 * part (RunState.tally); the finish notification and its Show Details read them. Not worded: it is data, not a cause.
 */
export const TALLY_CODE = "run_tally";

/** Longest error detail put on a card; the log keeps the rest. */
const MAX_DETAIL = 200;
/** The project settings file's own name for the unused-text check of one entry; shown as written, never translated. */
const UNUSED_CHECK_SETTING = "key_scan.enabled";
const MIB = 1024 ** 2;

/**
 * One error line made readable: secrets removed, the exception's dotted class path and the console's
 * "translate.py: error:" lead dropped, bounded. Empty when there is nothing to say.
 */
export function cleanDetail(text: string): string {
  return redact(text).replace(/^\s*translate\.py[^:]*: error:\s*/, "")
    .replace(/^\s*(?:[A-Za-z_]\w*\.)*[A-Z]\w*(?:Error|Exception|Refused|Unavailable):\s*/, "")
    .trim().slice(0, MAX_DETAIL);
}

/** A tool's line closed with a period, so the sentence after it does not run into it. Empty stays empty. */
export function ended(text: string): string {
  return text && !/[.!?]$/.test(text) ? `${text}.` : text;
}

/**
 * The words a thrown value carries; empty when it carries none. Anything can be thrown, so an object is
 * read field by field and never turned into text itself: that gave "[object Object]" on screen.
 */
export function thrownText(err: unknown): string {
  // A thrown string or number is its own message; null, undefined and the like say nothing.
  if (!err || typeof err !== "object") {
    return String(err || "");
  }
  const { message, error, reason, code } = err as { message?: unknown; error?: unknown; reason?: unknown; code?: unknown };
  // Best first: the message, then the fields other libraries use for it, then a named code ("EACCES").
  // `error` may itself be an object with the message inside ({ error: { message } }).
  const nested = (error as { message?: unknown } | null | undefined)?.message;
  const found = [message, error, nested, reason, code].find((v): v is string => typeof v === "string" && !!v.trim());
  return found ?? "";
}

/**
 * What a thrown error becomes on a row: its first line, cleaned, after "The action did not finish".
 * The full error still goes to the extension log at the call site.
 */
export function thrownReason(t: Translate, err: unknown): string {
  // Only the first line: later lines of a thrown error are stack or context, which stay in the log.
  // Trimmed first, so a message that opens with a line break is not read as empty.
  const first = thrownText(err).trim().split(/\r?\n/)[0];
  const detail = ended(cleanDetail(first));
  return detail ? t("The action did not finish: {detail}", { detail }) : t("The action did not finish.");
}

/** A refused model load in the shape of a cause, so one function words both. */
export function causeOfRefusal(r: Refusal): Cause {
  const facts: Cause["facts"] = { model: r.model };
  if (r.needBytes !== undefined && r.freeBytes !== undefined) {
    facts.need_bytes = r.needBytes;
    facts.free_bytes = r.freeBytes;
  }
  // Only a list that covers the shortfall is worth naming.
  if (r.apps?.length && r.appsEnough) {
    facts.apps = r.apps.map((a) => `${a.name} (${Math.round(a.bytes / MIB)} MB)`).join(", ");
  }
  return { code: r.code, facts };
}

/**
 * The one cause of a run that ended: a refused load (the most exact), else the last known cause the
 * tool sent, else the last unknown one. Undefined when the tool sent none.
 */
export function pickCause(causes: readonly Cause[], refusals: readonly Refusal[] = []): Cause | undefined {
  if (refusals.length) {
    return causeOfRefusal(refusals[0]);
  }
  const known = causes.filter((c) => c.code !== "unknown");
  return known.length ? known[known.length - 1] : causes[causes.length - 1];
}

/**
 * Words and fix for a cause. *here* is the tab that shows it: a button that would only open the same
 * tab is left out, since the fix sentence already says what to press there.
 */
export function causeText(t: Translate, cause: Cause, here?: TabId): CauseText {
  const f = cause.facts;
  const word = (name: string) => (typeof f[name] === "string" ? (f[name] as string) : "");
  // Every sentence that quotes the detail ends with it, so the detail brings its own period.
  const raw = cleanDetail(word("detail"));
  const detail = ended(raw);
  const file = word("file");
  const model = word("model");
  const open = (tab: TabId, label: string): Fix => ({ label, tab });
  const engines = () => open("engines", t("Open Engine"));
  // Model choice, sizes and downloads live on Setup > Models; Engine keeps only the runtime (Ollama, llama.cpp, keys).
  const models = () => open("benchmark", t("Open Models"));
  const settings = () => open("settings", t("Open Settings"));
  // Allow Changes is on Setup > Project Settings (the sentences name it), not on PC Settings.
  const projectSettings = () => open("projectSettings", t("Open Project Settings"));
  const problems = () => open("problems", t("Open Problems"));
  const openFile = (): Fix | undefined => (file ? { label: t("Open File"), file,
    ...(typeof f.line === "number" ? { line: f.line } : {}) } : undefined);
  const made = (line: string, fix: string, action?: Fix): CauseText => ({
    code: cause.code, line, fix, ...(action && (action.file || action.tab !== here || !action.tab) ? { action } : {}),
  });
  // Detail may be missing; a sentence ending in a bare colon would say nothing.
  const withDetail = (plain: string, detailed: string) => (detail ? detailed : plain);
  const again = t("Then try again.");
  const then = (fix: string) => `${fix} ${again}`;
  switch (cause.code) {
    case "ollama_not_installed":
      return made(t("Ollama is not installed on this PC."), then(t("Install it on [This PC > Engine](tab:engines).")), engines());
    case "ollama_not_running":
      // Fix (owner bug report): the card said "Start it on Setup > Engine" and offered Open Engine, so a
      // blocked run made the person navigate away to press Start. The button now starts Ollama in place;
      // Open Engine remains only where the screen cannot start it (no start command on this PC).
      // The sentence names the act, not a place: it reads true beside Start Ollama and beside Open Engine.
      // Fix (review): on the Engine tab a PC with no start command gets no button at all, so there the
      // sentence points at the Ollama step, which holds the button or the way to start it by hand.
      return made(t("Ollama is not running."), then(here === "engines" ? t("Start Ollama in [the Ollama step](here:step-ollama).") : t("Start Ollama.")),
        // On the Engine tab the fallback would only reopen the tab it is on, so there is none there.
        { label: t("Start Ollama"), op: START_OLLAMA_OP, ...(here === "engines" ? {} : { fallback: engines() }) });
    case "ollama_no_answer":
      // The start ran and the server stayed silent: the same in-place button starts it again.
      return made(t("Ollama was started but did not answer."), t("Start it from its app, then press Start Ollama again."),
        { label: t("Start Ollama"), op: START_OLLAMA_OP, ...(here === "engines" ? {} : { fallback: engines() }) });
    case "ollama_timeout":
      return made(t("Ollama did not answer in time."), then(t("Quit Ollama and start it again.")), engines());
    case "ollama_server_error":
      return made(t("Ollama failed while it was working."), then(t("Quit Ollama and start it again.")), engines());
    case "ollama_error":
      return made(withDetail(t("Ollama refused the request."), t("Ollama refused the request: {detail}", { detail })),
        then(t("Check the model on [This PC > Models](tab:benchmark).")), models());
    case "ollama_too_old":
      // Ollama refused a model that needs a newer Ollama (hub causes.is_version_refusal). Ollama's own words
      // carry the versions, so they are kept. On Setup > Engine the error's card looks up the newest Ollama by
      // itself and offers Update Ollama there, so no button here would only reopen the tab it is on.
      return made(withDetail(t("Ollama is too old for this model."), t("Ollama is too old for this model: {detail}", { detail })),
        t("Update Ollama, then download again."), engines());
    case "out_of_memory":
      return made(t("Memory ran out while the model was working."),
        // Fix: "choose a smaller model" named no place; the Models tab is where Use This Model makes the choice, so it is linked.
        then(t("Close apps that use the graphics card, or choose a smaller model on [This PC > Models](tab:benchmark).")), engines());
    case "vram": {
      const need = f.need_bytes;
      const free = f.free_bytes;
      const apps = word("apps");
      // Rounded up, so freeing the stated amount is always enough.
      const short = typeof need === "number" && typeof free === "number" ? Math.ceil((need - free) / MIB) : null;
      const fix = short === null ? t("Close apps that use the graphics card, such as browsers.")
        : apps ? t("Free {short} MB or more: close {apps}.", { short, apps })
          : t("Free {short} MB or more: close apps that use the graphics card, such as browsers.", { short });
      return made(t("{model} was not loaded: too little free graphics memory.", { model }), then(fix));
    }
    case "vram_unknown":
      return made(t("{model} was not loaded: free graphics memory could not be read.", { model }),
        then(t("Restart the PC, or reinstall the NVIDIA driver.")));
    case "not_pulled":
      return made(t("{model} is not downloaded.", { model }), then(t("Download it on [This PC > Models](tab:benchmark).")), models());
    case "not_resident": {
      // Needed against free, when the tool measured them (Compare Models and a run both can).
      const need = typeof f.need_bytes === "number" ? f.need_bytes : null;
      const free = typeof f.free_bytes === "number" ? f.free_bytes : null;
      if (need === null || free === null) {
        return made(t("{model} did not fit fully on the graphics card.", { model }),
          then(t("Close apps that use the graphics card, such as browsers.")));
      }
      const gib = (n: number) => (n / (MIB * 1024)).toFixed(1);
      // Rounded up, so freeing the stated amount is always enough.
      const short = Math.ceil((need - free) / MIB);
      return made(t("{model} needs {need} GB of graphics memory; the card had room for {free} GB.", { model, need: gib(need), free: gib(free) }),
        then(t("Free {short} MB or more: close apps that use the graphics card, such as browsers.", { short })));
    }
    case "ram": {
      // A llama.cpp model refused for too little free system memory (hub NotEnoughRam). Fix (owner: "again not
      // useful errors"): it read as load_failed, which blamed Ollama. Now: needed vs free, the apps to close when
      // known, and the smaller size that fits now; the size is chosen on Setup > Models, so that is the button.
      const gbOf = (n: unknown) => (typeof n === "number" ? (n / 1e9).toFixed(1) : "");
      const need = gbOf(f.need_bytes);
      const free = gbOf(f.free_bytes);
      const short = typeof f.need_bytes === "number" && typeof f.free_bytes === "number"
        ? (Math.ceil((f.need_bytes - f.free_bytes) / 1e8) / 10).toFixed(1) : "";
      // The apps come as a list of {name, bytes} from the tool, or already worded.
      const rawApps = f.apps as unknown;
      const apps = Array.isArray(rawApps)
        ? rawApps.map((a) => (a && typeof a === "object" && typeof (a as { name?: unknown }).name === "string" ? (a as { name: string }).name : ""))
          .filter(Boolean).join(", ")
        : word("apps");
      // The smaller size is named by its download size, never by its file code (style guide 3.3).
      const smallerSize = typeof f.smaller_download_gb === "number" ? f.smaller_download_gb.toFixed(1) : "";
      const smallerNeed = gbOf(f.smaller_need_bytes);
      const line = need && free
        ? t("{model} needs {need} GB of free memory; {free} GB is free.", { model, need, free })
        : t("{model} was not started: too little free memory.", { model });
      const close = short ? (apps ? t("Free {short} GB: close {apps}.", { short, apps }) : t("Free {short} GB by closing other apps.", { short }))
        : t("Close other apps.");
      const fix = smallerSize && smallerNeed
        ? `${close} ${t("Or choose the {size} GB size on [This PC > Models](tab:benchmark), which needs {need} GB.", { size: smallerSize, need: smallerNeed })}`
        : close;
      return made(line, then(fix), open("benchmark", t("Choose a Size")));
    }
    case "llamacpp_missing":
      return made(t("{model} needs llama.cpp build {min} or newer.", { model, min: String(f.min_build ?? "") }),
        then(t("Install or update llama.cpp on [This PC > Engine](tab:engines).")), engines());
    case "llamacpp_no_fit":
      return made(t("No size of {model} fits this PC.", { model }), t("Choose a model that fits on [This PC > Models](tab:benchmark)."), models());
    case "load_failed":
      return made(t("Ollama could not load {model}.", { model }), then(t("Quit Ollama and start it again.")), engines());
    case "no_model":
      return made(t("No model is chosen for a language."), then(t("Choose one on [This PC > Models](tab:benchmark).")), models());
    case "owner_go_missing":
      return made(t("The run had no go-ahead, so no model started."), t("Press the button again and answer the question."));
    case "agent_session":
      return made(t("This window was started from an assistant session, so no model may start."),
        then(t("Close the editor and open it from the Start menu.")));
    case "changes_not_allowed":
      return made(t("Changes to this project are not allowed yet."),
        then(t("Press Allow Changes on [Setup > Project Settings](tab:projectSettings).")), projectSettings());
    case "project_not_registered":
      return made(t("This project is not set up for changes yet."),
        then(t("Press Allow Changes on [Setup > Project Settings](tab:projectSettings).")), projectSettings());
    case "project_protected":
      return made(t("This project is protected and is never changed."), t("Open a different project folder to make changes."),
        { label: t("Open Folder"), command: "vscode.openFolder" });
    case "engine_not_allowed":
      return made(t("Online services are not allowed for this project."),
        then(t("Allow them on the [Translate tab](tab:translate), or choose a local model.")), open("translate", t("Open Translate")));
    case "project_not_found":
      return made(t("The project folder was not found."), then(t("Open the project folder in this window.")),
        { label: t("Open Folder"), command: "vscode.openFolder" });
    case "project_settings_invalid":
      return made(withDetail(t("The project's translation settings cannot be read."),
        t("The project's translation settings cannot be read: {detail}", { detail })),
      then(file ? t("Correct the settings file.") : t("Correct the settings on [This PC > PC Settings](tab:settings).")), openFile() || settings());
    case "file_unreadable":
      return made(file ? t("{file} cannot be read: {detail}", { file, detail })
        : withDetail(t("A translation file cannot be read."), t("A translation file cannot be read: {detail}", { detail })),
      then(file ? t("Correct that file.") : t("Correct the file named in [the log](log:last).")), openFile());
    case "merge_conflict": {
      // Owner bug report (contacts, run/translate screen): a language skipped for git merge-conflict markers read only
      // "cannot be read" with no fix, though Resolve Conflict exists. Says what is wrong, why the language is left out,
      // and what the button does; the file is opened by the row's own path link, so no path is hidden.
      return made(file ? t("{file} still holds git merge-conflict markers from an unfinished merge, so it cannot be read.", { file })
        : t("A translation file still holds git merge-conflict markers from an unfinished merge, so it cannot be read."),
      t("Resolve Conflict keeps one side of each conflict and lists every text that needs a person to choose. Then translate again."),
      file ? { label: t("Resolve Conflict"), op: RESOLVE_CONFLICT_OP, file, ...(word("locale") ? { locale: word("locale") } : {}),
        ...(openFile() ? { fallback: openFile() } : {}) } : undefined);
    }
    case "duplicate_keys": {
      // Owner bug report (contacts): a duplicate read as "cannot be read: invalid JSON" with only Open File. The tool
      // can fix it (duplicate_keys --apply), so the card links to Finish, whose
      // third step does it. The fix sentence says what Translate does too, so it is true without the button.
      const name = word("key");
      // Owner decision: Translate fixes such a file itself before translating, so the sentence says so.
      return made(file ? (name ? t("{file} lists the text {name} more than once.", { file, name }) : t("{file} lists a text more than once.", { file }))
        : withDetail(t("A translation file lists a text more than once."), t("A translation file cannot be read: {detail}", { detail })),
      then(t("Translate keeps one copy where the copies agree and removes texts whose copies differ, then translates them. Finish on [Status](tab:status) does it now.")),
      // Removing them by hand-picked file is a step of Finish now, so the button leads there.
      file ? open("status", t("Finish")) : undefined);
    }
    case "duplicate_keys_not_allowed": {
      // A duplicate a run may not fix because the project's changes are not allowed: that language is skipped, and
      // Allow Changes (on Setup > Settings) is what lets the next run fix and translate it.
      const name = word("key");
      return made(file ? (name ? t("{file} lists the text {name} more than once.", { file, name }) : t("{file} lists a text more than once.", { file }))
        : t("A translation file lists a text more than once."),
      t("Changes to this project are not allowed, so that language is skipped. Press Allow Changes on [Setup > Project Settings](tab:projectSettings), then translate again."),
      projectSettings());
    }
    case "duplicates_fixed": {
      // A file a run fixed before translating. The tab shows it on its language with Undo (duplicates.ts fixedLine);
      // worded here too, so a screen that only has the cause says the same thing. Nothing to fix: no button.
      const kept = typeof f.collapsed === "number" ? f.collapsed : 0;
      const removedCount = typeof f.removed === "number" ? f.removed : 0;
      return made(t("Duplicates removed from {file}: {kept} kept once, {removed} removed.", { file: file || t("a translation file"), kept, removed: removedCount }),
        t("The file before the change is kept as a backup."));
    }
    case "placeholders_cleaned": {
      // A pass of the run-start or run-end cleanup. The tab shows it on a language with Undo (duplicates.ts cleanedLine);
      // worded here too, so a screen that only has the cause says the same thing. Nothing to fix: no button.
      const files = typeof f.files === "number" ? f.files : 0;
      const texts = typeof f.texts === "number" ? f.texts : 0;
      return made(t("Placeholders the English text no longer uses were removed from {texts} texts in {files} translation files, so the app still builds.", { texts, files }),
        t("The files before the change are kept as one backup."));
    }
    case "files_checked": {
      // A run or Repair checked the project's JSON language files (always) and rewrote some in the tool's one JSON
      // layout (when the project's Format translation files switch is on). The tab shows the formatted files on a language
      // with Undo (duplicates.ts formattedLine); worded here too, so a screen that only has the cause says the same
      // thing. A file that fails the check has a fix: correct that place by hand, so Open File sits beside the sentence.
      const count = (name: string) => (typeof f[name] === "number" ? f[name] as number : 0);
      const formatted = count("formatted");
      const invalid = count("invalid");
      const done = formatted === 1 ? t("1 translation file was formatted in the tool's one JSON layout.")
        : formatted ? t("{count} translation files were formatted in the tool's one JSON layout.", { count: formatted }) : "";
      const both = (rest: string) => (done ? `${done} ${rest}` : rest);
      if (invalid) {
        const first = file ? t("{file} fails the check{detail}", { file, detail: raw ? `: ${raw}` : "" }) : t("A translation file fails the check.");
        const several = invalid > 1 ? ` ${t("{count} files fail it in all.", { count: invalid })}` : "";
        return made(both(`${first}${several}`), t("Correct that place by hand, then check again on [Problems](tab:problems)."), openFile());
      }
      if (formatted) {
        return made(done, t("The files before the change are kept as one backup."));
      }
      return made(t("The translation files were checked but not formatted: {detail}", { detail: raw || t("the change could not be saved") }),
        then(t("Make sure the project is allowed to change and its backup folder can be written to.")), projectSettings());
    }
    case "locales_registered": {
      // A run added languages to the project's own language lists (hub.write.locale_register). Nothing to fix here: the
      // tab puts the result and its Undo on the first added language's row (duplicates.ts registeredFromCauses, as for
      // placeholders_cleaned); the files before the change are one backup, which that Undo restores.
      const languages = word("locales") || t("new languages");
      return made(t("Added {languages} to the project's own language lists before translating.", { languages }),
        t("The files before the change are kept as one backup."));
    }
    case "rules_written":
      // Nothing to fix: the Translate screen offers the Undo of this run in its regional card.
      return made(t("Regional versions were written by rules ({count} texts).", { count: word("written") }),
        t("The files before the change are kept as one backup."));
    case "file_missing":
      return made(file ? t("{file} is missing.", { file })
        : withDetail(t("A needed file is missing."), t("A needed file is missing: {detail}", { detail })),
      then(t("Restore the file from version control or a backup.")));
    case "file_locked":
      return made(file ? t("{file} is open in another program or write-protected.", { file })
        : t("A file is open in another program or write-protected."),
      then(t("Close the other program, or clear the file's read-only setting.")));
    case "source_unparsable":
      return made(withDetail(t("An English text cannot be read."), t("An English text cannot be read: {detail}", { detail })),
        then(t("Correct that English text in the project.")), openFile());
    case "resource_unknown": {
      // Fix (owner bug report): this fell to the unknown cause, which said to press the button again; the
      // settings do not change by pressing, so the sentence names the settings file and offers to open it.
      const resource = word("resource");
      // The fix covers a name or a file, since either may have been asked for (or neither is known here), and
      // it only ever adds: two entries listing one English file are valid, so none is to be deleted.
      return made(resource ? t("The project's translation settings list no translation file or English file named {resource}.", { resource })
        : t("The project's translation settings do not match the texts that were asked for."),
      then(t("Add the missing name or English file to the project's translation settings file.")),
      openFile() || settings());
    }
    case "resource_clash":
      // Plain words (guide 3.3): a settings item is an "entry", never the tool's internal term.
      // Only the settings file can clear this, so the sentence says what to change there and the button opens it.
      return made(withDetail(t("Nothing was removed: two entries in the project's translation settings clash."),
        t("Nothing was removed: two entries in the project's translation settings clash: {detail}", { detail })),
      then(t("In the project's translation settings file, give each entry its own name and each language file one format.")),
      openFile() || settings());
    case "unused_list_old": {
      // Pressing Remove again sends the same old list, so the fix is a new check: the button runs it, and the
      // sentence says where, for a red row that shows these words without the button.
      const keys = word("keys");
      return made(keys ? t("Not removed, because the check no longer reports these as unused: {keys}.", { keys })
        : t("Not removed, because the list of unused texts is out of date."),
      t("Check the project again at the top of this screen, then remove from the new list."),
      { label: t("Check Again"), command: "saropaTranslate.refreshScreen" });
    }
    case "resource_not_scanned": {
      // Fix (review finding 8): this came as unused_list_old, whose Check Again can never clear it: no key scan
      // reads that resource's code, so only the settings (or a hand edit) change anything. The button opens them.
      // The words are the guide's plain ones (3.3): "checked for unused texts", never the tool's internal terms.
      const resource = word("resource");
      return made(resource ? t("Not removed, because {resource} is never checked for unused texts.", { resource })
        : t("Not removed, because the file listing these texts is never checked for unused texts."),
      // The setting's name as the file spells it is passed in, so it is never translated and the person can find it.
      then(t("Turn on {setting} for it in the project's translation settings file, or delete the texts by hand.",
        { setting: UNUSED_CHECK_SETTING })),
      openFile() || settings());
    }
    case "disk_full":
      return made(t("The disk is full."), then(t("Free disk space.")));
    case "backup_failed":
      return made(withDetail(t("The backup could not be written."), t("The backup could not be written: {detail}", { detail })),
        then(t("Check free space and folder permissions.")), settings());
    case "pc_memory":
      return made(t("This PC ran out of memory."), then(t("Close other apps.")));
    case "python_missing":
      return made(t("Python could not be started."), then(t("Check Python on [This PC > PC Settings](tab:settings).")), settings());
    case "python_package_missing": {
      const name = word("module");
      const line = name || raw ? t("A Python package is missing: {module}.", { module: name || raw })
        : t("A Python package is missing.");
      // Only a plain package name goes into a command a person will run; anything else (or no name, which
      // used to give "pip install " with nothing after it) points at the Python in use instead.
      if (!/^[A-Za-z0-9_][A-Za-z0-9_.-]*$/.test(name)) {
        return made(line, then(t("Install it for the Python shown on [This PC > PC Settings](tab:settings).")), settings());
      }
      // Fix (guide 7.15): the pip command sat inside the sentence; it is now on the button.
      return made(line, then(t("Press Copy Command and run it in a terminal.")),
        { label: t("Copy Command"), copy: `py -3 -m pip install ${name}` });
    }
    case "tool_missing":
      return made(t("The Saropa Translate tool files are not on this PC."), then(t("Reinstall the Saropa Translate extension.")));
    case "tool_settings_damaged":
      return made(withDetail(t("Saropa's saved settings cannot be read."), t("Saropa's saved settings cannot be read: {detail}", { detail })),
        then(file ? t("Correct that file.") : t("Save the setting again on [This PC > PC Settings](tab:settings).")), openFile() || settings());
    case "tool_records_damaged":
      return made(withDetail(t("A record saved by Saropa cannot be read."), t("A record saved by Saropa cannot be read: {detail}", { detail })),
        then(file ? t("Remove the damaged line from that file.") : t("Remove the damaged line from the file named in [the log](log:last).")), openFile());
    case "helper_running":
      // Fix (every problem fixable): this was a sentence only, though Stop Background Helper sits on the Background Helper
      // tab. The button takes the person there, where Stop Background Helper and the idle switch are; the stop itself
      // stays a click on that tab, which owns the helper's state.
      return made(t("Another background helper is already running."), then(t("In [This PC > Background Helper](tab:helper), turn off Translate when the PC is idle, then press Stop Background Helper.")),
        open("helper", t("Open Background Helper")));
    case "gpu_lock_held": {
      // Another GPU job (a Saropa Workspace pin, an old Contacts script, a second tool window) holds the machine-wide lock
      // file, so the run was refused before any model loaded. The fix is to wait: no button can end another program's job.
      const holder = word("holder");
      return made(holder ? t("{holder} is using the GPU, so the run did not start.", { holder }) : t("Another job is using the GPU, so the run did not start."),
        then(t("Wait for that job to finish, then press the button again. Nothing was written.")));
    }
    case "key_unreadable":
      return made(t("The saved service key cannot be read."), then(t("Store the service key again on [This PC > Engine](tab:engines).")), engines());
    case "git_failed":
      return made(withDetail(t("Git did not finish."), t("Git did not finish: {detail}", { detail })),
        then(t("Check that Git is installed and the folder is a repository.")));
    case "network":
      return made(t("The online lookup could not be reached."), then(t("Check the internet connection.")));
    case "run_stopped":
      return made(withDetail(t("The run stopped early."), t("The run stopped early: {detail}", { detail })),
        t("Press the button again to finish. Texts already written are kept."));
    case "values_restored":
      return made(t("Some written texts failed the final check and were put back."),
        t("Open [the log](log:last) to see which, then translate them again."), problems());
    case "writes_refused":
      return made(withDetail(t("Every new text was refused before writing."), t("Every new text was refused before writing: {detail}", { detail })),
        then(t("Clear the reason given.")), problems());
    case "all_held":
      return made(t("Every new text was held back by checks."), t("Texts held back by checks are listed on the [Problems page](tab:problems) when still missing or held."), problems());
    case "languages_skipped": {
      // A run (or its count) left out languages whose file cannot be read and did the rest (hub cli.run
      // _report_skipped_languages). The first skipped file's error decides the fix: Remove Duplicate Texts for a
      // duplicate, else Open File and the error itself.
      // A notice without its list (an older tool) still reads as a sentence.
      const languages = word("locales") || word("locale") || t("one language");
      const reason = word("reason");
      const line = t("Not translated: {languages}. Its translation file cannot be read.", { languages });
      // A file left with git conflict markers: Resolve Conflict fixes it in place; Open File when no tab can act.
      if (reason === "merge_conflict" && file) {
        return made(t("Not translated: {languages}. Its translation file still holds git merge-conflict markers.", { languages }),
          t("{file} is left from an unfinished merge. Resolve Conflict keeps one side of each conflict and lists the texts that need a person to choose. Then translate again.", { file }),
          { label: t("Resolve Conflict"), op: RESOLVE_CONFLICT_OP, file, ...(word("locale") ? { locale: word("locale") } : {}),
            ...(openFile() ? { fallback: openFile() } : {}) });
      }
      // A duplicate the run may not fix (changes not allowed): Allow Changes lets the next run fix and translate it.
      if (reason === "duplicate_keys_not_allowed") {
        return made(t("Not translated: {languages}. Its translation file lists a text more than once, and changes to this project are not allowed.", { languages }),
          t("Press Allow Changes on [Setup > Project Settings](tab:projectSettings), then translate again."), projectSettings());
      }
      // A duplicate still skipped after a writing run is one whose fix failed (no backup, a held file): the button
      // tries the same fix again on its own.
      if (reason === "duplicate_keys" && file) {
        return made(line, t("{file} lists a text more than once. Finish on [Status](tab:status) removes the duplicates, then translates.", { file }),
          open("status", t("Finish")));
      }
      // A language the tool could not add to the project's own language lists (hub.write.locale_register): the run left
      // it out. Fix and Translate settles the lists and translates it; the person edits no file.
      if (reason === "locale_not_registered") {
        const locales = languages.split(",").map((l) => l.trim()).filter(Boolean);
        return made(t("Not translated yet: {languages}. The tool cannot add new languages to the language list in {file}.", { languages, file: file || t("the project") }),
          t("Press Fix and Translate on [Translate](tab:translate)."),
          { label: t("Fix and Translate"), op: FIX_LISTS_OP, locales, fallback: open("translate", t("Open Translate")) });
      }
      return made(line, file ? (raw ? t("Correct {file}: {detail} Then translate again.", { file, detail }) : t("Correct {file}, then translate again.", { file }))
        : t("Correct the file named in [the log](log:last), then translate again."), openFile());
    }
    case "plural_number_held":
      // Texts the tool no longer sends (hub runner.held_reason): the same request already wrote a fixed number
      // into a plural form shown for other numbers too. Only a person, a new English or a new model changes that.
      // Fix (review): one held text read "1 texts"; the sentence follows the count.
      return made(f.count === 1
        ? t("1 text was not sent again: the model put a fixed number in a plural form shown for other numbers too.")
        : t("{count} texts were not sent again: the model put a fixed number in a plural form shown for other numbers too.", { count: typeof f.count === "number" ? f.count : 0 }),
        // The Problems tab lists each held text with Edit and Translate Again, so the fix points there.
        t("Each one is listed under [Problems](tab:problems): edit it by hand, or translate it again."), problems());
    case "plural_singular_held":
      // Texts the tool no longer sends (hub runner.held_reason, parking.HOLD_SINGULAR_KEPT): the model's answer used
      // the same words for one item as for many over an older text with words of its own, so the older text was
      // kept. The answer may still be right (some languages say both alike): a person decides on Problems.
      return made(f.count === 1
        ? t("1 text kept its older wording: the new text used the same words for one item as for many.")
        : t("{count} texts kept their older wording: the new texts used the same words for one item as for many.", { count: typeof f.count === "number" ? f.count : 0 }),
        // The Problems tab lists each one with Accept as Is (one click keeps the new text) and Edit (fix its words).
        t("Each one is listed under [Problems](tab:problems): use Accept as Is there if its words are right."), problems());
    case "repeated_words_held":
      // Texts the tool no longer sends (hub runner.held_reason, parking.HOLD_REPEAT): the model's answer repeated
      // words the English does not. Some languages double a word on purpose, so a person decides on Problems.
      return made(f.count === 1
        ? t("1 text was not saved: the model repeated words that the English does not.")
        : t("{count} texts were not saved: the model repeated words that the English does not.", { count: typeof f.count === "number" ? f.count : 0 }),
        t("Each one is listed under [Problems](tab:problems): write it by hand, or use Accept as Is there if it is right."), problems());
    case "second_tries_held":
      // Texts the tool no longer sends (hub second_tries): each was asked for in every way a run has and every
      // answer failed a check. They are what the AI export is for.
      return made(f.count === 1
        ? t("1 text could not be translated after several tries.")
        : t("{count} texts could not be translated after several tries.", { count: typeof f.count === "number" ? f.count : 0 }),
        t("Each one is listed under [Problems](tab:problems): write it by hand, or use Export for AI on [Status](tab:status)."), problems());
    case "second_tries": {
      // What a run closed by itself after a first refusal (hub cli.run _report_second_tries): good news, and the
      // rest is counted by its own notices.
      const closed = typeof f.closed === "number" ? f.closed : 0;
      const tried = typeof f.tried === "number" ? f.tried : 0;
      const line = tried === 1 ? t("1 text held back by checks was tried again, {closed} now translated.", { closed })
        : t("{tried} texts held back by checks were tried again, {closed} now translated.", { tried, closed });
      return closed < tried
        ? made(line, t("The others are listed under [Problems](tab:problems)."), problems())
        : made(line, t("Nothing more is needed for them."));
    }
    case "holding_damaged":
      // The file that holds translated texts until they are saved cannot be used (hub cli.run report_holding_error),
      // so no run starts. The Translate home's card shows the file and moves it aside.
      return made(t("Nothing was translated: the file that holds translated texts until they are saved cannot be read."),
        t("Press Set Aside and Start Fresh on [Translate](tab:translate), then translate again."), open("translate", t("Open Translate")));
    case "none_included":
      // The one place a project is included in "every project" is its Background switch.
      return made(t("Nothing was checked: every project has Background set to Off."),
        then(t("Set Background to On for a project on [This PC > Projects](tab:projects).")), open("projects", t("Open Projects")));
    case "none_registered":
      // An empty list has no switch to turn on: allowing changes in an open project is what registers it.
      // Fix: the line said "registered", a word banned on screens (UI guide 3.3): the user never sees that list.
      return made(t("Nothing was checked: there are no projects yet."),
        then(t("Open a project folder and press Allow Changes on [Setup > Project Settings](tab:projectSettings).")), projectSettings());
    case "run_cleanup": {
      // Owner decision (2026-12-13): every run that ended well fixes by rule what it can by itself (hub cli.run
      // clean_up_after) and writes what still fails to the hand-over file. The file's full path is in the line and
      // the button copies it, so the file can be handed to an AI by its path.
      const count = (name: string) => (typeof f[name] === "number" ? f[name] as number : 0);
      const fixed = count("fixed");
      const left = count("left");
      const fixedLine = fixed === 1 ? t("1 broken text was fixed by rule after the run.")
        : fixed ? t("{count} broken texts were fixed by rule after the run.", { count: fixed }) : "";
      const both = (rest: string) => (fixedLine ? `${fixedLine} ${rest}` : rest);
      if (file && left) {
        return made(both(left === 1 ? t("1 text still fails. It is listed in the hand-over file: {file}", { file })
          : t("{count} texts still fail. They are listed in the hand-over file: {file}", { count: left, file })),
          t("Give that file to an AI to fix."), { label: t("Copy Path"), copy: file, isPath: true });
      }
      if (raw) {
        return made(both(t("The clean-up after the run did not finish: {detail}", { detail })), t("Run the check again on [Problems](tab:problems)."), problems());
      }
      return made(both(t("Nothing is left failing.")), t("No hand-over is needed."));
    }
    case "canceled":
      return made(t("Stopped."), t("Press the button again to continue. Texts already written are kept."));
    case "run_paused":
      // The owner's own pause, not a failure: the run bar shows Resume beside this line.
      return made(t("Paused. Texts already written are kept."), t("Press Resume to go on."));
    case TALLY_CODE: {
      // Data, not a cause (SUCCESS_ONLY_CODES; the finish notification and its Show Details read it). Worded anyway, so
      // a screen that only has the line says the same counts, each problem with a fix that works (review fix: it sent
      // both to Review, which lists neither). Held texts still missing or held are on Problems; a failed write's
      // reason is only in the run's log, which this line cannot point at, so the sentence says where it is.
      const count = (name: string) => (typeof f[name] === "number" ? f[name] as number : 0);
      const counts = { locale: word("locale") || t("one language"), written: count("written"), held: count("held"), failed: count("failed") };
      const line = t("{locale}: {written} translated, {held} held back, {failed} failed.", counts);
      const failedFix = t("The reason of each failed text is in the run's log (Open Log on the run).");
      if (counts.held) {
        const heldFix = t("Texts held back by checks are listed on the [Problems page](tab:problems) when still missing or held.");
        return made(line, counts.failed ? `${heldFix} ${failedFix}` : heldFix, problems());
      }
      return counts.failed ? made(line, failedFix) : made(line, t("Every text of this language was written."));
    }
    case "model_busy":
      // UX redesign W6 (owner decision D7): one model run at a time, so a second start is refused, not queued. Not a
      // tool code: the run service words its own refusal here, so every screen says it the same way.
      // Activity plan Step 4b: Translate > Activity is the one place that shows every run (this window's translation
      // or redo and the background helper's jobs) with Pause, Resume and Stop, so Show It always opens it. It opened
      // the home's run panel, the sidebar run row or the run's own tab, which no longer draw a run.
      if (f.by === "helper") {
        return made(t("The background helper is translating this project."), t("Pause or stop it, or wait for it to end. Then try again."),
          { label: t("Show It"), tab: "activity" });
      }
      return made(t("A translation is running."), t("Pause or stop it, or wait for it to end. Then try again."),
        { label: t("Show It"), tab: "activity" });
    case "timeout":
      return made(t("The run passed its time limit and was stopped."), t("Press the button again."));
    case "ended_outside":
      return made(t("The run was ended from outside before it finished."),
        t("Press the button again. Texts already written are kept."));
    default:
      // No known cause: the tool's own error line is the fact; the log is only the backup.
      return made(detail ? t("The run did not finish: {detail}", { detail }) : t("The run did not finish, and gave no reason."),
        t("Press the button again. If it fails again, open [the log](log:last)."));
  }
}

/** Where a card stands: the open project, its file tokens and the words (a TabContext is one). */
export interface Where {
  t: Translate;
  project: { folder: string } | null;
  ref(file: string, line?: number): string;
  tab?: TabId;
  /** The one-click token store (TabContext.oneClick); without it an in-place fix falls back to its link. */
  oneClick?(key: string, data: unknown): string;
  /** The newest check of a kind (TabContext.check): whether this PC can start Ollama at all. */
  check?(kind: CheckKind): CheckResult<unknown> | null;
  /** Why the last click on a one-click fix started nothing (TabContext.fixNote); undefined when it did. */
  fixNote?(key: string): string | undefined;
}

/** What screenFix needs: file tokens, and the one-click store for a fix that acts in place. */
export type FixWhere = Pick<Where, "project" | "ref" | "oneClick" | "check" | "fixNote" | "tab">;

/**
 * A token for a file a cause names (relative paths are inside the open project); null when there is no
 * such file, so no button is offered that would open nothing.
 */
export function fileToken(where: Pick<Where, "project" | "ref">, file: string, line?: number): string | null {
  const folder = where.project?.folder;
  const full = path.isAbsolute(file) ? file : folder ? path.join(folder, file) : null;
  return full && fs.existsSync(full) ? where.ref(full, line) : null;
}

/**
 * The button as the screen gets it: a file path becomes a token, and is never sent. An in-place fix
 * (Start Ollama) becomes a one-click token for the card at `anchor`, whose run slot then shows the start.
 */
export function screenFix(action: Fix | undefined, where: FixWhere, anchor: string | null = null): ScreenFix | undefined {
  if (!action) {
    return undefined;
  }
  if (action.op) {
    // Only an op this module knows acts in place, and only where a token can be issued and this PC has
    // a start command; anywhere else the fallback link stands in, so the button never does nothing.
    if (action.op === START_OLLAMA_OP && where.oneClick && canStartOllama(where.check?.("engines"))) {
      const data: StartOllamaData = { kind: "startOllama", anchor };
      const key = startOllamaKey(anchor);
      const token = where.oneClick(key, data);
      // Asked after the token is issued: a refused or outdated click is explained beside the fresh button.
      const note = where.fixNote?.(key);
      return { label: action.label, token, ...(note ? { note } : {}) };
    }
    // Remove Duplicate Texts acts only on a tab whose confirm() runs it (REMOVE_DUPLICATES_TABS); one key per file.
    if (action.op === REMOVE_DUPLICATES_OP && action.file && where.oneClick && !!where.tab && REMOVE_DUPLICATES_TABS.has(where.tab)) {
      const data: RemoveDuplicatesData = { kind: "removeDuplicates", file: action.file, locale: action.locale ?? null };
      const key = removeDuplicatesKey(action.file, action.locale ?? null);
      const token = where.oneClick(key, data);
      const note = where.fixNote?.(key);
      return { label: action.label, token, ...(note ? { note } : {}) };
    }
    // Resolve Conflict: the same rule, redeemed by the Translate or Problems tab's confirm(); one key per file.
    if (action.op === RESOLVE_CONFLICT_OP && action.file && where.oneClick && !!where.tab && RESOLVE_CONFLICT_TABS.has(where.tab)) {
      const data: ResolveConflictData = { kind: "resolveConflict", file: action.file, locale: action.locale ?? null };
      const key = resolveConflictKey(action.file, action.locale ?? null);
      const token = where.oneClick(key, data);
      const note = where.fixNote?.(key);
      return { label: action.label, token, ...(note ? { note } : {}) };
    }
    if (action.op === FIX_LISTS_OP && action.locales?.length && where.oneClick && where.tab === "translate") {
      const data: FixListsData = { kind: "fixLists", locales: action.locales };
      const key = FIX_LISTS_KEY_PREFIX + action.locales.join(",");
      const token = where.oneClick(key, data);
      const note = where.fixNote?.(key);
      return { label: action.label, token, ...(note ? { note } : {}) };
    }
    return screenFix(action.fallback, where, anchor);
  }
  // A command to copy needs nothing from the extension: the screen puts it on the clipboard itself.
  if (action.copy) {
    // isPath carried over so the screen draws the icon-only Copy Path button instead of a text button.
    return { label: action.label, copy: action.copy, ...(action.isPath ? { isPath: true as const } : {}) };
  }
  if (action.file) {
    const token = fileToken(where, action.file, action.line);
    // A file that cannot be resolved gets no button: a button that opens nothing is worse than none.
    return token ? { label: action.label, ref: token } : undefined;
  }
  return { label: action.label, ...(action.tab ? { tab: action.tab } : {}), ...(action.command ? { command: action.command } : {}) };
}

/** A cause as a screen gets it: the words, and the button without any path. */
export interface CauseCard {
  /** What happened; absent for an unknown cause, whose card keeps its own headline. */
  line?: string;
  fix?: string;
  /** The tool's own error line, for an unknown cause. */
  reason?: string;
  action?: ScreenFix;
}

/**
 * A cause card's button. Fix (review): an in-place fix named no card, so its progress and result went
 * to the header run bar, possibly out of view. The button now carries the run slot the screen draws
 * under it, and its token names that slot.
 */
function cardFix(where: Where, action: Fix | undefined, anchor: string): ScreenFix | undefined {
  const fix = screenFix(action, where, anchor);
  // Only an in-place fix starts a run; a link needs no slot.
  return fix?.token ? { ...fix, slot: anchor } : fix;
}

/**
 * A stored cause as a card draws it. A known cause replaces the card's general line and fix; an
 * unknown one adds the tool's own error line, so the log is never the only thing offered.
 */
export function causeCard(where: Where, cause: Cause | undefined, anchor = "cause"): CauseCard | undefined {
  if (!cause) {
    return undefined;
  }
  if (cause.code !== "unknown") {
    const text = causeText(where.t, cause, where.tab);
    const action = cardFix(where, text.action, anchor);
    return { line: text.line, fix: text.fix, ...(action ? { action } : {}) };
  }
  const detail = ended(cleanDetail(typeof cause.facts.detail === "string" ? cause.facts.detail : ""));
  return detail ? { reason: where.t("Reason: {detail}", { detail }) } : undefined;
}

/** An already worded cause (RunOutcome.cause) as a card draws it. */
export function outcomeCard(where: Where, text: CauseText, anchor = "result"): CauseCard {
  if (text.code === "unknown") {
    // The card's headline already says the run did not finish: only the reason and the fix follow.
    return { line: text.line, fix: text.fix };
  }
  const action = cardFix(where, text.action, anchor);
  return { line: text.line, fix: text.fix, ...(action ? { action } : {}) };
}
