/*
 * Check kind "history": the progress history file after each project check.
 *
 * Stub (W1-A): the triggers are declared so the scheduler and the screens are wired; the run says it
 * is not built yet, so screens show "not checked yet". W2-2 builds the run.
 */
import { CheckDefinition, stubKind } from "../types";

// It is worked out from the project check, so it follows it (plan 4A.2 step 3).
export const kind: CheckDefinition = stubKind("history", { after: ["project"] }, true);
