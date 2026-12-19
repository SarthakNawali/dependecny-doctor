import * as path from "path";
import * as vscode from "vscode";
import { readExtensionConfig } from "../types/configuration";
import { isSupportedSourceFile } from "../utils/pathUtils";
import { AnalysisStateService } from "./analysisStateService";

export class FileWatcherService implements vscode.Disposable {
  private readonly disposables: vscode.Disposable[] = [];
  private debounceTimer: NodeJS.Timeout | undefined;

  constructor(
    private readonly state: AnalysisStateService,
    private readonly triggerLocalAnalysis: () => Promise<void>,
  ) {
    this.disposables.push(
      vscode.workspace.onDidSaveTextDocument((doc) => {
        this.handleDocumentSaved(doc);
      }),
    );
  }

  public dispose(): void {
    if (this.debounceTimer) {
      clearTimeout(this.debounceTimer);
      this.debounceTimer = undefined;
    }
    for (const d of this.disposables) {
      d.dispose();
    }
  }

  private handleDocumentSaved(doc: vscode.TextDocument): void {
    if (doc.uri.scheme !== "file" || !isSupportedSourceFile(doc.uri.fsPath)) {
      return;
    }

    const snapshot = this.state.getSnapshot();
    const selectedRoot = snapshot.selectedWorkspacePath;
    if (!selectedRoot) {
      return;
    }

    const docPath = process.platform === "win32" ? doc.uri.fsPath.toLowerCase() : doc.uri.fsPath;
    const rootNorm = process.platform === "win32" ? selectedRoot.toLowerCase() : selectedRoot;
    const prefix = rootNorm.endsWith(path.sep) ? rootNorm : `${rootNorm}${path.sep}`;
    if (docPath !== rootNorm && !docPath.startsWith(prefix)) {
      return;
    }

    const config = readExtensionConfig();
    if (!config.autoAnalyzeOnSave || !vscode.workspace.isTrusted) {
      this.state.markLocalResultStale();
      return;
    }

    if (this.debounceTimer) {
      clearTimeout(this.debounceTimer);
    }
    this.debounceTimer = setTimeout(() => {
      this.debounceTimer = undefined;
      if (this.state.getSnapshot().mode === "local") {
        void this.triggerLocalAnalysis();
      }
    }, config.analysisDebounceMs);
  }
}
