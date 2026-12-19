import * as vscode from "vscode";
import { AnalysisStateService } from "../services/analysisStateService";
import { DependencyDoctorController } from "../services/controller";
import { parseWebviewMessage } from "../types/messages";
import { logger } from "../utils/logger";
import { getWebviewHtml } from "../utils/webviewUtils";

export class SidebarProvider implements vscode.WebviewViewProvider, vscode.Disposable {
  private view: vscode.WebviewView | undefined;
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
    for (const d of this.disposables) {
      d.dispose();
    }
  }

  public resolveWebviewView(webviewView: vscode.WebviewView): void {
    this.view = webviewView;

    webviewView.webview.options = {
      enableScripts: true,
      localResourceRoots: [vscode.Uri.joinPath(this.extensionUri, "dist", "webview")],
    };

    webviewView.webview.html = getWebviewHtml(
      webviewView.webview,
      this.extensionUri,
      "sidebar",
    );

    const msgListener = webviewView.webview.onDidReceiveMessage((raw) => {
      const parsed = parseWebviewMessage(raw);
      if (!parsed) {
        logger.warn("Ignored malformed message from sidebar webview.");
        return;
      }
      if (parsed.type === "ready") {
        this.postState(this.state.getSnapshot());
      }
      void this.controller.handleWebviewMessage(parsed);
    });

    const visibilityListener = webviewView.onDidChangeVisibility(() => {
      if (webviewView.visible) {
        this.postState(this.state.getSnapshot());
        void this.controller.checkBackendHealth(false);
      }
    });

    const disposeListener = webviewView.onDidDispose(() => {
      this.view = undefined;
      msgListener.dispose();
      visibilityListener.dispose();
      disposeListener.dispose();
    });

    this.disposables.push(msgListener, visibilityListener, disposeListener);
    this.postState(this.state.getSnapshot());
  }

  private postState(snapshot: ReturnType<AnalysisStateService["getSnapshot"]>): void {
    if (!this.view) {
      return;
    }
    void this.view.webview.postMessage({ type: "stateUpdate", state: snapshot });
  }
}
