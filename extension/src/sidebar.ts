/*
 * The activity-bar sidebar: three tree views (Translate, Check, Setup; W4) drawn from sidebarModel.sidebarState, the
 * problem-count badge on Check, the run's percent badge on Translate while a translation goes or waits paused, and each
 * section's gear (options as checkboxes).
 *
 * W4 (UX redesign 7.1): the Translate section starts with a row per run under way or paused (this window's
 * translation runs and the background helper's jobs), each with its progress words, a child row with the pace, and
 * Pause / Stop / Resume icons that act on that run (package.json view/item/context, by the row's context value). The
 * Translate row carries a play icon only while nothing blocks a run; while something does, it says the first step
 * in a few words. Fix: the blue "next step" dot (a file decoration) was a third signal and is gone.
 *
 * The run panel (owner request): the page's run bar moved here, so the run is in view at all times and the page no
 * longer shifts when a run starts or ends. A run row's children stack what the bar showed on one wide row: a text
 * progress bar with the percent, the start and elapsed times, the pace ("Measuring speed..." until measured), and a
 * paused run's note with a refused Resume's fix. With no run, a neutral "No translation running" line holds the spot.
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

import { BADGE_VIEW, Entry, RunNode, SIDEBAR_CLICK, Section, SidebarState, TRANSLATE_READY_CONTEXT, runContext,
  pickRunNode, runDetails, sectionOptions, sections, sidebarBadges } from "./sidebarModel";
import { RUN_VIEW } from "./screens/protocol";
import { UpdateCard } from "./selfUpdate";
import { Translate } from "./types";

/**
 * One element of a section's tree: an entry, the tool-location item, a run row and its child rows, or the idle line
 * that holds the run's place while nothing translates.
 */
type Node = Entry | "chooseRepo" | "idle" | "update" | RunNode;

/** True for a run row or one of its child rows, as opposed to an entry, the idle line or the tool-location item. */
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
    private readonly state: () => SidebarState | null, private readonly update: () => UpdateCard | null) {}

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

  /**
   * The run row objects of the last top-level getChildren, the very objects VS Code holds. TreeView.reveal finds an
   * element by identity, so revealRun must hand back one of these, not a new object of the same shape.
   */
  private runNodes: RunNode[] = [];

  /**
   * The run row to show for `runId` (Show It, Resume, the status bar, What Is Running): that run's row, else the row of
   * the window run under way, else a paused window run's row. Null when no run row is drawn.
   */
  runNode(runId?: string): RunNode | null {
    return pickRunNode(this.runNodes, runId);
  }

  /**
   * The parent of a row, which TreeView.reveal needs: a run's child row belongs to that run's row (found by run id
   * among the rows drawn last); every other row is top level.
   */
  getParent(node: Node): Node | undefined {
    if (isRunNode(node) && node.kind !== "run") {
      return this.runNodes.find((n) => n.run.id === node.run.id);
    }
    return undefined;
  }

  getChildren(parent?: Node): Node[] {
    // A run row's children are its progress, times, pace and note rows (only those it has); no other row has children.
    if (parent !== undefined) {
      return isRunNode(parent) && parent.kind === "run" ? runDetails(parent.run).map((kind) => ({ kind, run: parent.run })) : [];
    }
    const state = this.state();
    // The run rows lead the Translate section (UX redesign 7.1): "what is translating" is the first thing seen. With
    // no run, a neutral idle line holds that place, so the run's status always has the same spot (owner request: the
    // run panel left the page for the sidebar, to be in view at all times).
    const live = state?.runs || [];
    // Kept for revealRun and getParent: the objects handed to VS Code are the ones it can find again.
    this.runNodes = this.section.id !== "run" ? [] : live.map((run) => ({ kind: "run" as const, run }));
    const runs: Node[] = this.section.id !== "run" ? [] : this.runNodes.length ? this.runNodes : ["idle"];
    // A run of the Translate tab stands in for the Translate row: its click opens the same home.
    const entries = this.section.entries.filter((e) => !(e.tab === "translate" && state?.hideTranslate));
    // The unlocated tool is shown once instead of as repeated notifications. A tool that comes inside the
    // extension is always located, so the item never shows then. It goes last: a first entry asking for a
    // folder read as "choose your project" (owner bug). W4: it moved from Setup to Translate, since Setup is
    // collapsed by default and a warning there would be out of sight.
    if (!this.repoSet() && this.section.id === "run") {
      return [...runs, ...entries, "chooseRepo"];
    }
    // An update of the extension leads the Translate section, so it is seen without opening a screen.
    const update: Node[] = this.section.id === "run" && this.update() ? ["update"] : [];
    return [...update, ...runs, ...entries];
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
    if (node === "update") {
      return this.updateItem();
    }
    if (node === "idle") {
      // Neutral info, not a warning: no status color, no count, no click (style guide 7.11: nothing here to fix).
      const item = new vscode.TreeItem(this.t("No translation running"));
      item.id = `${this.section.id}.idle.${this.generation}`;
      item.iconPath = new vscode.ThemeIcon("circle-outline");
      item.tooltip = this.t("A translation shows its progress, Pause and Stop here while it runs.");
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

  /** The self-update row: its click runs the card's action, or opens the screen whose card says the rest. */
  private updateItem(): vscode.TreeItem {
    const card = this.update();
    // The card can clear between listing the rows and drawing them; the next redraw drops the row.
    const item = new vscode.TreeItem(card?.row.label || "");
    item.id = `${this.section.id}.update.${this.generation}`;
    if (!card) {
      return item;
    }
    item.tooltip = card.text;
    const [icon, color] = card.tone === "busy" ? ["loading~spin", ""] : card.tone === "problem" ? ["error", "editorError.foreground"]
      : card.tone === "ok" ? ["pass", "testing.iconPassed"] : ["warning", "editorWarning.foreground"];
    item.iconPath = new vscode.ThemeIcon(icon, color ? new vscode.ThemeColor(color) : undefined);
    item.command = { command: card.row.command, title: card.row.label };
    return item;
  }

  /**
   * A run row (its label, progress words and icons) or one of its child rows. They open where the run is shown (W7):
   * the home for a translation, a redo or a helper job; the status menu only for a row that names no tab. A paused
   * run's note row with a refusal's fix runs that fix instead.
   */
  private runItem(node: RunNode): vscode.TreeItem {
    const { run } = node;
    // Fix (W7): a helper job's row opened the status menu, a passing list; it now opens the home like a window run.
    const command: vscode.Command = run.tab
      ? { command: "saropaTranslate.openScreen", title: run.label, arguments: [run.tab, undefined, SIDEBAR_CLICK] }
      : { command: "saropaTranslate.statusMenu", title: run.label };
    if (node.kind !== "run") {
      return this.detailItem(node, command);
    }
    // Expanded by default, so the progress, times and pace show without a click; a row with none has no child.
    const details = runDetails(run).length > 0;
    const item = new vscode.TreeItem(run.label, details ? vscode.TreeItemCollapsibleState.Expanded : vscode.TreeItemCollapsibleState.None);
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

  /**
   * One child row of a run: plain text with no icon, so it reads as a further line of that run (a stacked panel for a
   * narrow sidebar, in place of the page's one wide run bar). The one exception is a refused Resume's fix row, whose
   * arrow marks it as a button among the plain lines.
   */
  private detailItem(node: RunNode, open: vscode.Command): vscode.TreeItem {
    const { run } = node;
    const item = new vscode.TreeItem("");
    item.id = `${this.section.id}.${run.id}.${node.kind}.${this.generation}`;
    item.tooltip = run.tooltip;
    item.command = open;
    switch (node.kind) {
      case "bar":
        // A tree row cannot draw a real bar: block characters stand in, the exact percent muted beside them.
        item.label = run.bar?.cells || "";
        item.description = run.bar?.percent;
        // A screen reader hears the percent, not a string of block characters.
        item.accessibilityInformation = { label: this.t("{percent} done", { percent: run.bar?.percent || "" }) };
        break;
      case "times":
        item.label = run.times || "";
        break;
      case "pace":
        item.label = run.pace || "";
        break;
      case "now":
        // The text just translated, as the page's run panel said it: proof the run is alive between percent steps.
        item.label = run.now || "";
        break;
      case "note":
        item.label = run.note || "";
        // A narrow sidebar clips a long note, so its tooltip holds the whole sentence.
        item.tooltip = run.note || run.tooltip;
        break;
      case "noteFix":
        // Fix (review): the refused Resume's fix was the note row's description, clipped after the long note in a
        // narrow sidebar, so the one way to clear the refusal could be cut off. It is now this row, right under the
        // note, labeled with the button's name (style guide 7.11: the fix in the same place as the warning). The
        // tooltip carries the full refusal sentence and the act, since the note row above may be clipped.
        if (run.noteFix) {
          item.label = run.noteFix.label;
          item.iconPath = new vscode.ThemeIcon("arrow-right");
          item.tooltip = [run.note || "", run.noteFix.label].filter(Boolean).join("\n");
          // A tab fix opens that tab, as a sidebar click; a command fix runs its command.
          item.command = run.noteFix.tab
            ? { command: "saropaTranslate.openScreen", title: run.noteFix.label, arguments: [run.noteFix.tab, undefined, SIDEBAR_CLICK] }
            : { command: run.noteFix.command!, title: run.noteFix.label };
        }
        break;
    }
    return item;
  }
}

export class Sidebar {
  private readonly trees: SectionTree[] = [];
  private readonly views: vscode.TreeView<Node>[] = [];
  private state: SidebarState | null = null;
  /** The last state drawn, so progress lines that change nothing do not redraw the trees. */
  private drawn = "";
  /** The last state drawn without its run rows, to tell a run tick (only the runs moved) from any other change. */
  private drawnRest = "";

  constructor(private readonly t: Translate, repoSet: () => boolean, update: () => UpdateCard | null = () => null) {
    for (const section of sections(t)) {
      const tree = new SectionTree(section, t, repoSet, () => this.state, update);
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

  /**
   * Reveal, select and focus a run's row in the Translate view (SectionTree.runNode picks it). Fix (second review):
   * Show It on a paused run's row only focused the view it was clicked in, so nothing visibly happened; selecting the
   * run in the way shows which run it is. False when no run row is drawn or the reveal failed (the tree was redrawn
   * between the lookup and the reveal): the caller then focuses the view instead.
   */
  async revealRun(runId?: string): Promise<boolean> {
    const at = this.trees.findIndex((tree) => tree.id === "run");
    const node = at < 0 ? null : this.trees[at].runNode(runId);
    if (!node) {
      return false;
    }
    try {
      await this.views[at].reveal(node, { select: true, focus: true, expand: true });
      return true;
    } catch {
      // A run tick redrew the tree under new row objects; the view is still the place to look.
      return false;
    }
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

  /**
   * Take a new state: the entries, the run rows, the Check badge and the Translate view's run badge. While a run goes its elapsed time
   * changes every second; when only the run rows changed, only the Translate section is redrawn, so the Check and Setup
   * trees (and any tooltip open on them) are left alone.
   */
  update(state: SidebarState): void {
    const next = JSON.stringify(state);
    if (next === this.drawn) {
      return;
    }
    const rest = JSON.stringify({ ...state, runs: [] });
    const runsOnly = rest === this.drawnRest;
    this.drawn = next;
    this.drawnRest = rest;
    this.state = state;
    // Both badges from one pure rule (sidebarBadges): VS Code adds the view badges of one container on the activity-bar
    // icon, so the problem count steps aside while a run's percent shows and returns when the run badge clears. Set on
    // every update, the run ticks included, so the percent moves with the run. The badge option is already applied:
    // state.badge is null when it is off.
    const badges = sidebarBadges(state.badge, state.runs, this.t);
    const view = this.views[sections(this.t).findIndex((s) => s.view === BADGE_VIEW)];
    if (view) {
      view.badge = badges.check;
    }
    const runView = this.views[sections(this.t).findIndex((s) => s.view === RUN_VIEW)];
    if (runView) {
      runView.badge = badges.run;
    }
    if (runsOnly) {
      this.trees.find((tree) => tree.id === "run")?.refresh();
      return;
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
