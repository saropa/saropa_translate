/*
 * Check kind "keys": whether a service key is stored, `translate.py keys list --json` (never the key).
 *
 * Stub (W1-A): the triggers are declared so the scheduler and the screens are wired; the run says it
 * is not built yet, so screens show "not checked yet". W2-8 builds the run.
 */
import { CheckDefinition, stubKind } from "../types";

// Only when Engines opens and after a key change (the controller asks then).
export const kind: CheckDefinition = stubKind("keys", {}, false);
