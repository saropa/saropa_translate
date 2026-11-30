/*
 * The dashboard page for the VS Code webview (WS13 task 2): dashboard/index.html with every file
 * loaded through webview URIs, a strict content security policy and the postMessage transport.
 *
 * Content security policy: nothing loads unless listed. Styles, scripts and the icon font (font-src)
 * come only from the extension's resource roots; each script also carries this load's nonce; inline scripts, inline
 * styles, eval, network connections, frames, forms and plugins are all blocked. The webview never
 * sees the daemon's session token: it only talks to the extension (open item 3).
 *
 * The three screens (Setup, Audit, Run) load dashboard/screens.html through buildScreenHtml with the
 * same policy; their scripts and styles live one or two folders down (js/screens/, css/tabs/).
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

/**
 * Stylesheets that become webview URIs: css/<name>.css and the screens' css/tabs/<name>.css.
 * Folder names are fixed and file names have no slash, so no `..` or other folder can be named.
 */
const CSS_HREF = /href="(css\/(?:tabs\/)?[A-Za-z0-9_.-]+\.css)"/g;
/** Scripts that become webview URIs: js/<name>.js, js/screens/<name>.js and js/screens/tabs/<name>.js. */
const SCRIPT_SRC = /<script src="(js\/(?:screens\/(?:tabs\/)?)?[A-Za-z0-9_.-]+\.js)"/g;

/** Where the icon font's stylesheet goes in dashboard/screens.html (right after tokens.css). */
const CODICON_MARK = "<!-- saropa:codicons -->";

/** The screen options for one load of dashboard/screens.html. */
export interface ScreenHtmlOptions {
  /** The webview URI of a file under dashboard/. */
  asUri: (relative: string) => string;
  cspSource: string;
  nonce: string;
  lang: string;
  /** The screen this panel shows ("setup", "audit" or "run"). */
  section: string;
  /** The webview URI of dashboard/flags/, ending in a slash (SaropaKit.flag reads it from <html>). */
  flagsBase?: string;
  /** The webview URI of codicon.css (the icon font); without it the screens draw stand-in shapes. */
  codiconCss?: string;
}

/**
 * Rewrite dashboard/screens.html for a screen panel: the same policy as the dashboard, every file
 * through a webview URI with the nonce. Unlike buildHtml there is no transport script: the screen
 * talks to the extension with acquireVsCodeApi directly (contract C-B, dashboard/js/screens/host.js).
 * Throws on an inline script, which the policy would block anyway, so the defect shows at once.
 */
export function buildScreenHtml(template: string, o: ScreenHtmlOptions): string {
  if (/<script(?![^>]*\bsrc=)[^>]*>/i.test(template)) {
    throw new Error("dashboard/screens.html has an inline script; the webview policy allows none");
  }
  const lang = /^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$/.test(o.lang) ? o.lang : "en";
  // Only a known screen id goes on the page; the screen script reads it before init arrives.
  const section = /^(setup|audit|run)$/.test(o.section) ? o.section : "audit";
  // The icon font lives in the extension, not in dashboard/, so its link is added here.
  let html = template
    .replace(CODICON_MARK, () => (o.codiconCss ? `<link rel="stylesheet" href="${attr(o.codiconCss)}">` : CODICON_MARK))
    .replace(CSS_HREF, (_m, rel: string) => `href="${attr(o.asUri(rel))}"`)
    .replace(SCRIPT_SRC, (_m, rel: string) => `<script nonce="${o.nonce}" src="${attr(o.asUri(rel))}"`)
    .replace(/<html[^>]*>/, `<html lang="${attr(lang)}" data-saropa-section="${section}"${o.flagsBase ? ` data-saropa-flags="${attr(o.flagsBase)}"` : ""}>`);
  html = html.replace(/<head>/, `<head>\n<meta http-equiv="Content-Security-Policy" content="${csp(o.cspSource, o.nonce)}">`);
  // A script left with a relative path would be blocked by the policy and fail silently.
  if (/<script(?![^>]*\bnonce=)[^>]*\bsrc=/i.test(html)) {
    throw new Error("dashboard/screens.html has a script outside js/, js/screens/ or js/screens/tabs/");
  }
  return html;
}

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
    .replace(CSS_HREF, (_m, rel: string) => `href="${attr(o.asUri(rel))}"`)
    .replace(SCRIPT_SRC, (_m, rel: string) => `<script nonce="${o.nonce}" src="${attr(o.asUri(rel))}"`)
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
