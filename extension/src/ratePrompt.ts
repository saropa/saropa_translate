/*
 * The store rating request: when it shows, what it says, and what each answer stores.
 *
 * Standalone on purpose (no vscode import): state, notification, browser, clipboard, log and
 * translation are passed in, so the unit tests drive every rule with fakes.
 *
 * A "use" is one successful run the screen did not start by itself. The request is due once 2 uses are counted; "Not now" (or closing
 * it) puts it off by 10 more uses, with no limit; any other button ends it for good.
 */
import { Translate } from "./types";

// The extension's identity as the manifest has it; the store addresses are built from these two. Not
// taken from suiteApi.EXTENSION_ID, which has the two joined while Open VSX needs them apart.
const PUBLISHER = "saropa";
const NAME = "saropa-translate";
const LISTING = `https://marketplace.visualstudio.com/items?itemName=${PUBLISHER}.${NAME}`;

/** The public pages, in one place. A test checks them against package.json. */
export const RATE_URLS = {
  listing: LISTING,
  marketplaceReview: `${LISTING}&ssr=false#review-details`,
  openVsxReview: `https://open-vsx.org/extension/${PUBLISHER}/${NAME}/reviews`,
  // The source repository, not the extension id, so it stands on its own.
  issues: "https://github.com/saropa/saropa_translate/issues",
} as const;

/** The names of the values kept between sessions. Renaming one would ask users again who said no. */
export const RATE_KEYS = {
  dismissed: "saropaTranslate.rate.dismissed",
  useCount: "saropaTranslate.rate.useCount",
  deferred: "saropaTranslate.rate.deferred",
} as const;

/** Uses before the first request: the first run is a trial, the second shows the tool was useful. */
const FIRST_AT = 2;
/** Further uses before it returns after "Not now", so it stays rare. */
const AGAIN_AFTER = 10;

/** What the request needs from its host (the extension, or a test's fakes). */
export interface RateDeps {
  /** Read a stored value (globalState, so it is per installation, not per workspace). */
  get(key: string): unknown;
  /** Store a value. */
  update(key: string, value: unknown): PromiseLike<void>;
  /** A non-modal notification; resolves with the button clicked, or undefined when closed. */
  show(message: string, ...buttons: string[]): PromiseLike<string | undefined>;
  /** Open a page in the browser; false when it did not open. */
  open(url: string): PromiseLike<boolean>;
  /** Put text on the clipboard. */
  copy(text: string): PromiseLike<void>;
  /** A diagnostic line. */
  log(line: string): void;
  /** Named t so that `npm run l10n` collects the literals passed to it. */
  t: Translate;
}

/** A stored counter; anything that is not a finite number (missing, damaged) reads as 0. */
function counter(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

/** Counts successful runs and asks for a rating when one is due. */
export class RatePrompt {
  /** True while one use is processed or its notification waits, so a second one is never stacked. */
  private busy = false;

  constructor(private readonly deps: RateDeps) {}

  /**
   * Every run change passes through here. Only a run that ended well counts: running is not over,
   * and a failed or stopped run is no evidence that the tool helped. A run the screen started by
   * itself (`auto`) is not the user using the tool, so it does not count either. Never rejects.
   */
  runChanged(run: { phase: string; auto?: boolean }): Promise<void> {
    return run.phase === "done" && !run.auto ? this.noteUse() : Promise.resolve();
  }

  /** Count one use and show the request when due. Never rejects: it must not disturb the run. */
  private async noteUse(): Promise<void> {
    // A use arriving while another is in hand is dropped, not queued.
    if (this.busy) {
      return;
    }
    this.busy = true;
    try {
      // After a rating or "Don't ask again" nothing is counted or shown.
      if (this.dismissed()) {
        return;
      }
      const count = counter(this.deps.get(RATE_KEYS.useCount)) + 1;
      await this.deps.update(RATE_KEYS.useCount, count);
      const deferrals = counter(this.deps.get(RATE_KEYS.deferred));
      const threshold = FIRST_AT + deferrals * AGAIN_AFTER;
      // Not due yet.
      if (count < threshold) {
        return;
      }
      await this.ask(deferrals, threshold);
    } catch (err) {
      // Storage or notification trouble is only logged; the run already has its own result.
      this.deps.log(`rating request failed: ${String(err)}`);
    } finally {
      // Released on every path, or one error would silence the request for the whole session.
      this.busy = false;
    }
  }

  /** True once the user has rated or refused. */
  private dismissed(): boolean {
    return this.deps.get(RATE_KEYS.dismissed) === true;
  }

  /** Show the request and act on the answer. `deferrals` and `threshold` are those just reached. */
  private async ask(deferrals: number, threshold: number): Promise<void> {
    const { t } = this.deps;
    // The labels are kept because the answer comes back as the label text.
    const marketplace = t("Rate on Marketplace");
    const openVsx = t("Rate on Open VSX");
    const notNow = t("Not now");
    const never = t("Don’t ask again");
    // The two links are Markdown, which VS Code notifications render as clickable.
    const message = t("Finding Saropa Translate helpful? A quick rating or review helps other developers find it, "
      + "and it really motivates the people building it. Every one counts! If it could be more helpful, "
      + "please raise an issue report. [View the store page]({url}) · [Report an issue]({issuesUrl})",
    { url: RATE_URLS.listing, issuesUrl: RATE_URLS.issues });
    const choice = await this.deps.show(message, marketplace, openVsx, notNow, never);

    // A final answer. Stored before the browser opens, so a failure there cannot bring the request back.
    if (choice === marketplace || choice === openVsx || choice === never) {
      // Fix: a failed write here threw past the page, so the click did nothing. It is logged and the
      // page still opens; at worst the request returns after a later run.
      try {
        await this.deps.update(RATE_KEYS.dismissed, true);
      } catch (err) {
        this.deps.log(`rating request: the answer could not be stored: ${String(err)}`);
      }
      if (choice !== never) {
        await this.openReview(choice === marketplace ? RATE_URLS.marketplaceReview : RATE_URLS.openVsxReview);
      }
      return;
    }

    // "Not now" or closed. Another window shares this storage and may have answered meanwhile: a
    // final answer there, or a later postponement, must not be overwritten with older numbers.
    if (this.dismissed() || counter(this.deps.get(RATE_KEYS.deferred)) > deferrals + 1) {
      return;
    }
    // The count goes back to the threshold just answered, so the next request is exactly 10 uses on.
    await this.deps.update(RATE_KEYS.useCount, threshold);
    await this.deps.update(RATE_KEYS.deferred, deferrals + 1);
  }

  /** Open a review page; when the browser does not open, offer the link to copy instead. */
  private async openReview(url: string): Promise<void> {
    const { t } = this.deps;
    try {
      if (await this.deps.open(url)) {
        return;
      }
      this.deps.log(`rating request: the browser did not open ${url}`);
    } catch (err) {
      // A throw is the same outcome for the user as a refusal, so both reach the message below.
      this.deps.log(`rating request: the browser did not open ${url}: ${String(err)}`);
    }
    const copyLink = t("Copy link");
    // The click must have a visible result even though the page did not open.
    if (await this.deps.show(t("The review page could not be opened."), copyLink) !== copyLink) {
      return;
    }
    try {
      await this.deps.copy(url);
    } catch (err) {
      // Fix: a clipboard failure was only logged, so "Copy link" seemed to do nothing. The message
      // carries the address so it can still be taken by hand.
      this.deps.log(`rating request: the link ${url} could not be copied: ${String(err)}`);
      await this.deps.show(t("The link could not be copied: {url}", { url }));
      return;
    }
    await this.deps.show(t("Review link copied."));
  }
}
