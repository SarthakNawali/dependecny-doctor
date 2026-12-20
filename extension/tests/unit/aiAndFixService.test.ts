import * as fs from "fs";
import * as os from "os";
import * as path from "path";
import * as vscode from "vscode";
import { afterEach, describe, expect, it, vi } from "vitest";
import { adaptAIDiagnosisResponse } from "../../src/adapters/aiResponseAdapter";
import { adaptAnalysisResponse } from "../../src/adapters/analysisAdapter";
import { AiService } from "../../src/services/aiService";
import { ApiService } from "../../src/services/apiService";
import { AuthenticationService } from "../../src/services/authenticationService";
import { FixPreviewContentProvider, FixService } from "../../src/services/fixService";
import { DiagnosisFinding } from "../../src/types/analysis";
import { SECRET_SESSION_TOKEN_KEY } from "../../src/utils/constants";
import { SYNTHETIC_SIX_FILE_RESPONSE } from "../fixtures/syntheticAnalysisFixture";

const BASE_CONFIG = {
  localBackendUrl: "http://127.0.0.1:8000",
  cloudBackendUrl: "http://127.0.0.1:8001",
  autoAnalyzeOnSave: false,
  analysisDebounceMs: 1500,
  requestTimeoutMs: 10000,
  showInlineDiagnostics: true,
  enableAIDiagnosis: true,
  graphLayout: "hierarchical" as const,
};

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

describe("AI response adapter & AiService", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("normalizes findings, chains, fixes, and tests cleanly", () => {
    const aiView = adaptAIDiagnosisResponse(
      {
        ...SYNTHETIC_SIX_FILE_RESPONSE,
        ai: { status: "ok", findings: [SAMPLE_FINDING] },
      },
      "analysis-1",
    );

    expect(aiView.findings).toHaveLength(1);
    expect(aiView.findings[0].severity).toBe("high");
    expect(aiView.findings[0].chain).toEqual(["src/checkout.ts", "src/auth.ts"]);
    expect(aiView.suggestedFixes[0].canAutoApply).toBe(false);
    expect(aiView.suggestedFixes[0].readOnlyReason).toContain("read-only");
    expect(aiView.recommendedTests[0].targetFile).toBe("src/checkout.ts");
  });

  it("marks GitHub AI diagnosis stale if PR head_ref drifted since static analysis", async () => {
    const secrets = {
      get: vi.fn(async (key: string) =>
        key === SECRET_SESSION_TOKEN_KEY ? "session-123" : undefined,
      ),
      store: vi.fn(),
      delete: vi.fn(),
      keys: vi.fn(async () => []),
      onDidChange: vi.fn(() => ({ dispose: vi.fn() })),
    };

    const fetchMock = vi.fn(async () => ({
      ok: true,
      status: 200,
      text: async () =>
        JSON.stringify({
          ...SYNTHETIC_SIX_FILE_RESPONSE,
          head_ref: "newer_head_sha",
          ai: { status: "ok", findings: [SAMPLE_FINDING] },
        }),
    }));
    vi.stubGlobal("fetch", fetchMock);

    const api = new ApiService();
    const auth = new AuthenticationService(secrets as never, api);
    const aiService = new AiService(api, auth);
    const staticAnalysis = adaptAnalysisResponse(SYNTHETIC_SIX_FILE_RESPONSE);

    const result = await aiService.diagnoseAnalysis(BASE_CONFIG, staticAnalysis);
    expect(result.stale).toBe(true);
    expect(result.warnings[0]).toContain("Pull request references changed");
  });

  it("rejects AI request when enableAIDiagnosis setting is disabled", async () => {
    const secrets = {
      get: vi.fn(async () => undefined),
      store: vi.fn(),
      delete: vi.fn(),
      keys: vi.fn(async () => []),
      onDidChange: vi.fn(() => ({ dispose: vi.fn() })),
    };
    const api = new ApiService();
    const aiService = new AiService(api, new AuthenticationService(secrets as never, api));
    const staticAnalysis = adaptAnalysisResponse(SYNTHETIC_SIX_FILE_RESPONSE);

    await expect(
      aiService.diagnoseAnalysis({ ...BASE_CONFIG, enableAIDiagnosis: false }, staticAnalysis),
    ).rejects.toThrow(/disabled/i);
  });
});

describe("FixService safety validation", () => {
  const tempDirs: string[] = [];

  afterEach(() => {
    vi.restoreAllMocks();
    while (tempDirs.length > 0) {
      const dir = tempDirs.pop();
      if (dir) {
        fs.rmSync(dir, { recursive: true, force: true });
      }
    }
  });

  function makeTempWorkspace(fileContent: string): { root: string; filePath: string } {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "dd-fix-"));
    tempDirs.push(root);
    const srcDir = path.join(root, "src");
    fs.mkdirSync(srcDir, { recursive: true });
    const filePath = path.join(srcDir, "checkout.ts");
    fs.writeFileSync(filePath, fileContent, "utf8");
    return { root, filePath };
  }

  it("rejects path traversal and ambiguous multiple occurrences on a line", () => {
    const { root } = makeTempWorkspace(
      "import { getUser } from './auth';\nexport function checkoutTotal() {\n  return getUser().user_id + getUser().user_id;\n}\n",
    );
    const fixService = new FixService(new FixPreviewContentProvider());

    expect(() =>
      fixService.prepareLocalEdit(root, { ...SAMPLE_FINDING, path: "../outside.ts" }),
    ).toThrow(/outside/i);

    // Multiple occurrences on line 3 -> ambiguous -> rejected (returns null)
    expect(fixService.prepareLocalEdit(root, SAMPLE_FINDING)).toBeNull();
  });

  it("requires explicit user approval and applies valid WorkspaceEdit without mutating on preview", async () => {
    const original =
      "import { getUser } from './auth';\nexport function checkoutTotal() {\n  return getUser().user_id * 10;\n}\n";
    const { root } = makeTempWorkspace(original);

    const provider = new FixPreviewContentProvider();
    const fixService = new FixService(provider);
    const localAnalysis = adaptAnalysisResponse(
      { ...SYNTHETIC_SIX_FILE_RESPONSE, source: "local", pull_request_number: null },
      { repositoryRoot: root },
    );

    // Preview must never modify the file on disk
    await fixService.previewFix(SAMPLE_FINDING, localAnalysis);
    expect(fs.readFileSync(path.join(root, "src/checkout.ts"), "utf8")).toBe(original);

    // Cancelled approval does not apply edit
    vi.spyOn(vscode.window, "showWarningMessage").mockResolvedValueOnce(undefined);
    expect(await fixService.applyLocalFix(SAMPLE_FINDING, localAnalysis)).toBe(false);

    // Explicit approval verifies buffer & applies WorkspaceEdit
    vi.spyOn(vscode.workspace, "openTextDocument").mockResolvedValueOnce({
      uri: vscode.Uri.file(path.join(root, "src/checkout.ts")),
      lineAt: () => ({ text: "  return getUser().user_id * 10;" }),
    } as never);
    vi.spyOn(vscode.window, "showWarningMessage").mockResolvedValueOnce("Apply Edit" as never);
    const applyEditSpy = vi.spyOn(vscode.workspace, "applyEdit").mockResolvedValueOnce(true);

    expect(await fixService.applyLocalFix(SAMPLE_FINDING, localAnalysis)).toBe(true);
    expect(applyEditSpy).toHaveBeenCalledTimes(1);
  });

  it("rejects stale fixes when editor line differs from analyzed disk line", async () => {
    const original =
      "import { getUser } from './auth';\nexport function checkoutTotal() {\n  return getUser().user_id * 10;\n}\n";
    const { root } = makeTempWorkspace(original);

    const fixService = new FixService(new FixPreviewContentProvider());
    const localAnalysis = adaptAnalysisResponse(
      { ...SYNTHETIC_SIX_FILE_RESPONSE, source: "local", pull_request_number: null },
      { repositoryRoot: root },
    );

    vi.spyOn(vscode.window, "showWarningMessage").mockResolvedValueOnce("Apply Edit" as never);
    vi.spyOn(vscode.workspace, "openTextDocument").mockResolvedValueOnce({
      uri: vscode.Uri.file(path.join(root, "src/checkout.ts")),
      lineAt: () => ({ text: "  return getUser().something_else;" }),
    } as never);

    await expect(fixService.applyLocalFix(SAMPLE_FINDING, localAnalysis)).rejects.toThrow(
      /differs|stale/i,
    );
  });
});
