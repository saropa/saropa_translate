/*
 * Every check kind, in CHECK_KINDS order. The scheduler gets this list; a test checks that it covers
 * CHECK_KINDS exactly, so a new kind cannot be declared and forgotten.
 */
import { CheckDefinition } from "../types";
import { kind as afterRun } from "./afterRun";
import { kind as appFiles } from "./appFiles";
import { kind as bench } from "./bench";
import { kind as brands } from "./brands";
import { kind as engines } from "./engines";
import { kind as failed } from "./failed";
import { kind as flutter } from "./flutter";
import { kind as git } from "./git";
import { kind as handover } from "./handover";
import { kind as history } from "./history";
import { kind as holding } from "./holding";
import { kind as issues } from "./issues";
import { kind as keys } from "./keys";
import { kind as pc } from "./pc";
import { kind as prereq } from "./prereq";
import { kind as projconf } from "./projconf";
import { kind as project } from "./project";
import { kind as readiness } from "./readiness";
import { kind as repairs } from "./repairs";
import { kind as reports } from "./reports";
import { kind as review } from "./review";
import { kind as reviewAll } from "./reviewAll";
import { kind as settings } from "./settings";
import { kind as site } from "./site";
import { kind as status } from "./status";

export const KINDS: readonly CheckDefinition[] = [prereq, project, history, repairs, projconf, engines, keys, pc, settings,
  review, flutter, reports, bench, reviewAll, issues, git, afterRun, appFiles, holding, failed, site, readiness, brands, handover, status] as CheckDefinition[];
