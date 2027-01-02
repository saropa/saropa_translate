/*
 * Audit > Problems: the pure part of the tab (no vscode, no files, no runs), so every rule can be
 * tested on its own:
 *   - the view model the screen draws (rows, groups), built from the project check (project-check.v1)
 *     and the "repairs" check kind (repair.v1 plus bad translations; its reported bugs are drawn on the
 *     Issues tab's developer card, which reuses buildQa and the qa-close command lines kept here);
 *   - which actions a row offers, decided here once so the screen never guesses;
 *   - the command lines of every action, built here so a test can read each one.
 *
 * Command lines always put the options first and the positional parts after "--": a translation
 * that starts with "-" ("-5 items") must reach the tool as a value, never as an option.
 */
import type { FixEverythingView } from "./problemsFixAll";
import type { FailedView } from "./problemsFailed";
import type { GuidedView } from "./problemsGuided";
import type { HandoverView } from "./problemsHandover";
import type { AppUpdateView } from "../repairStatus";
import { CauseCard, Fix, ScreenFix } from "../../causes";
import * as crypto from "crypto";

import { BadTranslations, QaItem, QaView, RepairsData } from "../../checks/kinds/repairs";
import { HeldText } from "../../checks/kinds/flutter";
import { CatalogRow, SettingsData } from "../../checks/kinds/settings";
import { ProblemKind, ProblemSeverity, ProjectCheck } from "../../checks/types";
import { modelLabel } from "./reviewModel";
import { TextDiff, foldRanges, textDiff, textDirection } from "./textDiff";
// Type only (erased): the Repairs needed card's view, built by Overview's controller (W9).
import type { SuggestionCard } from "./overview";
import type { ApprovalState, ApprovalSwitch } from "../approval";
import type { IssuesState } from "./issuesModel";
// Type only (erased): the broken-file cards (Resolve Conflict).
import type { BrokenFileView } from "../conflicts";

/** One problem row of project-check.v1 (`checks` is in the contract; checks/types.ts predates it). */
export type Problem = ProjectCheck["problems"][number] & { checks?: string[] };

/** One repair of repair.v1. */
export type Repair = RepairsData["repairs"][number];

/** What a row offers; the screen turns each id into its button or menu entry. */
export type RowAction = "fix" | "edit"
  /**
   * Retranslate: a looped or garbled value needs new words from the model. The button only marks the text for the next
   * translation run (`levels queue`); it never runs a model, and the owner starts the run on Translate.
   */
  | "retranslate" | "fine" | "keepText" | "keepWord" | "remove" | "removeUnused" | "where" | "meaning"
  /** Allow This Difference (settings UI plan 4.5): a parity exception (D4) or a text allowed to match English (D5). */
  | "allowDiff"
  /** Add to Glossary (settings UI plan 4.5, ruling O-S2): one fixed translation in the project's glossary. */
  | "glossary"
  /**
   * Revert to English: a translation holding letters of another script (Korean in Hebrew) removed, so the app shows
   * English; no model, one backup, Undo (`repair --revert-script`).
   */
  | "revertEnglish"
  /** Translate Again: a held text sent once more on purpose (`run --key`; a model run, inline confirm). */
  | "retry"
  /**
   * Write by Hand: the row's Edit field opened with the model's held answer, its fixed number taken out (held rows
   * with a kept answer only). It saves through Edit's own Save and inline confirm, never by itself.
   */
  | "handEdit"
  /**
   * Accept as Is: the held answer written unchanged on its one click (`set --accept-held`, backup and Undo). Only on
   * a row held because its one form uses the same words as other (HOLD_SINGULAR_KEPT) with a kept answer: in a
   * language whose words for 1 rightly match other, that answer is right as it is.
   */
  | "acceptHeld";

/** The severities in their fixed order, worst first (contract: groups and rows follow it). */
export const SEVERITIES: readonly (ProblemSeverity)[] = ["broken", "warning", "missing", "unused"];

/**
 * A row's kind: the check's kinds, plus "not_in_catalog" for a text Saropa Lints found written in code
 * instead of a catalog (WS26, read from its lints.json envelope; not a project-check.v1 kind).
 */
export type RowKind = ProblemKind | "not_in_catalog" | "maybe_used" | "plural_held";
export const NOT_IN_CATALOG = "not_in_catalog";
/**
 * A text the translation run holds back (run-dry.v1 `held`, read by the "flutter" check): the same request already
 * wrote a fixed number into a plural form shown for other numbers too, so it is not sent again. A warning whose fix
 * is in its row: Edit (write it by hand) or Translate Again (try once more on purpose). Not a project-check.v1 kind.
 */
export const HELD = "plural_held";
/**
 * The hold code of a text whose answer used the same words for one item as for many over an older text with words of
 * its own (hub parking.HOLD_SINGULAR_KEPT, run-dry.v1 `held[].why`). Only these rows offer Accept as Is: the answer
 * passed every check, and the person decides whether its words are right for the language.
 */
export const HOLD_SINGULAR_KEPT = "plural_singular_kept";
/**
 * The hold code of an answer that repeats words the English does not (hub parking.HOLD_REPEAT). Like the one-form
 * hold it offers Accept as Is (some languages double a word on purpose); Write by Hand starts from the answer with the
 * repeat taken out, and the card shows the answer as the model gave it.
 */
export const HOLD_REPEAT = "repeated_words";
/** The holds whose kept answer a person may write unchanged (hub parking.ACCEPTABLE_HOLDS). */
const ACCEPTABLE_HOLDS: readonly string[] = [HOLD_SINGULAR_KEPT, HOLD_REPEAT];
/**
 * A text the unused scan could not call unused (project-check.v1 `unused` entry with `dynamic` true): code may
 * still read it. Its own group after "unused", never counted as unused and never offered for removal, so a
 * user cannot delete a text the app still shows.
 */
export const MAYBE_USED = "maybe_used";

/**
 * The `detail` of a certain unused text in a project with only English: no Remove action (the removal command
 * needs a second language's settings and never edits English), so the screen says to remove it by hand.
 */
export const ENGLISH_ONLY_DETAIL = "english_only";

/** The kinds in their fixed order (project-check.v1 "Kinds"), then the uncertain and Lints kinds. */
export const KINDS: readonly RowKind[] = ["placeholder_changed", "plural_broken", "markup_broken", "english_left", "garbage",
  "short_label", "brand_changed", "script_wrong", "outdated", "missing", "unused", MAYBE_USED, NOT_IN_CATALOG, HELD];

/**
 * The repair tool's reason key for a plural form a copy cannot fill (every plural suggestion's sibling): the text
 * needs new words, so its next steps are Edit and, with model runs allowed, Translate Again (owner decision D8).
 */
export const PLURAL_NEEDS_WORDS = "repair.skip.plural_needs_words";

/**
 * The reason key the tab gives a row whose suggested fix the person turned down (Reject): the row then has no fix
 * and moves to "write by hand" (plan 4.7a R-P14). Not a repair tool key, so it never collides with one.
 */
export const REJECTED = "rejected";

/** Kinds whose rows may be a word or text that should stay English (WOW 7). */
const KEEP_KINDS: readonly ProblemKind[] = ["english_left", "brand_changed"];

/** The short-label warnings: one group, dismissed by their own command (`findings accept`). */
export const LABEL_KIND: ProblemKind = "short_label";

/**
 * Kinds whose "It's fine" goes through `findings accept --check <id>` (not `set --accept-finding`): their check is not
 * a validator finding of the value, so `set` refuses it. Short labels and outdated texts (hub/health/kinds.py OWN_CHECKS).
 */
export const OWN_CHECK_KINDS: Readonly<Record<string, string>> = { short_label: "label.suspicious", outdated: "text.outdated" };

/**
 * `findings accept <project> (--all | --select FILE)`: dismiss short-label warnings (dismiss.v1).
 * Fix: this sent the folder, and the tool now writes a project's own records only for a project named by
 * its registered name (hub.write.approval); the caller passes the project argument (name when known).
 */
export function dismissLabelArgs(project: string, selectFile: string | null, reason: string,
  check: string = OWN_CHECK_KINDS[LABEL_KIND]): string[] {
  return ["findings", "accept", ...(selectFile ? ["--select", selectFile] : ["--all"]), "--check", check, "--reason", reason,
    "--format", "json", "--", project];
}

/** The rule codes' kinds the bulk Keep All covers: english_left_untranslated, unreadable_text, short_label_suspicious. */
export const KEEP_ALL_KINDS: readonly string[] = ["english_left", "garbage", "short_label"];

/**
 * `findings accept <project> --all --kind KIND [--locale TAG]`: keep every text of one rule code as it is (dismiss.v1),
 * in one language or in all. The same "It's Fine" records as the per-row button, so the same Undo takes them back
 * (`restoreLabelArgs`, one run per check id the result names).
 */
export function keepKindArgs(project: string, kind: string, locale: string | null, reason: string): string[] {
  return ["findings", "accept", "--all", "--kind", kind, ...(locale ? ["--locale", locale] : []), "--reason", reason,
    "--format", "json", "--", project];
}

/** `findings unaccept <project> --select FILE`: the undo (named like the accept, for the same reason). */
export function restoreLabelArgs(project: string, selectFile: string, check: string = OWN_CHECK_KINDS[LABEL_KIND]): string[] {
  return ["findings", "unaccept", "--select", selectFile, "--check", check, "--format", "json", "--", project];
}

/** One dismissed text, as dismiss.v1 names it. */
export interface LabelItem {
  resource: string;
  key: string;
  locale: string;
  /** The check the dismissal recorded (dismiss.v1 `check`); the Undo takes back that one. */
  check?: string;
}

/** The texts of a dismiss.v1 document; [] for anything else. */
export function dismissedItems(json: unknown): LabelItem[] {
  const doc = json && typeof json === "object" ? json as { schema?: unknown; items?: unknown; check?: unknown } : null;
  if (doc?.schema !== "dismiss.v1" || !Array.isArray(doc.items)) {
    return [];
  }
  // An item names its own check (a whole-kind keep records several ids); an older document names one for all items.
  const check = typeof doc.check === "string" ? doc.check : OWN_CHECK_KINDS[LABEL_KIND];
  return doc.items.filter((i) => i && typeof i === "object").map((i) => {
    const x = i as Record<string, unknown>;
    return { resource: String(x.resource ?? ""), key: String(x.key ?? ""), locale: String(x.locale ?? ""),
      check: typeof x.check === "string" && x.check ? x.check : check };
  });
}

/** At most this many words of the English are offered for "Always Keep a Word in English". */
const MAX_WORDS = 8;
/** At most this many places of use are offered per row ("Open in Code"). */
const MAX_WHERE = 3;

/** One row as the screen draws it. */
export interface RowView {
  /** The problem id (`p-...`) or, for an unused text, `u-` plus a hash of its file and ID. */
  id: string;
  group: string;
  severity: ProblemSeverity;
  kind: RowKind;
  key: string;
  locale: string;
  resource: string;
  english: string;
  value: string | null;
  /** One line from the checks, for the row's detail line (English from the tool, as the contract says). */
  detail: string;
  /**
   * Rows with the `length.blowup` check only: the limit it set and the value's length, as the tool measured them. The
   * Long texts list reads these two numbers and nothing else, so the 4 x + 10 rule lives only in the tool.
   */
  blowup?: { limit: number; length: number };
  known: boolean;
  /** What closes a broken or missing text (coverage.ts NextStep); absent on warnings and from an older tool. */
  next?: string;
  /** Places the app uses this text: a label ("lib/home.dart:42") and a token for openRef. */
  where: { label: string; ref: string }[];
  /** The translation file holding the text, with its line when known ("lib/l10n/app_de.arb:12"). */
  file?: { label: string; ref: string } | null;
  /**
   * True on a row known only from the uncut list (problems_export, item 31): that file names no places of use, so
   * the row has no Open in Code and its card says where to look instead (its translation file is still Open File).
   * Absent on every other row.
   */
  placesUnknown?: boolean;
  repair: { id: string; kind: Repair["kind"]; before: string; after: string; highlight: Repair["highlight"]; needsReview: boolean } | null;
  /**
   * Why the repair tool offers no safe fix for this row: its reason key (which decides the next step) and its
   * sentence (null from a tool that sends the key alone). Null or absent: the row has a fix, or the tool never
   * looked at it (a warning, a missing or unused text, a held text).
   */
  skip?: { reasonKey: string; reason: string | null } | null;
  /** Unused-scan rows only: code may still read the text (kind "maybe_used"), so it is never offered for removal. */
  dynamic: boolean;
  /**
   * "Maybe still used" summary rows only: how many texts the one pattern holds and a few of their IDs. The row
   * stands for the whole pattern, so thousands of texts are a few lines to decide on, not one line each.
   */
  count?: number;
  examples?: string[];
  /** Held rows only: the model whose answer is held, by name and size ("Qwen 3.5 9B"), never its tag. */
  model?: string;
  /**
   * How often this text in this language was removed before (C12 points 1-2): by a click, by the always-remove setting
   * or as a rejected meaning. `repeat` from two removals on: the row then says it keeps breaking and offers help
   * (Choose Another Model beside its Edit and Add to Glossary). Absent when never removed.
   */
  removed?: { count: number; bySetting: number; repeat: boolean };
  /** Held rows only: the start of Write by Hand (the held answer without its fixed number or repeat), when one was kept. */
  draft?: string;
  /**
   * Repeated-words rows only: the answer as the model gave it, when it differs from `draft`. The card shows it as the
   * held answer, because it is what Accept as Is writes.
   */
  heldAnswer?: string;
  /**
   * Held rows offering Accept as Is only: the tool's hashes of the answer and of the text the card shows (run-dry.v1
   * `answer_hash`, `current_hash`), sent back unchanged so the tool writes only that answer over only that text.
   */
  answerHash?: string;
  currentHash?: string;
  /**
   * Held rows only: true when the text the file holds now is the one the run kept at the park, so the card may call it
   * "Kept text"; otherwise the card says "Text in the file" (it changed after the park, or the tool cannot tell).
   */
  kept?: boolean;
  /**
   * Held rows of the one-form hold with an answer whose Accept as Is the tool would refuse: the stable reason code
   * (run-dry.v1 `acceptable_reason`). The card then shows a sentence naming the fix on the same card instead of a
   * button that would only refuse. Absent on every other row.
   */
  heldBlocked?: string;
  /**
   * Held rows whose card shows both the text in the file (`value`) and the held answer (`draft`): where the two
   * differ, as [start, end) ranges on each (`before` in value, `after` in draft), so the card marks them. Absent when
   * the card shows only one of them, when they are equal, or when the texts are too long to compare cheaply (the card
   * then shows both plainly).
   */
  heldMarks?: TextDiff;
  /**
   * Held rows with marks only: the unchanged stretches "Show Changes Only" folds on each text (`before` in value,
   * `after` in draft), as [start, end) ranges. Absent when neither text has a stretch long enough to fold, so the card
   * offers the toggle only where it changes something.
   */
  heldFolds?: TextDiff;
  /**
   * Held rows only: the writing direction of the row's language, which the card sets on the file's text and the held
   * answer, marked or not. dir="auto" guessed from the first letter, and a plural message starts with "{n", so a
   * right-to-left text was laid out left to right.
   */
  textDir?: "rtl" | "ltr";
  /** Words of the English that "Always Keep a Word in English" offers, in order. */
  words: string[];
  /**
   * Which project list "Allow This Difference" adds the row to: "parity" (a lost or extra placeholder or
   * link, catalog D4, a reason required) or "identical" (left the same as English, catalog D5); null when
   * the row offers no such action.
   */
  allow: AllowKind | null;
  actions: RowAction[];
  /** The hand tools offered on the For Translators tab only (problemsModel.translatorActions); absent on rows that have none. */
  translatorActions?: RowAction[];
  /**
   * The number of the open issue this row belongs to in the tool's issue record (Audit > Issues), or
   * null: the row then links to it. Filled by the controller from the "issues" check.
   */
  issue: number | null;
}

/** One group header: a (severity, kind) pair with its exact count from the check. */
export interface GroupView {
  id: string;
  severity: ProblemSeverity;
  kind: RowKind;
  /** The exact count (rows may be fewer when the check left some out). */
  count: number;
  /** How many languages its rows are in, counted over every row the extension holds; absent before rows are known. */
  languages?: number;
  /** Texts of the group a rule fixes with no checking (the group's Fix button), over every row held; absent for none. */
  ruleFix?: number;
}

/** One reported bug (a report in the tool's QA queue). */
export interface QaRowView {
  id: string;
  title: string;
  project: string;
  /** What the tool's checks say now (qa-queue.v1 tool_status). */
  tool: string;
  /** The report's own state in the tool's list: open, closed or reopened ("open" when the tool predates it). */
  qa: string;
  /** Token that opens the report file. */
  ref: string;
  evidence: string[];
}

/** The reported bugs (Issues tab, developer card), or null when the tool has no reports for this project. */
export interface QaStateView {
  scope: "project" | "all";
  rows: QaRowView[];
  /** Reports whose checks all pass and that are not closed yet: what "Close Fixed Reports" can close. */
  closable: number;
}

/**
 * The doubled plural form card. `files[].changes` are the texts the button would change, before and after
 * (the tool lists at most a few hundred; `more` counts the rest of a file's); empty from an older tool.
 * `left`: texts with a doubled form the fix leaves for a hand edit (they stay in the problem list).
 */
export interface PluralsView {
  texts: number;
  files: { file: string; locale: string; texts: number; changes: { key: string; before: string; after: string }[]; more: number }[];
  left: number;
  readOnly: boolean;
  /**
   * Files the plural scan skipped because one text took too long: the file (project-relative), the text it stopped in,
   * the time it was given and a token to open it. The card names each with its fix (open it, then Try Again).
   */
  skipped?: { file: string; locale: string; key: string; seconds: number; notStarted?: boolean; ref: string | null }[];
}

/** The whole view model of the tab (sent as plain JSON; the host adds `confirm`). */
/**
 * What the one primary button, Fix N Problems, will do, counted before the click (preview first): only rule-based
 * work, never a model run. `files` are project-file fixes (ignore lines, requirements, names), `unused` texts
 * removed from the language files, `bad` saved translations removed from the tool's own copy, `rules` texts fixed by
 * a fixed rule (placeholders, markup, plural shapes, spacing). `token` is the button's one-click key (the click is
 * the tool's yes for the removals); absent where the host issues none, and the button then asks inline.
 */
export interface FixAllView {
  /** Rule fixes, unused-text removals, bad-saved-translation removals, project-file fixes and reverts, added up. */
  count: number;
  rules: number;
  unused: number;
  bad: number;
  files: number;
  token: string | null;
  /** Repeated or runaway texts taken back to English (`repair --revert-repeats`): counted in `count`, queued for the next run. */
  reverts: number;
  /** Texts a person must send to the model again (looped or garbled values): queued by Retranslate, never run here. */
  retranslate: number;
}

/**
 * The problem kinds whose saved translation a new translation can replace (owner: everything listed on Problems is
 * fixable from the screen). A kind outside this list has its own way: a missing text is translated by the next run (the
 * Translate block), an unused text is removed (Remove Unused Texts). One list, used by the row button, its handler and
 * the editor quick fix (services/findingFix.ts, through the readable rule names).
 */
export const RETRANSLATE_KINDS: readonly string[] = [
  "placeholder_changed", "plural_broken", "markup_broken", "english_left", "garbage", "short_label", "brand_changed",
  "script_wrong", "outdated",
];

/**
 * True when Retranslate (mark the text for the next run, no model) is a fix this row can have: its kind is in
 * RETRANSLATE_KINDS and a translation is saved. Wider than needsRetranslation (looped or garbled values only), which
 * still decides what Fix N Problems counts and sends.
 */
export function canRetranslate(row: Pick<RowView, "kind" | "locale" | "value">): boolean {
  return RETRANSLATE_KINDS.includes(row.kind) && !!row.locale && row.value !== null;
}

/** True for a row whose value needs new words from the model (a looped or garbled value): only Retranslate queues it. */
export function needsRetranslation(row: Pick<RowView, "kind" | "locale" | "value">): boolean {
  // Garbage covers looped words and garbled output; a text with no saved value has nothing to queue again.
  return row.kind === "garbage" && !!row.locale && row.value !== null;
}

/**
 * The Removed translations card (C12 points 1-2): every removal counted per text and language, the texts that keep
 * breaking first, and whether the always-remove setting is on. Null when nothing was ever removed and the setting is
 * off (the card then has nothing to say), or with an older tool.
 */
export interface RemovalsView {
  texts: number;
  removals: number;
  repeats: number;
  bySetting: number;
  alwaysRemove: boolean;
  /** The history could not be read: the card says so instead of "nothing removed". */
  unreadable: boolean;
  /** The texts removed at least twice, most first, at most REMOVAL_LINES. */
  top: { key: string; locale: string; language: string; count: number; bySetting: number; rejected: number; checks: string[] }[];
}

/** The repeat lines the Removed translations card lists at most. */
export const REMOVAL_LINES = 10;

/** The card's view of project-check.v1 `removals` (see RemovalsView). */
export function removalsView(block: ProjectCheck["removals"], languages: readonly { locale: string; name: string }[]): RemovalsView | null {
  // An older tool sends no block; nothing removed with the setting off leaves nothing to say.
  if (!block || (!block.texts && !block.always_remove && !block.error)) {
    return null;
  }
  const names = new Map(languages.map((l) => [l.locale, l.name]));
  return {
    texts: block.texts, removals: block.removals, repeats: block.repeats, bySetting: block.by_setting,
    alwaysRemove: !!block.always_remove, unreadable: !!block.error,
    top: (block.rows || []).filter((r) => r.repeat).slice(0, REMOVAL_LINES).map((r) => ({ key: r.key, locale: r.locale,
      language: names.get(r.locale) || r.locale, count: r.count, bySetting: r.by_setting, rejected: r.rejected || 0, checks: r.checks || [] })),
  };
}

/**
 * True when the checker was updated since the check before this one: the result names an earlier checker version
 * ("" counts: that record predates the field) that differs from the one that judged it. The versions come from the
 * hub (project-check `checker`), never a constant here, so there is one source of truth. False for a result without
 * the field (an older tool) and for the first check (nothing to compare).
 */
export function checkerWasUpdated(check: { checker?: { version: string; last_version: string | null } } | null | undefined): boolean {
  const c = check?.checker;
  return !!c && c.last_version !== null && c.last_version !== undefined && c.last_version !== c.version;
}

export interface ProblemsState {
  /** Fix All: its button and the progress and outcome of its flow (problemsFixAll.ts). */
  everything?: FixEverythingView | null;
  /** The sentence shown on run buttons while Fix All or Fix This Language runs; null when nothing does. */
  flowRunning?: string | null;
  /** Fix This Language: the languages with problems and the guided flows of this window (problemsGuided.ts). */
  guided?: GuidedView | null;
  /** The Failed translations card: the report for an AI made after every check (problemsFailed.ts). */
  failed?: FailedView | null;
  /** The Brief for AI Tool card: the texts that need an AI coding tool, the briefs made and their checked results (problemsHandover.ts). */
  handover?: HandoverView | null;
  /** The Removed translations card (C12 points 1-2); null or absent when it has nothing to say. */
  removals?: RemovalsView | null;
  /**
   * Language files that are not valid JSON (project-check.v1 `broken_files`), one card each: a conflicted file offers
   * Resolve Conflict with its preview in the same card; any other invalid JSON says there is no automatic fix.
   */
  brokenFiles?: BrokenFileView[];
  /** Fix N Problems: the counts the one primary button covers (null until the first check). */
  fixAll?: FixAllView | null;
  /**
   * The History filter: the tool's record of the problems (Open, Back Again, Fixed, Ignored), embedded from the
   * issues model so Fixed and Ignored are a view of this screen, not a screen of their own. Null before it is read.
   */
  history?: IssuesState | null;
  /** The History filter is the view to show now (an old link to the Issues screen asks for it). */
  historyFocus?: { seq: number; number: number | null } | null;
  /**
   * W9: Overview's Repairs needed card, drawn on this tab: the card (none when nothing can be repaired), which card
   * the open question belongs to, whether its run is under way, and the approval with its one-click Allow Changes.
   */
  repairs: { cards: SuggestionCard[]; confirmFor: string | null; busy: boolean; approval: ApprovalState;
    approvalSwitch: ApprovalSwitch | null;
    /** Whether the app's files are behind the last repair, and Run Update's outcome (repairStatus.ts). */
    app?: AppUpdateView };
  /**
   * The checker was updated since the last check (checkerWasUpdated): the card shows one neutral info note, no
   * button: the automatic check already judged every text again. Clears once a newer check is on screen.
   */
  checkerUpdated?: boolean;
  status: "not_checked" | "unavailable" | "failed" | "success" | "attention";
  checkedAt: string | null;
  /** Not available: the card's words and its one way out (a VS Code command from the allow-list). */
  /** `arg` is the command's one argument (W9: openScreen's tab, now that Overview's place is on another screen). */
  unavailable?: { title: string; why: string; action: { label: string; command: string; arg?: unknown } | null };
  /** Failed: one plain line, the fix when known, the log path and a token to open it. */
  error?: { line: string; fix: string | null; log: string | null; logRef: string | null; cause?: CauseCard };
  /** True when the rows below a failure are the last good check, not the current one. */
  stale: boolean;
  totals: { broken: number; warnings: number; missing: number; unused: number | null; languages: number };
  unusedPending: boolean;
  truncated: boolean;
  /** The language whose own full list is shown or being read ("" or absent: the shared list). */
  rowsLocale?: string;
  /** Whether that language's own list was cut short too; null or absent until it has been read. */
  rowsCut?: boolean | null;
  /**
   * That language's own list could not be read (its name and the log token, when a log was written); null or
   * absent otherwise. The screen shows it in place of the rows it waited for, with Try Again.
   */
  /** reason: the refusal's own sentence when the read never started (another run, runs off, no tool). */
  rowsFailed?: { locale: string; name: string; logRef: string | null; reason?: string | null } | null;
  /**
   * True when the screen was sent only part of the rows (screenRows): a project with hundreds of thousands of texts
   * would otherwise send a message of hundreds of megabytes, which stops the screen. Counts stay exact.
   */
  rowsTrimmed?: boolean;
  /** Target languages in project order (`regional`: regional texts Translate writes, which have no rows); `missing` is that language's exact count of texts not translated yet. */
  languages: { locale: string; name: string; missing: number; missingByHand?: number; regional?: number }[];
  groups: GroupView[];
  rows: RowView[];
  /** Problems already on the known list (hidden by default). */
  known: number;
  /** "Hide Known Problems" can run: nothing is on the known list yet. */
  canHideKnown: boolean;
  /**
   * The one-click token of every Remove Unused Text button (plan 9.8: one click, backup, Undo). The screen sends
   * `removeUnusedAt` with the button's rows, then this token. Absent or null: the buttons send the op, which asks.
   */
  removeUnusedClick?: string | null;
  /**
   * The card for Flutter plural forms that replace each other: how many texts in which language files the
   * fix changes, each change before and after, and how many it leaves for a hand edit. `readOnly`: the
   * tool never writes this project, so the card offers no button. null: none.
   */
  plurals?: PluralsView | null;
  /** Rows with a write under way (spinner) and rows whose write was refused (red, with the reason). */
  busy: string[];
  errors: Record<string, string>;
  /** The last action's result line (an action that can be undone has its line in `undos` instead). */
  /** `approve`: the notice says changes are not allowed yet and carries the Allow Changes button. */
  /** `approveToken`: the button's one-click token (TabContext.oneClick); its click allows at once. */
  /** `neutral`: a plain fact with nothing to fix (no warning icon, no attention); `warn` always names its fix in the text or the button. */
  notice: { tone: "ok" | "warn" | "bad" | "neutral"; text: string; approve?: boolean; approveToken?: string;
    /** The card whose action made this line: the screen draws the line there, not at the top. */
    anchor?: string;
    /** The log of a failed approval change, for the notice's Open Log. */
    logRef?: string;
    /** The button that clears the line (UX redesign W6: Translate Again refused while another model run goes: Show It). */
    fix?: ScreenFix;
    /** In the tab's memory only: a cause's button before it is resolved into `fix` for a draw. */
    fixOf?: Fix } | null;
  /** Every reversible action that can still be taken back, newest first: its result line with its own Undo. */
  undos: {
    /** Sent back by the line's Undo and close buttons. */
    id: string;
    tone: "ok" | "warn" | "bad" | "neutral";
    text: string;
    /** The text (or languages) the action was done to; "" when `text` names it. */
    subject: string;
    /** The card whose action made the line. */
    anchor: string;
    /** Its Undo is running. */
    busy?: true;
    /** The log of a failed Undo. */
    logRef?: string;
  }[];
  /** Saved bad translations of the old tool, or null when unknown. */
  bad: { found: number; checked: number } | null;
  /** A row to select and a filter to apply, from another screen or the hover in code. */
  focus: FocusView | null;
  dev: boolean;
  /** Model runs are allowed (owner ruling O2); Check Meaning needs them. */
  translation: boolean;
  /** Names and (i) texts of Allow This Difference and Add to Glossary from the settings catalog (plain words when null). */
  settings: ActionSettings;
  /** Rows whose Allow This Difference or Add to Glossary went through: the green line shown in that row. */
  notes: Record<string, string>;
  /**
   * The guided path of the top block (plan 4.7b): broken texts first; warnings once nothing is broken; null when
   * neither is left (the block then offers the one step for missing or unused texts, or the clean headline).
   */
  path?: PathView | null;
  /**
   * Set while this window runs an older Saropa Translate than the installed one (item 28): the block shows the
   * sentence with Reload Window, and every repair write is off with this as its reason.
   */
  outdated?: { text: string } | null;
  /**
   * The last Export for AI's result line (R-P3): its sentence, the file's token for Open File and its full path for
   * Copy Path (owner rule: a report is handed to an AI by its path).
   */
  exported?: { text: string; ref: string; path?: string } | null;
  /**
   * The rows the last import (or its check, when nothing could be written) left out, each with the tool's reason, and
   * the id of the problem row of the same text and language when one is listed, so the row offers Edit (R-P10).
   * `accept` is set only on a row refused solely because the answer is the English text: the token its Accept as
   * Translated click sends (op acceptEnglish).
   */
  importRefused?: { label: string; reason: string; id?: string | null; accept?: string }[];
  /**
   * The uncut list (plan 4.7b requirement 3) while the check's own list was cut: "loading" while it is read, "failed"
   * with `snapshotFailed` when it could not be, null when not needed or read (then `truncated` is false).
   */
  snapshot?: "loading" | "failed" | null;
  snapshotFailed?: { logRef: string | null; reason: string | null } | null;
}

/** Where to land when the tab is opened from elsewhere (openScreen("problems", args)). */
export interface FocusArgs {
  problemId?: string;
  key?: string;
  locale?: string;
  kind?: string;
  severity?: string;
  /** What closes the texts to show (coverage.ts NextStep), or "left" for every text left; a count opens its own rows. */
  next?: string;
}

/** The values a focus request's `next` may have. Texts the spelling rules write have no rows, so `rules` is not one. */
const NEXT_FILTERS: readonly string[] = ["left", "translate", "by_hand"];

/** A focus request with its sequence number, so the screen applies each one once. */
export interface FocusView extends FocusArgs {
  seq: number;
}

/**
 * The rows a problem list shows by default: known problems (the project's known-problems list) left out. Accepted
 * ("fine") problems never reach a document (the tool drops them), so this is the one remaining filter. Shared by the
 * Problems screen's bulk counts and VS Code's Problems panel (findings surfacing item 3), so their counts cannot drift.
 */
export function listedProblems<T extends { known?: boolean }>(rows: readonly T[]): T[] {
  return rows.filter((r) => !r.known);
}

/** Parse untrusted focus arguments: only short plain strings for the known fields are kept. */
export function parseFocus(args: unknown): FocusArgs | null {
  if (!args || typeof args !== "object" || Array.isArray(args)) {
    return null;
  }
  const a = args as Record<string, unknown>;
  const out: FocusArgs = {};
  // Each field is optional; a wrong type or an overlong value is dropped, never passed on.
  for (const name of ["problemId", "key", "locale", "kind", "severity", "next"] as const) {
    const v = a[name];
    if (typeof v === "string" && v.length > 0 && v.length <= 200) {
      out[name] = v;
    }
  }
  if (out.kind && !(KINDS as readonly string[]).includes(out.kind)) {
    delete out.kind;
  }
  if (out.severity && !(SEVERITIES as readonly string[]).includes(out.severity)) {
    delete out.severity;
  }
  if (out.next && !NEXT_FILTERS.includes(out.next)) {
    delete out.next;
  }
  return Object.keys(out).length ? out : null;
}

/** The group id of a row: severity and kind, the pair the check counts by. */
export function groupId(severity: string, kind: string): string {
  return `${severity}:${kind}`;
}

/** The row id of an unused text: stable while its file and ID stay. */
export function unusedId(resource: string, key: string): string {
  return "u-" + crypto.createHash("sha256").update(`${resource}${key}`, "utf8").digest("hex").slice(0, 16);
}

/**
 * The words of an English text a user may want kept in English: letters and digits only, the
 * placeholders ({count}) and markup left out, each word once, at most MAX_WORDS. A one-word text
 * gives that word, so "Fahrenheit" offers exactly "Fahrenheit".
 */
export function keepWords(english: string): string[] {
  // Placeholders and tags are the app's, not words of the text.
  const text = english.replace(/\{[^{}]*\}/g, " ").replace(/<[^>]*>/g, " ");
  const seen = new Set<string>();
  const words: string[] = [];
  for (const match of text.matchAll(/[\p{L}\p{N}][\p{L}\p{N}'’.-]*[\p{L}\p{N}]|[\p{L}]{2,}/gu)) {
    const word = match[0];
    // Pure numbers are not words anyone keeps in English; two letters is the shortest name ("OK").
    if (/^\p{N}+$/u.test(word) || word.length < 2 || seen.has(word.toLowerCase())) {
      continue;
    }
    seen.add(word.toLowerCase());
    words.push(word);
    if (words.length >= MAX_WORDS) {
      break;
    }
  }
  return words;
}

/** The two project lists "Allow This Difference" writes to (settings UI plan 4.5). */
export type AllowKind = "parity" | "identical";

/** The validator check whose span count mismatch a parity exception (D4) silences. */
/** The check id of a value far longer than its English (the Long texts list); an id, not the rule's numbers. */
export const BLOWUP_CHECK = "length.blowup";
const PARITY_CHECK = "parity.count";
/** The validator check whose "same as English" finding an identical-allowed entry (D5) silences. */
const IDENTICAL_CHECK = "english.leftover";
/** Kinds a parity.count finding lands in that a parity exception covers (brand names keep their own action). */
const PARITY_KINDS: readonly ProblemKind[] = ["placeholder_changed", "markup_broken"];

/**
 * Which "Allow This Difference" list fits a problem, or null. Decided by the row's check ids when the
 * tool sent them (a placeholder_changed row from brace.imbalance is not a count difference, so an
 * exception would not silence it); an older check without ids falls back to the kind alone.
 */
export function allowKindOf(p: Pick<Problem, "kind" | "severity" | "checks">): AllowKind | null {
  const checks = p.checks || [];
  // A missing text has no translation to differ, so neither list applies.
  if (p.severity === "missing") {
    return null;
  }
  if ((PARITY_KINDS as readonly string[]).includes(p.kind) && (!checks.length || checks.includes(PARITY_CHECK))) {
    return "parity";
  }
  if (p.kind === "english_left" && (!checks.length || checks.includes(IDENTICAL_CHECK))) {
    return "identical";
  }
  return null;
}

/**
 * The validator checks whose fix is a hand edit at one place in the language file: a Flutter plural with
 * two forms in one slot, and an "=N" form Flutter also shows for other numbers of the language.
 */
const HAND_EDIT_CHECKS: readonly string[] = ["icu.selector_overlap", "icu.exact_form_shared"];

/**
 * The places a row can open: for a Flutter plural hand edit first the language file at the key's line
 * (the thing to edit), then the code that reads the text.
 */
function placesOf(p: Problem): { file: string; line: number }[] {
  const code = p.where || [];
  // An older check has no line; then only the code places are known.
  const own = (p.checks || []).some((c) => HAND_EDIT_CHECKS.includes(c)) && p.file && p.line ? [{ file: p.file, line: p.line }] : [];
  return [...own, ...code].slice(0, MAX_WHERE);
}

/** The check a Revert to English acts on, and the one other script check that may sit beside it on the row. */
const REVERT_HARD_CHECK = "script.foreign_letters";
const REVERT_CHECKS: readonly string[] = [REVERT_HARD_CHECK, "script.wrong"];

/**
 * True when a row's text is a wrong-script translation that Revert to English may take back: letters of another
 * script (the hard check) and no other script finding (a script variety problem has its own handling). An older
 * tool that sends no check ids offers nothing here, so a button never promises what the tool would refuse.
 */
export function revertable(p: Pick<Problem, "kind" | "severity" | "checks">): boolean {
  const checks = p.checks || [];
  return p.kind === "script_wrong" && p.severity === "broken" && checks.includes(REVERT_HARD_CHECK)
    && checks.every((c) => REVERT_CHECKS.includes(c));
}

/**
 * The checks of a repeated or runaway text (the tool's `LOOP_CHECKS`): a garbage row with only these has nothing
 * else wrong, so the tool either says the repeat once (a Fix) or takes the text back to English.
 */
// loop.adjacent (a word said twice in a row) is in the tool's LOOP_CHECKS too; without it here its rows offered no
// Revert This Text to English although the tool accepts it.
const REPEAT_CHECKS: readonly string[] = ["loop.echo", "loop.run", "loop.adjacent", "loop.repeat", "loop.doubled", "length.blowup", "length.ratio"];
/** The skip reasons that mean "the repeat cannot be said once": the row's way out is Revert This Text to English. */
const REPEAT_SKIP_REASONS: readonly string[] = ["repair.skip.repeat_incomplete", "repair.skip.still_broken"];

/**
 * True when a row's text repeats words or runs on and the tool found no rule fix that leaves a whole translation:
 * the row then offers Revert This Text to English (`repair --revert-repeats`), which marks the text for the next
 * translation run. A row with a fix keeps the fix (good words are never thrown away), and a row whose reason the
 * tool did not send (an older tool, a check still loading) offers nothing here, so a button never promises what the
 * tool would refuse.
 */
export function repeatRevertable(p: Pick<Problem, "kind" | "severity" | "checks">, skipReason: string | null | undefined): boolean {
  const checks = p.checks || [];
  return p.kind === "garbage" && p.severity === "broken" && !!skipReason && REPEAT_SKIP_REASONS.includes(skipReason)
    && checks.length > 0 && checks.every((c) => REPEAT_CHECKS.includes(c));
}

/**
 * The actions a problem row offers in the main flow (Problems), worst-fit last; the screen shows the first ones as
 * buttons. The tools that need someone who reads the language (Edit, It's Fine, Allow This Difference, Add to
 * Glossary, Check Meaning with Model) are not here: translatorActions lists them, and the For Translators tab shows them.
 */
export function problemActions(p: Problem, repair: Repair | null, _models: boolean): RowAction[] {
  const actions: RowAction[] = [];
  if (repair) {
    actions.push("fix");
  }
  if ((KEEP_KINDS as readonly string[]).includes(p.kind) || p.severity === "missing") {
    actions.push("keepText");
  }
  if ((KEEP_KINDS as readonly string[]).includes(p.kind) && keepWords(p.english).length) {
    actions.push("keepWord");
  }
  // Wrong-script text: the bulk way back to English, before the one-at-a-time Remove (hundreds of rows at once).
  if (revertable(p)) {
    actions.push("revertEnglish");
  }
  // A missing text has no translation to remove.
  if (p.severity !== "missing") {
    actions.push("remove");
  }
  if (placesOf(p).length) {
    actions.push("where");
  }
  return actions;
}

/**
 * The hand tools of a problem row, offered only on For Translators (plans/non_native_fix_flow.md section c): Edit and
 * It's Fine, Allow This Difference and Add to Glossary judge the language itself, and Check Meaning with Model reads
 * both texts. Nothing is dropped from the product: each tool moved here with its handler unchanged.
 */
export function translatorActions(p: Problem, models: boolean): RowAction[] {
  const actions: RowAction[] = ["edit"];
  // "It's fine" records an accepted check; one call accepts one check, so only one-check rows offer it.
  if (p.severity !== "missing" && (p.checks || []).length === 1) {
    actions.push("fine");
  }
  // Allow This Difference only where one of the two project lists silences the row's own check.
  if (allowKindOf(p)) {
    actions.push("allowDiff");
  }
  // A glossary entry needs an English term to start from; every problem row of a text has one.
  if (p.english.trim()) {
    actions.push("glossary");
  }
  // Check Meaning runs a model, so it is offered only where model runs are allowed (`models`). A missing text has
  // no translation to compare.
  if (models && p.severity !== "missing") {
    actions.push("meaning");
  }
  return actions;
}

/**
 * True when a row offers an action in either place: the main flow (`actions`) or the For Translators tab
 * (`translatorActions`). Handlers use it so a hand tool still works from its new tab, and a held row's Edit (which
 * stays in `actions`) still works from Problems.
 */
export function offers(row: Pick<RowView, "actions"> & { translatorActions?: readonly RowAction[] }, action: RowAction): boolean {
  return row.actions.includes(action) || !!row.translatorActions?.includes(action);
}

/**
 * Where a next-step button goes in a row's main-flow actions: right after the rule fix when there is one, else first.
 * (It followed Edit before Edit moved to For Translators; Edit no longer sits in this list.)
 */
function afterFix(actions: readonly RowAction[]): number {
  return actions.includes("fix") ? actions.indexOf("fix") + 1 : 0;
}

/** How rows become tokens: the controller passes ctx.ref with the project folder applied. */
export type RefMaker = (file: string, line?: number) => string;

/**
 * Where a problem's text sits in its translation file. A missing text has no line (the key is not in
 * the file), and an older tool sends neither: the file alone is then named, never a guessed line.
 */
export function translationPlace(p: Problem, ref: RefMaker): { label: string; ref: string } | null {
  const file = p.file || p.resource;
  if (!file) {
    return null;
  }
  return p.line ? { label: `${file}:${p.line}`, ref: ref(file, p.line) } : { label: file, ref: ref(file) };
}

/**
 * The rows of a project check, with their fixes, in the check's own order (worst first).
 * `translation`: model runs are allowed, so a broken row whose plural form needs new words also offers Translate
 * Again (D8); without it the row offers Edit alone, so it never shows a button that cannot run.
 */
export function buildRows(check: ProjectCheck, repairs: RepairsData | null, ref: RefMaker, dev: boolean, translation = false): RowView[] {
  const byProblem = new Map<string, Repair>();
  for (const r of repairs?.repairs || []) {
    byProblem.set(r.problem_id, r);
  }
  // Rows the repair tool looked at and left alone, by problem, so each can say why it has no Fix.
  const skipped = new Map<string, RepairsData["skipped"][number]>();
  for (const s of repairs?.skipped || []) {
    skipped.set(s.problem_id, s);
  }
  const rows: RowView[] = (check.problems as Problem[]).map((p) => {
    const repair = byProblem.get(p.id) || null;
    // A row with a fix never carries a reason for having none.
    const skip = repair ? null : skipped.get(p.id) || null;
    // Check Meaning runs a model: offered only in a build that runs models, for everyone (gap 18). Fix (item 17):
    // with model runs off the menu still offered it and the click only said it could not run.
    const actions = problemActions(p, repair, translation);
    // The hand tools for people who read the language: shown only on the For Translators tab.
    const hand = translatorActions(p, translation);
    // A repeated or runaway text with no rule fix: the way back to English, placed before Remove like the script one.
    if (repeatRevertable(p, skip?.reason_key) && !actions.includes("revertEnglish")) {
      const at = actions.indexOf("remove");
      actions.splice(at < 0 ? actions.length : at, 0, "revertEnglish");
    }
    // D8: a plural form that needs new words can be sent to the model once more, as a gray next step beside Edit.
    // Only with model runs allowed, and never twice (a held row has it already).
    if (translation && skip?.reason_key === PLURAL_NEEDS_WORDS && !actions.includes("retry")) {
      actions.splice(afterFix(actions), 0, "retry");
    }
    // A looped or garbled saved value cannot be fixed by a rule: it needs new words. Retranslate queues it (no model run).
    // Every other kind with a saved translation gets the same button when no rule fix exists (owner: all listed problems
    // are fixable here): the rule fix stays the first choice, a new translation is the fallback.
    if ((needsRetranslation({ kind: p.kind, locale: p.locale, value: p.value }) || (!repair && canRetranslate({ kind: p.kind, locale: p.locale, value: p.value })))
      && !actions.includes("retranslate")) {
      // After Translate Again when the row has it (the model retry is the first next step), else right after the fix.
      actions.splice(actions.includes("retry") ? actions.indexOf("retry") + 1 : afterFix(actions), 0, "retranslate");
    }
    return {
      id: p.id, group: groupId(p.severity, p.kind), severity: p.severity, kind: p.kind, key: p.key, locale: p.locale,
      resource: p.resource, english: p.english, value: p.value, detail: p.detail || "", known: !!p.known,
      ...(p.next ? { next: p.next } : {}),
      // Only a row whose check list holds length.blowup and whose numbers the tool sent is a long text; any other
      // row has no such field, so the list never guesses a limit.
      ...(p.blowup && (p.checks || []).includes(BLOWUP_CHECK) ? { blowup: { limit: p.blowup.limit, length: p.blowup.length } } : {}),
      where: placesOf(p).map((w) => ({ label: `${w.file}:${w.line}`, ref: ref(w.file, w.line) })),
      file: translationPlace(p, ref),
      // Owner decision (2026-12-14): "There is no person! The tool has to fix these." A repair the tool flags for review
      // (a plural form copied from another) passed the same checks as every other repair, so it is written with the
      // fixes by rule: no row waits for a person to read and Accept it. The field stays for the screen's shape.
      repair: repair ? { id: repair.id, kind: repair.kind, before: repair.before, after: repair.after, highlight: repair.highlight,
        needsReview: false } : null,
      // An older tool sends no sentence: null, never the raw key as words.
      skip: skip ? { reasonKey: skip.reason_key, reason: skip.reason || null } : null,
      dynamic: false,
      words: (KEEP_KINDS as readonly string[]).includes(p.kind) ? keepWords(p.english) : [],
      allow: allowKindOf(p),
      actions,
      translatorActions: hand,
      issue: null,
      ...(p.removed && p.removed.count > 0 ? { removed: { count: p.removed.count, bySetting: p.removed.by_setting, repeat: !!p.removed.repeat } } : {}),
    };
  });
  // Unused texts are in their own list in the contract; here they are rows of the "unused" group.
  const englishOnly = check.state === "only_english";
  for (const u of check.unused || []) {
    // Uncertain texts are summarized per blocking pattern below (maybeSummaries), never one row per text.
    if (u.dynamic) {
      continue;
    }
    // Certain texts keep their own row, with Remove (or the place to edit by hand).
    const kind: RowKind = "unused";
    const evidence = u.dynamic ? (u.where || []).slice(0, MAX_WHERE).map((w) => ({ label: `${w.file}:${w.line}`, ref: ref(w.file, w.line) })) : [];
    // English only: the removal command has no project to write (no settings, no other language file) and never
    // edits English, so a Remove button would be a dead end. The row opens the text in its English file instead.
    const englishPlace = englishOnly && !u.dynamic && u.file
      ? [{ label: u.line ? `${u.file}:${u.line}` : u.file, ref: u.line ? ref(u.file, u.line) : ref(u.file) }] : [];
    const where = u.dynamic ? evidence : englishPlace;
    // Certain texts: Remove when other languages exist; in an English-only project, open the place to edit by hand.
    const certain: RowAction[] = englishOnly ? (where.length ? ["where"] : []) : ["removeUnused"];
    rows.push({
      id: unusedId(u.resource, u.key), group: groupId("unused", kind), severity: "unused", kind, key: u.key,
      locale: check.source?.locale || "en", resource: u.resource, english: "", value: null,
      // A document from an older tool has no reason: "dynamic_prefix" was the only uncertain case then. A certain
      // text in an English-only project carries "english_only", so the screen says to remove it by hand.
      detail: u.dynamic ? (u.reason || "dynamic_prefix") : englishOnly ? ENGLISH_ONLY_DETAIL : "", known: false, where,
      repair: null, dynamic: !!u.dynamic, words: [], allow: null, actions: u.dynamic ? (where.length ? ["where"] : []) : certain,
      issue: null,
    });
  }
  rows.push(...maybeSummaries(check, ref, check.source?.locale || "en"));
  // Texts Saropa Lints found in code: a warning each, whose one action opens the line.
  for (const l of check.not_in_catalog || []) {
    const where = l.line ? [{ label: `${l.file}:${l.line}`, ref: ref(l.file, l.line) }] : [{ label: l.file, ref: ref(l.file) }];
    rows.push({
      id: l.id, group: groupId("warning", NOT_IN_CATALOG), severity: "warning", kind: NOT_IN_CATALOG, key: where[0].label,
      locale: check.source?.locale || "en", resource: l.file, english: l.title, value: null, detail: l.detail || l.ruleId,
      known: false, where, repair: null, dynamic: false, words: [], allow: null, actions: ["where"], issue: null,
    });
  }
  return rows;
}

/**
 * The rows with a fix, split by whether the fix may be written unread: `byRule` (fixed rules, nothing to judge)
 * and `review` (needs_review: a person reads before and after first). Each of the two Fix buttons counts and
 * writes its own list, so one click can never write a flagged fix along with the others. Rows without a fix are
 * in neither.
 */
export function splitFixes<T extends Pick<RowView, "repair">>(rows: readonly T[]): { byRule: T[]; review: T[] } {
  return {
    byRule: rows.filter((r) => r.repair && !r.repair.needsReview),
    review: rows.filter((r) => r.repair?.needsReview),
  };
}

/**
 * The rows with the turned-down suggestions taken off (Reject, plan 4.7a R-P14): such a row keeps its text, loses
 * its fix and its Fix action, and says why it has none (REJECTED), so it joins the texts to write by hand. Keyed by
 * the repair id, so a newer check with a different suggestion for the same text offers that one again.
 */
export function withoutRejected(rows: readonly RowView[], rejected: ReadonlySet<string>): RowView[] {
  // Nothing turned down: the rows as they are (no copies made on every redraw).
  if (!rejected.size) {
    return rows.slice();
  }
  return rows.map((r) => (r.repair && rejected.has(r.repair.id)
    ? { ...r, repair: null, actions: r.actions.filter((a) => a !== "fix"), skip: { reasonKey: REJECTED, reason: null } } : r));
}

/** One text's identity across its rows: language file, text ID and language (unit separators never occur in them). */
export function textKeyOf(row: Pick<RowView, "resource" | "key" | "locale">): string {
  return `${row.resource}\u001f${row.key}\u001f${row.locale}`;
}

/**
 * One step of the guided path (plan 4.7b requirement 2). `id` is "rule", "check" or "hand" on the broken path, a
 * warning kind or "other" on the warnings path. `texts` counts texts in a language, `ids` are all rows of those texts.
 */
export interface PathStep {
  id: string;
  texts: number;
  ids: string[];
}

/**
 * The guided path of the top block: the steps whose counts add up to what is left, progress as done of total, and
 * the texts the check counted but did not list (`unlisted`, outside every step until the list is uncut, item 31).
 */
export interface PathView {
  level: "broken" | "warning";
  total: number;
  done: number;
  left: number;
  steps: PathStep[];
  unlisted: number;
}

/** Warning kinds outside the check's warning total (said on their own lines), so never a step of the warnings path. */
const OUTSIDE_WARNINGS: readonly string[] = [NOT_IN_CATALOG, HELD, MAYBE_USED];

/** True for a row the warnings path counts: a warning inside the check's warning total. */
export function onWarningPath(row: Pick<RowView, "severity" | "kind">): boolean {
  return row.severity === "warning" && !OUTSIDE_WARNINGS.includes(row.kind);
}

/** The rows of each text, in the order the texts first appear (the check's order, worst first). */
function rowsByText(rows: readonly RowView[]): RowView[][] {
  const byText = new Map<string, RowView[]>();
  for (const r of rows) {
    const key = textKeyOf(r);
    const list = byText.get(key);
    // A text seen before takes its further rows (a second problem of the same text).
    if (list) {
      list.push(r);
    } else {
      byText.set(key, [r]);
    }
  }
  return [...byText.values()];
}

/**
 * The broken path's three steps: each broken text in exactly one, the first that can finish it, so the counts add up
 * to the broken texts listed. Rule: every broken row of the text has a fix that needs no check. Hand: any row has no
 * fix (a rejected suggestion included, since Reject takes the fix off). Check: the rest, fixes with a plural
 * suggestion a person reads first.
 *
 * `heldBroken`: ids of held rows (severity "warning", kind HELD) whose text the check calls broken. Fix: such a row
 * replaces the check's broken row of the same text (one text, one row), so the text dropped out of every step and
 * out of the "unlisted" count too, and the path's total fell short of the check's broken total. It now counts in
 * "hand": a held row has no fix by rule, and its Edit (or Translate Again) is the way out.
 */
export function brokenSteps(rows: readonly RowView[], heldBroken: ReadonlySet<string> = new Set()): PathStep[] {
  const steps: Record<string, RowView[][]> = { rule: [], check: [], hand: [] };
  for (const text of rowsByText(rows.filter((r) => r.severity === "broken" || heldBroken.has(r.id)))) {
    // The order of the tests is the step order backwards: no fix wins over a suggestion to check.
    const id = text.some((r) => !r.repair) ? "hand" : text.some((r) => r.repair!.needsReview) ? "check" : "rule";
    steps[id].push(text);
  }
  return ["rule", "check", "hand"].map((id) => ({ id, texts: steps[id].length, ids: steps[id].flat().map((r) => r.id) }));
}

/** At most this many warning steps: the two biggest kinds, then one step for the rest. */
const WARNING_STEPS = 3;

/**
 * The warnings path's steps: the warning kinds by text count, biggest first, each text in the first step that holds
 * it (so the counts add up); past three kinds, the smaller ones are one "other" step.
 */
export function warningSteps(rows: readonly RowView[]): PathStep[] {
  const texts = rowsByText(rows.filter(onWarningPath));
  // Texts per kind, to order the kinds by size; a text with two kinds counts in both here, only once below.
  const size = new Map<string, number>();
  for (const text of texts) {
    for (const kind of new Set(text.map((r) => r.kind))) {
      size.set(kind, (size.get(kind) || 0) + 1);
    }
  }
  // Ties keep the check's kind order (Map order), so the steps do not jump between redraws.
  const kinds = [...size.keys()].sort((a, b) => (size.get(b) || 0) - (size.get(a) || 0));
  const named = kinds.length > WARNING_STEPS ? kinds.slice(0, WARNING_STEPS - 1) : kinds;
  const steps: Record<string, RowView[][]> = {};
  for (const text of texts) {
    // The first (biggest) named kind the text has, else the rest step.
    const id = named.find((k) => text.some((r) => r.kind === k)) || "other";
    steps[id] = [...(steps[id] || []), text];
  }
  const order = kinds.length > WARNING_STEPS ? [...named, "other"] : named;
  return order.filter((id) => steps[id]?.length).map((id) => ({ id, texts: steps[id].length, ids: steps[id].flat().map((r) => r.id) }));
}

/** How many distinct texts some rows are. */
export function countTexts(rows: readonly Pick<RowView, "resource" | "key" | "locale">[]): number {
  return new Set(rows.map(textKeyOf)).size;
}

/**
 * The path view from its steps: `left` is what the steps hold plus the unlisted texts, `total` the larger of the
 * remembered total and what is left (a check that finds more raises it). Null when nothing is left.
 */
export function pathView(level: PathView["level"], steps: PathStep[], unlisted: number, remembered: number): PathView | null {
  const left = unlisted + steps.reduce((n, s) => n + s.texts, 0);
  if (!left) {
    return null;
  }
  const total = Math.max(remembered, left);
  return { level, total, done: total - left, left, steps, unlisted };
}

/** The arguments of the uncut list (plan 4.7b requirement 3): every problem, known ones too, into one file. */
export function snapshotArgs(project: string, out: string): string[] {
  return ["problems_export", project, "--include-known", "--out", out, "--json"];
}

/**
 * The problems of a problems-export.v1 file in the project check's row shape, or null for another document. The export
 * has no `resource` (its `file` is the project-relative language file the check names as resource) and no places of
 * use, so a row known only from it offers no Open in Code; the tab marks such a row `placesUnknown` (withPlacesUnknown),
 * and its card says where to look. Its language file and line still give it Open File.
 */
export function snapshotProblems(json: unknown): ProjectCheck["problems"] | null {
  const doc = json && typeof json === "object" ? json as Record<string, unknown> : null;
  if (!doc || doc.schema !== "problems-export.v1" || !Array.isArray(doc.problems)) {
    return null;
  }
  return (doc.problems as Record<string, unknown>[]).filter((p) => p && typeof p.id === "string").map((p) => ({
    id: String(p.id), kind: p.kind as ProblemKind, severity: p.severity as ProblemSeverity, resource: String(p.file || ""),
    key: String(p.key || ""), locale: String(p.locale || ""), english: String(p.english || ""),
    // A missing text has no translation: null, as the check's own missing rows carry.
    value: (typeof p.current === "string" ? p.current : null) as unknown as string,
    detail: String(p.detail || ""), known: p.known === true, where: [],
    ...(Array.isArray(p.checks) ? { checks: p.checks.map(String) } : {}),
    ...(typeof p.next === "string" ? { next: p.next as "translate" | "by_hand" } : {}),
    file: typeof p.file === "string" ? p.file : undefined, line: typeof p.line === "number" ? p.line : null,
  }));
}

/**
 * The rows with those known only from the uncut list (`exportOnly`, problem ids) marked `placesUnknown`. Fix: such a
 * row had no Open in Code and nothing said why or where to look. Only a row without any place of use is marked: one
 * that still has a place (a plural hand edit names its own language line) keeps its Open in Code and needs no note.
 */
export function withPlacesUnknown(rows: readonly RowView[], exportOnly: ReadonlySet<string>): RowView[] {
  // Nothing came from the export: the rows as they are (no copies on every redraw).
  if (!exportOnly.size) {
    return rows.slice();
  }
  return rows.map((r) => (exportOnly.has(r.id) && !r.where.length ? { ...r, placesUnknown: true } : r));
}

/** Example text IDs kept on a "maybe still used" summary row. */
const MAYBE_EXAMPLES = 3;

/**
 * One row per blocking pattern for the uncertain texts of the unused scan. Fix: every text the scan could not
 * prove unused was its own row with the same sentence (4,660 identical rows when the scan read no code). What
 * the person can act on is the pattern that blocks the proof, so texts are grouped by reason, project file and
 * that pattern: a run-time name start ("engines.*"), the code file that still names them, the code line that
 * can build any name, or the whole catalog when the scan itself read too little.
 */
export function maybeSummaries(check: ProjectCheck, ref: (file: string, line?: number) => string, locale: string): RowView[] {
  const groups = new Map<string, { reason: string; label: string; resource: string; keys: string[];
    place: { file: string; line: number } | null }>();
  for (const u of check.unused || []) {
    if (!u.dynamic) {
      continue;
    }
    // A document from an older tool has no reason: "dynamic_prefix" was the only uncertain case then.
    const reason = u.reason || "dynamic_prefix";
    const first = (u.where || [])[0] || null;
    // The label is what the person looks for: the name start, or the code place; a catalog the scan did not
    // trust has neither, so it is named by its file.
    const label = reason === "dynamic_prefix" ? (u.pattern || "*")
      : reason === "scan_untrusted" || !first ? u.resource
        : reason === "dynamic_unknown" ? `${first.file}:${first.line}` : first.file;
    const id = [reason, label, u.resource].join("|");
    const entry = groups.get(id) || { reason, label, resource: u.resource, keys: [], place: first };
    entry.keys.push(u.key);
    groups.set(id, entry);
  }
  return [...groups.entries()].map(([id, g]) => {
    const where = g.place ? [{ label: `${g.place.file}:${g.place.line}`, ref: ref(g.place.file, g.place.line) }] : [];
    return {
      id: "m-" + crypto.createHash("sha256").update(id, "utf8").digest("hex").slice(0, 16),
      group: groupId("unused", MAYBE_USED), severity: "unused" as const, kind: MAYBE_USED as RowKind, key: g.label,
      locale, resource: g.resource, english: "", value: null, detail: g.reason, known: false, where,
      repair: null, dynamic: true, count: g.keys.length, examples: g.keys.slice(0, MAYBE_EXAMPLES), words: [],
      allow: null, actions: where.length ? ["where" as RowAction] : [], issue: null,
    };
  });
}

/** The row id of a held text: stable while its file, ID and language stay (a hash, so no path reaches the screen). */
export function heldId(resource: string, key: string, locale: string): string {
  return "h-" + crypto.createHash("sha256").update(`${resource}\u001f${key}\u001f${locale}`, "utf8").digest("hex").slice(0, 16);
}

/**
 * The rows of the texts the translation run holds back (run-dry.v1 `held`). Each names its language file and line
 * (when the file holds the text), the model whose answer is held (`model`, by name) and why (`detail`, the stable
 * hold code the screen words). Edit is always offered (the fix by hand); Write by Hand only when the tool kept the
 * held answer (`draft`), so it never opens an empty shortcut; Accept as Is only when that answer was held for using
 * the same words for one as for many or for repeating words (ACCEPTABLE_HOLDS), whose answers can be right, and only
 * when the tool said what the file holds now (`current`, the row's value), so the card shows both texts before the
 * click, and the tool's own check says the write would go through (`acceptable`); otherwise such a row carries
 * `heldBlocked`, the reason the card words with its fix. Translate Again only when model runs are allowed
 * (`translation`), since it runs a model.
 */
export function buildHeldRows(held: readonly HeldText[], ref: RefMaker, translation: boolean): RowView[] {
  return held.map((h) => {
    // What Accept as Is would write: a repeat hold's answer as given, else the draft itself.
    const written = h.why === HOLD_REPEAT && h.answer ? h.answer : h.draft;
    // Whether this hold's answer can be right as it is.
    const acceptable = ACCEPTABLE_HOLDS.includes(h.why);
    // The text the file holds now (run-dry.v1 `current`), null when none or from an older tool.
    const current = typeof h.current === "string" ? h.current : null;
    // The fixes in button order: Edit, then Write by Hand when there is a draft, then Accept as Is, then Translate Again.
    const actions: RowAction[] = ["edit"];
    if (h.draft) {
      actions.push("handEdit");
      // The number-outside hold's draft is a repaired answer, never one to write unread; only this hold's is.
      // Fix (review): Accept as Is replaced a text the card never showed. It is offered only when the card can show
      // both the held answer (draft) and the text it replaces (current); without the text, Write by Hand remains.
      // Fix (second harden pass, item 2): it was also offered where the tool would always refuse. It now needs the
      // tool's own verdict (acceptable) and both of its hashes, which the click sends back unchanged.
      if (acceptable && current !== null && h.acceptable === true && h.answerHash && h.currentHash) {
        actions.push("acceptHeld");
      }
    }
    if (translation) {
      actions.push("retry");
    }
    // An acceptable hold whose answer the tool would refuse: the card says why and names the fix instead of the button.
    const heldBlocked = acceptable && h.draft && !actions.includes("acceptHeld") && h.acceptableReason
      ? h.acceptableReason : null;
    // The card shows the held answer beside the file's text only with Accept as Is or its refusal sentence (the
    // screen's own rule, problems.js); only then are there two texts to compare, so only then are the differences
    // marked. textDiff gives null for equal or over-long texts, and the card then shows both plainly.
    const marks = current !== null && written && (actions.includes("acceptHeld") || heldBlocked)
      ? textDiff(current, written, h.locale) : null;
    // What "Show Changes Only" would fold on each text; kept only when something folds (marks imply both texts).
    const folds = marks && current !== null && written
      ? { before: foldRanges(current, marks.before, h.locale, marks.beforeAt), after: foldRanges(written, marks.after, h.locale, marks.afterAt) } : null;
    return {
      id: heldId(h.resource, h.key, h.locale), group: groupId("warning", HELD), severity: "warning" as const, kind: HELD as RowKind,
      // value: the text the file holds now, which the card shows (it said "Not translated yet" over a kept text) and
      // Edit starts from, as on every other row; null only when the file holds none or the tool did not say.
      key: h.key, locale: h.locale, resource: h.resource, english: h.english, value: current, detail: h.why, known: false,
      // A run leaves a held text alone, so it is one of the texts for an AI or for Edit.
      next: "by_hand",
      where: [], file: translationPlace({ file: h.file, resource: h.resource, line: h.line } as Problem, ref),
      repair: null, dynamic: false, words: [], allow: null,
      actions, issue: null,
      model: h.model ? modelLabel(h.model) : undefined,
      // Absent rather than null, so rows without a draft read exactly as before.
      ...(h.draft ? { draft: h.draft } : {}),
      // Only when the answer shown differs from where Write by Hand starts.
      ...(written && written !== h.draft ? { heldAnswer: written } : {}),
      // The card names the text "Kept text" only when the tool says it is the one the park kept.
      ...(h.kept === true ? { kept: true } : {}),
      // The hashes travel only with the button that sends them.
      ...(actions.includes("acceptHeld") ? { answerHash: h.answerHash!, currentHash: h.currentHash! } : {}),
      ...(heldBlocked ? { heldBlocked } : {}),
      // Absent rather than null, so rows with nothing to mark read exactly as before.
      ...(marks ? { heldMarks: marks } : {}),
      ...(folds && (folds.before.length || folds.after.length) ? { heldFolds: folds } : {}),
      textDir: textDirection(h.locale),
    };
  });
}

/**
 * Keys of `run --key` are patterns (fnmatch), so a text ID with `*`, `?` or `[` would match others too. Each such
 * character is put in brackets, so Translate Again sends exactly the one text it names.
 */
export function exactKeyPattern(key: string): string {
  return key.replace(/[*?[]/g, (c) => `[${c}]`);
}

/**
 * `run <project> --locale TAG --resource=FILE --key=PATTERN`: one held text sent once more on purpose. A run for named
 * keys does not apply the hold (hub runner.plan_run), which is the tool's own way to try a held text again. The file
 * is named too, so the same ID in another language file of the project is not sent with it. "=" keeps a value that
 * starts with "-" a value.
 */
export function retryArgs(project: string, row: Pick<RowView, "key" | "locale" | "resource">): string[] {
  return ["run", project, "--locale", row.locale, `--resource=${row.resource}`, `--key=${exactKeyPattern(row.key)}`];
}

/**
 * The same run as a dry run (run-dry.v1): what Translate Again would send, read only. It contacts no model and writes
 * nothing, so it needs neither the go-ahead nor a confirm.
 */
export function retryCheckArgs(project: string, row: Pick<RowView, "key" | "locale" | "resource">): string[] {
  return [...retryArgs(project, row), "--dry-run", "--json"];
}

/**
 * What a Translate Again run would do, read from its dry run: `send` with the model tag it would use, or why it
 * would send nothing. "level": a run sends only texts that are missing, failed or outdated, and a text already
 * written and recorded as fine is none of them (a broken plural form the hub wrote and recorded is the usual case);
 * "no_model": no model is chosen for the language, so the run would refuse; "other": left out for another reason
 * (a blocked text, a language made by rules). Null for anything but a run-dry.v1 answer (the run then says itself).
 */
export type RetryPlan = { send: true; model: string } | { send: false; why: "level" | "no_model" | "other" };

/** The RetryPlan of a run-dry.v1 answer; see RetryPlan. */
export function retryPlan(json: unknown): RetryPlan | null {
  const doc = json && typeof json === "object" ? json as Record<string, unknown> : null;
  if (doc?.schema !== "run-dry.v1" || !Array.isArray(doc.requests)) {
    return null;
  }
  const requests = (doc.requests as unknown[]).filter((r): r is Record<string, unknown> => !!r && typeof r === "object");
  if (requests.length) {
    // The run names one text, so one request; a request with no model is a language with none chosen.
    const model = requests.map((r) => r.model).find((m): m is string => typeof m === "string" && !!m);
    return model ? { send: true, model } : { send: false, why: "no_model" };
  }
  const estimate = doc.estimate && typeof doc.estimate === "object" ? doc.estimate as Record<string, unknown> : {};
  const skipped = estimate.skipped && typeof estimate.skipped === "object" ? estimate.skipped as Record<string, unknown> : {};
  // runner._skip_reason's "level": the text's level is not one a run sends.
  return { send: false, why: Number(skipped.level) > 0 ? "level" : "other" };
}

/** The group headers, in the check's order, with the unused group last when it has rows. */
export function buildGroups(check: ProjectCheck, held = 0): GroupView[] {
  const groups: GroupView[] = (check.groups || []).filter((g) => g.severity !== "unused")
    .map((g) => ({ id: groupId(g.severity, g.kind), severity: g.severity, kind: g.kind, count: g.count }));
  const lints = (check.not_in_catalog || []).length;
  if (lints) {
    // After the check's own warnings, before unused: still a text to fix, but found by another tool.
    groups.push({ id: groupId("warning", NOT_IN_CATALOG), severity: "warning", kind: NOT_IN_CATALOG, count: lints });
  }
  // Texts the run holds back: a warning each, with its fix in the row, after the other warnings.
  if (held > 0) {
    groups.push({ id: groupId("warning", HELD), severity: "warning", kind: HELD, count: held });
  }
  const list = check.unused || [];
  // Fix: uncertain texts were counted in the unused group; they are not unused, so they have their own group.
  const unused = list.filter((u) => !u.dynamic).length;
  // The group counts its summary rows (the patterns to decide on), as the list shows them.
  const maybe = maybeSummaries(check, () => "", "en").length;
  if (unused) {
    // The exact count is totals.unused (it excludes uncertain texts); the list holds every text (never cut short).
    groups.push({ id: groupId("unused", "unused"), severity: "unused", kind: "unused", count: check.totals.unused ?? unused });
  }
  if (maybe) {
    // Last: nothing to fix, only places to check by hand.
    groups.push({ id: groupId("unused", MAYBE_USED), severity: "unused", kind: MAYBE_USED, count: maybe });
  }
  return groups;
}

/** The reported bugs view: newest state of each report, and how many "Close Fixed Reports" can close. */
export function buildQa(qa: QaView | null, ref: (file: string) => string): QaStateView | null {
  if (!qa || !qa.queue.items.length) {
    return null;
  }
  const rows = qa.queue.items.map((item: QaItem): QaRowView => ({
    id: item.id, title: item.title || item.id, project: item.project, tool: item.tool_status, qa: item.qa_status || "open",
    ref: ref(item.file), evidence: Array.isArray(item.evidence) ? item.evidence.slice(0, 5) : [],
  }));
  // A report closes when the tool's checks say it is fixed and it is still open (or reopened).
  const closable = rows.filter((r) => r.tool === "resolved" && r.qa !== "closed").length;
  return { scope: qa.scope, rows, closable };
}

/** The bad-translations summary, or null when unknown. */
export function buildBad(bad: BadTranslations | null): ProblemsState["bad"] {
  return bad ? { found: bad.found, checked: bad.checked } : null;
}

// ---- command lines -------------------------------------------------------------

/** `plural_forms <project> --preview --json` (plural-forms.v1): what Fix Plural Texts would change now (read only). */
export function pluralPreviewArgs(project: string): string[] {
  return ["plural_forms", "--preview", "--json", "--", project];
}

/**
 * The files of a plural-forms.v1 preview, each with its language; null when the document is not one (or a
 * file names no language), so the caller marks every language rather than none.
 */
export function pluralPreviewFiles(json: unknown): { locale: string }[] | null {
  const doc = json && typeof json === "object" ? json as { schema?: unknown; files?: unknown } : null;
  if (!doc || doc.schema !== "plural-forms.v1" || !Array.isArray(doc.files)) {
    return null;
  }
  const files = doc.files.map((f) => (f && typeof f === "object" ? (f as { locale?: unknown }).locale : undefined));
  return files.every((l): l is string => typeof l === "string" && l !== "") ? files.map((locale) => ({ locale })) : null;
}

/** `plural_forms <project> --apply --json` (plural-forms-apply.v1). */
export function pluralApplyArgs(project: string): string[] {
  return ["plural_forms", "--apply", "--json", "--", project];
}

/** What a plural-forms-apply.v1 document says, or null for anything else. */
export function pluralApplyResult(json: unknown): { texts: number; files: number; failed: { resource: string; reason: string }[];
  refused: string | null; backup: string | null; backupRun: string | null } | null {
  const doc = json && typeof json === "object" ? json as Record<string, unknown> : null;
  // Any other shape means the run did not get as far as an answer.
  if (doc?.schema !== "plural-forms-apply.v1") {
    return null;
  }
  const failed = Array.isArray(doc.failed) ? doc.failed as { resource: string; reason: string }[] : [];
  return { texts: Number(doc.texts) || 0, files: Array.isArray(doc.files) ? doc.files.length : 0, failed,
    refused: typeof doc.refused === "string" ? doc.refused : null, backup: typeof doc.backup === "string" ? doc.backup : null,
    // The whole-file run Undo restores; absent from an older tool, which then offers no Undo.
    backupRun: typeof doc.backup_run === "string" && doc.backup_run ? doc.backup_run : null };
}

/** `repair <project> --apply --select FILE --json` (repair-apply.v1). */
export function repairApplyArgs(project: string, selectFile: string): string[] {
  return ["repair", "--apply", "--select", selectFile, "--json", "--", project];
}

/**
 * `repair <project> --revert-script --apply --select FILE --json` (repair-apply.v1): the selected wrong-script
 * translations removed in one run with one backup. The file lists problem ids, which are the rows' own ids.
 * With `repeats`, the flag is `--revert-repeats`: the repeated or runaway texts no rule can collapse, removed the
 * same way (the text is then missing, so the next translation run translates it again).
 */
export function revertEnglishArgs(project: string, selectFile: string, repeats = false): string[] {
  return ["repair", repeats ? "--revert-repeats" : "--revert-script", "--apply", "--select", selectFile, "--json", "--", project];
}

/** `set <project> <key> <locale> <value> --resource R`: write one translation. */
export function setValueArgs(project: string, row: Pick<RowView, "key" | "locale" | "resource">, value: string): string[] {
  // --json (set.v1): the answer names the backup run that Undo restores (plan 6b and 9.8). Before "--", since
  // everything after it is the text itself.
  return ["set", "--resource", row.resource, "--json", "--", project, row.key, row.locale, value];
}

/**
 * `set --resource FILE --accept-held --answer-hash H --current-hash C --json -- <project> <id> <language>`: Accept as
 * Is, the held answer written as it is. The tool reads the answer from its own held record, so no text travels on the
 * command line, and it refuses when the English or the text changed since the answer was held. --json (set.v1) names
 * the backup run Undo restores. Fix (review): the tool wrote its newest held answer even when a later run had parked
 * another one than the card showed, so the answer's hash goes with the command. Second harden pass: the hashes are
 * the tool's own (run-dry.v1 `answer_hash`, `current_hash`), sent back unchanged (weak spot a: the screen hashed the
 * answer itself, so the two ends could disagree on the bytes), and --current-hash names the text the card showed, so a
 * text saved since is refused rather than overwritten (weak spot d).
 */
export function acceptHeldArgs(project: string,
  row: Pick<RowView, "key" | "locale" | "resource" | "answerHash" | "currentHash">): string[] {
  // Only a row with both hashes offers Accept as Is (buildHeldRows); an empty one is refused by the tool as malformed.
  return ["set", "--resource", row.resource, "--accept-held", "--answer-hash", row.answerHash ?? "",
    "--current-hash", row.currentHash ?? "", "--json", "--", project, row.key, row.locale];
}

/** `set ... --remove --reason R --json`: remove a translation, so the app shows English. */
export function removeArgs(project: string, row: Pick<RowView, "key" | "locale" | "resource">, reason: string): string[] {
  // --json (set.v1): the answer names the backup run Undo restores (plan 9.8: Remove runs on its click). Before
  // "--", since everything after it is the text id.
  return ["set", "--resource", row.resource, "--remove", "--reason", reason, "--json", "--", project, row.key, row.locale];
}

/** `set ... <value> --accept-finding ID --reason R`: "It's fine" for one check of the current value. */
export function acceptArgs(project: string, row: Pick<RowView, "key" | "locale" | "resource">, value: string, check: string,
  reason: string): string[] {
  // --json (set.v1): "It's fine" on the current value changes no bytes, and the answer says so, so no step after
  // translation follows it.
  return ["set", "--resource", row.resource, "--accept-finding", check, "--reason", reason, "--json", "--", project, row.key, row.locale, value];
}

/** `set ... --unaccept-finding ID`: the undo of "It's fine" (W2-15). */
export function unacceptArgs(project: string, row: Pick<RowView, "key" | "locale" | "resource">, check: string): string[] {
  return ["set", "--resource", row.resource, "--unaccept-finding", check, "--", project, row.key, row.locale];
}

/** One unused text to remove: the English file the check names for it and its ID. */
export type UnusedItem = { resource: string; key: string };

/**
 * The picked texts as the JSON list `keyscan remove --items -` reads on stdin. Review finding 2: one removal per
 * English file kept an entry two picked texts of two files share, so every picked text goes into the one removal.
 * Review items 3 and 6: one `--item FILE KEY` per text on the command line passed the Windows limit (32767
 * characters) at a few hundred texts, and an ID starting with "-" was read as an option; as data on stdin, neither
 * the count nor the spelling of an ID matters.
 */
export function unusedItemsText(items: UnusedItem[]): string {
  return JSON.stringify(items.map((i) => ({ resource: i.resource, key: i.key })));
}

/** `keyscan remove --items - --preview --json`: what the removal would change, each file with its language (read only). The texts go on stdin (unusedItemsText). */
export function removeUnusedPreviewArgs(project: string): string[] {
  return ["keyscan", "remove", "--items", "-", "--preview", "--json", "--", project];
}

/**
 * The languages whose files a removal preview changes (its `files[].locale`); null when the document is
 * not a preview, so the caller falls back to every language rather than marking none.
 */
export function removalLocales(json: unknown): string[] | null {
  const files = json && typeof json === "object" ? (json as { files?: unknown }).files : undefined;
  if (!Array.isArray(files)) {
    return null;
  }
  // A file without a language (an older or damaged document) cannot be placed: unknown as a whole.
  const locales = files.map((f) => (f && typeof f === "object" ? (f as { locale?: unknown }).locale : undefined));
  if (!locales.every((l): l is string => typeof l === "string" && l !== "")) {
    return null;
  }
  return [...new Set(locales)];
}

/**
 * Resources that list the removed texts while no key scan reads their code (`unchecked` of a removal preview or
 * result). Empty for a document without the field.
 */
export function uncheckedResources(json: unknown): string[] {
  const names = json && typeof json === "object" ? (json as { unchecked?: unknown }).unchecked : undefined;
  return Array.isArray(names) ? names.filter((n): n is string => typeof n === "string" && n !== "") : [];
}

/**
 * Translations a removal leaves in place because other texts still read them (`kept` of a removal preview or
 * result): each English entry once, with the IDs of the texts that need it. Fix (data loss): a removal deleted a
 * translation two texts with one English shared; the tool now keeps it, and the result line must say so or the
 * count reads as covering it. Empty for a document without the field (an older tool).
 */
export function keptTranslations(json: unknown): { text: string; ids: string[] }[] {
  const kept = json && typeof json === "object" ? (json as { kept?: unknown }).kept : undefined;
  if (!Array.isArray(kept)) {
    return [];
  }
  const byText = new Map<string, Set<string>>();
  for (const item of kept) {
    // A damaged item names no entry: skipped rather than shown as an empty quote.
    const text = item && typeof item === "object" ? (item as { entry?: unknown }).entry : undefined;
    if (typeof text !== "string" || text === "") {
      continue;
    }
    const ids = byText.get(text) ?? new Set<string>();
    const needed = (item as { needed_by?: unknown }).needed_by;
    // One entry is listed per language file; the line names it once with every text that needs it.
    for (const who of Array.isArray(needed) ? needed : []) {
      const key = who && typeof who === "object" ? (who as { key?: unknown }).key : undefined;
      if (typeof key === "string" && key !== "") {
        ids.add(key);
      }
    }
    byText.set(text, ids);
  }
  return [...byText].map(([text, ids]) => ({ text, ids: [...ids] }));
}

/**
 * `keyscan remove --items - --json -- <project>`: remove unused texts from every language file in one removal, the
 * texts on stdin (unusedItemsText). `--json` makes the tool answer with the removal's whole-file backup run
 * (`backup_run`), which Undo restores byte for byte.
 */
export function removeUnusedArgs(project: string): string[] {
  return ["keyscan", "remove", "--items", "-", "--json", "--", project];
}

/** The `{resource, key}` items of one list field of a removal answer; null when the field is absent (an older tool). */
function itemList(json: unknown, field: "removed_items" | "kept_items"): UnusedItem[] | null {
  const list = json && typeof json === "object" ? (json as Record<string, unknown>)[field] : undefined;
  if (!Array.isArray(list)) {
    return null;
  }
  // A damaged item is skipped rather than matched against every row.
  return list.filter((i): i is UnusedItem => !!i && typeof i === "object"
    && typeof (i as UnusedItem).resource === "string" && typeof (i as UnusedItem).key === "string");
}

/**
 * The picked texts whose translations leave (preview) or left (result) a language file, as (English file, ID) the
 * way the screen sent them (`removed_items`). Review item 2: bare IDs (`removed_keys`) could not tell two rows with
 * one ID apart. Null for an answer without the field (an older tool): the caller falls back to removedKeys.
 */
export function removedItems(json: unknown): UnusedItem[] | null {
  return itemList(json, "removed_items");
}

/** The picked texts some of whose translations stay for other texts (`kept_items`); null without the field. */
export function keptItems(json: unknown): UnusedItem[] | null {
  return itemList(json, "kept_items");
}

/** One picked text whose translation the write path refused to remove (`refused_items`), with the reason codes. */
export type RefusedItem = UnusedItem & { path: string; locale: string; reason: string; codes: string[] };

/**
 * The picked texts a removal could not take out of a file (`refused_items`): blocked, or refused by the write path.
 * Review item 1: one refusal made the run fail and every row turned red, though the others were deleted; these let
 * the screen mark only these rows. Empty for an answer without the field.
 */
export function refusedItems(json: unknown): RefusedItem[] {
  const list = json && typeof json === "object" ? (json as { refused_items?: unknown }).refused_items : undefined;
  return (Array.isArray(list) ? list : []).flatMap((i) => {
    const item = i && typeof i === "object" ? i as Record<string, unknown> : null;
    // Without its file and ID the refusal cannot be placed on a row.
    if (!item || typeof item.resource !== "string" || typeof item.key !== "string") {
      return [];
    }
    const text = (v: unknown) => (typeof v === "string" ? v : "");
    const codes = Array.isArray(item.codes) ? item.codes.filter((c): c is string => typeof c === "string") : [];
    return [{ resource: item.resource, key: item.key, path: text(item.path), locale: text(item.locale), reason: text(item.reason), codes }];
  });
}

/**
 * Whether a removal answer says it wrote: true, false (nothing was written: the project's changes are not allowed,
 * so the tool made a change set instead), or null when the answer does not say (an older tool, or no document).
 * Review item 4: a written-false answer exited OK and the screen said the texts were removed.
 */
export function removalWritten(json: unknown): boolean | null {
  const written = json && typeof json === "object" ? (json as { written?: unknown }).written : undefined;
  return typeof written === "boolean" ? written : null;
}

/**
 * Whether a removal answer says it stopped early (`interrupted`): an error or a stop came after some values were
 * written. The values written before it are named and have their Undo; the texts it did not reach stay listed.
 */
export function removalInterrupted(json: unknown): boolean {
  const note = json && typeof json === "object" ? (json as { interrupted?: unknown }).interrupted : undefined;
  return typeof note === "string" && note.length > 0;
}

/**
 * Whether a removal answer says values were removed but no Undo could be recorded: it names the folder holding the
 * files as they were (`backup_folder`) beside a null `backup_run`. The line then says Undo is not available.
 */
export function removalWithoutUndo(json: unknown): boolean {
  const doc = json && typeof json === "object" ? json as { backup_folder?: unknown; backup_run?: unknown } : null;
  return !!doc && typeof doc.backup_folder === "string" && doc.backup_folder.length > 0 && !doc.backup_run;
}

/**
 * The run id a removal printed before its first write (stderr, so it is in the run's log): the first id of the
 * `keyscan-<time>-<hex>` shape. Language-independent on purpose: the sentence around it is translated.
 */
export function runStartedIn(logText: string): string | null {
  const found = /keyscan-\d{8}T\d{6}Z-[0-9a-f]{8}/.exec(logText);
  return found ? found[0] : null;
}

/** `keyscan remove --record-run RUN --json -- project`: record the Undo of a removal run that was cut off. */
export function recordRunArgs(project: string, run: string): string[] {
  return ["keyscan", "remove", "--record-run", run, "--json", "--", project];
}

/** The run id a `--record-run` answer says it recorded (`recorded` true and `backup_run`); null otherwise. */
export function recordedRun(json: unknown): string | null {
  const doc = json && typeof json === "object" ? json as { recorded?: unknown; backup_run?: unknown } : null;
  return doc && doc.recorded === true && typeof doc.backup_run === "string" && doc.backup_run ? doc.backup_run : null;
}

/** The number of language values a removal wrote (`removed`); 0 when the answer does not say. */
export function removedCount(json: unknown): number {
  const count = json && typeof json === "object" ? (json as { removed?: unknown }).removed : undefined;
  return typeof count === "number" ? count : 0;
}

/** The lines the run-end check put back (`verify`): values found changed on disk after the removal wrote them. */
export function removalPutBack(json: unknown): string[] {
  const lines = json && typeof json === "object" ? (json as { verify?: unknown }).verify : undefined;
  return Array.isArray(lines) ? lines.filter((l): l is string => typeof l === "string") : [];
}

/** The key a row and a removal item share: its English file and ID together (review item 2). */
export function unusedItemKey(item: UnusedItem): string {
  return `${item.resource}\u001f${item.key}`;
}

/**
 * The picked text IDs whose translations leave (preview) or left (result) a language file: `removed_keys`. Null for
 * a document without the field (an older tool), so the caller counts every text as before. Review finding 5: the
 * count and Undo named texts whose translations were all kept.
 */
export function removedKeys(json: unknown): string[] | null {
  const keys = json && typeof json === "object" ? (json as { removed_keys?: unknown }).removed_keys : undefined;
  return Array.isArray(keys) ? keys.filter((k): k is string => typeof k === "string") : null;
}

/** The picked text IDs some of whose translations are kept for other texts (`kept[].keys`). Empty without the field. */
export function keptKeys(json: unknown): string[] {
  const kept = json && typeof json === "object" ? (json as { kept?: unknown }).kept : undefined;
  const keys = (Array.isArray(kept) ? kept : []).flatMap((item) => {
    const ids = item && typeof item === "object" ? (item as { keys?: unknown }).keys : undefined;
    return Array.isArray(ids) ? ids.filter((k): k is string => typeof k === "string") : [];
  });
  return [...new Set(keys)];
}

/** The projconf change ops the Problems and Review tabs send (project-config-change.v1). */
export type ProjconfOp = "add-dnt" | "remove-dnt" | "add-english-only" | "remove-english-only"
  | "add-parity-exception" | "add-identical-allowed" | "add-glossary";

/** `projconf <folder> change --op OP --value V --json` (project-config-change.v1); the `=` form keeps a "-" value a value. */
export function projconfArgs(folder: string, op: ProjconfOp, value: string): string[] {
  return ["projconf", folder, "change", "--op", op, `--value=${value}`, "--json"];
}

/** `catalog_check <project> --init-baseline --format json`: remember today's problems as known. */
export function hideKnownArgs(project: string): string[] {
  return ["catalog_check", "--init-baseline", "--format", "json", "--", project];
}

/** `catalog_check <project> --shrink-baseline --format json`: drop fixed problems from the known list. */
export function shrinkKnownArgs(project: string): string[] {
  return ["catalog_check", "--shrink-baseline", "--format", "json", "--", project];
}

/** `bad_translations --purge --project P --json`: forget the old tool's bad saved translations. */
export function forgetBadArgs(project: string): string[] {
  return ["bad_translations", "--purge", "--project", project, "--json"];
}

/**
 * `bad_translations --undo ID --project P --json`: put back the saved translations one purge removed (its
 * journal, bad-translations.v1 `undo_id`). Keys saved again since stay as they are now.
 */
export function forgetBadUndoArgs(project: string, id: string): string[] {
  return ["bad_translations", "--undo", id, "--project", project, "--json"];
}

/** `semantic_check --project P --locales L --json`: compare meaning with a model (bge-m3). */
export function meaningArgs(project: string, locales: string[]): string[] {
  return ["semantic_check", "--project", project, "--locales", locales.join(","), "--json"];
}

/** `findings qa-close [--dry-run] --format json [--project NAME]` (qa-close.v1). */
export function qaCloseArgs(project: string | null, dryRun: boolean): string[] {
  return ["findings", "qa-close", "--format", "json", ...(dryRun ? ["--dry-run"] : []), ...(project ? ["--project", project] : [])];
}

/** One change of `findings qa-close --format json`. */
export interface QaCloseChange {
  id: string;
  project: string;
  from: string;
  to: string;
  reason: string;
}

/** The changes of a qa-close answer; [] for anything not shaped like qa-close.v1. */
export function qaCloseChanges(json: unknown): QaCloseChange[] {
  const changes = json && typeof json === "object" ? (json as { changes?: unknown }).changes : null;
  if (!Array.isArray(changes)) {
    return [];
  }
  return changes.filter((c) => c && typeof c === "object" && typeof (c as QaCloseChange).id === "string")
    .map((c) => {
      const x = c as Record<string, unknown>;
      return { id: String(x.id), project: String(x.project ?? ""), from: String(x.from ?? ""), to: String(x.to ?? ""), reason: String(x.reason ?? "") };
    });
}

/** The written and refused ids of a repair-apply.v1 answer; null when it is not that shape. */
export function repairApplyResult(json: unknown): { written: string[]; refused: { id: string; reason: string }[] } | null {
  if (!json || typeof json !== "object") {
    return null;
  }
  const doc = json as { written?: unknown; refused?: unknown };
  // The contract has written as a list of ids; checks/types.ts once typed it as a count, so both are read.
  const written = Array.isArray(doc.written) ? doc.written.map(String) : [];
  const refused = Array.isArray(doc.refused)
    ? doc.refused.filter((r) => r && typeof r === "object").map((r) => {
      const x = r as Record<string, unknown>;
      return { id: String(x.id ?? ""), reason: String(x.reason ?? x.reason_key ?? "") };
    })
    : [];
  return { written, refused };
}

/** The history reason recorded with an Undo of a Fix (stored by the tool, never shown on a screen). */
export const FIX_UNDO_REASON = "Fix undone on the Problems screen";

/**
 * `restore <project> --run=ID --apply --reason R --json` (restore.v1): Undo of one Fix run (plan 4.7a R-P13). The tool
 * puts back only the texts that run wrote and leaves any text changed since then alone, so the Undo stays safe after
 * a later check or edit. "=" keeps a run folder name that starts with "-" from reading as an option.
 */
export function fixUndoArgs(project: string, run: string, includeProtected = false): string[] {
  // A person's own write (Write Text, an import of a person's answers) protects the texts it wrote, and restore
  // leaves a protected text alone unless told. Fix: Undo of such a write put nothing back. Undo takes back only
  // the texts that run wrote and still hold its value, so including them is safe (--include-protected).
  return ["restore", project, `--run=${run}`, "--apply", ...(includeProtected ? ["--include-protected"] : []),
    "--reason", FIX_UNDO_REASON, "--json"];
}

/**
 * `restore <project> --run=ID --apply --json` of a whole-file run (the plural fix, the first known-problems list):
 * restore puts the files back, or refuses when one changed since (restore.v1 `kind: "files"`).
 */
export function fileUndoArgs(project: string, run: string): string[] {
  return ["restore", project, `--run=${run}`, "--apply", "--json"];
}

/**
 * The counts of a restore.v1 apply answer: texts put back and texts left because they changed since; null for
 * anything else (the run then says why itself).
 */
export function restoreResult(json: unknown): { restored: number; skipped: number } | null {
  const doc = json && typeof json === "object" ? json as Record<string, unknown> : null;
  // Only an apply answer carries "restored"; a preview or another document does not.
  if (doc?.schema !== "restore.v1" || typeof doc.restored !== "number") {
    return null;
  }
  return { restored: doc.restored, skipped: Number(doc.skipped) || 0 };
}

/**
 * `restore <project> --run=ID --json` without --apply: a preview that writes nothing. Read after a Stop part-way
 * through an import, to say what the stopped run wrote (its process ended before it could report).
 */
export function runPreviewArgs(project: string, run: string): string[] {
  return ["restore", project, `--run=${run}`, "--json"];
}

/** One text of a restore.v1 preview: what the run wrote there, and whether Undo can still put it back (status). */
export interface RunPreviewItem {
  resource: string;
  key: string;
  locale: string;
  status: string;
}

/** The texts a restore.v1 preview lists (every text the run wrote), or null for any other document. */
export function runPreview(json: unknown): RunPreviewItem[] | null {
  const doc = json && typeof json === "object" ? json as Record<string, unknown> : null;
  // Only a preview carries `items`; an apply answer carries counts, and a whole-file run carries `files`.
  if (doc?.schema !== "restore.v1" || !Array.isArray(doc.items)) {
    return null;
  }
  return doc.items.filter((i): i is Record<string, unknown> => Boolean(i) && typeof i === "object")
    .map((i) => ({ resource: String(i.resource ?? ""), key: String(i.key ?? ""), locale: String(i.locale ?? ""), status: String(i.status ?? "") }));
}

/** `restore <project> --json`: the runs that have a backup (read only). */
export function runListArgs(project: string): string[] {
  return ["restore", project, "--json"];
}

/** The run ids a restore.v1 run list names, or null for any other document. */
export function listedRuns(json: unknown): string[] | null {
  const doc = json && typeof json === "object" ? json as Record<string, unknown> : null;
  // Only the run list carries `runs`; anything else (no document, a preview) cannot say whether the run is there.
  if (doc?.schema !== "restore.v1" || !Array.isArray(doc.runs)) {
    return null;
  }
  return doc.runs.map((r) => (r && typeof r === "object" ? String((r as Record<string, unknown>).run ?? "") : "")).filter((r) => r);
}

// ---- project list values (settings UI plan 4.5) -------------------------------------------------

/** Longest reason, term or translation the inline bars accept (one short line each). */
export const MAX_SHORT_TEXT = 300;

/**
 * One trimmed line of typed text, or null when it is empty, too long, or holds a line break or other
 * control character (the tool refuses those for a key or reason, so the tab says so first).
 */
export function oneLine(value: unknown): string | null {
  if (typeof value !== "string") {
    return null;
  }
  const text = value.trim();
  // \p{Cc} covers line breaks and tabs: a reason or term is one line in the project file.
  if (!text || text.length > MAX_SHORT_TEXT || /\p{Cc}/u.test(text)) {
    return null;
  }
  return text;
}

/**
 * The `add-parity-exception` value: `{"key","reason","locales":[TAG]}`, scoped to the row's language.
 * The resource is left out: rows carry the language file's path, not the resource name the project
 * file uses, and a wrong name would make the project file invalid. JSON.stringify escapes quotes and
 * keeps non-Latin text as is, so the tool reads back exactly what was typed.
 */
export function parityExceptionValue(key: string, locale: string, reason: string): string {
  return JSON.stringify({ key, reason, locales: [locale] });
}

/** The `add-identical-allowed` value: `{"key","locales":[TAG]}` (no reason: catalog D5 records none). */
export function identicalAllowedValue(key: string, locale: string): string {
  return JSON.stringify({ key, locales: [locale] });
}

/**
 * The `add-glossary` value: `{"term","translations":{TAG:text}}`, or the term alone when no translation
 * was typed (the tool refuses an empty translation; an existing term then keeps its translations).
 */
export function glossaryValue(term: string, locale: string, translation: string | null): string {
  return JSON.stringify(translation ? { term, translations: { [locale]: translation } } : { term });
}

/** A catalog row's name and (i) text, for the inline bars of these row actions. */
export interface ActionSetting {
  id: string;
  label: string;
  about: string;
}

/** The catalog texts of the row actions; each null when the settings check has not run (plain text then). */
export interface ActionSettings {
  parity: ActionSetting | null;
  identical: ActionSetting | null;
  glossary: ActionSetting | null;
}

/** Catalog rows of the actions: D4 and D5 (joint allow_difference) and C2 (joint project_glossary). */
export const PARITY_ROW = "D4";
export const IDENTICAL_ROW = "D5";
export const GLOSSARY_ROW = "C2";

/** The texts of the actions from the settings check's catalog (only rows with a label count). */
export function actionSettings(data: SettingsData | null): ActionSettings {
  const rows: CatalogRow[] = data?.view?.catalog?.rows || [];
  const text = (id: string): ActionSetting | null => {
    const row = rows.find((r) => r.id === id);
    // An older tool without labels: the screen falls back to its own plain words.
    return row && row.label ? { id: row.id, label: row.label, about: row.about || "" } : null;
  };
  return { parity: text(PARITY_ROW), identical: text(IDENTICAL_ROW), glossary: text(GLOSSARY_ROW) };
}

/** The most rows of one group the screen is sent; it shows 50 a page, so this is several pages. */
export const SCREEN_GROUP_ROWS = 500;

/** The most texts not translated yet the screen is sent per language (the Missing view lists a few as examples). */
export const SCREEN_MISSING_ROWS = 100;

/**
 * The state as sent to the screen: at most SCREEN_GROUP_ROWS rows per group and SCREEN_MISSING_ROWS missing rows per
 * language (unused texts are never trimmed). Fix: on a project of 27,000 texts in 28 languages the uncut list held 330,000 rows (170 MB), and the screen
 * stopped drawing. The extension keeps every row, so a group's buttons still act on all of its texts. Rows the person
 * is working on (busy, refused, or named by the guided path) are always kept.
 */
export function screenRows(state: ProblemsState): ProblemsState {
  const keep = new Set<string>([...state.busy, ...Object.keys(state.errors || {}), ...(state.path?.steps || []).flatMap((s) => s.ids || [])]);
  const used = new Map<string, number>();
  let trimmed = false;
  const rows = state.rows.filter((r) => {
    // Unused texts stay whole: Remove Unused Text acts on the ones the screen lists, and they are small.
    if (keep.has(r.id) || r.severity === "unused") {
      return true;
    }
    const slot = r.severity === "missing" ? `missing:${r.locale}:${r.next ?? ""}` : r.group;
    const n = used.get(slot) || 0;
    if (n >= (r.severity === "missing" ? SCREEN_MISSING_ROWS : SCREEN_GROUP_ROWS)) {
      trimmed = true;
      return false;
    }
    used.set(slot, n + 1);
    return true;
  });
  return trimmed ? { ...state, rows, rowsTrimmed: true } : state;
}
