/*
 * Check kind "bench": the last benchmark results, `translate.py bench_report --json`.
 *
 * Stub (W1-A): the triggers are declared so the scheduler and the screens are wired; the run says it
 * is not built yet, so screens show "not checked yet". W2-10 builds the run.
 */
import { CheckDefinition, stubKind } from "../types";

// Only when Benchmark opens; results change only when a comparison is run.
export const kind: CheckDefinition = stubKind("bench", {}, false);
