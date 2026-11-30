/*
 * The activity-bar sidebar: three tree views (Setup, Audit, Run) drawn from sidebarModel.sidebarState,
 * the problem-count badge on Audit, the blue "start here" dot on Overview, and each section's gear
 * (options as checkboxes).
 *
 * The gear opens a multi-select quick pick: VS Code title-bar menus cannot show a checkmark next to
 * an extension command, and a quick pick with checkboxes is the native control that shows every
 * option's state at once. Each option is a real extension setting (package.json configuration),
 * saved in the user settings so it persists across windows.
 */
import * as vscode from "vscode";

import { PageId } from "./pageSpecs";
import { TabId } from "./screens/protocol";
import { BADGE_VIEW, Entry, Section, SidebarState, badgeFor, sectionOptions, sections } from "./sidebarModel";
import { Translate } from "./types";

/** The URI scheme of the one entry that carries a decoration (the blue dot). */
const DOT_SCHEME = "saropa-translate-entry";

/** One section's tree: its entries, plus a tool-location item while the tool is not located. */
class SectionTree implements vscode.TreeDataProvider<Entry | "chooseRepo"> {
  private readonly changed = new vscode.EventEmitter<void>();
  readonly onDidChangeTreeData = this.changed.event;

  constructor(private readonly section: Section, private readonly t: Translate, private readonly repoSet: () => boolean,
    private readonly state: () => SidebarState | null) {}

  /** Redraw (a check ended, a run started, the folder was set or cleared). */
  refresh(): void {
    this.changed.fire();
  }

  getChildren(): (Entry | "chooseRepo")[] {
    // The unlocated tool is shown once, in Setup, instead of as repeated notifications. A tool that
    // comes inside the extension is always located, so the item never shows then. It goes last: a
    // first entry asking for a folder read as "choose your project" (owner bug).
    if (!this.repoSet() && this.section.id === "setup") {
      return [...this.section.entries, "chooseRepo"];
    }
    return this.section.entries;
  }

  getTreeItem(entry: Entry | "chooseRepo"): vscode.TreeItem {
    if (entry === "chooseRepo") {
      const item = new vscode.TreeItem(this.t("Set the translation tool location"));
      item.iconPath = new vscode.ThemeIcon("warning", new vscode.ThemeColor("editorWarning.foreground"));
      item.tooltip = this.t("The Saropa Translate tool is not located yet. This is the tool's own folder, not your project.");
      item.command = { command: "saropaTranslate.chooseRepoFolder", title: this.t("Set the translation tool location") };
      return item;
    }
    const state = this.state()?.entries[entry.tab];
    const item = new vscode.TreeItem(entry.label);
    // A status replaces the entry's icon with the matching colored codicon (style guide 5.4).
    item.iconPath = new vscode.ThemeIcon(state?.icon || entry.icon, state?.color ? new vscode.ThemeColor(state.color) : undefined);
    // The only extra text on an entry is a number that asks for attention.
    item.description = state?.count || undefined;
    item.tooltip = state?.tooltip || entry.label;
    // Only the dotted entry gets a URI, so no other row is decorated.
    if (state?.dot) {
      item.resourceUri = vscode.Uri.from({ scheme: DOT_SCHEME, path: `/${entry.tab}` });
    }
    item.command = { command: "saropaTranslate.openScreen", title: entry.label, arguments: [entry.tab] };
    return item;
  }
}

export class Sidebar {
  private readonly trees: SectionTree[] = [];
  private readonly views: vscode.TreeView<Entry | "chooseRepo">[] = [];
  private readonly decorated = new vscode.EventEmitter<vscode.Uri | undefined>();
  private readonly decorations: vscode.Disposable;
  private state: SidebarState | null = null;
  /** The last state drawn, so progress lines that change nothing do not redraw the trees. */
  private drawn = "";

  constructor(private readonly t: Translate, repoSet: () => boolean) {
    for (const section of sections(t)) {
      const tree = new SectionTree(section, t, repoSet, () => this.state);
      this.trees.push(tree);
      this.views.push(vscode.window.createTreeView(section.view, { treeDataProvider: tree }));
    }
    // The dot is a file decoration: the one native way to mark a tree row on its right.
    this.decorations = vscode.window.registerFileDecorationProvider({
      onDidChangeFileDecorations: this.decorated.event,
      provideFileDecoration: (uri) => {
        if (uri.scheme !== DOT_SCHEME || !this.state?.entries[uri.path.slice(1) as TabId]?.dot) {
          return undefined;
        }
        return new vscode.FileDecoration("●", this.t("Start here."), new vscode.ThemeColor("charts.blue"));
      },
    });
  }

  /** The disposables VS Code must release on deactivation. */
  get disposables(): vscode.Disposable[] {
    return [...this.views, this.decorations, this.decorated];
  }

  /** Redraw every section. */
  refresh(): void {
    this.trees.forEach((tree) => tree.refresh());
    this.decorated.fire(undefined);
  }

  /** Take a new state: the entries and the Audit badge (the only badge). */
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

/** Every old page id the open-page command accepts (the old pages go in Wave 4). */
export const PAGE_IDS: readonly PageId[] = ["projects", "tool", "project", "engines", "settings", "overview", "problems", "reports",
  "translate", "review", "benchmark"];
