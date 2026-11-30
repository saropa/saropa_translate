/*
 * Check kind "review": what needs a person's eye, `redo attention --format json` plus `levels list --format json`.
 *
 * Stub (W1-A): the triggers are declared so the scheduler and the screens are wired; the run says it
 * is not built yet, so screens show "not checked yet". W2-6 builds the run.
 */
import { CheckDefinition, stubKind } from "../types";

// English-changed and old-engine detection follow every project check (plan 4A.1).
export const kind: CheckDefinition = stubKind("review", { after: ["project"] }, true);
