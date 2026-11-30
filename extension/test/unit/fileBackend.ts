/*
 * A read-only backend over a report bundle, for the dashboard page tests: it answers views through
 * dashboard/js/data.js, as the static HTML report does, and refuses every action.
 */
import { Action, Backend, HubError, LoadRequest } from "../../src/types";
import { SaropaData } from "./dashboardScripts";

export class FileBackend implements Backend {
  readonly live = false;
  private readonly bundle: Record<string, unknown>;

  constructor(bundle: Record<string, unknown>, private readonly data: SaropaData,
              private readonly strings: (locale: string) => Record<string, string>) {
    // A file can never reach the hub, whatever the bundle says (the same rule as embeddedTransport).
    this.bundle = Object.assign({}, bundle, { mode: "static" });
  }

  load(request: LoadRequest): Promise<unknown> {
    if (request.strings) {
      return Promise.resolve(this.strings(request.locale || ""));
    }
    return Promise.resolve(this.data.resolveView(this.bundle, String(request.view), request.params || {}));
  }

  act(action: Action): Promise<unknown> {
    return Promise.reject(new HubError("static", "static", [`${action.kind}: read only without the daemon`]));
  }
}
