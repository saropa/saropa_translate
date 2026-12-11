/*
 * Multi-step actions (src/screens/steps.ts): the stepped() context and the guard that keeps every screen on it.
 *
 * The guard reads the screen sources with the TypeScript parser and finds each function that can start more than
 * one run: two run calls in a row, a run inside a loop, or calls to helpers that start runs (eachRow, runFor,
 * shrinkKnown, change) adding up to more than one. Each such function must begin with `ctx = stepped(ctx);`
 * before its first run, so a Stop between its steps is honored by construction. A new action that chains runs
 * without it fails here, naming the function and its line.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";
import * as ts from "typescript";

import { EXTENSION } from "./helpers";
import { fileItems, nextStep, plan, skipped, stepped, stopLine, unstepped } from "../../src/screens/steps";
import { RunOutcome } from "../../src/screens/runService";
import { TabContext, TabRunRequest } from "../../src/screens/tab";

/** How many runs a piece of code may start: none, one, or more than one (2 stands for "many"). */
type Cost = 0 | 1 | 2;

/** One function the guard looked at. */
interface Unit {
  file: string;
  name: string;
  line: number;
  node: ts.FunctionLikeDeclaration;
}

/** Array methods whose callback runs once per item: a run inside one is a run in a loop. */
const PER_ITEM = new Set(["map", "forEach", "flatMap", "reduce", "filter", "some", "every", "find", "findIndex"]);

/** Sum two costs, capped at "many". */
const add = (a: Cost, b: Cost): Cost => Math.min(2, a + b) as Cost;

/** True for nodes that start a new function (their body is a unit of its own, not part of the outer one). */
function isFunction(node: ts.Node): node is ts.FunctionLikeDeclaration {
  return ts.isFunctionDeclaration(node) || ts.isFunctionExpression(node) || ts.isArrowFunction(node)
    || ts.isMethodDeclaration(node) || ts.isGetAccessor(node) || ts.isSetAccessor(node) || ts.isConstructorDeclaration(node);
}

/** The name a function is called by (declaration, const, object member), or an anonymous label with its line. */
function nameOf(node: ts.FunctionLikeDeclaration, source: ts.SourceFile): string {
  if (node.name && ts.isIdentifier(node.name)) {
    return node.name.text;
  }
  const parent = node.parent;
  // const go = async () => ...; or { handle: async () => ... }: the binding's name is how it is called.
  if ((ts.isVariableDeclaration(parent) || ts.isPropertyAssignment(parent)) && ts.isIdentifier(parent.name)) {
    return parent.name.text;
  }
  return `<anonymous>@${source.getLineAndCharacterOfPosition(node.getStart(source)).line + 1}`;
}

/** Every function in the given sources, keyed for lookup by name (a name in the same file wins). */
function unitsOf(files: { file: string; text: string }[]): Unit[] {
  const units: Unit[] = [];
  for (const { file, text } of files) {
    const source = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true);
    const visit = (node: ts.Node): void => {
      // Only functions with a body can start runs (an overload signature or a declared type cannot).
      if (isFunction(node) && node.body) {
        units.push({ file, name: nameOf(node, source), line: source.getLineAndCharacterOfPosition(node.getStart(source)).line + 1, node });
      }
      ts.forEachChild(node, visit);
    };
    visit(source);
  }
  return units;
}

/**
 * True when the called name is a parameter of a function around the call: it shadows any function of that name, so
 * resolving it by name would charge the caller with a stranger's runs (selectionJson's `accept` callback was read as
 * benchmarkTrial.ts's `accept` action, and every caller of selectionJson then looked multi-step).
 */
function isParameter(callee: ts.Identifier): boolean {
  for (let node: ts.Node | undefined = callee.parent; node; node = node.parent) {
    if (isFunction(node) && node.parameters.some((p) => ts.isIdentifier(p.name) && p.name.text === callee.text)) {
      return true;
    }
  }
  return false;
}

/** True when the statement is `p = stepped(p);` for one of the function's parameters. */
function isSteppedStatement(statement: ts.Statement, params: Set<string>): boolean {
  if (!ts.isExpressionStatement(statement)) {
    return false;
  }
  const e = statement.expression;
  return ts.isBinaryExpression(e) && e.operatorToken.kind === ts.SyntaxKind.EqualsToken && ts.isIdentifier(e.left)
    && params.has(e.left.text) && ts.isCallExpression(e.right) && ts.isIdentifier(e.right.expression)
    && e.right.expression.text === "stepped" && e.right.arguments.length === 1 && ts.isIdentifier(e.right.arguments[0])
    && e.right.arguments[0].text === e.left.text;
}

/**
 * The guard's analysis: each function's cost (how many runs it may start) to a fixpoint, since a function's cost
 * depends on the helpers it calls, and the functions with a cost of "many" that do not start with stepped().
 */
function analyze(files: { file: string; text: string }[]): { violations: string[]; chained: string[] } {
  const units = unitsOf(files);
  const cost = new Map<Unit, Cost>(units.map((u) => [u, 0]));
  const guarded = new Map<Unit, boolean>();
  // A call by plain name resolves to the function of that name in the same file, else in any scanned file.
  const lookup = (file: string, name: string): Unit | undefined =>
    units.find((u) => u.file === file && u.name === name) || units.find((u) => u.name === name);

  /** The cost of one node of a unit's body, skipping nested functions (their own units) unless run per item. */
  const costOf = (unit: Unit, node: ts.Node): Cost => {
    if (isFunction(node)) {
      // A callback run once per item (rows.forEach(async (r) => ctx.run(...))) is a loop of its runs.
      const call = node.parent;
      if (ts.isCallExpression(call) && ts.isPropertyAccessExpression(call.expression) && PER_ITEM.has(call.expression.name.text)
        && node.body && costOf(unit, node.body) > 0) {
        return 2;
      }
      // Any other nested function (a whenIdle retry, a label maker) is a separate unit, started on its own.
      return 0;
    }
    // A loop with any run in it may start many.
    if (ts.isForStatement(node) || ts.isForOfStatement(node) || ts.isForInStatement(node) || ts.isWhileStatement(node) || ts.isDoStatement(node)) {
      return costOf(unit, node.statement) > 0 ? 2 : 0;
    }
    // Statements in a row add up, except that a branch which returns skips the statements after it.
    if (ts.isBlock(node) || ts.isSourceFile(node)) {
      return sum(unit, node.statements);
    }
    // Alternatives: only one branch runs, so the dearer branch counts, not their sum.
    if (ts.isIfStatement(node) || ts.isSwitchStatement(node)) {
      return branches(unit, node, []);
    }
    if (ts.isConditionalExpression(node)) {
      return add(costOf(unit, node.condition), Math.max(costOf(unit, node.whenTrue), costOf(unit, node.whenFalse)) as Cost);
    }
    let own: Cost = 0;
    if (ts.isCallExpression(node)) {
      const callee = node.expression;
      // ctx.run(...) (any receiver), or a `run` handed in as a parameter (changeApproval's wrapper).
      if ((ts.isPropertyAccessExpression(callee) && callee.name.text === "run") || (ts.isIdentifier(callee) && callee.text === "run")) {
        own = 1;
      } else if (ts.isIdentifier(callee) && !isParameter(callee)) {
        const target = lookup(unit.file, callee.text);
        // A helper that guards itself is one step for its caller; an unguarded one adds every run it may start.
        if (target && target !== unit) {
          const c = cost.get(target)!;
          own = guarded.get(target) && c > 0 ? 1 : c;
        }
      }
    }
    let total = own;
    ts.forEachChild(node, (child) => { total = add(total, costOf(unit, child)); });
    return total;
  };

  /**
   * The cost of statements in a row: their sum, except that after an if or switch the rest belongs to each branch
   * that does not return. The common early return (`if (x) { await a(); return; } await b();`) is two
   * alternatives, one run each, not a chain of two.
   */
  const sum = (unit: Unit, statements: readonly ts.Statement[]): Cost => {
    let total: Cost = 0;
    for (let i = 0; i < statements.length; i += 1) {
      const s = statements[i];
      if (ts.isIfStatement(s) || ts.isSwitchStatement(s)) {
        return add(total, branches(unit, s, statements.slice(i + 1)));
      }
      total = add(total, costOf(unit, s));
      // Code after a return or throw never runs.
      if (exits(s)) {
        return total;
      }
    }
    return total;
  };

  /** An if or switch followed by `rest`: its condition, then the dearest branch with the rest added where it falls through. */
  const branches = (unit: Unit, s: ts.IfStatement | ts.SwitchStatement, rest: readonly ts.Statement[]): Cost => {
    const after = sum(unit, rest);
    // One branch's statements, plus what runs after the if or switch when the branch does not return.
    const arm = (statements: readonly ts.Statement[]): Cost => {
      const own = sum(unit, statements);
      return statements.some(exits) ? own : add(own, after);
    };
    const list = (st: ts.Statement | undefined): readonly ts.Statement[] => (!st ? [] : ts.isBlock(st) ? st.statements : [st]);
    if (ts.isIfStatement(s)) {
      return add(costOf(unit, s.expression), Math.max(arm(list(s.thenStatement)), arm(list(s.elseStatement))) as Cost);
    }
    const clauses = s.caseBlock.clauses;
    // Without a default clause, no case may match: the rest alone is one more way through.
    const none = clauses.some((c) => ts.isDefaultClause(c)) ? 0 : after;
    return add(costOf(unit, s.expression), Math.max(none, ...clauses.map((c) => arm(c.statements))) as Cost);
  };

  /** True for a statement after which the function never goes on: a return, a throw, or a block or if ending in one on every path. */
  const exits = (s: ts.Statement): boolean => {
    if (ts.isReturnStatement(s) || ts.isThrowStatement(s)) {
      return true;
    }
    if (ts.isBlock(s)) {
      return s.statements.some(exits);
    }
    return ts.isIfStatement(s) && !!s.elseStatement && exits(s.thenStatement) && exits(s.elseStatement);
  };

  /** True when the unit's first statement that may start a run comes after `p = stepped(p);` at its top level. */
  const startsStepped = (unit: Unit): boolean => {
    const body = unit.node.body;
    if (!body || !ts.isBlock(body)) {
      return false;
    }
    const params = new Set(unit.node.parameters.map((p) => (ts.isIdentifier(p.name) ? p.name.text : "")));
    for (const statement of body.statements) {
      if (isSteppedStatement(statement, params)) {
        return true;
      }
      // A run before the guard is not covered by it.
      if (costOf(unit, statement) > 0) {
        return false;
      }
    }
    return false;
  };

  // Fixpoint: costs only grow and are capped, so this ends.
  for (let changed = true; changed;) {
    changed = false;
    for (const unit of units) {
      const next = costOf(unit, unit.node.body!);
      const isGuarded = next === 2 && startsStepped(unit);
      if (next !== cost.get(unit) || isGuarded !== !!guarded.get(unit)) {
        cost.set(unit, next);
        guarded.set(unit, isGuarded);
        changed = true;
      }
    }
  }
  const chained = units.filter((u) => cost.get(u) === 2);
  return {
    chained: chained.map((u) => `${u.file}:${u.name}`),
    violations: chained.filter((u) => !guarded.get(u)).map((u) => `${u.file}:${u.line} ${u.name}`),
  };
}

/** The screen sources the guard reads: every tab controller and the shared helpers that start runs for tabs. */
function screenSources(): { file: string; text: string }[] {
  const dir = path.join(EXTENSION, "src", "screens");
  const tabs = fs.readdirSync(path.join(dir, "tabs")).filter((f) => f.endsWith(".ts")).map((f) => path.join("tabs", f));
  return [...tabs, "approval.ts", "ollamaStart.ts"].map((f) => ({ file: f.split(path.sep).join("/"), text: fs.readFileSync(path.join(dir, f), "utf8") }));
}

describe("multi-step guard", () => {
  it("every screen action that can start more than one run begins with ctx = stepped(ctx)", () => {
    const { violations } = analyze(screenSources());
    assert.deepEqual(violations, [], `chain runs only after \`ctx = stepped(ctx);\` (src/screens/steps.ts):\n${violations.join("\n")}`);
  });

  it("finds the known multi-step actions (the guard is not silently empty)", () => {
    const { chained } = analyze(screenSources());
    for (const name of ["tabs/problems.ts:eachRow", "tabs/problems.ts:doFix", "tabs/problems.ts:doPlurals", "tabs/problems.ts:runEntry",
      "tabs/review.ts:performEvery", "tabs/reports.ts:exportReport"]) {
      assert.ok(chained.includes(name), `${name} should be seen as a multi-step action; seen: ${chained.join(", ")}`);
    }
  });

  it("fails a screen that chains runs without stepped()", () => {
    const head = "import { TabContext } from '../tab';\n";
    const cases: Record<string, string> = {
      twoInARow: "async function a(ctx: TabContext) { await ctx.run(x); await ctx.run(y); }",
      inALoop: "async function a(ctx: TabContext) { for (const r of rows) { await ctx.run(r); } }",
      perItem: "async function a(ctx: TabContext) { rows.forEach(async (r) => { await ctx.run(r); }); }",
      throughHelpers: "async function one(ctx: TabContext) { await ctx.run(x); }\nasync function a(ctx: TabContext) { await ctx.run(y); await one(ctx); }",
      guardTooLate: "async function a(ctx: TabContext) { await ctx.run(x); ctx = stepped(ctx); await ctx.run(y); }",
      otherVariable: "async function a(ctx: TabContext) { const s = stepped(ctx); await ctx.run(x); await ctx.run(y); }",
    };
    for (const [name, code] of Object.entries(cases)) {
      assert.notDeepEqual(analyze([{ file: "tabs/x.ts", text: head + code }]).violations, [], name);
    }
  });

  it("passes guarded chains and single runs", () => {
    const cases: Record<string, string> = {
      guarded: "async function a(ctx: TabContext) { ctx = stepped(ctx); await ctx.run(x); await ctx.run(y); }",
      alternatives: "async function a(ctx: TabContext) { if (p) { await ctx.run(x); } else { await ctx.run(y); } }",
      cases: "async function a(ctx: TabContext) { switch (op) { case 'a': await ctx.run(x); return; case 'b': await ctx.run(y); } }",
      guardedHelperOnce: "async function h(ctx: TabContext) { ctx = stepped(ctx); for (const r of rows) { await ctx.run(r); } }\nasync function a(ctx: TabContext) { await h(ctx); }",
      laterRetry: "async function a(ctx: TabContext) { await ctx.run(x); ctx.whenIdle(() => { void ctx.run(y); }); }",
      // A callback parameter is not the screen action that happens to share its name.
      shadowedName: "async function accept(ctx: TabContext) { await ctx.run(x); }\nfunction json(items: string[], accept: (i: string) => string) { return items.map((i) => accept(i)); }",
    };
    for (const [name, code] of Object.entries(cases)) {
      assert.deepEqual(analyze([{ file: "tabs/x.ts", text: code }]).violations, [], name);
    }
  });
});

/** A run outcome for the fake context (each with a run id, as the run service gives). */
let runs = 0;
function outcome(reason: RunOutcome["reason"], ok = reason === "exit"): RunOutcome {
  runs += 1;
  return { ok, code: ok ? 0 : null, reason, json: null, log: null, summary: reason === "cancel" ? "Stopped." : "", runId: `run-${runs}` };
}

/** A read-only run request with this label. */
const req = (label: string): TabRunRequest => ({ label, script: "translate", args: [], log: "onFailure" });

/** A minimal context that records the runs it was asked to start and answers from a list. */
function fakeContext(answers: RunOutcome[]): { ctx: TabContext; started: string[] } {
  const started: string[] = [];
  const ctx = {
    t: (text: string, args?: Record<string, string | number>) => text.replace(/\{(\w+)\}/g, (_m, k: string) => String(args?.[k] ?? "")),
    memory: { kept: 1 },
    clicked: true,
    run: async (request: TabRunRequest) => {
      started.push(request.label);
      return answers.shift() ?? outcome("exit");
    },
  } as unknown as TabContext;
  return { ctx, started };
}

describe("stepped()", () => {
  it("starts no run once a step ended stopped, and marks the skipped outcomes", async () => {
    const { ctx, started } = fakeContext([outcome("exit"), outcome("cancel")]);
    const steps = stepped(ctx);
    const first = await steps.run(req("one"));
    const second = await steps.run(req("two"));
    const third = await steps.run(req("three"));
    assert.deepEqual(started, ["one", "two"]);
    assert.equal(steps.stopped, true);
    // The real stopped run keeps its own outcome (its log, its partial result); only the step never started is skipped.
    assert.equal(skipped(first), false);
    assert.equal(skipped(second), false);
    assert.equal(third.reason, "cancel");
    assert.equal(third.ok, false);
    assert.equal(skipped(third), true);
  });

  it("carries on after a refusal or a failure (only Stop ends the action)", async () => {
    const { ctx, started } = fakeContext([outcome("busy", false), outcome("exit", false)]);
    const steps = stepped(ctx);
    for (const label of ["one", "two", "three"]) {
      await steps.run(req(label));
    }
    assert.deepEqual(started, ["one", "two", "three"]);
    assert.equal(steps.stopped, false);
  });

  it("hands a stepped context back as is, so helpers share the action's Stop", async () => {
    const { ctx, started } = fakeContext([outcome("cancel")]);
    const steps = stepped(ctx);
    assert.equal(stepped(steps), steps);
    await stepped(steps).run(req("helper"));
    await steps.run(req("after"));
    assert.deepEqual(started, ["helper"]);
  });

  // A write stopped part-way must still read what it wrote (Problems' import): the plain context under the action.
  it("unstepped() hands back the plain context, whose runs still start after the action's Stop", async () => {
    const { ctx, started } = fakeContext([outcome("cancel"), outcome("exit")]);
    const steps = stepped(ctx);
    await steps.run(req("write"));
    assert.equal(unstepped(steps), ctx);
    assert.equal(unstepped(ctx), ctx);
    await unstepped(steps).run(req("look"));
    assert.deepEqual(started, ["write", "look"]);
  });

  it("reads everything else through to the context (memory, click)", () => {
    const { ctx } = fakeContext([]);
    const steps = stepped(ctx);
    assert.equal(steps.memory, ctx.memory);
    assert.equal(steps.clicked, true);
    // A separate action gets its own state.
    assert.notEqual(stepped(ctx), steps);
  });
});

describe("the summary after Stop", () => {
  /** An item whose id is its name. */
  const it_ = (name: string) => ({ id: name, name });
  /** A request naming its item. */
  const named = (item: string): TabRunRequest => ({ ...req(item), item: it_(item) });

  it("counts the items done and names the rest, planned ones never reached included, on the stopped run's bar", async () => {
    const { ctx } = fakeContext([outcome("exit"), outcome("cancel")]);
    const notes: Array<[string, string]> = [];
    (ctx as { stopNote?: (id: string, note: string) => void }).stopNote = (id, note) => { notes.push([id, note]); };
    const steps = stepped(ctx);
    plan(steps, ["a.arb", "b.arb", "c.arb"].map(it_));
    assert.equal(stopLine(steps), null, "nothing to say before a Stop");
    await steps.run(named("a.arb"));
    const stopped = await steps.run(named("b.arb"));
    // c.arb is never run: the action ended its loop at the Stop.
    const line = "Stopped. Done: 1 of 3. Not done: b.arb, c.arb. Press the same button again to do the rest.";
    assert.equal(stopLine(steps), line);
    assert.deepEqual(notes.at(-1), [stopped.runId, line]);
  });

  it("past three names the rest are counted, and a preview then a write of one item is one item", async () => {
    const { ctx } = fakeContext([outcome("exit"), outcome("exit"), outcome("cancel")]);
    const steps = stepped(ctx);
    plan(steps, ["a", "b", "c", "d", "e"].map(it_));
    await steps.run(named("a"));
    await steps.run(named("b"));
    await steps.run(named("b"));
    assert.equal(stopLine(steps), "Stopped. Done: 1 of 5. Not done: b, c, d and 1 more. Press the same button again to do the rest.");
  });

  it("one item or none: no summary, the bar keeps its plain Stopped.", async () => {
    const { ctx } = fakeContext([outcome("cancel")]);
    const notes: string[] = [];
    (ctx as { stopNote?: (id: string, note: string) => void }).stopNote = (_id, note) => { notes.push(note); };
    const steps = stepped(ctx);
    await steps.run(named("only"));
    await steps.run(req("unnamed cleanup"));
    assert.equal(stopLine(steps), null);
    assert.deepEqual(notes, []);
  });

  it("items planned after the Stop (a helper entered once stopped) join the summary", async () => {
    const { ctx } = fakeContext([outcome("cancel")]);
    const notes: string[] = [];
    (ctx as { stopNote?: (id: string, note: string) => void }).stopNote = (_id, note) => { notes.push(note); };
    const steps = stepped(ctx);
    await steps.run(named("labels"));
    plan(steps, ["row 1", "row 2"].map(it_));
    assert.equal(notes.at(-1), "Stopped. Done: 0 of 3. Not done: labels, row 1, row 2. Press the same button again to do the rest.");
  });

  // Review: items were keyed by the name shown, so two files or texts of the same name merged into one.
  it("items are counted by id: two items of the same name stay two", async () => {
    const { ctx } = fakeContext([outcome("exit"), outcome("cancel")]);
    const steps = stepped(ctx);
    const a = { id: "lib/a/app_en.arb", name: "app_en.arb" };
    const b = { id: "lib/b/app_en.arb", name: "app_en.arb" };
    plan(steps, [a, b]);
    await steps.run({ ...req("a"), item: a });
    await steps.run({ ...req("b"), item: b });
    assert.equal(stopLine(steps), "Stopped. Done: 1 of 2. Not done: app_en.arb. Press the same button again to do the rest.");
    // File items show the path only where two share a file name.
    assert.deepEqual([...fileItems(["lib/a/app_en.arb", "lib/b/app_en.arb", "lib/c/app_fr.arb"]).values()].map((i) => i.name),
      ["lib/a/app_en.arb", "lib/b/app_en.arb", "app_fr.arb"]);
  });

  // Review: "Press the same button again" is not true for every action; each may give its own next step.
  it("an action's own next step replaces the default; an empty one leaves the counts only", async () => {
    const { ctx } = fakeContext([outcome("cancel")]);
    const notes: string[] = [];
    (ctx as { stopNote?: (id: string, note: string) => void }).stopNote = (_id, note) => { notes.push(note); };
    const steps = stepped(ctx);
    plan(steps, ["x", "y"].map(it_));
    nextStep(steps, "Press Undo to undo the rest.");
    await steps.run(named("x"));
    assert.equal(notes.at(-1), "Stopped. Done: 0 of 2. Not done: x, y. Press Undo to undo the rest.");
    nextStep(steps, "");
    assert.equal(notes.at(-1), "Stopped. Done: 0 of 2. Not done: x, y.");
  });

  // Review: Stop during an unnamed trailing step (the known-problems tidy, the backup read) after every item
  // finished printed "Not done: ." and "Press the same button again".
  it("every item done, Stop on a trailing unnamed step: counts only, or the action's own next step", async () => {
    const { ctx } = fakeContext([outcome("exit"), outcome("exit"), outcome("cancel")]);
    const steps = stepped(ctx);
    plan(steps, ["a", "b"].map(it_));
    await steps.run(named("a"));
    await steps.run(named("b"));
    await steps.run(req("tidy"));
    assert.equal(stopLine(steps), "Stopped. Done: 2 of 2.");
    // An empty next step (the card says it, as the restore's Read Backup Again) adds nothing.
    nextStep(steps, "");
    assert.equal(stopLine(steps), "Stopped. Done: 2 of 2.");
    // A next step the action gave itself still applies.
    nextStep(steps, "Press Read Backup Again to see the list.");
    assert.equal(stopLine(steps), "Stopped. Done: 2 of 2. Press Read Backup Again to see the list.");
  });
});
