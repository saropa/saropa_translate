/*
 * The activity-bar sidebar: three tree views (Translate, Check, Setup; W4) drawn from sidebarModel.sidebarState, the
 * problem-count badge on Check, and each section's gear (options as checkboxes).
 *
 * W4 (UX redesign 7.1): the Translate section starts with a row per run under way or paused (this window's
 * translation runs and the background helper's jobs), each with its progress words, a child row with the pace, and
 * Pause / Stop / Resume icons that act on that run (package.json view/item/context, by the row's context value). The
 * Translate row carries a play icon only while nothing blocks a run; while something does, it says the first step
 * in a few words. Fix: the blue "next step" dot (a file decoration) was a third signal and is gone.
 *
 * After a click the row's selection is cleared (reveal-then-refresh, UI plan 4.1): the screen opens first,
 * then the tree is redrawn under new item ids, which VS Code treats as new rows with no selection. Before,
 * the clicked row stayed highlighted beside the focused one in the next section, so two rows looked active.
 *
 * The gear opens a multi-select quick pick: VS Code title-bar menus cannot show a checkmark next to
 * an extension command, and a quick pick with checkboxes is the native control that shows every
 * option's state at once. Each option is a real extension setting (package.json configuration),
 * saved in the user settings so it persists across windows.
 */
import * as vscode from "vscode";

import { BADGE_VIEW, Entry, RunNode, SIDEBAR_CLICK, Section, SidebarState, TRANSLATE_READY_CONTEXT, badgeFor, runContext,
  sectionOptions, sections } from "./sidebarModel";
import { Translate } from "./types";

/** One element of a section's tree: an entry, the tool-location item, or a run row and its pace row. */
type Node = Entry | "chooseRepo" | RunNode;

/** True for a run row or its pace row, as opposed to an entry or the tool-location item. */
function isRunNode(node: Node): node is RunNode {
  return typeof node === "object" && "kind" in node;
}

/** One section's tree: its run rows (Translate only), its entries, plus a tool-location item while the tool is not located. */
class SectionTree implements vscode.TreeDataProvider<Node> {
  private readonly changed = new vscode.EventEmitter<void>();
  readonly onDidChangeTreeData = this.changed.event;
  /**
   * Part of every item id. Raised to clear the selection: rows under new ids are new rows to VS Code, which
   * has no API to deselect a tree row.
   */
  private generation = 0;

  constructor(private readonly section: Section, private readonly t: Translate, private readonly repoSet: () => boolean,
    private readonly state: () => SidebarState | null) {}

  /** Redraw (a check ended, a run started, the folder was set or cleared). */
  refresh(): void {
    this.changed.fire();
  }

  /**
   * W8: whether `node` is this tree's own entry object for `tab` (compared by identity, not by shape), so a command
   * can tell a click on its row from a call that only copies the row's fields.
   */
  owns(node: unknown, tab: Entry["tab"]): boolean {
    return this.section.entries.some((e) => e === node && e.tab === tab);
  }

  /** Redraw under new item ids, which drops the selection (and keeps every row's look). */
  clearSelection(): void {
    this.generation += 1;
    this.changed.fire();
  }

  getChildren(parent?: Node): Node[] {
    // A run row's one child is its pace line; no other row has children.
    if (parent !== undefined) {
      return isRunNode(parent) && parent.kind === "run" && parent.run.pace ? [{ kind: "pace", run: parent.run }] : [];
    }
    const state = this.state();
    // The run rows lead the Translate section (UX redesign 7.1): "what is translating" is the first thing seen.
    const runs: Node[] = this.section.id === "run" ? (state?.runs || []).map((run) => ({ kind: "run" as const, run })) : [];
    // A run of the Translate tab stands in for the Translate row: its click opens the same home.
    const entries = this.section.entries.filter((e) => !(e.tab === "translate" && state?.hideTranslate));
    // The unlocated tool is shown once instead of as repeated notifications. A tool that comes inside the
    // extension is always located, so the item never shows then. It goes last: a first entry asking for a
    // folder read as "choose your project" (owner bug). W4: it moved from Setup to Translate, since Setup is
    // collapsed by default and a warning there would be out of sight.
    if (!this.repoSet() && this.section.id === "run") {
      return [...runs, ...entries, "chooseRepo"];
    }
    return [...runs, ...entries];
  }

  getTreeItem(node: Node): vscode.TreeItem {
    if (node === "chooseRepo") {
      const item = new vscode.TreeItem(this.t("Set the translation tool location"));
      item.id = `${this.section.id}.chooseRepo.${this.generation}`;
      item.iconPath = new vscode.ThemeIcon("warning", new vscode.ThemeColor("editorWarning.foreground"));
      item.tooltip = this.t("The Saropa Translate tool is not located yet. This is the tool's own folder, not your project.");
      item.command = { command: "saropaTranslate.chooseRepoFolder", title: this.t("Set the translation tool location") };
      return item;
    }
    if (isRunNode(node)) {
      return this.runItem(node);
    }
    const entry = node;
    const state = this.state()?.entries[entry.tab];
    const item = new vscode.TreeItem(entry.label);
    // The generation in the id is what clearSelection changes.
    item.id = `${this.section.id}.${entry.tab}.${this.generation}`;
    // A status replaces the entry's icon with the matching colored codicon (style guide 5.4).
    item.iconPath = new vscode.ThemeIcon(state?.icon || entry.icon, state?.color ? new vscode.ThemeColor(state.color) : undefined);
    // The only extra text on an entry is a number that asks for attention, or (Translate, W4) the first blocked
    // step in a few words, whose fix is on the home the click opens.
    item.description = state?.blocked || state?.count || undefined;
    item.tooltip = state?.tooltip || entry.label;
    // Only the ready Translate row offers its play icon (package.json view/item/context reads this value).
    if (state?.play) {
      item.contextValue = TRANSLATE_READY_CONTEXT;
    }
    // The third argument tells openScreen the click came from here, so it clears this selection after
    // the screen opens. The second (a row to select on the tab) is empty: a sidebar row opens the tab only.
    item.command = { command: "saropaTranslate.openScreen", title: entry.label, arguments: [entry.tab, undefined, SIDEBAR_CLICK] };
    return item;
  }

  /**
   * A run row (its label, progress words and icons) or its pace row. Both open where the run is shown (W7): the home's
   * run panel for a translation, a redo or a helper job; the status menu only for a row that names no tab.
   */
  private runItem(node: RunNode): vscode.TreeItem {
    const { run } = node;
    // Fix (W7): a helper job's row opened the status menu, a passing list; it now opens the home like a window run.
    const command: vscode.Command = run.tab
      ? { command: "saropaTranslate.openScreen", title: run.label, arguments: [run.tab, undefined, SIDEBAR_CLICK] }
      : { command: "saropaTranslate.statusMenu", title: run.label };
    if (node.kind === "pace") {
      // The pace sits under its run as plain text: no icon, so it reads as a second line of that row.
      const item = new vscode.TreeItem(run.pace || "");
      item.id = `${this.section.id}.${run.id}.pace.${this.generation}`;
      item.tooltip = run.tooltip;
      item.command = command;
      return item;
    }
    // Expanded by default, so the pace shows without a click; a row with no pace yet has no child.
    const item = new vscode.TreeItem(run.label, run.pace ? vscode.TreeItemCollapsibleState.Expanded : vscode.TreeItemCollapsibleState.None);
    item.id = `${this.section.id}.${run.id}.${this.generation}`;
    item.description = run.description;
    item.tooltip = run.tooltip;
    // A running run spins; a paused one shows the pause icon (style guide 5.4: the icon is the state).
    item.iconPath = new vscode.ThemeIcon(run.phase === "paused" ? "debug-pause" : "loading~spin");
    // The row's icons (Pause, Stop, Resume) are chosen by this value in package.json.
    item.contextValue = runContext(run);
    item.command = command;
    return item;
  }
}

export class Sidebar {
  private readonly trees: SectionTree[] = [];
  private readonly views: vscode.TreeView<Node>[] = [];
  private state: SidebarState | null = null;
  /** The last state drawn, so progress lines that change nothing do not redraw the trees. */
  private drawn = "";

  constructor(private readonly t: Translate, repoSet: () => boolean) {
    for (const section of sections(t)) {
      const tree = new SectionTree(section, t, repoSet, () => this.state);
      this.trees.push(tree);
      this.views.push(vscode.window.createTreeView(section.view, { treeDataProvider: tree }));
    }
  }

  /** The disposables VS Code must release on deactivation. */
  get disposables(): vscode.Disposable[] {
    return [...this.views];
  }

  /**
   * W8 (owner decision D5): true when `arg` is the Translate row this sidebar drew, with its play icon showing now.
   * VS Code hands an inline icon's command the row's own element, the very object getChildren returned, so only a
   * click on that icon passes this test: the Command Palette passes nothing, and another extension or a script
   * cannot get hold of the element. Only then is the command a person's click that may start a run.
   */
  isPlayRow(arg: unknown): boolean {
    return !!arg && typeof arg === "object" && !!this.state?.entries.translate?.play
      && this.trees.some((tree) => tree.owns(arg, "translate"));
  }

  /** Redraw every section. */
  refresh(): void {
    this.trees.forEach((tree) => tree.refresh());
  }

  /**
   * After a sidebar click opened its screen: clear the selection of every section, so only the screen shows
   * what is open. Every tree is redrawn, not only views whose `selection` lists a row: the selection reaches
   * the extension as a separate event that may arrive after the click's command, so it cannot be trusted
   * here. The window draws the selection before it runs the command, so this redraw always lands after it.
   */
  clearSelection(): void {
    this.trees.forEach((tree) => tree.clearSelection());
  }

  /** Take a new state: the entries, the run rows and the Check badge (the only badge). */
  update(state: SidebarState): void {
    const next = JSON.stringify(state);
    if (next === this.drawn) {
      return;
    }
    this.drawn = next;
    this.state = state;
    const view = this.views[sections(this.t).findIndex((s) => s.view === BADGE_VIEW)];
    if (view) {
      // The badge option is already applied: state.badge is null when it is off.
      view.badge = badgeFor(state.badge, true, this.t);
    }
    this.refresh();
  }

  /** The gear of one section: its options as checkboxes; the ticks are saved as settings. */
  async options(sectionId: Section["id"], config: () => vscode.WorkspaceConfiguration, developerByFolder: boolean): Promise<void> {
    const opts = sectionOptions(this.t)[sectionId];
    const c = config();
    // Developer functions are also on by themselves while the open folder is the tool.
    const auto = (key: string) => key === "setup.developerFunctions" && developerByFolder;
    const items = opts.map((o) => ({ label: o.label, option: o,
      picked: !o.disabled && (auto(o.key) || c.get<boolean>(o.key, o.def)),
      description: o.disabled || (auto(o.key) ? this.t("On while the tool's own folder is open") : undefined) }));
    const title = sections(this.t).find((s) => s.id === sectionId)?.title || "";
    const picked = await vscode.window.showQuickPick(items, { canPickMany: true, title: this.t("{section} options", { section: title }),
      placeHolder: this.t("Tick the options to turn on") });
    // Escape keeps every option as it was, and says so.
    if (!picked) {
      vscode.window.setStatusBarMessage(this.t("Cancelled; nothing changed."), 4000);
      return;
    }
    const on = new Set(picked.map((p) => p.option.key));
    let changes = 0;
    for (const o of opts) {
      // An option that is not available, or on by itself, is never written from its tick.
      if (o.disabled || auto(o.key)) {
        continue;
      }
      const want = on.has(o.key);
      // Only changed options are written, so an untouched default stays a default.
      if (c.get<boolean>(o.key, o.def) !== want) {
        await c.update(o.key, want, vscode.ConfigurationTarget.Global);
        changes += 1;
      }
    }
    // A status bar line, not a pop-up: the result of a routine change.
    vscode.window.setStatusBarMessage(changes ? this.t("Options saved: {count}", { count: changes })
      : this.t("No option changed."), 4000);
  }
}
