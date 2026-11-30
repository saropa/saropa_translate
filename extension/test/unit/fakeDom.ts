/*
 * A small DOM for running the shared dashboard pages in Node (WS13 tests for tasks 2, 3, 4 and 7).
 *
 * Why not a browser or jsdom: the owner allowed four dev packages, and the pages use a small part of
 * the DOM (ui.js builds nodes with createElement and textContent only). This fake has exactly that
 * part, so a page that starts to need more fails here loudly instead of passing by accident.
 * Real rendering in VS Code is the LOCAL screenshot check (task 6, bugs/human/).
 */
import * as fs from "fs";
import * as path from "path";
import * as vm from "vm";

type Listener = (event: FakeEvent) => void;

/** The event object handlers receive. */
export interface FakeEvent {
  type: string;
  target: FakeNode;
  data?: unknown;
}

/** Text and element nodes share this base. */
export class FakeNode {
  parentNode: FakeElement | null = null;
  constructor(readonly nodeType: number) {}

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
  children: FakeNode[] = [];
  readonly attributes = new Map<string, string>();
  private readonly listeners = new Map<string, Listener[]>();
  /** Live form state (the attribute is only the initial value, as in a browser). */
  private valueState: string | null = null;
  private checkedState: boolean | null = null;
  focused = false;
  /** The style object (CSSOM): the components set bar widths through it, which the page policy allows. */
  readonly styles = new Map<string, string>();
  readonly style = { setProperty: (name: string, value: string): void => { this.styles.set(name, value); } };
  readonly dataset: Record<string, string>;
  readonly classList: { add(c: string): void; remove(c: string): void; toggle(c: string, on?: boolean): boolean; contains(c: string): boolean };

  constructor(readonly tagName: string, readonly ownerDocument: FakeDocument) {
    super(1);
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

  get textContent(): string {
    return this.children.map((c) => c.textContent).join("");
  }

  set textContent(text: string) {
    this.replaceChildren(this.ownerDocument.createTextNode(String(text)));
  }

  appendChild<T extends FakeNode>(child: T): T {
    child.remove();
    child.parentNode = this;
    this.children.push(child);
    return child;
  }

  replaceChildren(...nodes: (FakeNode | string)[]): void {
    this.children.forEach((c) => { c.parentNode = null; });
    this.children = [];
    nodes.forEach((n) => this.appendChild(typeof n === "string" ? this.ownerDocument.createTextNode(n) : n));
  }

  addEventListener(type: string, fn: Listener): void {
    this.listeners.set(type, (this.listeners.get(type) || []).concat(fn));
  }

  /** Run this element's handlers for one event. */
  dispatch(type: string): void {
    (this.listeners.get(type) || []).forEach((fn) => fn({ type, target: this }));
  }

  /** A click, as a user makes it: nothing happens on a disabled control. */
  click(): void {
    if (!this.disabled) {
      this.dispatch("click");
    }
  }

  focus(): void {
    this.focused = true;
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

  /** Only tag-name selectors: the one form app.js uses (nav "a"). */
  querySelectorAll(selector: string): FakeElement[] {
    if (!/^[a-z]+$/.test(selector)) {
      throw new Error("fake DOM: unsupported selector " + selector);
    }
    return this.findAll((el) => el.tagName === selector);
  }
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

  constructor() {
    this.documentElement = new FakeElement("html", this);
    this.body = new FakeElement("body", this);
    this.documentElement.appendChild(this.body);
  }

  createElement(tag: string): FakeElement {
    return new FakeElement(tag.toLowerCase(), this);
  }

  createTextNode(text: string): FakeText {
    return new FakeText(text);
  }

  getElementById(id: string): FakeElement | null {
    return this.documentElement.findAll((el) => el.id === id)[0] || null;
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

  addEventListener(type: string, fn: Listener): void {
    this.listeners.set(type, (this.listeners.get(type) || []).concat(fn));
  }

  /** Deliver one window event (hashchange, message). */
  emit(type: string, data?: unknown): void {
    (this.listeners.get(type) || []).forEach((fn) => fn({ type, target: this.document.documentElement, data }));
  }
}

/** Load scripts into a window context, in order, as the browser does from index.html. */
export function runScripts(win: FakeWindow, files: string[]): void {
  const context = win as unknown as vm.Context;
  win.window = win;
  // Promise, JSON, Set and friends come from the context's own globals; URLSearchParams too.
  win.URLSearchParams = URLSearchParams;
  win.setTimeout = setTimeout;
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
