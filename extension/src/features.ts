/*
 * Build flags. Owner ruling: translation features are ON. A click on Translate, Redo or Run Comparison
 * starts a real model run, and only that click hands the owner go-ahead to that one child process.
 * Agents never click or run one: tests use fakes.
 *
 * TRANSLATION_FEATURES is the one switch for everything that can start, steer or prepare a
 * translation: the daemon status poll and its toasts, the live (writing) dashboard, the job controls,
 * the open-in-browser link to the live dashboard, and the setup check and fixes. With it off the
 * dashboard is built from the newest audit file only and offers no action. The code stays in place.
 *
 * To build a reports-only copy: set it to false, rebuild, and package. package.json hides the same
 * commands from the command palette with the context key below, which activation sets from this flag.
 */
export const TRANSLATION_FEATURES: boolean = true;

/** The context key package.json's commandPalette `when` clauses read. */
export const TRANSLATION_CONTEXT = "saropaTranslate.translationFeatures";

/** Command names (without the "saropaTranslate." prefix) that exist only with translation features on. */
export const TRANSLATION_COMMANDS = ["openInBrowser", "runJobNow", "pauseJob", "resumeJob", "cancelJob",
  "setJobPriority", "moveJob", "snoozeToasts", "checkSetup", "fixSetupItem",
  // WS25: Approve or Reject agent proposals (an approved job proposal starts a translation).
  "reviewProposals"] as const;
