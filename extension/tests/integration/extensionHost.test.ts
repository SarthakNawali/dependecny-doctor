import * as vscode from "vscode";
import { describe, expect, it, vi } from "vitest";
import { adaptAnalysisResponse } from "../../src/adapters/analysisAdapter";
import { activate } from "../../src/extension";
import { DiagnosticsProvider } from "../../src/providers/diagnosticsProvider";
import { StatusBarProvider } from "../../src/providers/statusBarProvider";
import { AnalysisStateService } from "../../src/services/analysisStateService";
import { COMMAND_IDS } from "../../src/utils/constants";
import { SYNTHETIC_SIX_FILE_RESPONSE } from "../fixtures/syntheticAnalysisFixture";

describe("VS Code Extension Integration (mocked host)", () => {
  it("registers all commands, providers, and disposables on activate()", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: false,
        status: 503,
        text: async () => "{}",
      })),
    );

    const subscriptions: Array<{ dispose: () => unknown }> = [];
    const context = {
      subscriptions,
      extensionUri: vscode.Uri.file("/ext"),
      secrets: {
        get: vi.fn(async () => undefined),
        store: vi.fn(async () => undefined),
        delete: vi.fn(async () => undefined),
        keys: vi.fn(async () => []),
        onDidChange: vi.fn(() => ({ dispose: vi.fn() })),
      },
    };

    await activate(context as never);

    expect(subscriptions.length).toBeGreaterThan(10);
    const registeredCalls = (vscode.commands.registerCommand as ReturnType<typeof vi.fn>).mock.calls.map(
      (c) => c[0],
    );
    for (const commandId of Object.values(COMMAND_IDS)) {
      expect(registeredCalls).toContain(commandId);
    }

    vi.restoreAllMocks();
  });

  it("populates diagnostics only for local analysis and updates status bar", () => {
    const diagnostics = new DiagnosticsProvider();
    const statusBar = new StatusBarProvider();
    const state = new AnalysisStateService();

    // GitHub PR result should never attach inline diagnostics to unrelated local files.
    const githubResult = adaptAnalysisResponse(SYNTHETIC_SIX_FILE_RESPONSE);
    diagnostics.updateFromAnalysis(githubResult);
    const collection = (vscode.languages.createDiagnosticCollection as ReturnType<typeof vi.fn>).mock
      .results[0].value;
    let diagCount = 0;
    collection.forEach(() => {
      diagCount += 1;
    });
    expect(diagCount).toBe(0);

    // Local analysis result populates line-level evidence diagnostics safely.
    const localResult = adaptAnalysisResponse(
      { ...SYNTHETIC_SIX_FILE_RESPONSE, source: "local", pull_request_number: null },
      { repositoryRoot: process.platform === "win32" ? "D:\\repo" : "/tmp/repo" },
    );
    diagnostics.updateFromAnalysis(localResult);
    const filesWithDiags: string[] = [];
    collection.forEach((uri: vscode.Uri) => {
      filesWithDiags.push(uri.fsPath);
    });
    expect(filesWithDiags).toHaveLength(2);

    const req = state.beginAnalysis("Analyzing");
    statusBar.update(state.getSnapshot());
    state.completeAnalysis(req.requestId, localResult);
    statusBar.update(state.getSnapshot());
  });
});
