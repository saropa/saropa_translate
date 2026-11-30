/*
 * Check kind "projconf": the project settings, `translate.py projconf <folder> show --json` (project-config.v1).
 *
 * Stub (W1-A): the triggers are declared so the scheduler and the screens are wired; the run says it
 * is not built yet, so screens show "not checked yet". W2-2 (Audit > Overview) with W2-16 builds the run.
 */
import { CheckDefinition, stubKind } from "../types";

// Its own settings file and the files it detects languages from rerun it.
export const kind: CheckDefinition = stubKind("projconf", { files: [".saropa-translate/**", "l10n.yaml", "pubspec.yaml", "package.json"] }, true);
