/*
 * Check kind "settings": the tool settings, `translate.py settings show --json`.
 *
 * Stub (W1-A): the triggers are declared so the scheduler and the screens are wired; the run says it
 * is not built yet, so screens show "not checked yet". W2-9 builds the run.
 */
import { CheckDefinition, stubKind } from "../types";

// Only when Settings opens; a saved change asks for it again.
export const kind: CheckDefinition = stubKind("settings", {}, false);
