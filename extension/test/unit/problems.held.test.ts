/*
 * Audit > Problems: texts the translation run holds back (run-dry.v1 `held`, owner-approved feature). The run
 * plan's held list becomes rows of their own group, each with file, line, why, Edit and Translate Again; Translate
 * Again only asks, and only its confirm click runs exactly that one text with the owner go-ahead.
 */
import * as assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { describe, it } from "node:test";

import { HeldText, heldTexts } from "../../src/checks/kinds/flutter";
import { controller } from "../../src/screens/tabs/problems";
import { FIX_UNDO_REASON, HELD, HOLD_REPEAT, HOLD_SINGULAR_KEPT, acceptHeldArgs, buildGroups, buildHeldRows, exactKeyPattern, heldId, retryArgs }
  from "../../src/screens/tabs/problemsModel";
import { fixture, passed, rig } from "./problemsFixtures";
import { ProjectCheck } from "../../src/checks/types";

/** One held text as the run plan lists it. */
const HELD_ROW: HeldText = { resource: "lib/l10n/app_ru.arb", key: "filesCount", locale: "ru", model: "qwen3.5:9b",
  english: "{n} {n, plural, =1{file} other{files}}", file: "lib/l10n/app_ru.arb", line: 12, why: "plural_number_outside", draft: null, current: null,
  acceptable: false, acceptableReason: null, kept: false, answerHash: null, currentHash: null };
/** The tool's hash of a text (hub value_hash), as run-dry.v1 held rows carry it; the screen never computes one itself. */
const toolHash = (text: string) => "sha256:" + createHash("sha256").update(Buffer.from(text, "utf8")).digest("hex");
/** The tool's verdict that Accept as Is would write, with both hashes of the texts it listed. */
const ACCEPTABLE = (answer: string, current: string) => ({ acceptable: true, acceptableReason: null, kept: true,
  answerHash: toolHash(answer), currentHash: toolHash(current) });
/** The text the language file holds now (run-dry.v1 `current`), shown on a held row's card as the kept text. */
const KEPT = "{n} {n, plural, =1{1 файл} other{файлов}}";
/** The same text with the held answer kept: the tool's draft for Write by Hand (its fixed number taken out). */
const DRAFT = "{n} {n, plural, =1{(файл)} few{(файла)} many{(файлов)} other{(файла)}}";

/** The "flutter" check result with the held list (the rest of the facts as a project with nothing to translate). */
function plan(held: HeldText[] = [HELD_ROW], at?: string) {
  const data = { project: "my_app", languages: [], planError: null, regional: null, regionalError: null,
    flutter: true, manifest: null, manifestError: null, ...(held.length ? { held } : {}) };
  // A given time stands for a newer read of the held list (the refusal's own read keeps the fixture's time).
  return at ? passed("flutter", data, at) : passed("flutter", data);
}

describe("held texts: the run plan's list", () => {
  it("reads each row, with an older tool's row still listed and nothing else passed on", () => {
    const rows = heldTexts({ held: [HELD_ROW, { resource: "a.json", key: "k", locale: "de", model: "m" }, "junk", { key: 1 }] });
    assert.equal(rows.length, 2);
    assert.deepEqual(rows[0], HELD_ROW);
    // No file, line or why from an older tool: the language file stands in, the line is unknown, the code is the one case.
    assert.deepEqual(rows[1], { resource: "a.json", key: "k", locale: "de", model: "m", english: "", file: "a.json", line: null,
      why: "plural_number_outside", draft: null, current: null, acceptable: false, acceptableReason: null, kept: false,
      answerHash: null, currentHash: null });
    assert.deepEqual(heldTexts({}), []);
  });

  it("reads the draft of Write by Hand; anything but a non-empty text means none", () => {
    assert.equal(heldTexts({ held: [{ ...HELD_ROW, draft: DRAFT }] })[0].draft, DRAFT);
    for (const draft of [null, "", 3, undefined]) {
      assert.equal(heldTexts({ held: [{ ...HELD_ROW, draft }] })[0].draft, null);
    }
  });

  it("reads the text the file holds now; any text is kept, anything else is unknown", () => {
    // Review fix: the card shows this text beside the held answer, so Accept as Is never replaces a text unseen.
    assert.equal(heldTexts({ held: [{ ...HELD_ROW, current: KEPT }] })[0].current, KEPT);
    assert.equal(heldTexts({ held: [{ ...HELD_ROW, current: "" }] })[0].current, "");
    for (const current of [null, 3, undefined]) {
      assert.equal(heldTexts({ held: [{ ...HELD_ROW, current }] })[0].current, null);
    }
  });

  it("reads the tool's Accept as Is verdict and hashes; only an explicit true is acceptable", () => {
    const raw = { ...HELD_ROW, acceptable: true, acceptable_reason: null, kept: true, answer_hash: "sha256:" + "1".repeat(64),
      current_hash: "sha256:" + "2".repeat(64) };
    const [row] = heldTexts({ held: [raw] });
    assert.deepEqual([row.acceptable, row.acceptableReason, row.kept, row.answerHash, row.currentHash],
      [true, null, true, raw.answer_hash, raw.current_hash]);
    for (const acceptable of ["true", 1, null, undefined]) {
      assert.equal(heldTexts({ held: [{ ...raw, acceptable }] })[0].acceptable, false);
    }
    assert.equal(heldTexts({ held: [{ ...raw, acceptable: false, acceptable_reason: "text_changed" }] })[0].acceptableReason, "text_changed");
  });

  it("a line that is not a positive whole number is unknown, never a place to open", () => {
    for (const line of [0, -3, 1.5, "12"]) {
      assert.equal(heldTexts({ held: [{ ...HELD_ROW, line }] })[0].line, null);
    }
  });
});

describe("held texts: rows and command lines", () => {
  const ref = (file: string, line?: number) => `${file}#${line ?? ""}`;

  it("each row names file and line, the model by name, why, and offers Edit and Translate Again", () => {
    const [row] = buildHeldRows([HELD_ROW], ref, true);
    assert.equal(row.id, heldId(HELD_ROW.resource, HELD_ROW.key, HELD_ROW.locale));
    assert.equal(row.kind, HELD);
    assert.equal(row.severity, "warning");
    assert.deepEqual(row.file, { label: "lib/l10n/app_ru.arb:12", ref: "lib/l10n/app_ru.arb#12" });
    assert.equal(row.detail, "plural_number_outside");
    // Style guide 3.3: the model's name and size, never its tag.
    assert.equal(row.model, "Qwen 3.5 9B");
    assert.deepEqual(row.actions, ["edit", "retry"]);
  });

  it("without model runs a row offers Edit alone (Translate Again runs a model)", () => {
    assert.deepEqual(buildHeldRows([HELD_ROW], ref, false)[0].actions, ["edit"]);
  });

  it("a kept answer adds Write by Hand after Edit, with the draft on the row; none without one", () => {
    const [row] = buildHeldRows([{ ...HELD_ROW, draft: DRAFT }], ref, true);
    assert.deepEqual(row.actions, ["edit", "handEdit", "retry"]);
    assert.equal(row.draft, DRAFT);
    assert.deepEqual(buildHeldRows([{ ...HELD_ROW, draft: DRAFT }], ref, false)[0].actions, ["edit", "handEdit"]);
    // No answer kept: the plain Edit alone, and no draft field on the row.
    assert.equal("draft" in buildHeldRows([HELD_ROW], ref, true)[0], false);
  });

  it("a text held for wording its one form like other keeps its code and offers the answer to save as typed", () => {
    // Review fix (hub parking.HOLD_SINGULAR_KEPT): the code reaches the row, so the screen says this hold's own
    // sentence, and the refused answer is the draft a person saves when its words are right.
    const answer = "{n, plural, one{{n} dossiers} other{{n} dossiers}}";
    const [row] = buildHeldRows([{ ...HELD_ROW, why: "plural_singular_kept", draft: answer, current: KEPT, ...ACCEPTABLE(answer, KEPT) }], ref, true);
    assert.equal(row.detail, "plural_singular_kept");
    // The kept text is the row's value: the card shows it, and Edit starts from it as on every other row.
    assert.equal(row.value, KEPT);
    // Accept as Is follows Write by Hand: one click keeps the answer where its words are right (Bengali).
    assert.deepEqual(row.actions, ["edit", "handEdit", "acceptHeld", "retry"]);
    assert.equal(row.draft, answer);
    assert.deepEqual(buildHeldRows([{ ...HELD_ROW, why: "plural_singular_kept", draft: answer, current: KEPT, ...ACCEPTABLE(answer, KEPT) }], ref, false)[0].actions,
      ["edit", "handEdit", "acceptHeld"]);
  });

  it("Accept as Is is offered only for the one-form hold with a kept answer", () => {
    // The number-outside draft is a repaired answer, never written unread; no answer kept means nothing to accept.
    assert.equal(buildHeldRows([{ ...HELD_ROW, draft: DRAFT }], ref, true)[0].actions.includes("acceptHeld"), false);
    assert.equal(buildHeldRows([{ ...HELD_ROW, why: HOLD_SINGULAR_KEPT, draft: null, current: KEPT }], ref, true)[0].actions.includes("acceptHeld"), false);
    // Review fix: without the text the file holds (an older tool, or none) the card cannot show what would be
    // replaced, so Accept as Is is not offered; Write by Hand still is.
    const unknown = buildHeldRows([{ ...HELD_ROW, why: HOLD_SINGULAR_KEPT, draft: DRAFT, current: null }], ref, true)[0];
    assert.deepEqual(unknown.actions, ["edit", "handEdit", "retry"]);
    assert.equal(unknown.value, null);
  });

  it("Accept as Is is offered only when the tool says it would write; otherwise the row carries the reason", () => {
    // Second harden pass, item 2: the screen offered Accept as Is where set would always refuse (the text changed
    // after the park, or an old park had no record). The tool's own check now decides.
    for (const reason of ["text_changed", "text_unknown", "english_changed"]) {
      const [row] = buildHeldRows([{ ...HELD_ROW, why: HOLD_SINGULAR_KEPT, draft: DRAFT, current: KEPT, ...ACCEPTABLE(DRAFT, KEPT),
        acceptable: false, acceptableReason: reason, kept: reason === "english_changed" }], ref, true);
      assert.deepEqual(row.actions, ["edit", "handEdit", "retry"], reason);
      assert.equal(row.heldBlocked, reason);
      // No button, so no hashes on the row; "Kept text" only where the tool still vouches for the text.
      assert.equal("answerHash" in row, false);
      assert.equal(row.kept === true, reason === "english_changed");
    }
    // An older tool (no verdict, no hashes): no button and no reason sentence, Write by Hand remains.
    const old = buildHeldRows([{ ...HELD_ROW, why: HOLD_SINGULAR_KEPT, draft: DRAFT, current: KEPT }], ref, true)[0];
    assert.deepEqual(old.actions, ["edit", "handEdit", "retry"]);
    assert.equal("heldBlocked" in old, false);
    // A verdict without the hashes is not enough: the click could not name what it saw.
    const noHash = buildHeldRows([{ ...HELD_ROW, why: HOLD_SINGULAR_KEPT, draft: DRAFT, current: KEPT, ...ACCEPTABLE(DRAFT, KEPT),
      answerHash: null }], ref, true)[0];
    assert.equal(noHash.actions.includes("acceptHeld"), false);
    // The number-outside hold never carries a reason: it has no Accept as Is to explain.
    assert.equal("heldBlocked" in buildHeldRows([{ ...HELD_ROW, draft: DRAFT, acceptableReason: "text_changed" }], ref, true)[0], false);
  });

  it("Accept as Is names exactly one text and the tool's own hashes, byte for byte, never the text itself", () => {
    // Weak spot (a): the screen hashed the answer itself, so a difference in bytes between the two ends (Unicode
    // normalization, line ends) would refuse a right answer or name a wrong one. The hashes now come from the tool and
    // go back unchanged. NFC and NFD spellings of the same word and a CRLF line end each keep their own bytes.
    const nfc = "{n, plural, one{{n} café} other{{n} cafés}}".normalize("NFC");
    const nfd = nfc.normalize("NFD");
    const crlf = "{n, plural, one{{n}টি ফাইল\r\n} other{{n}টি ফাইল}}";
    assert.notEqual(nfc, nfd);
    for (const answer of [nfc, nfd, crlf]) {
      const raw = { ...HELD_ROW, why: HOLD_SINGULAR_KEPT, draft: answer, current: KEPT, acceptable: true, acceptable_reason: null, kept: true,
        answer_hash: toolHash(answer), current_hash: toolHash(KEPT) };
      const [held] = heldTexts({ held: [raw] });
      // The answer itself is not normalized on its way to the card.
      assert.equal(held.draft, answer);
      const [row] = buildHeldRows([held], ref, true);
      assert.deepEqual(acceptHeldArgs("my_app", { ...row, key: "-odd", locale: "bn", resource: "lib/l10n/app_bn.arb" }),
        ["set", "--resource", "lib/l10n/app_bn.arb", "--accept-held", "--answer-hash", raw.answer_hash, "--current-hash", raw.current_hash,
          "--json", "--", "my_app", "-odd", "bn"]);
    }
    // The three spellings hash differently: the hash is of the exact bytes, so none stands for another.
    assert.equal(new Set([toolHash(nfc), toolHash(nfd), toolHash(crlf), toolHash(crlf.replace("\r\n", "\n"))]).size, 4);
  });

  it("a text with no line names its file alone", () => {
    assert.deepEqual(buildHeldRows([{ ...HELD_ROW, line: null }], ref, true)[0].file, { label: "lib/l10n/app_ru.arb", ref: "lib/l10n/app_ru.arb#" });
  });

  it("Translate Again names exactly one text: pattern characters of the ID are matched as themselves", () => {
    assert.equal(exactKeyPattern("a*b?[c]"), "a[*]b[?][[]c]");
    // The language file is named too, so the same ID in another file of the project is not sent with it.
    assert.deepEqual(retryArgs("my_app", { key: "-odd*", locale: "ru", resource: "lib/a_ru.arb" }),
      ["run", "my_app", "--locale", "ru", "--resource=lib/a_ru.arb", "--key=-odd[*]"]);
  });

  it("held texts get their own warning group after the check's groups", () => {
    const check = fixture<ProjectCheck>("project-check.ok.json");
    const groups = buildGroups(check, 2);
    assert.deepEqual(groups.find((g) => g.kind === HELD), { id: "warning:plural_held", severity: "warning", kind: HELD, count: 2 });
    assert.equal(buildGroups(check).some((g) => g.kind === HELD), false);
  });
});

describe("held texts: the tab", () => {
  it("lists the run plan's held texts as rows and counts their group", () => {
    const r = rig({ checks: { flutter: plan() } });
    const state = r.state();
    const row = state.rows.find((x) => x.kind === HELD);
    assert.ok(row, "a held row");
    assert.equal(state.groups.find((g) => g.kind === HELD)?.count, 1);
    // A warning with its fix: the row's own buttons, so the tab asks attention.
    assert.equal(state.status, "attention");
  });

  it("no plan read yet, or nothing held: no held group", () => {
    for (const checks of [{}, { flutter: plan([]) }]) {
      const state = rig({ checks }).state();
      assert.equal(state.groups.some((g) => g.kind === HELD), false);
    }
  });

  it("Translate Again only asks; its confirm click runs exactly that text with the go-ahead", async () => {
    const r = rig({ checks: { flutter: plan() } });
    const id = r.state().rows.find((x) => x.kind === HELD)!.id;
    await controller.handle("retry", { id }, r.ctx);
    // Before the question only the read-only dry run of the same command (no model, no go-ahead, no write).
    assert.equal(r.runs.length, 1);
    assert.deepEqual(r.runs[0].args.slice(-2), ["--dry-run", "--json"]);
    assert.equal(r.runs[0].ownerGo, undefined);
    assert.equal(r.runs[0].writesProject, undefined);
    assert.equal(r.confirms.length, 1);
    assert.equal(r.confirms[0].action, "Translate Again");
    await r.click();
    assert.equal(r.runs.length, 2);
    const run = r.runs[1];
    assert.deepEqual(run.args, ["run", "my_app", "--locale", "ru", "--resource=lib/l10n/app_ru.arb", "--key=filesCount"]);
    assert.equal(run.ownerGo, true);
    assert.equal(run.writesProject, true);
    assert.equal(run.clicked, true);
  });

  it("Translate Again on a row without it (model runs off) says so and runs nothing", async () => {
    const r = rig({ checks: { flutter: plan() }, translation: false });
    const id = r.state().rows.find((x) => x.kind === HELD)!.id;
    await controller.handle("retry", { id }, r.ctx);
    assert.equal(r.confirms.length, 0);
    assert.equal(r.runs.length, 0);
    assert.equal(r.state().notice?.tone, "neutral");
  });

  it("a confirm that is not a click starts no model run", async () => {
    const r = rig({ checks: { flutter: plan() } });
    const row = r.state().rows.find((x) => x.kind === HELD)!;
    await controller.handle("retry", { id: row.id }, r.ctx);
    // confirmData is null without a click, so the confirm only redraws: no model run (the dry run before is read only).
    await controller.confirm!("c1", r.ctx);
    assert.equal(r.runs.filter((x) => x.ownerGo).length, 0);
  });

  it("a failed Translate Again says why in the row's notice", async () => {
    // The dry run before the question succeeds; the model run fails.
    const r = rig({ checks: { flutter: plan() }, outcome: (req) => (req.args.includes("--dry-run") ? {}
      : { ok: false, code: 1, summary: "The run stopped.", message: "Ollama is not running." }) });
    const id = r.state().rows.find((x) => x.kind === HELD)!.id;
    await controller.handle("retry", { id }, r.ctx);
    await r.click();
    const notice = r.state().notice;
    assert.equal(notice?.tone, "bad");
    assert.equal(notice?.text, "Ollama is not running.");
  });

  it("a Translate Again that wrote nothing says so with its fix, never \"Sent once more\"", async () => {
    // Review fix: the text held back again (all_held) names Edit, the fix left in the row.
    const held = rig({ checks: { flutter: plan() }, outcome: () => ({ ok: true, code: 0, summary: "Done.",
      cause: { code: "all_held", line: "Every new text was held back by checks.", fix: "Review them under Run > Review." } }) });
    await controller.handle("retry", { id: held.state().rows.find((x) => x.kind === HELD)!.id }, held.ctx);
    await held.click();
    assert.equal(held.state().notice?.tone, "warn");
    assert.match(held.state().notice!.text, /Write it by hand in For Translators\.$/);
    // Any other reason: the cause's own line and fix.
    const refused = rig({ checks: { flutter: plan() }, outcome: () => ({ ok: true, code: 0, summary: "Done.",
      cause: { code: "writes_refused", line: "Every new text was refused before writing.", fix: "Clear the reason given." } }) });
    await controller.handle("retry", { id: refused.state().rows.find((x) => x.kind === HELD)!.id }, refused.ctx);
    await refused.click();
    assert.deepEqual([refused.state().notice?.tone, refused.state().notice?.text],
      ["warn", "Every new text was refused before writing. Clear the reason given."]);
  });

  it("a clean Translate Again says it was sent", async () => {
    const r = rig({ checks: { flutter: plan() } });
    await controller.handle("retry", { id: r.state().rows.find((x) => x.kind === HELD)!.id }, r.ctx);
    await r.click();
    assert.equal(r.state().notice?.tone, "ok");
  });

  it("a held text is one row: the check's row of the same text steps aside and its group count drops", () => {
    const check = fixture<ProjectCheck>("project-check.ok.json");
    const first = check.problems[0];
    assert.ok(first, "the fixture lists a problem");
    const same: HeldText = { ...HELD_ROW, resource: first.resource, key: first.key, locale: first.locale };
    const before = rig({ checks: { project: passed("project", check) } }).state();
    const after = rig({ checks: { project: passed("project", check), flutter: plan([same]) } }).state();
    const checkRow = before.rows.find((x) => x.resource === first.resource && x.key === first.key && x.locale === first.locale)!;
    assert.equal(after.rows.filter((x) => x.resource === first.resource && x.key === first.key && x.locale === first.locale).length, 1);
    assert.equal(after.rows.find((x) => x.id === checkRow.id), undefined);
    const count = (s: typeof before, id: string) => s.groups.find((g) => g.id === id)?.count ?? 0;
    assert.equal(count(after, checkRow.group), count(before, checkRow.group) - 1);
  });

  // Plan 6b: the write keeps a backup and offers Undo, so it runs on the Save click with no question.
  it("Edit on a held row writes the typed text with set on its click", async () => {
    const r = rig({ checks: { flutter: plan() } });
    const id = r.state().rows.find((x) => x.kind === HELD)!.id;
    await controller.handle("edit", { id, value: "{n} {n, plural, =1{файл} few{файла} many{файлов} other{файла}}" }, r.ctx);
    assert.equal(r.confirms.length, 0);
    assert.deepEqual(r.runs[0].args.slice(0, 5), ["set", "--resource", "lib/l10n/app_ru.arb", "--json", "--"]);
    assert.deepEqual(r.runs[0].args.slice(6, 8), ["filesCount", "ru"]);
  });

  it("Write by Hand saves only through Edit's click: the draft reaches the screen, nothing runs by itself", async () => {
    const r = rig({ checks: { flutter: plan([{ ...HELD_ROW, draft: DRAFT }]) } });
    const row = r.state().rows.find((x) => x.kind === HELD)!;
    assert.equal(row.draft, DRAFT);
    assert.equal(r.runs.length, 0, "opening the field runs nothing");
    // The screen sends the field's text through the same edit op; the save click writes it (backup and Undo).
    await controller.handle("edit", { id: row.id, value: DRAFT }, r.ctx);
    assert.equal(r.confirms.length, 0);
    assert.deepEqual(r.runs[0].args.slice(0, 5), ["set", "--resource", "lib/l10n/app_ru.arb", "--json", "--"]);
  });

  /** The run plan with the row held for using the same words for one item as for many, its answer kept. */
  const SINGULAR_ANSWER = "{n, plural, one{{n}টি ফাইল} other{{n}টি ফাইল}}";
  const singular = () => plan([{ ...HELD_ROW, why: HOLD_SINGULAR_KEPT, draft: SINGULAR_ANSWER, current: KEPT, ...ACCEPTABLE(SINGULAR_ANSWER, KEPT) }]);

  it("Accept as Is writes the held answer on its click, shows it in the row, and offers Undo", async () => {
    const r = rig({ checks: { flutter: singular() }, outcome: (req) => (req.args[0] === "set"
      ? { json: { schema: "set.v1", backup_run: "set-r9", summary: "Saved the held answer." } }
      : req.args[0] === "restore" ? { json: { schema: "restore.v1", restored: 1, skipped: 0, summary: "Restored 1 values." } } : {}) });
    const row = r.state().rows.find((x) => x.kind === HELD)!;
    assert.ok(row.actions.includes("acceptHeld"));
    // Its run bar, refusal and Undo line open in the row's own card.
    assert.equal(controller.anchor!("acceptHeld", { id: row.id }, r.ctx), "row:" + row.id);
    await controller.handle("acceptHeld", { id: row.id }, r.ctx);
    // Style guide 7.3: no question; the one write, exactly this text, declared as writing its language.
    assert.equal(r.confirms.length, 0);
    const write = r.runs[0];
    // The answer the card showed is named by its hash, so the tool writes no other one.
    assert.deepEqual(write.args, ["set", "--resource", "lib/l10n/app_ru.arb", "--accept-held", "--answer-hash", toolHash(SINGULAR_ANSWER),
      "--current-hash", toolHash(KEPT), "--json", "--", "my_app", "filesCount", "ru"]);
    assert.equal(write.writesProject, true);
    assert.deepEqual(write.writesLocales, ["ru"]);
    assert.equal(write.ownerGo, undefined, "no model runs");
    // The row leaves the list as written; the result is said once, on its Undo line.
    assert.ok(!r.state().rows.some((x) => x.id === row.id));
    assert.equal(r.state().undos[0].text, "Answer saved as it is. A backup is kept.");
    assert.equal(r.state().notice, null);
    // Undo restores exactly that run; the owner's own write is protected, so Undo includes protected texts.
    await controller.handle("undo", { id: r.state().undos[0].id }, r.ctx);
    const undo = r.runs.find((x) => x.args[0] === "restore")!;
    assert.deepEqual(undo.args, ["restore", "my_app", "--run=set-r9", "--apply", "--include-protected", "--reason", FIX_UNDO_REASON, "--json"]);
    assert.deepEqual(r.state().undos, []);
  });

  it("a refused Accept as Is turns its row red with the tool's line and its fix", async () => {
    const line = "filesCount [ru] changed since the answer was held; nothing written. Look at the text now, then use Edit.";
    const r = rig({ checks: { flutter: singular() }, outcome: (req) => (req.args[0] === "set" ? { ok: false, code: 1, summary: line } : {}) });
    const row = r.state().rows.find((x) => x.kind === HELD)!;
    await controller.handle("acceptHeld", { id: row.id }, r.ctx);
    const s = r.state();
    assert.equal(s.errors[row.id], line);
    // The row stays with its Edit, the fix the line names; nothing to undo and no tidy after a refusal.
    assert.ok(s.rows.some((x) => x.id === row.id && x.actions.includes("edit")));
    assert.deepEqual(s.undos, []);
    assert.deepEqual(r.runs.map((x) => x.args[0]), ["set"]);
    // Review fix: the held list is read again (no model), so the card shows the answer and text the tool holds now.
    assert.deepEqual(r.requested, ["flutter"]);
  });

  it("a refusal whose re-read drops the held row keeps its line in place as a notice", async () => {
    // Second harden pass, item 3: the line lived only on the row, so when the held list read after the refusal no
    // longer held the text, the row left and the reason went with it.
    const line = "filesCount [ru] has no held answer to accept; nothing written. Write the text with Edit.";
    const r = rig({ checks: { flutter: singular() }, outcome: (req) => (req.args[0] === "set" ? { ok: false, code: 1, summary: line } : {}) });
    const row = r.state().rows.find((x) => x.kind === HELD)!;
    // The host gives the click its card (controller.anchor): the row's own.
    await controller.handle("acceptHeld", { id: row.id }, { ...r.ctx, anchor: controller.anchor!("acceptHeld", { id: row.id }, r.ctx) ?? undefined });
    // While the row is listed its own card says it, once: no notice beside it.
    assert.equal(r.state().errors[row.id], line);
    assert.equal(r.state().notice, null);
    // Third review round, item 1: no newer list yet (the same read), or a failed read: nothing is said beyond the row.
    r.checks.flutter = { ...plan([]), at: r.checks.flutter!.at };
    assert.equal(r.state().notice, null);
    r.checks.flutter = { ...plan([]), at: "2099-01-01T00:00:00Z", ok: false, data: null, lastGood: null } as unknown as typeof r.checks.flutter;
    assert.equal(r.state().notice, null);
    // The re-read comes back without the held text: the row leaves, the line stays, in the card it was clicked in
    // (the screen hands a line whose card is gone to the action bar's card).
    r.checks.flutter = plan([], "2099-01-01T00:00:00Z");
    const after = r.state();
    assert.equal(after.rows.some((x) => x.id === row.id), false);
    assert.equal(after.notice?.tone, "neutral");
    assert.ok(after.notice!.text.startsWith(line));
    assert.match(after.notice!.text, /no longer held back/);
    assert.equal(after.notice?.anchor, "row:" + row.id);
    // Its close button closes it, and it does not come back on a later read.
    await controller.handle("dismiss", {}, r.ctx);
    assert.equal(r.state().notice, null);
    r.checks.flutter = plan([], "2099-01-02T00:00:00Z");
    assert.equal(r.state().notice, null);
  });

  it("a refusal closed on its row (clearError) does not come back as a notice when the row leaves", async () => {
    const line = "filesCount [ru] has no held answer to accept; nothing written. Write the text with Edit.";
    const r = rig({ checks: { flutter: singular() }, outcome: (req) => (req.args[0] === "set" ? { ok: false, code: 1, summary: line } : {}) });
    const row = r.state().rows.find((x) => x.kind === HELD)!;
    await controller.handle("acceptHeld", { id: row.id }, r.ctx);
    await controller.handle("clearError", { id: row.id }, r.ctx);
    r.checks.flutter = plan([], "2099-01-01T00:00:00Z");
    assert.equal(r.state().notice, null);
  });

  it("a stopped Accept as Is reads nothing again (only a refusal does)", async () => {
    const r = rig({ checks: { flutter: singular() }, outcome: (req) => (req.args[0] === "set" ? { ok: false, reason: "cancel" } : {}) });
    await controller.handle("acceptHeld", { id: r.state().rows.find((x) => x.kind === HELD)!.id }, r.ctx);
    assert.deepEqual(r.requested, []);
  });

  it("Accept as Is on a row that does not offer it runs nothing and says so", async () => {
    const r = rig({ checks: { flutter: plan([{ ...HELD_ROW, draft: DRAFT }]) } });
    await controller.handle("acceptHeld", { id: r.state().rows.find((x) => x.kind === HELD)!.id }, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.equal(r.state().notice?.tone, "neutral");
  });

  it("an answer the file already held changes nothing and offers no Undo", async () => {
    const r = rig({ checks: { flutter: singular() }, outcome: (req) => (req.args[0] === "set"
      ? { json: { schema: "set.v1", backup_run: null, summary: "already" } } : {}) });
    await controller.handle("acceptHeld", { id: r.state().rows.find((x) => x.kind === HELD)!.id }, r.ctx);
    assert.deepEqual(r.state().undos, []);
    assert.equal(r.state().notice?.tone, "neutral");
  });

  it("the tab watches the run plan, so the list follows each new plan without running it", () => {
    assert.ok(controller.watches?.includes("flutter"));
    assert.equal(controller.checks.includes("flutter"), false);
  });
});

describe("held texts: answers that repeat words (HOLD_REPEAT)", () => {
  const ref = (path: string) => ({ ref: path }) as never;
  // The model's answer, and the same answer with the repeat taken out (the tool's suggestion).
  const ANSWER = "Gesundheit Gesundheit";
  const SUGGESTION = "Gesundheit";
  const CURRENT = "Gesundheit";
  const repeat = (over: Partial<HeldText> = {}): HeldText => ({ ...HELD_ROW, why: HOLD_REPEAT, locale: "de", draft: SUGGESTION, answer: ANSWER,
    current: CURRENT, ...ACCEPTABLE(ANSWER, CURRENT), ...over });

  it("reads the answer beside the draft; absent or empty means none", () => {
    assert.equal(heldTexts({ held: [{ ...HELD_ROW, answer: ANSWER }] })[0].answer, ANSWER);
    for (const answer of [null, "", 3, undefined]) {
      assert.equal("answer" in heldTexts({ held: [{ ...HELD_ROW, answer }] })[0], false);
    }
  });

  it("offers Accept as Is for the answer as given, and Write by Hand from the suggestion", () => {
    const [row] = buildHeldRows([repeat()], ref, true);
    assert.deepEqual(row.actions, ["edit", "handEdit", "acceptHeld", "retry"]);
    // Write by Hand starts from the suggestion; the card shows the answer Accept as Is would write.
    assert.equal(row.draft, SUGGESTION);
    assert.equal(row.heldAnswer, ANSWER);
  });

  it("without a suggestion the draft is the answer and no second text is carried", () => {
    const [row] = buildHeldRows([repeat({ draft: ANSWER, answer: undefined })], ref, true);
    assert.equal(row.heldAnswer, undefined);
    assert.ok(row.actions.includes("acceptHeld"));
  });

  it("a refused Accept as Is names its reason on the card instead of a button that only refuses", () => {
    const [row] = buildHeldRows([repeat({ acceptable: false, acceptableReason: "two_repeats", answerHash: null })], ref, true);
    assert.equal(row.actions.includes("acceptHeld"), false);
    assert.equal(row.heldBlocked, "two_repeats");
  });
});
