/*
 * The text lookup service (contract C-D lookup, WOW 9): English, every language and its problems for
 * one text, for the hover in code and the Problems tab.
 *
 * Stub (W1-A): wired into the router; every request is answered "not available yet". W2-19 replaces
 * it with one long-lived `translate.py lookup --serve --project <folder>` child.
 */
import { LineService, ServiceNotBuilt } from "./render";

/** The lookup service stub. */
export class LookupService implements LineService {
  request(): Promise<unknown> {
    return Promise.reject(new ServiceNotBuilt("lookup"));
  }

  dispose(): void {
    // Nothing runs yet, so there is nothing to stop.
  }
}
