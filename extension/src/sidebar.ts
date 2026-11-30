/*
 * The activity-bar sidebar: three tree views (Setup, Audit, Run) from sidebarModel.sections, the
 * problem-count badge on Audit, and each section's gear (options as checkboxes).
 *
 * The gear opens a multi-select quick pick: VS Code title-bar menus cannot show a checkmark next to
 * an extension command, and a quick pick with checkboxes is the native control that shows every
 * option's state at once. Each option is a real extension setting (package.json configuration),
 * saved in the user settings so it persists across windows.
 */
import * as vscode from "vscode";

import { PageId } from "./pageSpecs";
import { BADGE_VIEW, Entry, Section, badgeFor, sectionOptions, sections } from "./sidebarModel";
import { Translate } from "./types";

/** One section's tree: its entries, plus a tool-location item while the tool is not located. */
class SectionTree implements vscode.TreeDataProvider<Entry | "chooseRepo"> {
  private readonly changed = new vscode.EventEmitter<void>();
  readonly onDidChangeTreeData = this.changed.event;

  constructor(private readonly section: Section, private readonly t: Translate, private readonly repoSet: () => boolean,
    private readonly project: () => string) {}

  /** Redraw (the folder was set or cleared). */
  refresh(): void {
    this.changed.fire();
  }

  getChildren(): (Entry | "chooseRepo")[] {
    // The unlocated tool is shown once, in Setup, instead of as repeated notifications. It goes last:
    // the first entry is the current project (owner bug: a first entry asking for a folder read as
    // "choose your project").
    if (!this.repoSet() && this.section.id === "setup") {
      return [...this.section.entries, "chooseRepo"];
    }
    return this.section.entries;
  }

  getTreeItem(entry: Entry | "chooseRepo"): vscode.TreeItem {
    if (entry === "chooseRepo") {
      const item = new vscode.TreeItem(this.t("Set the translation tool location"));
      item.iconPath = new vscode.ThemeIcon("warning");
      item.tooltip = this.t("The Saropa Translate tool is not located yet. This is the tool's own folder, not your project.");
      item.command = { command: "saropaTranslate.chooseRepoFolder", title: this.t("Set the translation tool location") };
      return item;
    }
    const item = new vscode.TreeItem(entry.label);
    item.iconPath = new vscode.ThemeIcon(entry.icon);
    // The Project entry shows which project this window is on.
    if (entry.page === "project") {
      item.description = this.project();
    }
    item.command = { command: "saropaTranslate.openPage", title: entry.label, arguments: [entry.page] };
    return item;
  }
}

export class Sidebar {
  private readonly trees: SectionTree[] = [];
  private readonly views: vscode.TreeView<Entry | "chooseRepo">[] = [];

  constructor(private readonly t: Translate, repoSet: () => boolean, project: () => string) {
    for (const section of sections(t)) {
      const tree = new SectionTree(section, t, repoSet, project);
      this.trees.push(tree);
      this.views.push(vscode.window.createTreeView(section.view, { treeDataProvider: tree }));
    }
  }

  /** The disposables VS Code must release on deactivation. */
  get disposables(): vscode.Disposable[] {
    return this.views;
  }

  /** Redraw every section. */
  refresh(): void {
    this.trees.forEach((tree) => tree.refresh());
  }

  /** Set the problem-count badge on the Audit section (the only badge). */
  setProblems(count: number | null, enabled: boolean): void {
    const view = this.views[sections(this.t).findIndex((s) => s.view === BADGE_VIEW)];
    if (view) {
      view.badge = badgeFor(count, enabled, this.t);
    }
  }

  /** The gear of one section: its options as checkboxes; the ticks are saved as settings. */
  async options(sectionId: Section["id"], config: () => vscode.WorkspaceConfiguration): Promise<void> {
    const opts = sectionOptions(this.t)[sectionId];
    const c = config();
    const items = opts.map((o) => ({ label: o.label, picked: c.get<boolean>(o.key, o.def), option: o }));
    const title = sections(this.t).find((s) => s.id === sectionId)?.title || "";
    const picked = await vscode.window.showQuickPick(items, { canPickMany: true, title: this.t("{section} options", { section: title }),
      placeHolder: this.t("Tick the options to turn on") });
    // Escape keeps every option as it was, and says so.
    if (!picked) {
      void vscode.window.showInformationMessage(this.t("Cancelled; nothing changed."));
      return;
    }
    const on = new Set(picked.map((p) => p.option.key));
    let changes = 0;
    for (const o of opts) {
      const want = on.has(o.key);
      // Only changed options are written, so an untouched default stays a default.
      if (c.get<boolean>(o.key, o.def) !== want) {
        await c.update(o.key, want, vscode.ConfigurationTarget.Global);
        changes += 1;
      }
    }
    void vscode.window.showInformationMessage(changes ? this.t("{count} options saved.", { count: changes })
      : this.t("No option changed."));
  }
}

/** Every page id the open-page command accepts. */
export const PAGE_IDS: readonly PageId[] = ["projects", "tool", "project", "engines", "settings", "overview", "problems", "reports",
  "translate", "review", "benchmark"];
