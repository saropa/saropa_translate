/*
 * The activity-bar sidebar: three tree views (Translate, Check, Setup; W4) drawn from sidebarModel.sidebarState, the
 * problem-count badge on Check, and each section's gear (options as checkboxes).
 *
 * Activity plan surface 2: the Translate section no longer draws run rows, a run badge or an idle line. Its second row (after the Translate home, protocol.SECTION_TABS order)
 * is Activity, the one list of what runs and waits, which spins while anything runs. The Translate row carries a play
 * icon only while nothing blocks a run; while something does, it says the first step in a few words.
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

import { OPEN_PATH_COMMAND, targetCommands, tooltipMarkdown } from "./pathLinks";
import { BADGE_VIEW, Entry, SIDEBAR_CLICK, Section, SidebarState, TRANSLATE_READY_CONTEXT, badgeFor, sectionOptions, sections } from "./sidebarModel";
import { Translate } from "./types";

/** One element of a section's tree: an entry, or the tool-location item. */
type Node = Entry | "chooseRepo";

/**
 * A tooltip for a sidebar row or the status bar item: the words as they are, or, when they name a file or folder,
 * Markdown with that path as a link (style guide 7.15). Trusted for the one open command only.
 */
export function linkedTooltip(text: string, folder: string | null): string | vscode.MarkdownString {
  const markdown = tooltipMarkdown(text, folder);
  if (markdown === null) {
    return text;
  }
  const tooltip = new vscode.MarkdownString(markdown);
  // The screen and log links of a message (pathLinks.targetCommands) run too; they open a screen or a log and change nothing.
  tooltip.isTrusted = { enabledCommands: [OPEN_PATH_COMMAND, ...targetCommands()] };
  return tooltip;
}

/** One section's tree: its entries, plus a tool-location item while the tool is not located. */
class SectionTree implements vscode.TreeDataProvider<Node> {
  private readonly changed = new vscode.EventEmitter<void>();
  readonly onDidChangeTreeData = this.changed.event;
  /**
   * Part of every item id. Raised to clear the selection: rows under new ids are new rows to VS Code, which
   * has no API to deselect a tree row.
   */
  private generation = 0;

  constructor(private readonly section: Section, private readonly t: Translate, private readonly repoSet: () => boolean,
    private readonly state: () => SidebarState | null, private readonly folder: () => string | null) {}

  /** The section this tree draws ("run" is Translate), so a run tick can redraw that one tree alone. */
  get id(): Section["id"] {
    return this.section.id;
  }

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
    // No row has children.
    if (parent !== undefined) {
      return [];
    }
    const entries = this.section.entries;
    // The unlocated tool is shown once instead of as repeated notifications. A tool that comes inside the
    // extension is always located, so the item never shows then. It goes last: a first entry asking for a
    // folder read as "choose your project" (owner bug). W4: it moved from Setup to Translate, since Setup is
    // collapsed by default and a warning there would be out of sight.
    if (!this.repoSet() && this.section.id === "run") {
      return [...entries, "chooseRepo"];
    }
    return [...entries];
  }

  getTreeItem(node: Node): vscode.TreeItem {
    const item = this.treeItem(node);
    // Every row's tooltip passes through one place, so a path named in any of them can be clicked.
    if (typeof item.tooltip === "string") {
      item.tooltip = linkedTooltip(item.tooltip, this.folder());
    }
    return item;
  }

  /** The row for one node, its tooltip still plain words. */
  private treeItem(node: Node): vscode.TreeItem {
    if (node === "chooseRepo") {
      const item = new vscode.TreeItem(this.t("Set the translation tool location"));
      item.id = `${this.section.id}.chooseRepo.${this.generation}`;
      item.iconPath = new vscode.ThemeIcon("warning", new vscode.ThemeColor("editorWarning.foreground"));
      item.tooltip = this.t("The Saropa Translate tool is not located yet. This is the tool's own folder, not your project.");
      item.command = { command: "saropaTranslate.chooseRepoFolder", title: this.t("Set the translation tool location") };
      return item;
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

}

export class Sidebar {
  private readonly trees: SectionTree[] = [];
  private readonly views: vscode.TreeView<Node>[] = [];
  private state: SidebarState | null = null;
  /** The last state drawn, so progress lines that change nothing do not redraw the trees. */
  private drawn = "";

  /** `folder` is the open project, against which a tooltip's project-relative paths are looked up. */
  constructor(private readonly t: Translate, repoSet: () => boolean, folder: () => string | null) {
    for (const section of sections(t)) {
      const tree = new SectionTree(section, t, repoSet, () => this.state, folder);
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

  /** Take a new state: the entries and the Check badge. A state that changes nothing redraws nothing. */
  update(state: SidebarState): void {
    const next = JSON.stringify(state);
    if (next === this.drawn) {
      return;
    }
    this.drawn = next;
    this.state = state;
    // The problem count on the Check view; the badge option is already applied (state.badge is null when it is off).
    const view = this.views[sections(this.t).findIndex((s) => s.view === BADGE_VIEW)];
    if (view) {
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
