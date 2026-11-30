/* Read-only fallback without the daemon (WS13 task 3): the report command, its bundle, the cache. */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { FallbackOptions, FileBackend, Runner, childEnv, errorBundle, loadFallback, pageStrings, pythonCommand, readBundle, reportCommand } from "../../src/fallback";
import { DASHBOARD, EXTENSION, FIXTURES, bundle, data } from "./helpers";

const REPORT = fs.readFileSync(path.join(FIXTURES, "report-static.json"), "utf8");

/** Options with a fake runner and an in-memory file table (no process, no disk outside fixtures). */
function options(run: Runner, files: Record<string, string>): FallbackOptions {
  return { repo: "R", dataOverride: "", outDir: "OUT", python: ["py", "-3"], pageLocale: "de", run,
    env: { PATH: "p", SAROPA_TRANSLATE_OWNER_GO: "run-it" },
    read: (f) => { if (f in files) { return files[f]; } throw new Error("ENOENT " + f); } };
}

describe("the report command", () => {
  it("is the read-only report in JSON, into the extension's folder", () => {
    const o = options(async () => ({ code: 0, stdout: "" }), {});
    assert.deepEqual(reportCommand(o), { file: "py", args: ["-3", path.join("R", "scripts", "translate.py"), "report",
      "--format", "json", "--out", "OUT", "--page-locale", "de"] });
    const args = reportCommand({ ...o, dataOverride: "D", setupFile: "S" }).args;
    assert.ok(args.includes("--settings-dir") && args[args.indexOf("--settings-dir") + 1] === "D");
    assert.ok(args.includes("--setup") && args[args.indexOf("--setup") + 1] === "S");
  });

  it("never passes the owner go-ahead on", () => {
    assert.deepEqual(childEnv({ PATH: "p", SAROPA_TRANSLATE_OWNER_GO: "run-it", EMPTY: undefined }), { PATH: "p" });
  });

  it("python: the setting, else py -3 on Windows, else python3", () => {
    assert.deepEqual(pythonCommand(" C:\\Py\\python.exe ", "win32"), ["C:\\Py\\python.exe"]);
    assert.deepEqual(pythonCommand("py -3", "linux"), ["py", "-3"]);
    assert.deepEqual(pythonCommand("", "win32"), ["py", "-3"]);
    assert.deepEqual(pythonCommand("", "linux"), ["python3"]);
  });
});

describe("loading the bundle", () => {
  it("fresh: the command wrote report.json", async () => {
    let env: Record<string, string> = {};
    const r = await loadFallback(options(async (_f, _a, e) => { env = e; return { code: 0, stdout: "" }; },
      { [path.join("OUT", "report.json")]: REPORT }));
    assert.equal(r.source, "fresh");
    assert.equal(r.problem, null);
    assert.equal((r.bundle as { schema: string }).schema, "report-data.v1");
    assert.ok(!("SAROPA_TRANSLATE_OWNER_GO" in env));
  });

  it("exit 1 (damaged audit, error-state report written) still counts as fresh", async () => {
    const r = await loadFallback(options(async () => ({ code: 1, stdout: "" }), { [path.join("OUT", "report.json")]: REPORT }));
    assert.equal(r.source, "fresh");
  });

  it("cached: the command failed, the last report is shown with the reason", async () => {
    const r = await loadFallback(options(async () => { throw new Error("spawn py ENOENT"); }, { [path.join("OUT", "report.json")]: REPORT }));
    assert.equal(r.source, "cached");
    assert.ok(r.problem!.includes("ENOENT"));
  });

  it("none: nothing to show, with the reason", async () => {
    const r = await loadFallback(options(async () => ({ code: 2, stdout: "" }), {}));
    assert.equal(r.source, "none");
    assert.equal(r.bundle, null);
    assert.ok(r.problem!.includes("exited 2"));
  });

  it("a file that is not a report-data.v1 bundle is not used", () => {
    assert.equal(readBundle("x", () => '{"schema": "other", "views": {}}'), null);
    assert.equal(readBundle("x", () => "not json"), null);
  });
});

describe("the read-only backend", () => {
  it("is static even for a live bundle, and answers views through data.js", async () => {
    const b = new FileBackend(bundle("live"), data, () => ({}));
    assert.equal(b.live, false);
    const meta = await b.load({ view: "meta", params: {} }) as { mode: string };
    assert.equal(meta.mode, "static");
    await assert.rejects(b.act({ kind: "jobs.pause", job_id: "j" }));
  });

  it("the error bundle is the core's error state with the reason", async () => {
    const template = JSON.parse(fs.readFileSync(path.join(EXTENSION, "media", "error-bundle.json"), "utf8"));
    const b = new FileBackend(errorBundle(template, "no audit yet"), data, () => ({}));
    const meta = await b.load({ view: "meta", params: {} }) as { audit: { state: string; error: string } };
    assert.deepEqual(meta.audit, { state: "error", error: "no audit yet" });
  });

  it("page strings fall back to English key by key, and a locale is never a path", () => {
    const files: Record<string, string> = { [path.join(DASHBOARD, "strings.en.json")]: '{"a": "A", "b": "B"}',
      [path.join(DASHBOARD, "strings.fr.json")]: '{"a": "Á"}' };
    const read = (f: string) => { if (f in files) { return files[f]; } throw new Error("ENOENT"); };
    assert.deepEqual(pageStrings(DASHBOARD, "fr", read), { a: "Á", b: "B" });
    assert.deepEqual(pageStrings(DASHBOARD, "../../x", read), { a: "A", b: "B" });
    assert.deepEqual(pageStrings(DASHBOARD, "ja", read), { a: "A", b: "B" });
  });

  it("page strings merge the per-area fragments, English under the locale's (contract C-E)", () => {
    const folder = path.join(DASHBOARD, "strings");
    const files: Record<string, string> = {
      [path.join(DASHBOARD, "strings.en.json")]: '{"a": "A"}',
      [path.join(folder, "kit.en.json")]: '{"kit.stop": "Stop", "kit.log": "Open Log"}',
      [path.join(folder, "kit.fr.json")]: '{"kit.stop": "Arreter"}',
      // Not <area>.<tag>.json: must not be merged.
      [path.join(folder, "kit.old.en.json")]: '{"kit.stale": "Old"}',
    };
    const read = (f: string) => { if (f in files) { return files[f]; } throw new Error("ENOENT"); };
    const list = () => ["kit.old.en.json", "kit.fr.json", "kit.en.json"];
    assert.deepEqual(pageStrings(DASHBOARD, "en", read, list), { a: "A", "kit.stop": "Stop", "kit.log": "Open Log" });
    assert.deepEqual(pageStrings(DASHBOARD, "fr", read, list), { a: "A", "kit.stop": "Arreter", "kit.log": "Open Log" });
    // No fragments folder: the main file alone, as before.
    assert.deepEqual(pageStrings(DASHBOARD, "fr", read, () => []), { a: "A" });
  });
});
