/* Hover in code (WOW 9): which text is under the pointer, what the hover says, and the delay. */
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import * as path from "node:path";
import { describe, it } from "node:test";

import { HOVER_DELAY_MS, escapeMarkdown, hoverMarkdown, hoverReply, problemsLink, textIdAt } from "../../src/hover";
import { LookupContext, LookupReply } from "../../src/services/lookup";
import { FakeTimers, flush } from "./fakeChild";
import { FIXTURES, t } from "./helpers";

const fixture = (name: string): LookupReply => JSON.parse(fs.readFileSync(path.join(FIXTURES, "screens", name), "utf8"));

/** The ID found with the pointer on the first character of `at` in a one-line source. */
function idAt(line: string, at: string, language = "dart"): string | null {
  return textIdAt(() => line, 0, line.indexOf(at), language)?.id ?? null;
}

describe("hover: the text under the pointer", () => {
  it("takes a string literal", () => {
    assert.equal(idAt("final x = t('btn.save');", "btn", "typescript"), "btn.save");
    assert.equal(idAt('vscode.l10n.t("Save \\"all\\"")', "Save", "typescript"), 'Save "all"');
    assert.equal(idAt("lookup('plain');", "plain"), "plain");
  });

  it("takes a Dart getter on the localizations object", () => {
    for (const line of ["AppLocalizations.of(context).greeting", "AppLocalizations.of(context)!.greeting",
      "S.of(context).greeting", "S.current.greeting", "context.l10n.greeting", "l10n?.greeting", "_l10n.greeting(name)",
      "AppLocalizations.of(Navigator.of(context))!.greeting"]) {
      assert.equal(idAt(line, "greeting"), "greeting", line);
    }
    const lines = ["AppLocalizations.of(context)!", "    .greeting,"];
    assert.equal(textIdAt((n) => lines[n], 1, 7, "dart")?.id, "greeting");
  });

  it("ignores ordinary words, comments, imports, templates and other members", () => {
    assert.equal(idAt("final greeting = 1;", "greeting"), null);
    assert.equal(idAt("user.greeting", "greeting"), null);
    assert.equal(idAt("l10n.localeName", "localeName"), null);
    assert.equal(idAt("// l10n.greeting", "greeting"), null);
    assert.equal(idAt("/* 'greeting' */ x", "greeting"), null);
    assert.equal(idAt("import 'package:app/main.dart';", "package"), null);
    assert.equal(idAt("t(`btn.${name}`)", "btn", "typescript"), null);
    assert.equal(idAt("l10n.greeting", "greeting", "typescript"), null);
  });
});

describe("hover: what it says", () => {
  it("shows English, every language and where the English is", () => {
    const text = hoverMarkdown(fixture("lookup.ok.json"), t);
    assert.ok(text.startsWith("**Saropa Translate** · buttonSave"));
    for (const part of ["English: Save", "German \\(de\\)", "Speichern", "保存", "No problems found", "line 17"]) {
      assert.ok(text.includes(part), part);
    }
    assert.ok(!text.includes("command:"));
  });

  it("marks problems in words and links each to the Problems tab", () => {
    const reply = fixture("lookup.problems.json");
    const text = hoverMarkdown(reply, t);
    assert.ok(text.includes("Languages needing attention\\: 2"));
    assert.ok(text.includes("$(error) **German"));
    assert.ok(text.includes("Placeholder changed"));
    assert.ok(text.includes("Not translated"));
    assert.ok(text.includes(problemsLink(reply.key, "de", reply.values![0].problems[0].id)));
  });

  it("shows all 24 languages and cuts long text", () => {
    const text = hoverMarkdown(fixture("lookup.large.json"), t);
    assert.equal(text.split("\n").filter((l) => l.startsWith("- $(")).length, 24);
    assert.ok(text.includes("…"));
  });

  it("does not call an unread file clean", () => {
    const text = hoverMarkdown({ id: 1, ok: true, key: "k", english: "E", defined_in: null,
      values: [{ locale: "de", name: "German", value: null, problems: [], note: "unreadable" }] }, t);
    assert.ok(text.includes("Some files could not be read"));
    assert.ok(!text.includes("No problems found"));
  });

  it("translated text can form no link, icon or markup", () => {
    const text = escapeMarkdown("[x](command:evil) $(error) <b>\nnext &#40;");
    assert.equal(text, "\\[x\\]\\(command\\:evil\\) \\$\\(error\\) \\<b\\> next &amp;\\#40;");
    // A key with parentheses keeps the link in one piece.
    assert.ok(!/[()]/.test(problemsLink("a)b(", "de", "p-1")));
  });
});

describe("hover: asking", () => {
  const context: LookupContext = { folder: "f", repo: "r", python: ["python"], dataOverride: "" };

  /** Deps that record what was asked. */
  function deps(answer: () => Promise<LookupReply>) {
    const asked: string[] = [];
    const timers = new FakeTimers();
    return { asked, timers, deps: { context: () => context, timers, log: () => undefined,
      lookup: (_c: LookupContext, id: string) => { asked.push(id); return answer(); } } };
  }

  it("waits before asking and asks nothing once the pointer moved on", async () => {
    const d = deps(() => Promise.resolve(fixture("lookup.ok.json")));
    const cancel = { isCancellationRequested: false };
    const pending = hoverReply(d.deps, null, "buttonSave", cancel);
    d.timers.advance(HOVER_DELAY_MS - 1);
    await flush();
    assert.deepEqual(d.asked, []);
    cancel.isCancellationRequested = true;
    d.timers.advance(1);
    assert.equal(await pending, null);
    assert.deepEqual(d.asked, []);
  });

  it("gives the reply, and nothing for an unknown text or a failure", async () => {
    for (const [answer, shown] of [
      [() => Promise.resolve(fixture("lookup.ok.json")), true],
      [() => Promise.resolve(fixture("lookup.unknown.json")), false],
      [() => Promise.reject(new Error("gone")), false],
    ] as [() => Promise<LookupReply>, boolean][]) {
      const d = deps(answer);
      const pending = hoverReply(d.deps, null, "x", { isCancellationRequested: false });
      d.timers.advance(HOVER_DELAY_MS);
      assert.equal((await pending) !== null, shown);
    }
  });
});
