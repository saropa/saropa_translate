/*
 * The live plural and placeholder preview service (contract C-D render, WOW 5).
 *
 * Stub (W1-A): the router (screens/services.ts) is wired to it; every request is answered "not
 * available yet". W2-11 replaces it with one long-lived `translate.py render --serve` child.
 */

/** A long-lived service a screen calls while the user types. */
export interface LineService {
  /** Answer one request; rejects with a plain line when it cannot. */
  request(request: unknown): Promise<unknown>;
  dispose(): void;
}

/** Thrown by a service that is not built yet; the router answers with this line. */
export class ServiceNotBuilt extends Error {
  constructor(name: string) {
    super(`${name} is not available yet`);
    this.name = "ServiceNotBuilt";
  }
}

/** The render service stub. */
export class RenderService implements LineService {
  request(): Promise<unknown> {
    return Promise.reject(new ServiceNotBuilt("render"));
  }

  dispose(): void {
    // Nothing runs yet, so there is nothing to stop.
  }
}
