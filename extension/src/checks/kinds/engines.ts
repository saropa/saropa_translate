/*
 * Check kind "engines": the engine and model status (engines-status.v1).
 *
 * Stub (W1-A): the triggers are declared so the scheduler and the screens are wired; the run says it
 * is not built yet, so screens show "not checked yet". W2-8 with the engine agent builds the run.
 */
import { CheckDefinition, stubKind } from "../types";

// Every 10 minutes while a screen that shows it is visible (plan 4A.1); never online by itself.
export const kind: CheckDefinition = stubKind("engines", { everyMs: 10 * 60 * 1000 }, false);
