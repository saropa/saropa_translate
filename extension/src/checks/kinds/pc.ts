/*
 * Check kind "pc": the PC and setup check, `translate.py pc_profile --json`.
 *
 * Stub (W1-A): the triggers are declared so the scheduler and the screens are wired; the run says it
 * is not built yet, so screens show "not checked yet". W2-9 builds the run.
 */
import { CheckDefinition, stubKind } from "../types";

// Once per session, and on opening Settings when the last check is over a day old (plan 4A.1).
export const kind: CheckDefinition = stubKind("pc", { startup: true, maxAgeMs: 24 * 60 * 60 * 1000 }, false);
