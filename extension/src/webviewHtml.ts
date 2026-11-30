/*
 * The dashboard page for the VS Code webview (WS13 task 2): dashboard/index.html with every file
 * loaded through webview URIs, a strict content security policy and the postMessage transport.
 *
 * Content security policy: nothing loads unless listed. Styles and scripts come only from the
 * extension's resource roots; each script also carries this load's nonce; inline scripts, inline
 * styles, eval, network connections, frames, forms and plugins are all blocked. The webview never
 * sees the daemon's session token: it only talks to the extension (open item 3).
 */

export interface HtmlOptions {
  /** The webview URI of a file under dashboard/ (for example "css/tokens.css"). */
  asUri: (relative: string) => string;
  /** The webview URI of media/webviewTransport.js. */
  transportUri: string;
  /** webview.cspSource: the origin of the extension's resource roots. */
  cspSource: string;
  /** A fresh random nonce for this load. */
  nonce: string;
  /** True when the daemon answers (the pages then offer actions). */
  live: boolean;
  /** The VS Code display language, for <html lang> (the pages ask for that catalog). */
  lang: string;
  /** The current project's name for the default project filter; empty or absent for none. */
  project?: string;
}

/** The anchor the transport goes in front of: the first dashboard script (data.js reads it at boot). */
const FIRST_SCRIPT = '<script src="js/i18n.js"';

/** The content security policy for one load. */
export function csp(cspSource: string, nonce: string): string {
  return [
    "default-src 'none'",
    `style-src ${cspSource}`,
    `script-src 'nonce-${nonce}'`,
    `img-src ${cspSource} data:`,
    `font-src ${cspSource}`,
    "connect-src 'none'",
    "frame-src 'none'",
    "object-src 'none'",
    "form-action 'none'",
    "base-uri 'none'",
  ].join("; ");
}

/** Attribute-safe text (URIs and the language tag are ours, but escaping costs nothing). */
function attr(value: string): string {
  return value.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");
}

/** Rewrite index.html for the webview; throws when the template has a script this host cannot vouch for. */
export function buildHtml(index: string, o: HtmlOptions): string {
  // An inline script would need 'unsafe-inline'; the shell has none, and one appearing is a defect.
  if (/<script(?![^>]*\bsrc=)[^>]*>/i.test(index)) {
    throw new Error("dashboard/index.html has an inline script; the webview policy allows none");
  }
  if (!index.includes(FIRST_SCRIPT)) {
    throw new Error("dashboard/index.html has no js/i18n.js script to put the transport before");
  }
  const lang = /^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$/.test(o.lang) ? o.lang : "en";
  let html = index
    // Stylesheets and scripts from dashboard/ become webview URIs; scripts get the nonce.
    .replace(/href="(css\/[A-Za-z0-9_.-]+\.css)"/g, (_m, rel: string) => `href="${attr(o.asUri(rel))}"`)
    .replace(/<script src="(js\/[A-Za-z0-9_.-]+\.js)"/g,
      (_m, rel: string) => `<script nonce="${o.nonce}" src="${attr(o.asUri(rel))}"`)
    // The mode is an attribute the transport reads; the language picks the page catalog.
    .replace(/<html lang="[^"]*">/, `<html lang="${attr(lang)}" data-saropa-bridge="${o.live ? "live" : "static"}"${
      o.project ? ` data-saropa-project="${attr(o.project)}"` : ""}>`);
  html = html.replace(/<head>/, `<head>\n<meta http-equiv="Content-Security-Policy" content="${csp(o.cspSource, o.nonce)}">`);
  const anchor = `<script nonce="${o.nonce}" src="${attr(o.asUri("js/i18n.js"))}"`;
  return html.replace(anchor, `<script nonce="${o.nonce}" src="${attr(o.transportUri)}"></script>\n${anchor}`);
}

/** A nonce from a random source (crypto in the extension; the tests pass a fixed one). */
export function makeNonce(random: (bytes: number) => Buffer): string {
  return random(18).toString("base64").replace(/[^A-Za-z0-9]/g, "");
}
