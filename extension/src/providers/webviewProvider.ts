import * as vscode from "vscode";
import { AnalysisStateService } from "../services/analysisStateService";
import { DependencyDoctorController } from "../services/controller";
import { parseWebviewMessage } from "../types/messages";
import { VIEW_IDS } from "../utils/constants";
import { logger } from "../utils/logger";
import { getWebviewHtml } from "../utils/webviewUtils";

export class GraphPanelProvider implements vscode.Disposable {
  private panel: vscode.WebviewPanel | undefined;
  private readonly disposables: vscode.Disposable[] = [];

  constructor(
    private readonly extensionUri: vscode.Uri,
    private readonly state: AnalysisStateService,
    private readonly controller: DependencyDoctorController,
  ) {
    this.disposables.push(
      this.state.onDidChange((snapshot) => {
        this.postState(snapshot);
      }),
    );
  }

  public dispose(): void {
    this.panel?.dispose();
    for (const d of this.disposables) {
      d.dispose();
    }
  }

  public openOrReveal(): void {
    if (this.panel) {
      this.panel.reveal(vscode.ViewColumn.One);
      this.postState(this.state.getSnapshot());
      return;
    }

    const panel = vscode.window.createWebviewPanel(
      VIEW_IDS.GRAPH_PANEL,
      "Dependency Doctor: Dependency Graph",
      vscode.ViewColumn.One,
      {
        enableScripts: true,
        retainContextWhenHidden: true,
        localResourceRoots: [vscode.Uri.joinPath(this.extensionUri, "dist", "webview")],
      },
    );

    panel.iconPath = vscode.Uri.joinPath(this.extensionUri, "media", "logo.svg");
    panel.webview.html = getWebviewHtml(panel.webview, this.extensionUri, "graph");

    const msgListener = panel.webview.onDidReceiveMessage((raw) => {
      const parsed = parseWebviewMessage(raw);
      if (!parsed) {
        logger.warn("Ignored malformed message from graph webview.");
        return;
      }
      if (parsed.type === "ready") {
        this.postState(this.state.getSnapshot());
      }
      void this.controller.handleWebviewMessage(parsed);
    });

    panel.onDidDispose(() => {
      msgListener.dispose();
      this.panel = undefined;
    });

    this.panel = panel;
    this.postState(this.state.getSnapshot());
  }

  private postState(snapshot: ReturnType<AnalysisStateService["getSnapshot"]>): void {
    if (!this.panel) {
      return;
    }
    void this.panel.webview.postMessage({ type: "stateUpdate", state: snapshot });
  }
}
