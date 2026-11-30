/*
 * Check kind "flutter": the Flutter text list status, `translate.py manifest --check --json`.
 *
 * Stub (W1-A): the triggers are declared so the scheduler and the screens are wired; the run says it
 * is not built yet, so screens show "not checked yet". W2-5 builds the run.
 */
import { CheckDefinition, stubKind } from "../types";

// Only Flutter files change its answer.
export const kind: CheckDefinition = stubKind("flutter", { files: ["pubspec.yaml", "l10n.yaml", "**/*.arb"] }, true);
