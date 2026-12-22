/*
 * Setup > After Translating (tabs/after.ts; UI plan 4.3a section 8, 9.6, work item 18): the project's own steps after
 * a translation run, over `translate.py after_run` (docs/contracts/after-run.v1.md). The steps were a closed card at the
 * end of Setup > Languages until nobody found them; the logic below is unchanged by the move.
 *
 * Each step shows its command, whether it is allowed on this PC, "Run automatically after a run: Off / On" (Off by
 * default) and Run Now, with its last result, the time and Open Log. The owner's own act is needed to allow a step,
 * to turn its automatic run on and to run it (the click: one-click tokens for a step that can be undone, an inline
 * confirm that shows the step's note first for one marked irreversible, which then runs with --confirm-irreversible).
 * Turning a step off needs no click. Steps are added from a preset (Saropa Contacts' upload) or by name and command,
 * and removed, through `projconf change --op add-after-step|remove-after-step` (the tool's copy; Save to Project
 * puts a change into a project with its own settings file).
 *
 * The automatic run itself is started by services/afterRunAuto.ts when a run that wrote translations ends; this section shows
 * whether it waits for the Git step and how the last one went. Nothing here ever runs a step without a click.
 *
 * Project scripts (work item 18b, UI plan 9.6b): a step may be a Python file in the project with arguments, a working
 * folder, the Python version it needs and when it runs (after, before, as a check, only when clicked). Each script card
 * has a Python list (the installs found with their versions, the default, Browse…); a path asks first in the card,
 * since the Python is the program that runs. Edit fills the form with a step; saving replaces it in place. The steps
 * set to run before a translation run are run by runBeforeSteps(), called before every translation run started in this
 * window: Translate (a translation or a regional write), a Review redo, and the regional versions card. Idle runs of
 * the background helper run without VS Code, so no step runs before them; the step card says so.
 *
 * App files (owner report, contacts): the section also says where the app's own copy of the translation files is
 * (contacts: assets/l10n, merged from lib/l10n by its update step). The tool finds it itself (`after_run <folder>
 * app-files`); with several candidates the best is used and a picker offers the others, None and Find Again, plus
 * Choose File… for a copy the tool did not find (`after_run <folder> app-files-link`). Problems' Repairs card compares
 * the content with it.
 *
 * No vscode import.
 */
import { AfterRunData } from "../../checks/kinds/afterRun";
import { AfterRunInstall, AfterRunPython, AfterRunReason, AfterRunResult, AfterRunRun, AfterRunStep, AfterRunSteps, AfterRunWhen,
  AppFiles, ProjectConfigChange } from "../../checks/types";
import { AFTER_RUN_ANCHOR, AfterRunLast, afterRunKey, nothingSet, ranNothing, readLastRun, readWaiting } from "../../services/afterRunAuto";
import { ConfirmRequest, TabContext } from "../tab";
import { plan, stepped } from "../steps";
import { pinLog } from "../../pathLinks";

/** The result line of one click, in the card of the step (or the section) it belongs to. */
export interface StepNote {
  level: "ok" | "attention" | "problem";
  line: string;
  /** Open Log beside the line. */
  logRef?: string;
  /** The last output lines of a step that ran. */
  tail?: string[];
}

/** One step as the screen draws it. */
export interface StepView {
  name: string;
  command: string;
  irreversible: boolean;
  note: string | null;
  /** One plain sentence: what the step does and why (see aboutOf). Never empty. */
  about: string;
  enabled: boolean;
  changed: boolean;
  auto: boolean;
  last: (AfterRunRun & { logRef: string }) | null;
  /** One-click tokens of a step that can be undone (Run Now, Turn On); null for an irreversible step (it asks). */
  runToken: string | null;
  autoToken: string | null;
  result: StepNote | null;
  /** The open inline question belongs to this step. */
  asking: boolean;
  /** 18b: when it runs by itself (after, before, check, manual); "after" for a hub older than 18b. */
  when: AfterRunWhen;
  /** 18b: a Python file in the project ("script") or the project's own command. */
  kind: "command" | "script";
  script: string | null;
  args: string[];
  /** The working folder inside the project; "" is the project folder. */
  cwd: string;
  requiresPython: string;
  /** The script's Python on this PC, its version and problem; null for a command step. */
  python: AfterRunPython | null;
  /** The script's Python list: the installs found (version and path), the default, and Browse. Empty for a command. */
  pythons: PythonChoice[];
}

/** One option of a script's Python list. `value` is a path, "default" or "browse". */
export interface PythonChoice {
  value: string;
  label: string;
  selected: boolean;
}

/** The Add or Edit Step form's values (kept while a file is picked, and filled from a step by Edit). */
export interface StepDraft {
  kind: "command" | "script";
  name: string;
  command: string;
  script: string;
  /** One argument per line. */
  args: string;
  cwd: string;
  requires: string;
  when: AfterRunWhen;
  irreversible: boolean;
  /** The step being edited (its name when Edit opened the form), so the form says Save Step, not Add Step. */
  editing: string | null;
}

/** The section's view model. */
export interface AfterRunView {
  state: "loading" | "failed" | "ready";
  /** The check's failure line and its log (failed). */
  error: { line: string; logRef: string | null } | null;
  /** The list's own problem (unreadable settings, damaged record), with what to do. */
  listError: AfterRunReason | null;
  /** The project allows changes: logs go into its reports folder; else the tool's data folder. */
  approved: boolean;
  logFolder: string | null;
  /** True when this window can open that folder (the Open Log Folder link). */
  canOpenLogs?: boolean;
  steps: StepView[];
  presets: { id: string; name: string; suggested: boolean; added: boolean }[];
  /** A step change waits for Save to Project (the project has its own settings file). */
  unsaved: boolean;
  /** The result of an add, a remove or a preset, drawn by the section. */
  result: StepNote | null;
  /** The open question is about a step removal or another section-wide act. */
  asking: boolean;
  /** The automatic run: waiting for the Git step, or how the last one went. */
  auto: { waiting: boolean; forRun?: true; last: (AfterRunLast & { logRef: string | null }) | null };
  /** The Add or Edit Step form's kept values (18b), or null for an empty form. */
  draft: StepDraft | null;
  /** The host can open VS Code's file picker (Choose File… for a script, Browse… for a Python). */
  canPick: boolean;
  /** Where the app's own copy of each set of translation files is (null until the comparison is read). */
  appFiles: AppFilesView | null;
}

/** One set of translation files and the app's copy of it, as the picker shows it. */
export interface AppFilesChoice {
  resource: string;
  /** The translation files' folder ("lib/l10n"). */
  translation: string;
  /** The copy's folder, or null when the app has no copy. */
  app: string | null;
  /** How it was decided: found by the tool, the owner's pick, or the best of several until a pick. */
  how: "found" | "chosen" | "default";
  /** The folders offered: each as `value` (the pattern sent back) and `label` (the folder shown). */
  options: { value: string; label: string }[];
}

/** The App files part of the section. */
export interface AppFilesView {
  choices: AppFilesChoice[];
  /** No set has a copy: the app reads the translation files as they are. */
  none: boolean;
  /** A picked file fits several sets: which one it is a copy of is asked here, in the section. */
  ask: { folder: string; sets: { resource: string; translation: string }[] } | null;
}

/** Memory keys (prefixed, so they never collide with the Languages page's own keys). */
const NOTES = "afterRun.notes";
const ASKING = "afterRun.asking";
const DRAFT = "afterRun.draft";
/** The sets a picked app file fits, while the owner has not said which one. */
const PICKED = "afterRun.appPick";
const GENERAL = "";

/** The moments of a step, in the order the form offers them. */
const WHENS: readonly AfterRunWhen[] = ["after", "before_commit", "before", "check", "manual"];

/** What a confirm or one-click button of this section carries back. */
export interface AfterRunConfirm {
  kind: "afterRun";
  action: "enable" | "auto" | "run" | "remove" | "python";
  name: string;
  /** The command shown when asked, so a step changed since then is not acted on. */
  command: string;
  /** The Python chosen for a script (action "python"). */
  path?: string;
}

/** The check's data, or its last good data while a recheck failed. */
function dataOf(ctx: TabContext): AfterRunData | null {
  const result = ctx.check<AfterRunData>("after_run");
  return (result?.ok ? result.data : result?.lastGood?.data) ?? null;
}

/** The notes by step name ("" for the section). */
function notes(ctx: TabContext): Record<string, StepNote> {
  return (ctx.memory[NOTES] as Record<string, StepNote> | undefined) ?? {};
}

/** The result line a step's last click left, or null. Read by Problems' Run Update, which draws it in its own card. */
export function stepNote(ctx: TabContext, name: string): StepNote | null {
  return notes(ctx)[name] ?? null;
}

/** Record one note and redraw. */
function setNote(ctx: TabContext, name: string, note: StepNote | null): void {
  const next = { ...notes(ctx) };
  if (note) {
    next[name] = note;
  } else {
    delete next[name];
  }
  ctx.memory[NOTES] = next;
}

/** The one-click data of a step's act. */
function clickData(step: AfterRunStep, action: AfterRunConfirm["action"]): AfterRunConfirm {
  return { kind: "afterRun", action, name: step.name, command: step.command };
}

/** The first sentence of a text ("Merges the files. Runs first." gives "Merges the files."), trimmed. */
function firstSentence(text: string): string {
  const match = /^.*?[.!?](?=\s|$)/s.exec(text.trim());
  return (match ? match[0] : text).trim();
}

/**
 * The one plain sentence a step's row shows (what it does and why), so the owner reads a purpose and not a command.
 * Order: the sentence the tool keeps for a ready-made step of that name (also for a project whose settings already
 * hold the step, written before the sentences existed); else the first sentence of the step's own note; else a
 * sentence from when the step runs. Fix: a step showed only its command and a long technical note.
 */
function aboutOf(ctx: TabContext, step: AfterRunStep, known: Map<string, string>): string {
  const kept = known.get(step.name.toLowerCase());
  if (kept) {
    return kept;
  }
  if (step.note && step.note.trim()) {
    return firstSentence(step.note);
  }
  switch (step.when ?? "after") {
    case "before":
      return ctx.t("Runs before each translation run, so the run starts from current files.");
    case "before_commit":
      return ctx.t("Runs right after translations are written, before they are committed.");
    case "check":
      return ctx.t("Checks the project after translating and reports what it found.");
    case "manual":
      return ctx.t("Runs only when you click Run Now.");
    default:
      return ctx.t("Runs after translations are written.");
  }
}

/** The section's view model. `unsaved`: the project settings' Save to Project bar lists after_run. */
export function afterRunView(ctx: TabContext, unsaved: boolean): AfterRunView {
  const result = ctx.check<AfterRunData>("after_run");
  const data = dataOf(ctx);
  const own = notes(ctx);
  const asking = ctx.memory[ASKING] as string | undefined;
  const folder = ctx.project?.folder;
  const last = folder ? readLastRun(ctx.kept?.get(afterRunKey("last", folder))) : null;
  // A wait for the Git step is shown unless the list shows no step that runs after a run: the wait is recorded even
  // when the list was not read in this window (run-auto decides then), and must not claim steps that are all off.
  // A before-commit step runs ahead of the Git step, so it alone never waits for the commit; it can still be put
  // off until the work under way ends.
  const kept = folder ? readWaiting(ctx.kept?.get(afterRunKey("waiting", folder))) : null;
  const held = kept?.on === "run" ? ["before"] : ["before", "before_commit"];
  const afterOn = !data || data.list.steps.some((s) => s.auto && !held.includes(s.when ?? "after"));
  const wait = afterOn ? kept : null;
  // Waiting for the work under way is told apart from waiting for the commit: only the latter has Finish to open.
  const auto = { waiting: !!wait, ...(wait?.on === "run" ? { forRun: true as const } : {}),
    last: last ? { ...last, logRef: last.log ? ctx.ref(last.log) : null } : null };
  const base: AfterRunView = { state: "loading", error: null, listError: null, approved: false, logFolder: null, steps: [], presets: [],
    unsaved, result: own[GENERAL] ?? null, asking: asking === GENERAL, auto, draft: readDraft(ctx.memory[DRAFT]), canPick: !!ctx.pickFile,
    appFiles: appFilesView(ctx) };
  if (!result) {
    return base;
  }
  const error = result.ok ? null : { line: result.error?.line || ctx.t("The steps after translation could not be read."),
    logRef: result.error?.log ? ctx.ref(result.error.log) : null };
  if (!data) {
    return { ...base, state: "failed", error };
  }
  const list: AfterRunSteps = data.list;
  const names = new Set(list.steps.map((s) => s.name.toLowerCase()));
  // The tool's plain sentence per ready-made step name, across every preset (a step added from one keeps its name).
  const known = new Map<string, string>();
  for (const p of data.presets) {
    for (const [name, sentence] of Object.entries(p.about ?? {})) {
      known.set(name.toLowerCase(), sentence);
    }
  }
  return {
    ...base, state: "ready", error, listError: list.error, approved: list.approved, logFolder: list.log_folder,
    canOpenLogs: !!ctx.revealFolder,
    steps: list.steps.map((s) => ({
      name: s.name, command: s.command, irreversible: s.irreversible, note: s.note, about: aboutOf(ctx, s, known),
      enabled: s.enabled, changed: s.changed, auto: s.auto,
      last: s.last ? { ...s.last, logRef: ctx.ref(s.last.log) } : null,
      // Only an allowed step can run or be turned on; an irreversible one asks with its note instead of a token.
      runToken: s.enabled && !s.irreversible && ctx.oneClick ? ctx.oneClick(`afterRun:run:${s.name}`, clickData(s, "run")) : null,
      autoToken: s.enabled && !s.auto && !s.irreversible && ctx.oneClick ? ctx.oneClick(`afterRun:auto:${s.name}`, clickData(s, "auto")) : null,
      result: own[s.name] ?? null, asking: asking === s.name,
      // 18b fields; a hub older than 18b sends none, so the step reads as a command run after a translation run.
      when: s.when ?? "after", kind: s.kind ?? "command", script: s.script ?? null, args: s.args ?? [], cwd: s.cwd ?? "",
      requiresPython: s.requires_python ?? "", python: s.python ?? null,
      pythons: s.kind === "script" && s.python ? pythonChoices(ctx, s.python, data.interpreters ?? []) : [],
    })),
    // A preset counts as added when every one of its steps is listed (by name, any case).
    presets: data.presets.map((p) => ({ id: p.id, name: p.name, suggested: p.suggested,
      added: p.steps.length > 0 && p.steps.every((s) => names.has(s.name.toLowerCase())) })),
  };
}

/** The app-files comparison (this read's, or the last good one beside a failure), or null. */
function appFilesOf(ctx: TabContext): AppFiles | null {
  const result = ctx.check<AppFiles>("app_files");
  return (result?.ok ? result.data : result?.lastGood?.data) ?? null;
}

/** The folder part of a file pattern ("assets/l10n/app_{file_tag}.arb" -> "assets/l10n"; "." for the project root). */
function folderOf(pattern: string): string {
  return pattern.replace(/\\/g, "/").split("/").slice(0, -1).join("/") || ".";
}

/** The App files part: each set's copy with its picker, or null until the comparison is read (or when it failed). */
export function appFilesView(ctx: TabContext): AppFilesView | null {
  const doc = appFilesOf(ctx);
  // An answer that names a settings problem has nothing to choose from; the settings notes above say why.
  if (!doc || doc.error) {
    return null;
  }
  const choices = doc.links.map((l) => {
    // The kept copy first, then the others found, without repeats; each shown by its folder.
    const values = [...new Set([...(l.app ? [l.app] : []), ...l.options])];
    return { resource: l.resource, translation: folderOf(l.translation), app: l.app ? folderOf(l.app) : null, how: l.how,
      options: values.map((v) => ({ value: v, label: folderOf(v) })) };
  });
  const picked = ctx.memory[PICKED] as PickedSet[] | undefined;
  return { choices, none: !choices.some((c) => c.app),
    ask: picked?.length ? { folder: folderOf(picked[0].pattern),
      sets: picked.map((p) => ({ resource: p.resource, translation: folderOf(p.translation) })) } : null };
}

/** One set a picked app file can be a copy of, with the pattern that would be kept for it. */
export interface PickedSet {
  resource: string;
  translation: string;
  pattern: string;
}

/** How many folder names two folders share at their start plus at their end ("web/l10n" and "web/assets": 1). */
function sharedFolders(a: string, b: string): number {
  const x = a.toLowerCase().split("/");
  const y = b.toLowerCase().split("/");
  const most = Math.min(x.length, y.length);
  let head = 0;
  while (head < most && x[head] === y[head]) {
    head += 1;
  }
  // The end is counted only over what the start did not already use, so one name never counts twice.
  let tail = 0;
  while (tail < most - head && x[x.length - 1 - tail] === y[y.length - 1 - tail]) {
    tail += 1;
  }
  return head + tail;
}

/**
 * The sets a file the owner picked can be a copy of: those whose language files are named like it. Empty when none is
 * (another kind of file, or the English file itself); one entry when it is clear; several when the owner must say.
 *
 * Fix: with two sets naming their files alike (two folders of app_{file_tag}.arb), the pick went to whichever came
 * first. Now the set that corresponds is taken: first the one whose translation folder is the picked folder, then the
 * one the tool's comparison of the texts already ties to that folder (`links`), then the one whose folder path is
 * closest. Only a real tie is left to the owner.
 */
export function patternsForPick(sets: { resource: string; translation: string }[], relative: string,
  links: { resource: string; app: string | null; options: string[] }[] = []): PickedSet[] {
  const file = relative.replace(/\\/g, "/");
  const name = file.split("/").pop() || "";
  const folder = file.split("/").slice(0, -1).join("/");
  const fits: PickedSet[] = [];
  for (const set of sets) {
    const template = set.translation.split("/").pop() || "";
    const [before, after] = template.split("{file_tag}");
    if (after === undefined || !name.toLowerCase().startsWith(before.toLowerCase()) || !name.toLowerCase().endsWith(after.toLowerCase())) {
      continue;
    }
    const tag = name.slice(before.length, name.length - after.length);
    // A language tag, as the tool reads one in a file name; the English file is the set itself, never its copy.
    if (!/^[A-Za-z]{2,3}([-_][A-Za-z0-9]{2,8})*$/.test(tag) || tag.toLowerCase() === "en") {
      continue;
    }
    fits.push({ resource: set.resource, translation: set.translation, pattern: folder ? `${folder}/${template}` : template });
  }
  if (fits.length < 2) {
    return fits;
  }
  const here = folder || ".";
  // A pick inside a set's own translation folder is that set's; the tool then refuses it with the reason.
  const own = fits.filter((f) => samePath(folderOf(f.translation), here));
  if (own.length === 1) {
    return own;
  }
  const tied = fits.filter((f) => links.some((l) => l.resource === f.resource
    && [...(l.app ? [l.app] : []), ...l.options].some((p) => samePath(folderOf(p), here))));
  if (tied.length === 1) {
    return tied;
  }
  const pool = tied.length ? tied : fits;
  const scores = pool.map((f) => sharedFolders(folderOf(f.translation), here));
  const best = Math.max(...scores);
  return pool.filter((_f, i) => scores[i] === best);
}

/** Keep one set's app copy (a pattern, "none" or "auto"); the line goes in the section and the comparison is read again. */
async function linkAppFiles(ctx: TabContext, resource: string, value: string): Promise<void> {
  const folder = ctx.project!.folder;
  const out = await ctx.run({ label: ctx.t("Keeping where the app's files are"), script: "translate",
    // The section's line says a failure with its log, so the run bar steps aside after the run.
    args: ["after_run", folder, "app-files-link", resource, value, "--json"], log: "onFailure", resultInTab: true });
  const refused = refusalOf(out.json);
  // Success is shown by the picker itself (UI guide 7.12): only a refusal or a failure gets a line.
  setNote(ctx, GENERAL, refused ? { level: "attention", line: refused.reason }
    : out.ok || out.reason === "cancel" ? null
      : { level: "problem", line: out.summary || unexplained(ctx, ctx.t("Where the app's files are was not saved, and the tool gave no reason."), out.log),
        ...(out.log ? { logRef: ctx.ref(out.log) } : {}) });
  ctx.requestCheck("app_files", "app files chosen");
  ctx.refresh();
}

/**
 * The line for a run that failed and sent no words of its own: *what* says what did not happen and that no reason
 * came, then what to do. Fix: these places all read "It did not work", which named neither. The log is only
 * mentioned when one was written, so the line never sends the person to a button that is not there.
 */
function unexplained(ctx: TabContext, what: string, log: string | null | undefined): string {
  const next = log ? ctx.t("Try again. If it fails again, press Open Log.") : ctx.t("Try again.");
  return `${what} ${next}`;
}

/** Same file path, whatever the case or slash direction (Windows paths compare that way). */
function samePath(a: string, b: string): boolean {
  return a.replace(/\\/g, "/").toLowerCase() === b.replace(/\\/g, "/").toLowerCase();
}

/** One Python as an option: its version (and build) first, then its path, so two installs read apart. */
function installLabel(ctx: TabContext, install: { version: string; free_threaded: boolean; path: string }): string {
  const version = install.free_threaded ? ctx.t("Python {version} free-threaded", { version: install.version })
    : ctx.t("Python {version}", { version: install.version });
  return `${version} · ${install.path}`;
}

/**
 * A script's Python list: the default (the tool's own Python) first, each install found, the current choice even
 * when the scan did not find it (a browsed path), then Browse… The current one is selected.
 */
export function pythonChoices(ctx: TabContext, current: AfterRunPython, installs: AfterRunInstall[]): PythonChoice[] {
  const out: PythonChoice[] = [{ value: "default", selected: !current.chosen,
    label: ctx.t("Default: the tool's Python") + (!current.chosen && current.version ? ` (${installLabel(ctx, current)})` : "") }];
  for (const install of installs) {
    out.push({ value: install.path, label: installLabel(ctx, install), selected: current.chosen && samePath(install.path, current.path) });
  }
  // A path chosen by Browse is not in the scan: it is still listed, so the list shows what runs.
  if (current.chosen && !out.some((o) => o.selected)) {
    out.push({ value: current.path, selected: true,
      label: current.version ? installLabel(ctx, current) : `${current.path} (${ctx.t("not found")})` });
  }
  out.push({ value: "browse", label: ctx.t("Browse…"), selected: false });
  return out;
}

/** The kept form values, or null when none or not this shape. */
function readDraft(value: unknown): StepDraft | null {
  const d = value as StepDraft | null;
  return d && typeof d === "object" && (d.kind === "command" || d.kind === "script") && typeof d.name === "string" ? d : null;
}

/** The form's values as the screen sent them (anything missing is empty), so a pick or an error never loses typing. */
function draftOf(raw: unknown): StepDraft {
  const d = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  const text = (key: string): string => (typeof d[key] === "string" ? (d[key] as string) : "");
  const when = WHENS.includes(d.when as AfterRunWhen) ? d.when as AfterRunWhen : "after";
  return { kind: d.kind === "script" ? "script" : "command", name: text("name"), command: text("command"), script: text("script"),
    args: text("args"), cwd: text("cwd"), requires: text("requires"), when, irreversible: d.irreversible === true,
    editing: typeof d.editing === "string" && d.editing ? d.editing : null };
}

/** A listed step as form values, for Edit. */
function draftFromStep(step: AfterRunStep): StepDraft {
  return { kind: step.kind === "script" ? "script" : "command", name: step.name, command: step.kind === "script" ? "" : step.command,
    script: step.script ?? "", args: (step.args ?? []).join("\n"), cwd: step.cwd ?? "", requires: step.requires_python ?? "",
    when: step.when ?? "after", irreversible: step.irreversible, editing: step.name };
}

/** A path inside the project as the settings write it (relative, forward slashes), or null when it is outside. */
export function insideProject(folder: string, file: string): string | null {
  const base = folder.replace(/\\/g, "/").replace(/\/+$/, "");
  const path = file.replace(/\\/g, "/");
  // Compared without case: Windows paths are, and a project picked on another drive spelling is still outside.
  if (!path.toLowerCase().startsWith(base.toLowerCase() + "/")) {
    return null;
  }
  return path.slice(base.length + 1);
}

/**
 * The settings entry for a form, or the line that says what is missing. A command step keeps its command line as
 * typed; a script step has its file, one argument per line, a working folder and the Python version it needs.
 */
export function stepFromDraft(ctx: TabContext, d: StepDraft): { step: Record<string, unknown> } | { line: string } {
  const name = d.name.trim();
  if (!name || name.length > MAX_NAME || /[\r\n]/.test(name)) {
    // A command step needs both, so its line names both (as before 18b); a script step's file is checked below.
    return { line: d.kind === "command" ? ctx.t("Type a name and a command (one line each), then click Add Step.")
      : ctx.t("Type a name on one line, then click Add Step.") };
  }
  const step: Record<string, unknown> = { name };
  if (d.kind === "script") {
    const script = d.script.trim();
    if (!script || /[\r\n]/.test(script)) {
      return { line: ctx.t("Choose the script's file, then click Add Step.") };
    }
    step.script = script;
    // One argument per line, so an argument with a space needs no quoting; blank lines are not arguments.
    const args = d.args.split(/\r?\n/).map((a) => a.trim()).filter((a) => a.length > 0);
    if (args.length) {
      step.args = args;
    }
    if (d.requires.trim()) {
      step.requires_python = d.requires.trim();
    }
  } else {
    const command = d.command.trim();
    if (!command || command.length > MAX_COMMAND || /[\r\n]/.test(command)) {
      return { line: ctx.t("Type a name and a command (one line each), then click Add Step.") };
    }
    step.command = command;
  }
  // Only what differs from the defaults is written, so the settings stay as short as the step needs.
  if (d.cwd.trim()) {
    step.cwd = d.cwd.trim();
  }
  if (d.when !== "after") {
    step.when = d.when;
  }
  if (d.irreversible) {
    step.irreversible = true;
  }
  return { step };
}

/**
 * What a question names as running: the command, or for a script the Python path in place of the word "python",
 * so the owner consents to the program that really starts (and the folder when it is not the project's).
 */
function shownCommand(ctx: TabContext, step: AfterRunStep): string {
  const command = step.kind === "script" && step.python ? step.python.path + step.command.replace(/^python/, "") : step.command;
  return step.cwd ? ctx.t("{command} (in {folder})", { command, folder: step.cwd }) : command;
}

/** The listed step called `name` (any case), or null. */
function stepOf(ctx: TabContext, name: unknown): AfterRunStep | null {
  if (typeof name !== "string") {
    return null;
  }
  return dataOf(ctx)?.list.steps.find((s) => s.name.toLowerCase() === name.toLowerCase()) ?? null;
}

/** The card a click's run bar and question open in: the step's own, or the section's. */
export function afterRunAnchor(op: string, args: unknown): string | null {
  const name = (args as { name?: unknown } | null)?.name;
  if (op.startsWith("after") && typeof name === "string" && op !== "afterAdd") {
    return "after:" + name;
  }
  return op.startsWith("after") ? AFTER_RUN_ANCHOR : null;
}

/** The first refusal's reason of an answer, if any. */
function refusalOf(json: unknown): AfterRunReason | null {
  const doc = json as { refused?: AfterRunReason[] } | null;
  return doc?.refused?.length ? doc.refused[0] : null;
}

/** Run one switch act (enable, disable, auto on/off) and record its line; the list is read again. */
async function switchAct(ctx: TabContext, step: AfterRunStep, args: string[], label: string, done: string): Promise<void> {
  const folder = ctx.project!.folder;
  // The step's line says the result with its log, so the run bar steps aside after the run.
  const out = await ctx.run({ label, script: "translate", args: ["after_run", folder, ...args, "--json"], log: "onFailure", resultInTab: true });
  const refused = refusalOf(out.json);
  setNote(ctx, step.name, refused ? { level: "attention", line: refused.reason }
    : out.ok ? { level: "ok", line: done }
      : out.reason === "cancel" ? null
        : { level: "problem", line: out.summary || unexplained(ctx, ctx.t("{step} was not changed, and the tool gave no reason.", { step: step.name }), out.log),
          ...(out.log ? { logRef: ctx.ref(out.log) } : {}) });
  ctx.requestCheck("after_run", "step changed");
  ctx.refresh();
}

/** Run Now: the step runs in the project folder; its result, time and log are shown in its card. */
async function runStep(ctx: TabContext, step: AfterRunStep): Promise<void> {
  const folder = ctx.project!.folder;
  const out = await ctx.run({ label: ctx.t("Running {step}", { step: step.name }), script: "translate",
    args: ["after_run", folder, "run", step.name, ...(step.irreversible ? ["--confirm-irreversible"] : []), "--json"], log: "always",
    // The step's output streams into the bar in its card while it runs (UI plan 9.6); the card keeps the tail after.
    liveOutput: true,
    // The step runs the project's own command in its folder, so it may change any file there.
    writesProject: true, writesLocales: "all", resultInTab: true });
  const doc = out.json as AfterRunResult | null;
  const refused = refusalOf(doc);
  const ran = doc?.schema === "after-run-result.v1" ? doc.runs[0] : undefined;
  if (refused) {
    setNote(ctx, step.name, { level: "attention", line: refused.reason });
  } else if (ran) {
    const words = ctx.t("{result}. Took {seconds} s.", { result: ran.result, seconds: Math.round(ran.seconds * 10) / 10 });
    setNote(ctx, step.name, { level: ran.status === "done" ? "ok" : "problem", line: words, logRef: ctx.ref(ran.log),
      tail: (ran.tail || []).slice(-40) });
  } else if (out.reason !== "cancel") {
    setNote(ctx, step.name, { level: "problem", line: pinLog(out.summary || ctx.t("The step could not start. Open [the log](log:last), then try again."), out.log ? ctx.ref(out.log) : null),
      ...(out.log ? { logRef: ctx.ref(out.log) } : {}) });
  } else {
    setNote(ctx, step.name, null);
  }
  ctx.requestCheck("after_run", "step ran");
  ctx.refresh();
}

/**
 * One projconf change (add-after-step, remove-after-step); its line goes in the section. `names` are the steps the
 * values stand for, in order, given when there are several (a preset), so a Stop can say which were not added.
 */
async function changeSteps(ctx: TabContext, op: "add-after-step" | "remove-after-step", values: string[], done: string,
  names: readonly string[] = []): Promise<boolean> {
  // One run per value: Stop on one starts no later one (steps.ts).
  ctx = stepped(ctx);
  // Declared before the first run, so values never reached after a Stop are still listed as not done.
  const items = names.map((name) => ({ id: name, name }));
  plan(ctx, items);
  const folder = ctx.project!.folder;
  for (const [index, value] of values.entries()) {
    const out = await ctx.run({ label: op === "add-after-step" ? ctx.t("Adding a step after translation") : ctx.t("Removing a step after translation"),
      // The section's line says a failure with its log, so the run bar steps aside after the run (a Stop still
      // shows the bar with what was done and what not, stopNote).
      script: "translate", args: ["projconf", folder, "change", "--op", op, "--value", value, "--json"], log: "onFailure", item: items[index],
      resultInTab: true });
    const refused = (out.json as ProjectConfigChange | null)?.refused;
    if (refused?.length || !out.ok) {
      // Used only when the tool sent no words: it names which of the two changes did not happen.
      const what = op === "add-after-step" ? ctx.t("The step was not added, and the tool gave no reason.")
        : ctx.t("The step was not removed, and the tool gave no reason.");
      setNote(ctx, GENERAL, out.reason === "cancel" ? null : { level: refused?.length ? "attention" : "problem",
        line: refused?.length ? refused[0].reason : out.summary || unexplained(ctx, what, out.log),
        ...(out.log ? { logRef: ctx.ref(out.log) } : {}) });
      ctx.requestCheck("projconf", "steps changed");
      ctx.refresh();
      return false;
    }
  }
  setNote(ctx, GENERAL, { level: "ok", line: done });
  // The list comes from the settings (the after_run check follows projconf), and the save bar may now list the change.
  ctx.requestCheck("projconf", "steps changed");
  ctx.refresh();
  return true;
}

/** Ask in the step's card (or the section) before an act that needs the owner's click. */
function ask(ctx: TabContext, owner: string, request: ConfirmRequest): void {
  ctx.memory[ASKING] = owner;
  ctx.askConfirm(request);
  ctx.refresh();
}

/** The longest name and command a person may type (the settings keep them; a screen never sends more). */
const MAX_NAME = 80;
const MAX_COMMAND = 2000;

/** Every op of the section. True when the op was this section's. */
export async function handleAfterRun(op: string, args: unknown, ctx: TabContext): Promise<boolean> {
  // Saving a renamed step is two writes (add, then remove the old name): Stop on the first keeps the second from starting.
  ctx = stepped(ctx);
  if (!op.startsWith("after")) {
    return false;
  }
  const a = (args && typeof args === "object" ? args : {}) as Record<string, unknown>;
  if (!ctx.project) {
    ctx.refresh();
    return true;
  }
  if (op === "afterRecheck") {
    ctx.requestCheck("after_run", "check again");
    ctx.requestCheck("projconf", "check again");
    ctx.refresh();
    return true;
  }
  if (op === "afterOpenLogs") {
    // The folder comes from the tool's own answer, never from the screen.
    const logs = dataOf(ctx)?.list.log_folder;
    const opened = logs && ctx.revealFolder ? await ctx.revealFolder(logs) : false;
    // A folder that could not be opened is said in the section, so the click is never silent. The sentence
    // ends with what to do, because no button can make the folder (style guide 7.11).
    if (!opened) {
      setNote(ctx, GENERAL, { level: "attention", line: ctx.t("The log folder could not be opened. It is made by the first step that runs: run a step, then press Open Log Folder again.") });
    }
    ctx.refresh();
    return true;
  }
  if (op === "afterCopyLogs") {
    // Copy Path beside Open Log Folder: the same folder (from the tool's answer, never the screen) on the clipboard.
    const logs = dataOf(ctx)?.list.log_folder;
    const copied = logs && ctx.copyText ? await ctx.copyText(logs) : false;
    // The redraw replaces the button, so the outcome is a line in the section either way; a refusal ends with what to do.
    setNote(ctx, GENERAL, copied ? { level: "ok", line: ctx.t("Path copied.") }
      : { level: "attention", line: ctx.t("The log folder path could not be copied. It is made by the first step that runs: run a step, then press Copy Path again.") });
    ctx.refresh();
    return true;
  }
  if (op === "afterAddPreset") {
    const preset = dataOf(ctx)?.presets.find((p) => p.id === a.id);
    if (!preset) {
      ctx.requestCheck("after_run", "presets changed");
      ctx.refresh();
      return true;
    }
    // Adding only lists the steps: each still needs Allow on this PC before it can run.
    await changeSteps(ctx, "add-after-step", preset.steps.map((s) => JSON.stringify(s)),
      ctx.t("{name} was added. Allow each step on this PC before it can run.", { name: preset.name }),
      preset.steps.map((s) => s.name));
    return true;
  }
  if (op === "afterAdd") {
    // The form's values are kept first, so a refusal below leaves what was typed in place.
    const draft = draftOf(a);
    ctx.memory[DRAFT] = draft;
    const built = stepFromDraft(ctx, draft);
    if ("line" in built) {
      setNote(ctx, GENERAL, { level: "attention", line: built.line });
      ctx.refresh();
      return true;
    }
    const old = draft.editing ? stepOf(ctx, draft.editing) : null;
    // Edit keeps what the form does not show (the note and the exit-code words, as a preset wrote them).
    if (old?.note) {
      built.step.note = old.note;
    }
    if (old && Object.keys(old.exit_codes || {}).length) {
      built.step.exit_codes = old.exit_codes;
    }
    const name = String(built.step.name);
    const renamed = !!old && old.name.toLowerCase() !== name.toLowerCase();
    const ok = await changeSteps(ctx, "add-after-step", [JSON.stringify(built.step)],
      old ? ctx.t("{step} was saved. Allow it on this PC again before it runs.", { step: name })
        : ctx.t("{step} was added. Allow it on this PC before it can run.", { step: name }));
    // A renamed step is added under its new name; the old name goes, so the list does not keep both.
    if (ok && renamed) {
      await changeSteps(ctx, "remove-after-step", [old!.name], ctx.t("{step} was saved. Allow it on this PC again before it runs.", { step: name }));
    }
    if (ok) {
      ctx.memory[DRAFT] = undefined;
      ctx.refresh();
    }
    return true;
  }
  if (op === "afterAppFilesSet" || op === "afterAppFilesSetCancel") {
    // The answer to "which translation files is this a copy of": only a set that was offered, with its own pattern.
    const chosen = (ctx.memory[PICKED] as PickedSet[] | undefined)?.find((p) => p.resource === a.resource);
    ctx.memory[PICKED] = undefined;
    if (op === "afterAppFilesSet" && chosen) {
      await linkAppFiles(ctx, chosen.resource, chosen.pattern);
      return true;
    }
    ctx.refresh();
    return true;
  }
  if (op === "afterAppFiles") {
    // A choice made in the list settles the question about an earlier pick.
    ctx.memory[PICKED] = undefined;
    // The picker's choice: a folder offered, None (the app has no copy) or Find Again (the tool decides again).
    const resource = typeof a.resource === "string" ? a.resource : "";
    const value = typeof a.value === "string" ? a.value : "";
    if (!resource || !value) {
      ctx.refresh();
      return true;
    }
    await linkAppFiles(ctx, resource, value);
    return true;
  }
  if (op === "afterAppFilesPick") {
    // Choose File… for a copy the tool did not find: one of the app's language files, inside the project.
    const folder = ctx.project.folder;
    const picked = ctx.pickFile ? await ctx.pickFile({ title: ctx.t("Choose one of the app's language files"), action: ctx.t("Use This Folder"),
      folder }) : null;
    if (picked) {
      const rel = insideProject(folder, picked);
      const doc = appFilesOf(ctx);
      const found = rel === null ? [] : patternsForPick(doc?.sets ?? [], rel, doc?.links ?? []);
      ctx.memory[PICKED] = undefined;
      if (!found.length) {
        // Outside the project, or not named like a language file of any set: nothing is kept, and the line says what to pick.
        setNote(ctx, GENERAL, { level: "attention", line: ctx.t("Choose a language file inside this project, named like the translation files (app_de.arb).") });
        ctx.refresh();
        return true;
      }
      if (found.length > 1) {
        // Nothing is kept until the owner says which set; the question opens in the section (no pop-up).
        ctx.memory[PICKED] = found;
        setNote(ctx, GENERAL, null);
        ctx.refresh();
        return true;
      }
      await linkAppFiles(ctx, found[0].resource, found[0].pattern);
      return true;
    }
    ctx.refresh();
    return true;
  }
  if (op === "afterEditCancel") {
    // Clear the form: Cancel on an Edit, or Clear on a half-typed new step.
    ctx.memory[DRAFT] = undefined;
    setNote(ctx, GENERAL, null);
    ctx.refresh();
    return true;
  }
  if (op === "afterPickScript") {
    const draft = draftOf(a.draft);
    ctx.memory[DRAFT] = draft;
    const folder = ctx.project.folder;
    const picked = ctx.pickFile ? await ctx.pickFile({ title: ctx.t("Choose the Python script to run"), action: ctx.t("Use This Script"),
      filters: { [ctx.t("Python scripts")]: ["py"] }, folder }) : null;
    if (picked) {
      const rel = insideProject(folder, picked);
      // The settings travel with the project, so a script outside it would point at another folder on another PC.
      if (rel === null) {
        setNote(ctx, GENERAL, { level: "attention", line: ctx.t("Choose a script inside this project's folder.") });
      } else {
        ctx.memory[DRAFT] = { ...draft, kind: "script", script: rel };
        setNote(ctx, GENERAL, null);
      }
    }
    ctx.refresh();
    return true;
  }
  const step = stepOf(ctx, a.name);
  if (!step) {
    // The step is gone or renamed since the screen drew it: read the list again.
    setNote(ctx, GENERAL, { level: "attention", line: ctx.t("The list changed since it was shown. Check it and click again.") });
    ctx.requestCheck("after_run", "step not found");
    ctx.refresh();
    return true;
  }
  switch (op) {
    case "afterAllow":
      ask(ctx, step.name, { text: ctx.t("Allow {step} to run on this PC? It runs: {command}", { step: step.name, command: shownCommand(ctx, step) }),
        // Owner ruling: allowing is reversible (Stop Allowing undoes it), so the button's click is the go-ahead.
        // The command the card lists is the step's own description, so nothing the question said is lost.
        action: ctx.t("Allow Step"), data: clickData(step, "enable"), anchor: "after:" + step.name, direct: true });
      return true;
    case "afterDisallow":
      // Taking the permission back only stops something from running, so no question.
      await switchAct(ctx, step, ["disable", step.name], ctx.t("Stopping {step} from running", { step: step.name }),
        ctx.t("{step} no longer runs on this PC.", { step: step.name }));
      return true;
    case "afterAuto":
      if (a.on !== true) {
        await switchAct(ctx, step, ["auto", step.name, "off"], ctx.t("Turning off the automatic run"),
          ctx.t("{step} no longer runs by itself.", { step: step.name }));
        return true;
      }
      // On for an irreversible step: the note first, because the opt-in is then the only consent each run gets.
      // A step before a run asks about before; after and check steps both run after translations are written.
      ask(ctx, step.name, { text: (step.when === "before"
        ? ctx.t("{note} Run {step} by itself before every translation run? If it fails, the translation does not start.", { note: step.note || "", step: step.name })
        : ctx.t("{note} Run {step} by itself every time translations are written?", { note: step.note || "", step: step.name })).trim(),
        // Owner ruling: switching on is reversible, so the click acts. An irreversible step keeps its question,
        // because the opt-in is then the only consent each automatic run gets and the note must be read first.
        action: ctx.t("Turn On"), data: clickData(step, "auto"), anchor: "after:" + step.name, direct: !step.irreversible });
      return true;
    case "afterRun":
      // An irreversible step asks with its note; one that can be undone runs from its one-click token (confirm()).
      ask(ctx, step.name, { text: step.irreversible
        ? ctx.t("{note} Run {step} now?", { note: step.note || "", step: step.name }).trim()
        : ctx.t("Run {step} now? It runs: {command}", { step: step.name, command: shownCommand(ctx, step) }),
      // Owner ruling: a step that can be undone runs on the click; an irreversible one keeps its question.
      action: ctx.t("Run Now"), data: clickData(step, "run"), anchor: "after:" + step.name, direct: !step.irreversible });
      return true;
    case "afterRemove":
      ask(ctx, step.name, { text: ctx.t("Remove {step} from this project's steps after translation?", { step: step.name }),
        action: ctx.t("Remove Step"), data: clickData(step, "remove"), anchor: "after:" + step.name });
      return true;
    case "afterEdit":
      // The form below the list opens filled with this step; saving replaces it in place (same name).
      ctx.memory[DRAFT] = draftFromStep(step);
      setNote(ctx, GENERAL, null);
      ctx.refresh();
      return true;
    case "afterPython":
      await choosePython(ctx, step, typeof a.choice === "string" ? a.choice : "");
      return true;
    default:
      ctx.refresh();
      return true;
  }
}

/** The answer to the section's question or one-click button. True when the data was this section's. */
export async function confirmAfterRun(data: unknown, ctx: TabContext): Promise<boolean> {
  const d = data as AfterRunConfirm | null;
  if (!d || d.kind !== "afterRun") {
    return false;
  }
  ctx.memory[ASKING] = undefined;
  const step = stepOf(ctx, d.name);
  // Only the owner's real click acts, and only on the step as it was shown.
  if (!ctx.clicked || !ctx.project || !step || step.command !== d.command) {
    if (ctx.clicked) {
      setNote(ctx, d.name, { level: "attention", line: ctx.t("The step changed since it was shown. Check it and click again.") });
      ctx.requestCheck("after_run", "step changed");
    }
    ctx.refresh();
    return true;
  }
  switch (d.action) {
    case "enable":
      await switchAct(ctx, step, ["enable", step.name], ctx.t("Allowing {step}", { step: step.name }),
        ctx.t("{step} is allowed on this PC.", { step: step.name }));
      break;
    case "auto":
      await switchAct(ctx, step, ["auto", step.name, "on", ...(step.irreversible ? ["--confirm-irreversible"] : [])],
        ctx.t("Turning on the automatic run"), step.when === "before"
          ? ctx.t("{step} now runs by itself before every translation run.", { step: step.name })
          : ctx.t("{step} now runs by itself every time translations are written.", { step: step.name }));
      break;
    case "run":
      await runStep(ctx, step);
      break;
    case "remove":
      await changeSteps(ctx, "remove-after-step", [step.name], ctx.t("{step} was removed.", { step: step.name }));
      break;
    case "python":
      // The path asked about is the one kept: the click consented to that Python, not whatever is picked later.
      if (d.path) {
        await switchAct(ctx, step, ["python", step.name, d.path], ctx.t("Choosing the Python for {step}", { step: step.name }),
          ctx.t("{step} now runs with {path}.", { step: step.name, path: d.path }));
      }
      break;
  }
  return true;
}

/**
 * The script's Python list changed. Default needs no click (the tool's own Python); a path, found or browsed, asks
 * first in the step's card, because the Python is the program that runs (after-run.v1: `python` needs the click).
 */
async function choosePython(ctx: TabContext, step: AfterRunStep, choice: string): Promise<void> {
  if (choice === "default") {
    await switchAct(ctx, step, ["python", step.name, "default"], ctx.t("Choosing the Python for {step}", { step: step.name }),
      ctx.t("{step} now runs with the tool's own Python.", { step: step.name }));
    return;
  }
  let path = choice;
  if (choice === "browse") {
    // Windows names a Python by its .exe; elsewhere it has no extension, so no filter is set there.
    const filters = process.platform === "win32" ? { [ctx.t("Programs")]: ["exe"] } : undefined;
    const picked = ctx.pickFile ? await ctx.pickFile({ title: ctx.t("Choose the Python for {step}", { step: step.name }),
      action: ctx.t("Use This Python"), ...(filters ? { filters } : {}) }) : null;
    // Cancelled: the list goes back to what it was, with nothing changed.
    if (!picked) {
      ctx.refresh();
      return;
    }
    path = picked;
  }
  if (!path) {
    ctx.refresh();
    return;
  }
  ask(ctx, step.name, { text: ctx.t("Run {step} with the Python at {path}?", { step: step.name, path }),
    // Owner ruling: choosing a Python is reversible (pick another), so the file pick plus the click is the go-ahead.
    action: ctx.t("Use This Python"), data: { ...clickData(step, "python"), path }, anchor: "after:" + step.name, direct: true });
}

/** What the steps before a translation run left: ok to translate, or the line that says why not, with its log. */
/** `stopped`: the person pressed Stop on the steps; the run bar says so and the caller adds no line of its own. */
export type BeforeOutcome = { ok: true } | { ok: false; stopped?: true; line: string; log: string | null };

/**
 * Run the project's steps set to run automatically before a translation run (18b, `run-auto --when before`). The tool
 * is asked before every translation run; with no such step on it runs nothing and exits at once (after-run.v1
 * "Consent"). A failed or refused one stops the translation run: that is what
 * a step before a run is for (fetching the newest texts, say), and translating without it would translate old text.
 */
export async function runBeforeSteps(ctx: TabContext): Promise<BeforeOutcome> {
  const folder = ctx.project?.folder;
  if (!folder) {
    return { ok: true };
  }
  // Fix: the run was skipped when the step list in this window showed none on. The switch is kept in the tool's own
  // data, which no check watches, so a step turned on from a console or another window was skipped and old text was
  // translated. The tool alone knows what is on, so it is always asked.
  const out = await ctx.run({ label: ctx.t("Running the steps before translation"), script: "translate",
    args: ["after_run", folder, "run-auto", "--when", "before", "--json"], log: "always", auto: true,
    // The steps' own output streams into the bar while they run (UI plan 9.6).
    liveOutput: true,
    // A step runs the project's own command in its folder, so it may change any file there.
    writesProject: true, writesLocales: "all",
    // Its end is not the end of a translation run: neither the automatic commit nor the steps after one follow it.
    beforeTranslation: true,
    // Fix: the tool is now asked before every translation run, and with no step on each ask left a log file and
    // flashed its own bar. With nothing set to run it leaves no trace, as the automatic run after translation does.
    quietWhen: nothingSet });
  // Only an ask that ran something can have changed the steps' state; a quiet one needs no new read.
  if (!ranNothing(out)) {
    ctx.requestCheck("after_run", "steps before translation ran");
  }
  // Stopped by the person (on the steps' run bar): the bar already says so, and the translation does not start.
  // Fix: a Stop was reported as "a step before translation did not finish (Stopped.)", a problem with a fix to look
  // for when there was none.
  if (out.reason === "cancel") {
    return { ok: false, stopped: true, line: "", log: null };
  }
  const doc = out.json as AfterRunResult | null;
  if (ranNothing(out) || (out.ok && doc?.schema === "after-run-result.v1" && doc.runs.every((r) => r.status === "done"))) {
    return { ok: true };
  }
  // The first reason the tool gave (a refusal, a failed step's result, a skipped step), else the run's own line.
  const failed = doc?.runs.find((r) => r.status !== "done");
  const why = doc?.refused[0]?.reason || (failed ? `${failed.name}: ${failed.result}` : "") || doc?.skipped[0]?.reason || out.summary;
  return { ok: false, log: out.log,
    line: ctx.t("Not translated: a step before translation did not finish ({why}). Fix it on [Setup > After Translating](tab:after), then translate again.", { why }) };
}

/** Any other answer closes this section's question too, so its bar is not left open in a step's card. */
export function forgetAfterRunQuestion(ctx: TabContext): void {
  ctx.memory[ASKING] = undefined;
}
