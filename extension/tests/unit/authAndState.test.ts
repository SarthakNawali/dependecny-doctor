import { describe, expect, it, vi } from "vitest";
import { adaptAnalysisResponse } from "../../src/adapters/analysisAdapter";
import { AnalysisStateService } from "../../src/services/analysisStateService";
import { ApiService } from "../../src/services/apiService";
import { AuthenticationService } from "../../src/services/authenticationService";
import { SECRET_SESSION_TOKEN_KEY } from "../../src/utils/constants";
import { SYNTHETIC_SIX_FILE_RESPONSE } from "../fixtures/syntheticAnalysisFixture";

function createSecretStorageStub(initial: Record<string, string> = {}) {
  const store = new Map<string, string>(Object.entries(initial));
  return {
    get: vi.fn(async (key: string) => store.get(key)),
    store: vi.fn(async (key: string, value: string) => {
      store.set(key, value);
    }),
    delete: vi.fn(async (key: string) => {
      store.delete(key);
    }),
    keys: vi.fn(async () => Array.from(store.keys())),
    onDidChange: vi.fn(() => ({ dispose: vi.fn() })),
  };
}

const config = {
  localBackendUrl: "http://127.0.0.1:8000",
  cloudBackendUrl: "http://127.0.0.1:8001",
  autoAnalyzeOnSave: false,
  analysisDebounceMs: 1500,
  requestTimeoutMs: 10000,
  showInlineDiagnostics: true,
  enableAIDiagnosis: false,
  graphLayout: "hierarchical" as const,
};

describe("AuthenticationService & SecretStorage", () => {
  it("restores valid session and clears expired 401 session", async () => {
    const secrets = createSecretStorageStub({
      [SECRET_SESSION_TOKEN_KEY]: "valid-session-id",
    });
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        text: async () =>
          JSON.stringify({
            authenticated: true,
            user: { id: 1, login: "octocat" },
            expires_at: "2026-12-20T00:00:00Z",
          }),
      })
      .mockResolvedValueOnce({
        ok: false,
        status: 401,
        text: async () => JSON.stringify({ error: "authentication_error", detail: "Expired" }),
      });
    vi.stubGlobal("fetch", fetchMock);

    const auth = new AuthenticationService(secrets as never, new ApiService());
    const valid = await auth.restoreSession(config);
    expect(valid.status).toBe("authenticated");
    expect(valid.user?.login).toBe("octocat");
    expect(JSON.stringify(valid)).not.toContain("valid-session-id");

    const expired = await auth.restoreSession(config);
    expect(expired.status).toBe("signed_out");
    expect(secrets.delete).toHaveBeenCalledWith(SECRET_SESSION_TOKEN_KEY);

    vi.restoreAllMocks();
  });
});

describe("AnalysisStateService", () => {
  it("ignores stale request completions and marks PR stale when head SHA changes", () => {
    const state = new AnalysisStateService(config, true);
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
        title: "Rename field",
        state: "open",
        base_ref: "main",
        base_sha: "base_sha_111",
        head_ref: "feat",
        head_sha: "head_sha_222",
      },
    ]);
    state.selectPullRequest(5);

    const first = state.beginAnalysis("first");
    const second = state.beginAnalysis("second");
    const vm = adaptAnalysisResponse(SYNTHETIC_SIX_FILE_RESPONSE);

    expect(state.completeAnalysis(first.requestId, vm)).toBe(false);
    expect(state.completeAnalysis(second.requestId, vm)).toBe(true);
    expect(state.getSnapshot().analysisStatus).toBe("success");
    expect(state.getSnapshot().selectedNodeId).toBe("src/checkout.ts");

    // Simulate updated PR commit SHA
    state.setPullRequestsResult([
      {
        number: 5,
        title: "Rename field",
        state: "open",
        base_ref: "main",
        base_sha: "base_sha_111",
        head_ref: "feat",
        head_sha: "head_sha_999",
      },
    ]);
    state.selectPullRequest(5);
    expect(state.getSnapshot().analysisResult?.stale).toBe(true);
  });

  it("manages independent AI lifecycle without clearing static analysis on AI error", () => {
    const state = new AnalysisStateService({ ...config, enableAIDiagnosis: true }, true);
    const analysisReq = state.beginAnalysis("Analyzing");
    const vm = adaptAnalysisResponse(SYNTHETIC_SIX_FILE_RESPONSE);
    state.completeAnalysis(analysisReq.requestId, vm);
    expect(state.getSnapshot().aiState.status).toBe("idle");

    const aiReq1 = state.beginAI("AI 1");
    const aiReq2 = state.beginAI("AI 2");
    expect(state.getSnapshot().aiState.status).toBe("loading");

    // Stale AI completion is ignored cleanly.
    expect(
      state.completeAI(aiReq1.requestId, vm.id, {
        analysisId: vm.id,
        source: "github",
        repository: vm.repository,
        baseRef: vm.baseRef,
        headRef: vm.headRef,
        backendStatus: "ok",
        findings: [],
        suggestedFixes: [],
        recommendedTests: [],
        analysisComplete: true,
        warnings: [],
        diagnosedAt: "2026-12-20T00:00:00Z",
        stale: false,
      }),
    ).toBe(false);

    // AI failure keeps static analysis intact.
    expect(state.failAI(aiReq2.requestId, "Gemini timeout")).toBe(true);
    expect(state.getSnapshot().aiState.status).toBe("error");
    expect(state.getSnapshot().analysisResult?.id).toBe(vm.id);
    expect(state.getSnapshot().analysisStatus).toBe("success");
  });
});
