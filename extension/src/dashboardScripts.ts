/*
 * The WS08 data layer (dashboard/js/data.js) loaded into the extension host (WS13 task 3).
 *
 * Why: the read-only fallback must answer view requests exactly as the static report and the daemon
 * do. data.js already has resolveView (with its Python twin in daemon/server.py), so the extension
 * runs that same file in a sandbox instead of keeping a third copy.
 */
import * as fs from "fs";
import * as path from "path";
import * as vm from "vm";

/** The part of window.SaropaData the extension uses. */
export interface SaropaData {
  VIEWS: string[];
  resolveView(bundle: unknown, name: string, params: Record<string, string>): unknown;
}

/** Run dashboard/js/data.js in an empty context and return its SaropaData. */
export function loadDataLayer(dashboard: string, read: (f: string) => string = (f) => fs.readFileSync(f, "utf8")): SaropaData {
  const source = read(path.join(dashboard, "js", "data.js"));
  // No fetch, no document, no require: data.js only defines functions at load.
  const sandbox: Record<string, unknown> = {};
  vm.createContext(sandbox);
  vm.runInContext(source, sandbox, { filename: "dashboard/js/data.js", timeout: 1000 });
  const data = sandbox.SaropaData as SaropaData | undefined;
  if (!data || typeof data.resolveView !== "function") {
    throw new Error("dashboard/js/data.js did not define SaropaData.resolveView");
  }
  return data;
}
