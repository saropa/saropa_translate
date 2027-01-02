/*
 * A small DOM for running the shared dashboard pages in Node (WS13 tests for tasks 2, 3, 4 and 7).
 *
 * Why not a browser or jsdom: the owner allowed four dev packages, and the pages use a small part of
 * the DOM (ui.js builds nodes with createElement and textContent only). This fake has exactly that
 * part, so a page that starts to need more fails here loudly instead of passing by accident.
 * Real rendering in VS Code is the LOCAL screenshot check (task 6, bugs/human/).
 */
import { checkDensity } from "./densityBudget";
import * as fs from "fs";
import * as path from "path";
import * as vm from "vm";

type Listener = (event: FakeEvent) => void;

/** The event object handlers receive. */
export interface FakeEvent {
  type: string;
  target: FakeNode;
  data?: unknown;
  /** The element whose handler runs (set by fire(), which bubbles). */
  currentTarget?: FakeNode;
  /** A key event's key ("ArrowRight", "Escape"). */
  key?: string;
  preventDefault?: () => void;
  defaultPrevented?: boolean;
}

/** Text and element nodes share this base. */
export class FakeNode {
  /**
   * The parent, a back link up the tree. Not enumerable: assert's failure message inspects both operands at
   * depth 1000 with getters and without custom inspectors, and walked the nodes again and again through each
   * back link (parentNode, ownerDocument), so one failed assert.equal on two elements grew past 15 GB and never
   * ended. Without the back links the walk covers each node once, down the children only.
   */
  declare parentNode: FakeElement | null;
  constructor(readonly nodeType: number) {
    Object.defineProperty(this, "parentNode", { value: null, writable: true, enumerable: false, configurable: true });
  }

  get textContent(): string {
    return "";
  }

  /** Detach from the parent. */
  remove(): void {
    if (this.parentNode) {
      this.parentNode.children = this.parentNode.children.filter((c) => c !== this);
      this.parentNode = null;
    }
  }
}

export class FakeText extends FakeNode {
  constructor(public data: string) {
    super(3);
  }

  get textContent(): string {
    return this.data;
  }
}

export class FakeElement extends FakeNode {
  // The child nodes; not enumerable either: with them, a failed assert.equal on a screen's panel printed the
  // whole page (over 1 GB and most of a second per failure). The `summary` getter names the element instead.
  declare children: FakeNode[];
  readonly attributes = new Map<string, string>();
  // Handlers by event type; not enumerable for the same reason as parentNode (their closures reach the page).
  private declare readonly listeners: Map<string, Listener[]>;
  /** Live form state (the attribute is only the initial value, as in a browser). */
  private valueState: string | null = null;
  private checkedState: boolean | null = null;
  focused = false;
  /** The style object (CSSOM): the components set bar widths through it, which the page policy allows. */
  readonly styles = new Map<string, string>();
  readonly style = { setProperty: (name: string, value: string): void => { this.styles.set(name, value); } };
  readonly dataset: Record<string, string>;
  readonly classList: { add(c: string): void; remove(c: string): void; toggle(c: string, on?: boolean): boolean; contains(c: string): boolean };

  // The document, a back link like parentNode, so not enumerable either (see FakeNode.parentNode).
  declare readonly ownerDocument: FakeDocument;

  constructor(readonly tagName: string, ownerDocument: FakeDocument) {
    super(1);
    Object.defineProperty(this, "ownerDocument", { value: ownerDocument, enumerable: false });
    Object.defineProperty(this, "listeners", { value: new Map<string, Listener[]>(), enumerable: false });
    Object.defineProperty(this, "children", { value: [], writable: true, enumerable: false });
    // What a failed assert prints for an element (it reads own getters): its tag, classes and the start of its
    // text, enough to tell which element a test got without printing the page.
    Object.defineProperty(this, "summary", { enumerable: true, get: () =>
      `<${this.tagName} class="${this.getAttribute("class") || ""}">${this.textContent.slice(0, 60)}` });
    const self = this;
    // dataset maps camelCase names to data-* attributes, as the browser does.
    this.dataset = new Proxy({} as Record<string, string>, {
      get: (_t, name: string) => self.getAttribute("data-" + kebab(name)) ?? undefined,
      set: (_t, name: string, value) => { self.setAttribute("data-" + kebab(name), String(value)); return true; },
    });
    const classes = () => (this.getAttribute("class") || "").split(/\s+/).filter(Boolean);
    this.classList = {
      add: (c) => { if (!classes().includes(c)) { this.setAttribute("class", classes().concat(c).join(" ")); } },
      remove: (c) => { this.setAttribute("class", classes().filter((x) => x !== c).join(" ")); },
      toggle: (c, on) => {
        const want = on === undefined ? !classes().includes(c) : on;
        if (want) { this.classList.add(c); } else { this.classList.remove(c); }
        return want;
      },
      contains: (c) => classes().includes(c),
    };
  }

  setAttribute(name: string, value: string): void {
    this.attributes.set(name, String(value));
  }

  getAttribute(name: string): string | null {
    return this.attributes.has(name) ? this.attributes.get(name)! : null;
  }

  hasAttribute(name: string): boolean {
    return this.attributes.has(name);
  }

  removeAttribute(name: string): void {
    this.attributes.delete(name);
  }

  get className(): string {
    return this.getAttribute("class") || "";
  }

  set className(value: string) {
    this.setAttribute("class", value);
  }

  get id(): string {
    return this.getAttribute("id") || "";
  }

  get value(): string {
    if (this.valueState !== null) {
      return this.valueState;
    }
    // A select's value is its selected option's (or the first option's) value.
    if (this.tagName === "select") {
      const options = this.findAll((n) => n.tagName === "option");
      const chosen = options.find((o) => o.hasAttribute("selected")) || options[0];
      return chosen ? chosen.value : "";
    }
    // A textarea's initial value is its text.
    return this.tagName === "textarea" ? this.textContent : (this.getAttribute("value") ?? "");
  }

  set value(v: string) {
    this.valueState = String(v);
  }

  get checked(): boolean {
    return this.checkedState !== null ? this.checkedState : this.hasAttribute("checked");
  }

  set checked(v: boolean) {
    this.checkedState = Boolean(v);
  }

  get disabled(): boolean {
    return this.hasAttribute("disabled");
  }

  /** The screens kit sets disabled as a property, as a browser allows; it reflects to the attribute. */
  set disabled(on: boolean) {
    if (on) { this.setAttribute("disabled", ""); } else { this.removeAttribute("disabled"); }
  }

  /** hidden reflects to the attribute, as in a browser (the screens hide and show panels with it). */
  get hidden(): boolean {
    return this.hasAttribute("hidden");
  }

  set hidden(on: boolean) {
    if (on) { this.setAttribute("hidden", ""); } else { this.removeAttribute("hidden"); }
  }

  /** A checkbox's mixed look (group boxes in the grouped list); a plain property, as in a browser. */
  indeterminate = false;

  get textContent(): string {
    return this.children.map((c) => c.textContent).join("");
  }

  set textContent(text: string) {
    this.replaceChildren(this.ownerDocument.createTextNode(String(text)));
  }

  /**
   * Detach from the parent. As in a browser, a focused element that leaves the page (removed, or moved to a
   * new parent, which removes it first) loses the focus to the body. Without this the fake page kept the focus
   * on a moved button, so a screen that dropped its user's focus on a redraw still passed its tests.
   */
  remove(): void {
    this.dropFocus();
    super.remove();
  }

  /** Give the focus to the body when it is on this element or below it and this element leaves the page. */
  dropFocus(): void {
    const doc = this.ownerDocument;
    const active = doc.activeElement;
    // Only a node on the page can hold the focus; a detached part being built has nothing to lose.
    if (this.parentNode && active && this.contains(active) && doc.documentElement.contains(this)) {
      active.focused = false;
      doc.activeElement = doc.body;
    }
  }

  appendChild<T extends FakeNode>(child: T): T {
    child.remove();
    child.parentNode = this;
    this.children.push(child);
    return child;
  }

  /** Insert child before ref (at the end when ref is null), moving it from any old parent. */
  insertBefore<T extends FakeNode>(child: T, ref: FakeNode | null): T {
    // As every browser does. Fix: this fake accepted a ref that was not a child, so the Problems screen passed its
    // tests while it threw in VS Code and stayed blank.
    if (ref && ref.parentNode !== this) {
      throw new Error("Failed to execute 'insertBefore' on 'Node': The node before which the new node is to be inserted is not a child of this node.");
    }
    child.remove();
    child.parentNode = this;
    const at = ref ? this.children.indexOf(ref) : -1;
    if (at < 0) {
      this.children.push(child);
    } else {
      this.children.splice(at, 0, child);
    }
    return child;
  }

  /** True when node is this element or below it. */
  contains(node: FakeNode | null): boolean {
    let at: FakeNode | null = node;
    while (at) {
      if (at === this) {
        return true;
      }
      at = at.parentNode;
    }
    return false;
  }

  replaceChildren(...nodes: (FakeNode | string)[]): void {
    // Each old child leaves the page, so a focused one among them loses the focus (see remove()).
    this.children.forEach((c) => {
      if (c instanceof FakeElement) { c.dropFocus(); }
      c.parentNode = null;
    });
    this.children = [];
    nodes.forEach((n) => this.appendChild(typeof n === "string" ? this.ownerDocument.createTextNode(n) : n));
  }

  addEventListener(type: string, fn: Listener): void {
    this.listeners.set(type, (this.listeners.get(type) || []).concat(fn));
  }

  /** Run this element's handlers for one event. */
  dispatch(type: string): void {
    this.ownerDocument.touched = true;
    (this.listeners.get(type) || []).forEach((fn) => fn({ type, target: this }));
  }

  /**
   * One event that bubbles up through the parents, as a browser delivers keydown and click; extra
   * adds fields such as key. Returns the event, so a test can see whether a handler prevented it.
   */
  fire(type: string, extra: Partial<FakeEvent> = {}): FakeEvent {
    this.ownerDocument.touched = true;
    const event: FakeEvent = { type, target: this, defaultPrevented: false, ...extra };
    event.preventDefault = () => { event.defaultPrevented = true; };
    let at: FakeElement | null = this;
    while (at) {
      event.currentTarget = at;
      (at.listeners.get(type) || []).forEach((fn) => fn(event));
      at = at.parentNode;
    }
    return event;
  }

  /** A click, as a user makes it: nothing happens on a disabled control. */
  click(): void {
    if (!this.disabled) {
      this.dispatch("click");
    }
  }

  focus(): void {
    this.focused = true;
    // The document knows which element has focus (the screens move focus on purpose).
    const doc = this.ownerDocument;
    if (doc.activeElement && doc.activeElement !== this) {
      doc.activeElement.focused = false;
    }
    doc.activeElement = this;
  }

  /** Every element below this one matching a test, in document order. */
  findAll(test: (el: FakeElement) => boolean): FakeElement[] {
    const out: FakeElement[] = [];
    const walk = (node: FakeNode) => {
      if (node instanceof FakeElement) {
        if (test(node)) {
          out.push(node);
        }
        node.children.forEach(walk);
      }
    };
    this.children.forEach(walk);
    return out;
  }

  /**
   * Simple selectors only: a tag ("a", app.js), a class (".rel-time") or a tag with classes
   * ("button.btn-primary"), the forms the screens use. Anything else fails loudly.
   */
  querySelectorAll(selector: string): FakeElement[] {
    const match = /^([a-z][a-z0-9]*)?((?:\.[A-Za-z0-9_-]+)*)$/.exec(selector);
    if (!match || (!match[1] && !match[2])) {
      throw new Error("fake DOM: unsupported selector " + selector);
    }
    const tag = match[1];
    const classes = match[2].split(".").filter(Boolean);
    return this.findAll((el) => (!tag || el.tagName === tag) && classes.every((c) => el.classList.contains(c)));
  }
}

/** The words behind every (i) under a node (kit.about), one per line: explanations a screen shows on hover, not in its text. */
export function aboutTexts(root: FakeElement): string {
  return root.findAll((e) => e.classList.contains("kit-about")).map((e) => e.getAttribute("title") || "").join("\n");
}

/**
 * Open the tab's More section, as choosing one of its parts in the screen's menu does: closed, it is not on the page.
 * False when there is none or it is open already.
 */
export function openMore(root: FakeElement): boolean {
  const around: FakeElement[] = [];
  // root can be a card inside the section.
  for (let at: FakeElement | null = root; at; at = at.parentNode as FakeElement | null) { if (at.classList && at.classList.contains("kit-more")) { around.push(at); } }
  const closed = around.concat(root.querySelectorAll(".kit-more")).map((n) => (n as unknown as { saropaSection?: { closed(): boolean; open(): void } }).saropaSection)
    .filter((section) => section && section.closed());
  closed.forEach((section) => section!.open());
  return closed.length > 0;
}

/** The classes whose rows draw every non-primary .btn as text (dashboard/css/buttons.css). */
const ROW_CLASSES = ["kit-row", "kit-group-head", "ov-row"];

/**
 * The buttons below root that the page draws blue and shows (style guide 5.2, one blue button per tab): the .btn
 * look that is neither secondary nor a link, not hidden by itself or a parent, and not a non-primary button inside
 * a list row (drawn as text). The same rule as dashboard/js/screens/host.js drawnBlue, so a test that counts with
 * this fails where the page would warn.
 */
export function blueButtons(root: FakeElement): FakeElement[] {
  return root.findAll((el) => {
    const c = el.classList;
    // Only buttons with the blue look qualify; gray, text and toolbar looks never do.
    if (el.tagName !== "button" || !c.contains("btn") || c.contains("btn-secondary") || c.contains("btn-link") || c.contains("btn-text-action")) {
      return false;
    }
    for (let at: FakeElement | null = el; at && at !== root; at = at.parentNode as FakeElement | null) {
      // A hidden element on the way up hides the button.
      if (at.hidden) {
        return false;
      }
      // A row draws its non-primary buttons as text; the marked primary keeps its fill.
      if (at !== el && !c.contains("btn-primary") && ROW_CLASSES.some((name) => at!.classList.contains(name))) {
        return false;
      }
    }
    // root itself may be hidden (an inactive panel); the caller passes the panel it looks at.
    return true;
  });
}

/** camelCase to kebab-case for data-* names. */
function kebab(name: string): string {
  return name.replace(/[A-Z]/g, (c) => "-" + c.toLowerCase());
}

export class FakeDocument {
  readonly documentElement: FakeElement;
  readonly body: FakeElement;
  readyState = "complete";
  title = "";
  /** The focused element (FakeElement.focus sets it). */
  activeElement: FakeElement | null = null;
  /** True once a test clicked or pressed something: what is open then is the person's choice (see checkDensity). */
  touched = false;

  constructor() {
    this.documentElement = new FakeElement("html", this);
    this.body = new FakeElement("body", this);
    this.documentElement.appendChild(this.body);
  }

  createElement(tag: string): FakeElement {
    return new FakeElement(tag.toLowerCase(), this);
  }

  /** SVG elements (the screens' ring): the same fake element, the namespace is not modeled. */
  createElementNS(_ns: string, tag: string): FakeElement {
    return new FakeElement(tag, this);
  }

  createTextNode(text: string): FakeText {
    return new FakeText(text);
  }

  getElementById(id: string): FakeElement | null {
    return this.documentElement.findAll((el) => el.id === id)[0] || null;
  }

  /** The first element matching a simple selector (the same forms as FakeElement.querySelectorAll), or null. */
  querySelector(selector: string): FakeElement | null {
    // Scroll-to-part (the Disk space row) looks a part up by class; without this the fake page threw.
    return this.documentElement.querySelectorAll(selector)[0] || null;
  }

  addEventListener(): void {
    // readyState is "complete", so no DOMContentLoaded listener is ever needed.
  }
}

/** A window for the pages: document, location.hash, events, storage that is blocked. */
export class FakeWindow {
  readonly document = new FakeDocument();
  readonly warnings: string[] = [];
  readonly console = { warn: (m: string) => { this.warnings.push(m); }, log: () => undefined, error: () => undefined };
  private readonly listeners = new Map<string, Listener[]>();
  readonly location = { hash: "" };
  /** Storage throws, as a locked-down webview may: the pages must cope (app.js storedTheme). */
  readonly localStorage = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); } };
  [key: string]: unknown;
  /**
   * A minimal FileReader: readAsText hands back the picked file's `text` property at once and calls
   * onload. A file whose `fail` is true calls onerror instead. Enough for the list import path.
   */
  FileReader = class {
    result: string | null = null;
    onload: (() => void) | null = null;
    onerror: (() => void) | null = null;
    readAsText(file: { text?: string; fail?: boolean }): void {
      if (file.fail) { this.onerror?.(); return; }
      this.result = file.text ?? "";
      this.onload?.();
    }
  };
  /** The reduce-motion request matchMedia answers (the screens read it at each use). */
  reduceMotion = false;
  /** Fake timers (useFakeTimers): pending callbacks by id, and the fake clock in ms. */
  private timers = new Map<number, { at: number; fn: () => void; every: number | null }>();
  private timerId = 0;
  clockMs = 0;

  /** Media queries: only prefers-reduced-motion is modeled; everything else does not match. */
  matchMedia(query: string): { matches: boolean } {
    return { matches: this.reduceMotion && /prefers-reduced-motion:\s*reduce/.test(query) };
  }

  /**
   * Replace setTimeout and setInterval with fake ones that run only on advance(), so a screen's
   * minute tick or a row's leave delay never keeps the test process alive. Call before runScripts.
   */
  useFakeTimers(): void {
    const add = (fn: () => void, ms: number, every: boolean) => {
      this.timerId += 1;
      this.timers.set(this.timerId, { at: this.clockMs + (ms || 0), fn, every: every ? Math.max(1, ms || 0) : null });
      return this.timerId;
    };
    this.setTimeout = (fn: () => void, ms: number) => add(fn, ms, false);
    this.setInterval = (fn: () => void, ms: number) => add(fn, ms, true);
    this.clearTimeout = (id: number) => { this.timers.delete(id); };
    this.clearInterval = (id: number) => { this.timers.delete(id); };
  }

  /** Move the fake clock on by ms, running every timer that falls due, in time order. */
  advance(ms: number): void {
    const end = this.clockMs + ms;
    for (;;) {
      let next: [number, { at: number; fn: () => void; every: number | null }] | null = null;
      for (const entry of this.timers) {
        if (entry[1].at <= end && (!next || entry[1].at < next[1].at)) {
          next = entry;
        }
      }
      if (!next) {
        break;
      }
      const [id, timer] = next;
      this.clockMs = timer.at;
      if (timer.every === null) {
        this.timers.delete(id);
      } else {
        timer.at += timer.every;
      }
      timer.fn();
    }
    this.clockMs = end;
  }

  /** How many fake timers are waiting (a test checks that stopped work leaves none behind). */
  pendingTimers(): number {
    return this.timers.size;
  }

  addEventListener(type: string, fn: Listener): void {
    this.listeners.set(type, (this.listeners.get(type) || []).concat(fn));
  }

  /** Deliver one window event (hashchange, message). */
  emit(type: string, data?: unknown): void {
    (this.listeners.get(type) || []).forEach((fn) => fn({ type, target: this.document.documentElement, data }));
    // Every state any test draws is held to the screens' density budget, as long as nothing was clicked, no saved open
    // section came with it, and the panel is the one in view.
    const m = (type === "message" ? data : null) as { type?: string; tab?: string; folds?: Record<string, boolean> } | null;
    if (m?.type === "init" && Object.values(m.folds || {}).some(Boolean)) { this.document.touched = true; }
    const panel = m?.type === "tab" && m.tab && !this.document.touched ? this.document.getElementById("panel-" + m.tab) : null;
    if (panel && !panel.hidden) { checkDensity(m!.tab!, panel); }
  }
}

/** Load scripts into a window context, in order, as the browser does from index.html. */
export function runScripts(win: FakeWindow, files: string[]): void {
  const context = win as unknown as vm.Context;
  win.window = win;
  // Promise, JSON, Set and friends come from the context's own globals; URLSearchParams too.
  win.URLSearchParams = URLSearchParams;
  // Fake timers set by useFakeTimers stay; otherwise the real setTimeout, as before.
  if (typeof win.setTimeout !== "function") {
    win.setTimeout = setTimeout;
  }
  vm.createContext(context);
  for (const file of files) {
    vm.runInContext(fs.readFileSync(file, "utf8"), context, { filename: path.basename(file) });
  }
}

/** Let every pending promise and message settle. */
export async function settle(rounds = 20): Promise<void> {
  for (let i = 0; i < rounds; i++) {
    await new Promise((resolve) => setImmediate(resolve));
  }
}
