/*
 * The dashboard webview panel (WS13 task 2): one panel that shows the shared WS08 pages, answered
 * through the bridge. The panel is rebuilt when the backend changes between live (daemon) and read
 * only, because the pages read transport.live once at boot.
 */
import * as crypto from "crypto";
import * as fs from "fs";
import * as path from "path";
import * as vscode from "vscode";

import { Bridge } from "./bridge";
import { Translate } from "./types";
import { buildHtml, makeNonce } from "./webviewHtml";

export class DashboardPanel {
  private panel: vscode.WebviewPanel | null = null;
  private bridge: Bridge | null = null;
  /** The current project's name, the default of the pages' project filters ("" for none). */
  private project = "";

  constructor(private readonly extensionUri: vscode.Uri, private readonly t: Translate) {}

  /** True while the panel is open. */
  get open(): boolean {
    return this.panel !== null;
  }

  /** Show the panel with this bridge (a new bridge reloads the pages), then open a route. */
  show(dashboard: string, bridge: Bridge, route?: string, project = ""): void {
    this.project = project;
    const dashboardUri = vscode.Uri.file(dashboard);
    const media = vscode.Uri.joinPath(this.extensionUri, "media");
    if (!this.panel) {
      this.panel = vscode.window.createWebviewPanel("saropaTranslate.dashboard", this.t("Saropa: {page}", { page: this.t("Dashboard") }),
        vscode.ViewColumn.Active, {
          enableScripts: true,
          // The pages and the transport only; nothing else on disk is reachable from the webview.
          localResourceRoots: [dashboardUri, media],
          enableCommandUris: false,
          enableForms: false,
        });
      this.panel.onDidDispose(() => { this.panel = null; this.bridge = null; });
      this.panel.webview.onDidReceiveMessage((message: unknown) => this.answer(message));
    } else {
      this.panel.reveal();
    }
    // A different bridge means a different mode or backend: reload the pages so they see it.
    if (bridge !== this.bridge) {
      this.bridge = bridge;
      this.panel.webview.html = this.html(dashboard, bridge.live);
    }
    // A page that was already loaded learns the current project here.
    this.setProject(project);
    if (route) {
      void this.panel.webview.postMessage({ type: "navigate", route });
    }
  }

  /** Tell an open dashboard the current project; it applies from the next page it draws. */
  setProject(name: string): void {
    this.project = name;
    void this.panel?.webview.postMessage({ type: "project", name });
  }

  /** Close the panel (extension deactivation). */
  dispose(): void {
    this.panel?.dispose();
  }

  /** Answer one message from the webview through the current bridge. */
  private async answer(message: unknown): Promise<void> {
    const bridge = this.bridge;
    const panel = this.panel;
    if (!bridge || !panel) {
      return;
    }
    const reply = await bridge.handle(message);
    // A reply for a panel that was closed or reloaded meanwhile has nobody to go to.
    if (reply && panel === this.panel && bridge === this.bridge) {
      void panel.webview.postMessage(reply);
    }
  }

  /** The page HTML for this load. */
  private html(dashboard: string, live: boolean): string {
    const webview = this.panel!.webview;
    const index = fs.readFileSync(path.join(dashboard, "index.html"), "utf8");
    return buildHtml(index, {
      asUri: (rel) => webview.asWebviewUri(vscode.Uri.file(path.join(dashboard, ...rel.split("/")))).toString(),
      transportUri: webview.asWebviewUri(vscode.Uri.joinPath(this.extensionUri, "media", "webviewTransport.js")).toString(),
      cspSource: webview.cspSource,
      nonce: makeNonce(crypto.randomBytes),
      live,
      lang: vscode.env.language,
      project: this.project,
    });
  }
}
