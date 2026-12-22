/*
 * The words for a request the background helper could not handle (as opposed to one it refused for a
 * reason of its own, such as "that job has ended"). The helper's raw words ("body is not JSON") named
 * neither the request nor a file, and said nothing to do; every notice that shows them goes through here.
 *
 * No vscode import: the translator and the log's path are passed in.
 */
import { Translate } from "../types";

/** The envelope codes (daemon/api.py) that mean the request itself broke: unreadable, a crash, a wrong token. */
const BROKEN = new Set(["invalid", "unavailable", "token", "http"]);

/** True when *code* means the helper could not handle the request. */
export function isBrokenRequest(code: string | undefined): boolean {
  return BROKEN.has(code || "");
}

/** What a failed call carries (HubError and the bridge's error fields both fit). */
export interface FailedRequest {
  code?: string;
  problems?: string[];
  request?: string;
}

/**
 * One notice: what failed and the helper's answer, what to do and where, and the log's full path (a link
 * where it is shown, pathLinks.ts). The request's own name stays out: it is a route the person never typed
 * (style guide 7.15). The helper's words are untrusted text; a notification shows them as plain text.
 */
export function brokenRequestText(error: FailedRequest, logPlace: string, t: Translate): string {
  const reason = error.problems?.length ? error.problems.join("; ") : error.code || "";
  const first = t("The background helper could not handle the request. Its answer: {reason}.", { reason });
  // Fix: "turn the switch off and on" left a helper the switch had not started running. With the switch off,
  // the card offers Stop Background Helper for any helper, and the next action starts a fresh one.
  const fix = t("In [This PC > Background Helper](tab:helper), turn off Translate when the PC is idle, press Stop Background Helper if it is shown, then try again.");
  return [first, fix, logPlace ? t("Helper log: {path}", { path: logPlace }) : ""].filter(Boolean).join(" ");
}
