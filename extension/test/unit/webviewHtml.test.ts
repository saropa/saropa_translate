/* The screen page (dashboard/screens.html): strict content security policy, every file through webview URIs. */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { buildScreenHtml, csp, makeNonce } from "../../src/webviewHtml";

describe("the policy and the nonce", () => {
  it("the policy blocks everything not listed: no inline, eval, network, frames or forms", () => {
    const policy = csp("vscode-resource:", "N0nce");
    assert.ok(policy.startsWith("default-src 'none'"));
    assert.ok(!policy.includes("unsafe-inline") && !policy.includes("unsafe-eval"));
    for (const rule of ["connect-src 'none'", "frame-src 'none'", "form-action 'none'", "object-src 'none'", "base-uri 'none'",
      "script-src 'nonce-N0nce'"]) {
      assert.ok(policy.includes(rule), rule);
    }
  });

  it("nonces are letters and digits only", () => {
    assert.match(makeNonce(() => Buffer.from("++//==abcdefghijkl")), /^[A-Za-z0-9]+$/);
  });
});

describe("screen HTML (W1-A: the three screens load dashboard/screens.html)", () => {
  it("puts the icon font's stylesheet at the marker, or none", () => {
    const template = "<html><head><!-- saropa:codicons --></head><body></body></html>";
    const o = { asUri: (rel: string) => rel, cspSource: "vscode-resource:", nonce: "N0nce", lang: "en", section: "audit" };
    assert.ok(buildScreenHtml(template, { ...o, codiconCss: "vscode-resource://font/codicon.css" })
      .includes('href="vscode-resource://font/codicon.css"'));
    assert.ok(!buildScreenHtml(template, o).includes("<link"));
    // The policy lets the font file itself load from the extension's roots.
    assert.ok(csp("vscode-resource:", "N0nce").includes("font-src vscode-resource:"));
  });

  // A stand-in template; the real screens.html is W1-B's and arrives with the Wave 1 merge.
  const TEMPLATE = [
    '<!DOCTYPE html><html lang="en"><head>',
    '<link rel="stylesheet" href="css/tokens.css"><link rel="stylesheet" href="css/tabs/overview.css">',
    '</head><body><div id="screen"></div>',
    '<script src="js/progress.js"></script><script src="js/screens/host.js"></script><script src="js/screens/tabs/overview.js"></script>',
    "</body></html>",
  ].join("\n");
  const SOPTS = { asUri: (rel: string) => "vscode-resource://dash/" + rel, cspSource: "vscode-resource:", nonce: "N0nce", lang: "de", section: "audit" };
  const html = buildScreenHtml(TEMPLATE, SOPTS);

  it("rewrites js/, js/screens/, js/screens/tabs/, css/ and css/tabs/ paths with the nonce", () => {
    for (const rel of ["js/progress.js", "js/screens/host.js", "js/screens/tabs/overview.js"]) {
      assert.ok(html.includes(`<script nonce="N0nce" src="vscode-resource://dash/${rel}"`), rel);
    }
    assert.ok(html.includes('href="vscode-resource://dash/css/tabs/overview.css"'));
    assert.ok(!/(src|href)="(css|js)\//.test(html));
    assert.ok(html.includes(`<meta http-equiv="Content-Security-Policy" content="${csp("vscode-resource:", "N0nce")}">`));
  });

  it("puts the language and the screen on <html>; a bad screen id falls back", () => {
    assert.ok(html.includes('<html lang="de" data-saropa-section="audit">'));
    assert.ok(buildScreenHtml(TEMPLATE, { ...SOPTS, section: "x\"y", lang: "bad lang" }).includes('<html lang="en" data-saropa-section="audit">'));
  });

  it("refuses an inline script and a script in another folder", () => {
    assert.throws(() => buildScreenHtml(TEMPLATE.replace("</body>", "<script>alert(1)</script></body>"), SOPTS));
    assert.throws(() => buildScreenHtml(TEMPLATE.replace("js/progress.js", "js/../../x.js"), SOPTS));
    assert.throws(() => buildScreenHtml(TEMPLATE.replace("js/progress.js", "lib/x.js"), SOPTS));
  });


});
