import * as fs from "fs";
import * as os from "os";
import * as path from "path";
import * as vscode from "vscode";
import { afterEach, describe, expect, it, vi } from "vitest";
import { adaptAnalysisResponse } from "../../src/adapters/analysisAdapter";
import { AiService } from "../../src/services/aiService";
import { AnalysisService } from "../../src/services/analysisService";
import { AnalysisStateService } from "../../src/services/analysisStateService";
import { ApiService } from "../../src/services/apiService";
import { AuthenticationService } from "../../src/services/authenticationService";
import { BackendHealthService } from "../../src/services/backendHealthService";
import { DependencyDoctorController } from "../../src/services/controller";
import { FileWatcherService } from "../../src/services/fileWatcher";
import { FixPreviewContentProvider, FixService } from "../../src/services/fixService";
import { GithubService } from "../../src/services/githubService";
import { WorkspaceService } from "../../src/services/workspaceService";
import { DiagnosisFinding } from "../../src/types/analysis";
import { SECRET_SESSION_TOKEN_KEY } from "../../src/utils/constants";
import { SYNTHETIC_SIX_FILE_RESPONSE } from "../fixtures/syntheticAnalysisFixture";

const SAMPLE_FINDING: DiagnosisFinding = {
  case_id: 1,
  code: "removed_field",
  root_cause: "Consumer still reads `user_id` from `getUser`.",
  suggested_fix: "Migrate reads to `customer_id`.",
  regression_test: "Assert checkoutTotal uses customer_id cleanly.",
  path: "src/checkout.ts",
  source: "src/auth.ts",
  line: 3,
  symbol: "getUser",
  field: "user_id",
  evidence: "getUser no longer returns user_id",
  code_example: "result.user_id → result.customer_id (verify equivalent meaning)",
};

function makeSecretsStub(token?: string) {
  return {
    get: vi.fn(async (key: string) => (key === SECRET_SESSION_TOKEN_KEY ? token : undefined)),
    store: vi.fn(async () => undefined),
    delete: vi.fn(async () => undefined),
    keys: vi.fn(async () => []),
    onDidChange: vi.fn(() => ({ dispose: vi.fn() })),
  };
}

describe("Phase 5 Static-First, Privacy, and Lifecycle Verification", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("never calls /agent/diagnose during analyzeLocal, analyzePullRequest, or auto-save", async () => {
    const calledPaths: string[] = [];
    const fetchMock = vi.fn(async (url: string) => {
      const parsed = new URL(url);
      calledPaths.push(parsed.pathname);
      if (parsed.pathname === "/health") {
        return {
          ok: true,
          status: 200,
          text: async () => JSON.stringify({ status: "ok", service: "test", version: "1.0.0" }),
        };
      }
      if (parsed.pathname === "/analyze/local") {
        return {
          ok: true,
          status: 200,
          text: async () =>
            JSON.stringify({ ...SYNTHETIC_SIX_FILE_RESPONSE, source: "local", pull_request_number: null }),
        };
      }
      return {
        ok: true,
        status: 200,
        text: async () => JSON.stringify(SYNTHETIC_SIX_FILE_RESPONSE),
      };
    });
    vi.stubGlobal("fetch", fetchMock);

    vi.spyOn(vscode.workspace, "getConfiguration").mockReturnValue({
      get: <T>(key: string, def: T): T => {
        if (key === "enableAIDiagnosis") return true as T;
        if (key === "autoAnalyzeOnSave") return true as T;
        if (key === "analysisDebounceMs") return 250 as T;
        return def;
      },
    } as never);

    const api = new ApiService();
    const secrets = makeSecretsStub("session-tok");
    const auth = new AuthenticationService(secrets as never, api);
    const health = new BackendHealthService(api);
    const github = new GithubService(api, auth);
    const analysisSvc = new AnalysisService(api, auth);
    const aiSvc = new AiService(api, auth);
    const aiSpy = vi.spyOn(aiSvc, "diagnoseAnalysis");
    const fixSvc = new FixService(new FixPreviewContentProvider());
    const state = new AnalysisStateService(
      {
        localBackendUrl: "http://127.0.0.1:8000",
        cloudBackendUrl: "http://127.0.0.1:8001",
        autoAnalyzeOnSave: true,
        analysisDebounceMs: 250,
        requestTimeoutMs: 10000,
        showInlineDiagnostics: true,
        enableAIDiagnosis: true,
        graphLayout: "hierarchical",
      },
      true,
    );
    const ws = new WorkspaceService();
    vi.spyOn(ws, "listWorkspaces").mockReturnValue([
      { id: "r", name: "repo", path: "/repo", isGitRepo: true, hasUnsavedFiles: false },
    ]);
    vi.spyOn(ws, "hasDirtyDocuments").mockReturnValue(false);

    const controller = new DependencyDoctorController(
      state,
      health,
      auth,
      github,
      analysisSvc,
      ws,
      aiSvc,
      fixSvc,
    );

    // 1. Local static analysis
    await controller.analyzeLocal();
    // 2. GitHub static analysis
    state.setAuth({ status: "authenticated", user: { id: 1, login: "dev" } });
    state.setRepositoriesResult([
      {
        id: 1,
        name: "shop",
        full_name: "example/shop",
        owner: "example",
        private: false,
        default_branch: "main",
        html_url: "https://github.com/example/shop",
      },
    ]);
    state.selectRepository("example/shop");
    state.setPullRequestsResult([
      {
        number: 5,
        title: "Test PR",
        state: "open",
        base_ref: "main",
        base_sha: "base_sha_111",
        head_ref: "feat",
        head_sha: "head_sha_222",
      },
    ]);
    state.selectPullRequest(5);
    await controller.analyzePullRequest();

    // 3. Save-triggered local analysis does not call AI
    vi.useFakeTimers();
    let saveHandler: ((doc: { uri: { scheme: string; fsPath: string } }) => void) | undefined;
    vi.spyOn(vscode.workspace, "onDidSaveTextDocument").mockImplementation((cb) => {
      saveHandler = cb as never;
      return { dispose: vi.fn() };
    });
    const watcher = new FileWatcherService(state, () => controller.analyzeLocal());
    state.setMode("local");
    saveHandler?.({ uri: { scheme: "file", fsPath: "/repo/src/auth.ts" } });
    await vi.advanceTimersByTimeAsync(300);
    watcher.dispose();

    expect(calledPaths).not.toContain("/agent/diagnose");
    expect(aiSpy).not.toHaveBeenCalled();
  });

  it("enforces local consent, preserves static result on AI failure, and invalidates analysis after local fix", async () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "dd-p5-"));
    try {
      fs.mkdirSync(path.join(root, "src"), { recursive: true });
      fs.writeFileSync(
        path.join(root, "src/checkout.ts"),
        "import { getUser } from './auth';\nexport function c() {\n  return getUser().user_id * 10;\n}\n",
        "utf8",
      );

      const fetchMock = vi.fn(async (url: string) => {
        const parsed = new URL(url);
        if (parsed.pathname === "/health") {
          return {
            ok: true,
            status: 200,
            text: async () => JSON.stringify({ status: "ok", service: "local", version: "1.0.0" }),
          };
        }
        return {
          ok: false,
          status: 502,
          text: async () => JSON.stringify({ error: "gemini_error", detail: "Gemini unavailable" }),
        };
      });
      vi.stubGlobal("fetch", fetchMock);
      vi.spyOn(vscode.workspace, "getConfiguration").mockReturnValue({
        get: <T>(key: string, def: T): T => (key === "enableAIDiagnosis" ? (true as T) : def),
      } as never);

      const api = new ApiService();
      const auth = new AuthenticationService(makeSecretsStub() as never, api);
      const fixSvc = new FixService(new FixPreviewContentProvider());
      const state = new AnalysisStateService(
        {
          localBackendUrl: "http://127.0.0.1:8000",
          cloudBackendUrl: "http://127.0.0.1:8001",
          autoAnalyzeOnSave: false,
          analysisDebounceMs: 1500,
          requestTimeoutMs: 10000,
          showInlineDiagnostics: true,
          enableAIDiagnosis: true,
          graphLayout: "hierarchical",
        },
        true,
      );

      const localResult = adaptAnalysisResponse(
        { ...SYNTHETIC_SIX_FILE_RESPONSE, source: "local", pull_request_number: null },
        { repositoryRoot: root },
      );
      const req = state.beginAnalysis("Analyzing");
      state.completeAnalysis(req.requestId, localResult);

      const controller = new DependencyDoctorController(
        state,
        new BackendHealthService(api),
        auth,
        new GithubService(api, auth),
        new AnalysisService(api, auth),
        new WorkspaceService(),
        new AiService(api, auth),
        fixSvc,
      );

      // 1. User declines local consent -> zero /agent/diagnose calls
      vi.spyOn(vscode.window, "showInformationMessage").mockResolvedValueOnce(undefined);
      await controller.diagnoseWithAI();
      expect(fetchMock).not.toHaveBeenCalled();

      // 2. User accepts local consent, Gemini fails -> static analysis remains preserved
      vi.spyOn(vscode.window, "showInformationMessage").mockResolvedValueOnce("Generate Diagnosis" as never);
      await controller.diagnoseWithAI();
      expect(state.getSnapshot().aiState.status).toBe("error");
      expect(state.getSnapshot().analysisResult?.id).toBe(localResult.id);

      // 3. Apply approved local fix -> marks local analysis stale
      vi.spyOn(vscode.window, "showWarningMessage").mockResolvedValueOnce("Apply Edit" as never);
      vi.spyOn(vscode.workspace, "openTextDocument").mockResolvedValueOnce({
        uri: vscode.Uri.file(path.join(root, "src/checkout.ts")),
        lineAt: () => ({ text: "  return getUser().user_id * 10;" }),
      } as never);
      vi.spyOn(vscode.workspace, "applyEdit").mockResolvedValueOnce(true);

      await controller.applySuggestedFix(SAMPLE_FINDING);
      expect(state.getSnapshot().analysisResult?.stale).toBe(true);
    } finally {
      fs.rmSync(root, { recursive: true, force: true });
    }
  });

  it("rejects symlink escapes, directory symlink escapes, and stale analysis when applying fixes", async () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "dd-sym-"));
    const outside = fs.mkdtempSync(path.join(os.tmpdir(), "dd-out-"));
    try {
      fs.mkdirSync(path.join(root, "src"), { recursive: true });
      const target = path.join(root, "src/checkout.ts");
      fs.writeFileSync(target, "return getUser().user_id;\n", "utf8");

      // 1. Direct file symlink rejection
      const symlinkFileSvc = new FixService(new FixPreviewContentProvider(), {
        ...fs,
        lstatSync: (() => ({ isSymbolicLink: () => true })) as unknown as typeof fs.lstatSync,
      });
      expect(() => symlinkFileSvc.prepareLocalEdit(root, SAMPLE_FINDING)).toThrow(/symbolic link/i);

      // 2. Directory symlink escape resolved via realpathSync
      const escapeSvc = new FixService(new FixPreviewContentProvider(), {
        ...fs,
        realpathSync: ((p: fs.PathLike) =>
          String(p) === target ? path.join(outside, "secret.ts") : fs.realpathSync(p)) as typeof fs.realpathSync,
      });
      expect(() => escapeSvc.prepareLocalEdit(root, SAMPLE_FINDING)).toThrow(/outside/i);

      // 3. Stale analysis rejection
      const fixSvc = new FixService(new FixPreviewContentProvider());
      const staleAnalysis = {
        ...adaptAnalysisResponse(
          { ...SYNTHETIC_SIX_FILE_RESPONSE, source: "local", pull_request_number: null },
          { repositoryRoot: root },
        ),
        stale: true,
      };
      await expect(fixSvc.applyLocalFix(SAMPLE_FINDING, staleAnalysis)).rejects.toThrow(/stale/i);
    } finally {
      fs.rmSync(root, { recursive: true, force: true });
      fs.rmSync(outside, { recursive: true, force: true });
    }
  });
});
