/*
 * Check kind "reports": the release readiness and the list of past reports and logs.
 *
 * Stub (W1-A): the triggers are declared so the scheduler and the screens are wired; the run says it
 * is not built yet, so screens show "not checked yet". W2-4 builds the run.
 */
import { CheckDefinition, stubKind } from "../types";

// Release readiness comes from the project check, so it follows it.
export const kind: CheckDefinition = stubKind("reports", { after: ["project"] }, true);
