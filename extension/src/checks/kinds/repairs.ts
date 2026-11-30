/*
 * Check kind "repairs": the safe repair preview, `translate.py repair <project> --preview --json` (repair.v1).
 *
 * Stub (W1-A): the triggers are declared so the scheduler and the screens are wired; the run says it
 * is not built yet, so screens show "not checked yet". W2-3 with W2-12 builds the run.
 */
import { CheckDefinition, stubKind } from "../types";

// Repairs depend on the problems the project check found, so they follow it.
export const kind: CheckDefinition = stubKind("repairs", { after: ["project"] }, true);
