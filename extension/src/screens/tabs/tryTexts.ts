/*
 * "Try {count} Texts": a few texts in every language of the open project, with a verdict per language. One
 * action shown on both Translate ("This run") and Models, so its logic lives here once.
 *
 * It runs `try <project> --per-language N --json --partial` as one job. The command writes nothing to the
 * project or the tool's stores; the result is held only in this window's memory, shared by both tabs, so it
 * is gone when the window closes. The click on the button is the owner go-ahead for that one run.
 *
 * No vscode import.
 */
import { TabContext } from "../tab";
import { projectLanguages, projectName } from "./benchmarkTrial";

/** The card of the action: its run bar and failure open there, on either tab. */
export const TRY_CARD = "try";
/** Texts per language on offer; the first is the default (owner decision). */
export const TRY_SIZES = [5, 20] as const;

/** The tab drawing the card: the next step of a row differs between the two. */
export type TryFrom = "translate" | "benchmark";

/** What a click carries back (kept in the extension, never sent to the screen). */
export interface TryPending {
  kind: "try";
  project: string;
  size: number;
  /** Empty: every language. One: the retry of that language alone. */
  locales: string[];
}

/** One answered text, shown only. */
interface TryItem {
  english: string;
  value: string | null;
  passed: boolean;
}

/** One language of a try-texts.v1 document, as far as the screen uses it. */
interface TryRow {
  locale: string;
  name: string;
  verdict: "works" | "problems" | "does_not_work" | "not_tested";
  reason: string | null;
  detail: string | null;
  passed: number;
  tried: number;
  model: string | null;
  rating: number | null;
  items: TryItem[];
}

interface Kept {
  at: string;
  rows: TryRow[];
  textsOmitted: boolean;
}

/** Results and size choices by project: both tabs read them, and nothing is written to disk. */
const KEPT = new Map<string, Kept>();
const SIZE = new Map<string, number>();

/** Forget every result and choice (tests). */
export function resetTry(): void {
  KEPT.clear();
  SIZE.clear();
}

/** The languages a try covers: the project's own, English being the source. */
function tryLanguages(ctx: TabContext): { locale: string; name: string }[] {
  return projectLanguages(ctx).filter((l) => l.locale !== "en");
}

const sizeOf = (project: string): number => SIZE.get(project) || TRY_SIZES[0];

const text = (value: unknown): string | null => (typeof value === "string" ? value : null);
const whole = (value: unknown): number => (typeof value === "number" ? value : 0);

/** The rows of a try-texts.v1 document (untrusted JSON: every field is checked); null when it is not one. */
function rowsOf(json: unknown): TryRow[] | null {
  const doc = json as { schema?: unknown; languages?: unknown } | null;
  if (doc?.schema !== "try-texts.v1" || !Array.isArray(doc.languages)) {
    return null;
  }
  const verdicts = ["works", "problems", "does_not_work", "not_tested"];
  return (doc.languages as Record<string, unknown>[])
    .filter((r) => r && typeof r === "object" && typeof r.locale === "string" && verdicts.includes(r.verdict as string))
    .map((r) => ({
      locale: r.locale as string, name: text(r.name) || (r.locale as string), verdict: r.verdict as TryRow["verdict"],
      reason: text(r.reason), detail: text(r.detail), passed: whole(r.passed), tried: whole(r.tried), model: text(r.model),
      rating: typeof r.rating === "number" ? r.rating : null,
      items: (Array.isArray(r.items) ? (r.items as Record<string, unknown>[]) : [])
        .filter((i) => i && typeof i.english === "string")
        .map((i) => ({ english: i.english as string, value: text(i.value), passed: i.passed === true })),
    }));
}

/**
 * The one next step of a row: "forward" (works), "models" (another or a missing model is the fix), "again"
 * (a passing failure), or "none" (nothing to do for it, or the run bar above holds the fix, as for a stopped
 * server; a stopped run is repeated with the main button, not once per row).
 */
function nextStep(row: TryRow): "forward" | "models" | "again" | "none" {
  if (row.verdict === "works") {
    return "forward";
  }
  if (row.reason === "timed_out" || row.reason === "error") {
    return "again";
  }
  const nothing = ["stopped", "server_down", "made_by_rules", "no_texts", "file_unreadable", "bad_english"];
  return row.reason && nothing.includes(row.reason) ? "none" : "models";
}

/** The card as the screens draw it; null with no registered project, no language, or translation runs off. */
export function tryView(ctx: TabContext): object | null {
  const project = projectName(ctx);
  const languages = tryLanguages(ctx);
  if (!ctx.translation || !project || !languages.length) {
    return null;
  }
  const size = sizeOf(project);
  const kept = KEPT.get(project);
  return {
    size, sizes: [...TRY_SIZES], languages: languages.length, count: size * languages.length,
    result: kept ? {
      at: kept.at, textsOmitted: kept.textsOmitted,
      // The headline of a clean result, only when every language really passed.
      allWork: kept.rows.length > 0 && kept.rows.every((r) => r.verdict === "works"),
      works: kept.rows.filter((r) => r.verdict === "works").length, total: kept.rows.length,
      rows: kept.rows.map((r) => ({ ...r, next: nextStep(r) })),
    } : null,
  };
}

/** Run one try and keep what it reports. */
async function start(ctx: TabContext, pending: TryPending): Promise<void> {
  const count = pending.size * (pending.locales.length || tryLanguages(ctx).length);
  const outcome = await ctx.run({
    label: ctx.t("Trying {count} texts", { count }), script: "translate",
    args: ["try", pending.project, "--per-language", String(pending.size),
      ...pending.locales.flatMap((locale) => ["--locale", locale]), "--json", "--partial"],
    ownerGo: true, repeat: "confirm", log: "always",
  });
  // A refused or broken start has no document: the earlier result stays, and the run bar says why.
  const rows = rowsOf(outcome.json);
  if (rows) {
    const doc = outcome.json as { at?: unknown; texts_omitted?: unknown };
    const before = KEPT.get(pending.project);
    // A retry of one language replaces that row only; the others keep what they showed.
    const merged = pending.locales.length && before
      ? before.rows.map((old) => rows.find((r) => r.locale === old.locale) || old) : rows;
    KEPT.set(pending.project, { at: text(doc.at) || new Date().toISOString(), rows: merged, textsOmitted: doc.texts_omitted === true });
  }
  ctx.refresh();
}

/** The request of one click: its button is the go-ahead (nothing is saved, so there is nothing to confirm). */
function ask(ctx: TabContext, locales: string[]): void {
  const project = projectName(ctx);
  if (!ctx.translation || !project || !tryLanguages(ctx).length) {
    // The card left the screen while the click was on its way; the redraw shows what is there now.
    ctx.refresh();
    return;
  }
  const size = sizeOf(project);
  const count = size * (locales.length || tryLanguages(ctx).length);
  ctx.askConfirm({
    text: ctx.t("Try {count} texts? This runs on this PC; nothing is saved to the project.", { count }),
    action: ctx.t("Try {count} Texts", { count }),
    data: { kind: "try", project, size, locales } satisfies TryPending,
    direct: true,
  });
}

/** True for the data of this action's click. */
export function isTryPending(data: unknown): data is TryPending {
  return (data as { kind?: unknown } | null)?.kind === "try";
}

/** The confirmed click. */
export async function tryConfirm(pending: TryPending, ctx: TabContext): Promise<void> {
  // Run Again after another project was opened: its texts are not on this screen, so only the redraw happens.
  if (!ctx.translation || projectName(ctx) !== pending.project) {
    ctx.refresh();
    return;
  }
  await start(ctx, pending);
}

/** The ops of this card. */
export const isTryOp = (op: string): boolean =>
  op === "trySize" || op === "tryRun" || op === "tryAgain" || op === "tryNext" || op === "tryMeaning";

/** The card of a click on this action, or null when the op is not one of its own. */
export const tryAnchor = (op: string): string | null => (isTryOp(op) ? TRY_CARD : null);

/** Apply one click of the card. The screen's values are untrusted, so only offered ones are used. */
export function tryHandle(op: string, args: unknown, ctx: TabContext, from: TryFrom): void {
  const a = (args && typeof args === "object" ? args : {}) as { size?: unknown; locale?: unknown };
  const project = projectName(ctx);
  const locale = tryLanguages(ctx).find((l) => l.locale === a.locale)?.locale;
  if (op === "tryRun") {
    ask(ctx, []);
    return;
  }
  if (op === "tryAgain" && locale) {
    ask(ctx, [locale]);
    return;
  }
  if (op === "trySize" && project && TRY_SIZES.some((size) => size === a.size)) {
    SIZE.set(project, a.size as number);
  }
  // The result's one link to the meaning check. The screen cannot switch to another screen's tab, so the host does.
  if (op === "tryMeaning") {
    ctx.open?.("problems");
  }
  // A row's next step that leads to the other tab; on Models itself the controller handles "models".
  if (op === "tryNext" && locale && ctx.open) {
    if (from === "benchmark") {
      ctx.open("translate", { locale });
    } else {
      const row = project ? KEPT.get(project)?.rows.find((r) => r.locale === locale) : undefined;
      if (row && nextStep(row) === "models") {
        ctx.open("benchmark", { language: locale });
      }
    }
  }
  ctx.refresh();
}
