/*
 * Setup > Engines (plan 7.2 and 8).
 *
 * Stub (W1-A): the tab is wired into its screen with the checks it shows, so opening it rechecks
 * them; it offers no controls yet. W2-8 builds the real controller in this file.
 */
import { TabController, stubTab } from "../tab";

// The prerequisite check comes first on every tab: without Python nothing else can run (plan 4A.2).
export const controller: TabController = stubTab("engines", "setup", ["prereq", "engines", "keys"]);
