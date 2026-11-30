/*
 * The service router: a screen's {type:"service", id, name, request} goes to the named long-lived
 * service and comes back as {type:"serviceReply", id, ok, result?, error?}. Only the two services of
 * contract C-B exist; the protocol parser already refused any other name.
 *
 * No vscode import.
 */
import { LineService } from "../services/render";
import { ServiceName, ToScreen } from "./protocol";

/** The longest error line sent to a screen. */
const MAX_ERROR = 300;

export class ServiceRouter {
  constructor(private readonly services: Readonly<Record<ServiceName, LineService>>) {}

  /** Answer one call. Never rejects: a failure is an ok:false reply with one line. */
  async call(id: string | number, name: ServiceName, request: unknown): Promise<Extract<ToScreen, { type: "serviceReply" }>> {
    try {
      const result = await this.services[name].request(request);
      return { type: "serviceReply", id, ok: true, result };
    } catch (err) {
      // Only the first line: a stack trace must never reach a screen (style guide 3.2).
      const line = String((err as Error)?.message || err).split("\n")[0].slice(0, MAX_ERROR);
      return { type: "serviceReply", id, ok: false, error: line };
    }
  }

  /** Stop every service child (deactivation, or another folder is the project). */
  dispose(): void {
    for (const service of Object.values(this.services)) {
      try {
        service.dispose();
      } catch {
        // One service failing to stop must not keep the others running.
      }
    }
  }
}
