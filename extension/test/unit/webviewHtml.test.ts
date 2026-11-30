/* The webview page (WS13 task 2): strict content security policy, every file through webview URIs. */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { buildHtml, csp, makeNonce } from "../../src/webviewHtml";
import { DASHBOARD } from "./helpers";

const INDEX = fs.readFileSync(path.join(DASHBOARD, "index.html"), "utf8");
const OPTS = { asUri: (rel: string) => "vscode-resource://dash/" + rel, transportUri: "vscode-resource://ext/media/webviewTransport.js",
  cspSource: "vscode-resource:", nonce: "N0nce", live: true, lang: "de" };

describe("webview HTML", () => {
  const html = buildHtml(INDEX, OPTS);

  it("puts the policy in the head", () => {
    assert.ok(html.includes(`<meta http-equiv="Content-Security-Policy" content="${csp("vscode-resource:", "N0nce")}">`));
  });

  it("the policy blocks everything not listed: no inline, eval, network, frames or forms", () => {
    const policy = csp("vscode-resource:", "N0nce");
    assert.ok(policy.startsWith("default-src 'none'"));
    assert.ok(!policy.includes("unsafe-inline") && !policy.includes("unsafe-eval"));
    for (const rule of ["connect-src 'none'", "frame-src 'none'", "form-action 'none'", "object-src 'none'", "base-uri 'none'",
      "script-src 'nonce-N0nce'"]) {
      assert.ok(policy.includes(rule), rule);
    }
  });

  it("every script has the nonce and a webview URI; the transport comes first", () => {
    const scripts = [...html.matchAll(/<script([^>]*)>/g)].map((m) => m[1]);
    assert.equal(scripts.length, 7);
    for (const s of scripts) {
      assert.ok(s.includes('nonce="N0nce"') && /src="vscode-resource:\/\//.test(s), s);
    }
    assert.ok(scripts[0].includes("webviewTransport.js"));
    assert.ok(scripts[6].includes("js/app.js"));
  });

  it("stylesheets come through webview URIs; nothing relative is left", () => {
    assert.ok(html.includes('href="vscode-resource://dash/css/tokens.css"'));
    assert.ok(html.includes('href="vscode-resource://dash/css/components.css"'));
    assert.ok(!/(src|href)="(css|js)\//.test(html));
  });

  it("the mode and the language are on <html>", () => {
    assert.ok(html.includes('<html lang="de" data-saropa-bridge="live">'));
    assert.ok(buildHtml(INDEX, { ...OPTS, live: false, lang: "bad lang\"" }).includes('<html lang="en" data-saropa-bridge="static">'));
  });

  it("refuses a template with an inline script", () => {
    assert.throws(() => buildHtml(INDEX.replace("</body>", "<script>alert(1)</script></body>"), OPTS));
  });

  it("nonces are letters and digits only", () => {
    assert.match(makeNonce(() => Buffer.from("++//==abcdefghijkl")), /^[A-Za-z0-9]+$/);
  });
});
