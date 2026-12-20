import { afterEach, describe, expect, it, vi } from "vitest";
import { adaptAnalysisResponse } from "../../src/adapters/analysisAdapter";
import { ApiService } from "../../src/services/apiService";
import { parseWebviewMessage } from "../../src/types/messages";
import { DependencyDoctorError } from "../../src/utils/errors";
import { redactSensitiveText } from "../../src/utils/logger";
import {
  buildGitHubBlobUrl,
  isSupportedSourceFile,
  resolveSafeWorkspacePath,
} from "../../src/utils/pathUtils";
import { SYNTHETIC_SIX_FILE_RESPONSE } from "../fixtures/syntheticAnalysisFixture";

describe("Analysis adapter & synthetic 6-file fixture", () => {
  it("keeps the strongest reported risk and all evidence on a file with several impacts", () => {
    const data = structuredClone(SYNTHETIC_SIX_FILE_RESPONSE);
    const impact = data.analysis.impacts[0];
    data.analysis.impacts.unshift({ ...impact, evidence: [], risk: "low" });
    data.analysis.impacts.push({ ...impact, source: "src/profile.ts" });
    data.analysis.changes.push({ ...data.analysis.changes[0], path: impact.path, risk: "low" });
    const node = adaptAnalysisResponse(data).nodes.find((n) => n.id === impact.path);
    expect(node).toMatchObject({ risk: "high", impactRole: "direct", evidenceCount: 2 });
  });

  it("normalizes modified, direct, indirect, and unaffected files accurately", () => {
    const view = adaptAnalysisResponse(SYNTHETIC_SIX_FILE_RESPONSE, {
      repositoryHtmlUrl: "https://github.com/example/shop",
      pullRequestTitle: "Rename user_id to customer_id",
    });

    expect(view.riskLevel).toBe("high");
    expect(view.blastRadius).toBe(4);
    expect(view.nodes).toHaveLength(6);
    expect(view.edges).toHaveLength(4);

    const byId = new Map(view.nodes.map((n) => [n.id, n]));
    expect(byId.get("src/auth.ts")?.changeStatus).toBe("modified");
    expect(byId.get("src/checkout.ts")?.impactRole).toBe("direct");
    expect(byId.get("src/profile.ts")?.impactRole).toBe("direct");
    expect(byId.get("src/orders.ts")?.impactRole).toBe("indirect");
    expect(byId.get("src/dashboard.ts")?.impactRole).toBe("indirect");
    expect(byId.get("src/email.ts")?.changeStatus).toBe("unchanged");
    expect(byId.get("src/email.ts")?.impactRole).toBe("unaffected");

    // Preserve importer -> dependency edge direction.
    const checkoutEdge = view.edges.find((e) => e.source === "src/checkout.ts");
    expect(checkoutEdge?.target).toBe("src/auth.ts");
    expect(checkoutEdge?.symbols).toEqual(["getUser"]);
  });
});

describe("Path, URL, message, and log security", () => {
  it("rejects path traversal and accepts valid repository paths", () => {
    const root = process.platform === "win32" ? "D:\\repo" : "/tmp/repo";
    expect(resolveSafeWorkspacePath(root, "src/auth.ts")).not.toBeNull();
    expect(resolveSafeWorkspacePath(root, "../secrets.env")).toBeNull();
    expect(resolveSafeWorkspacePath(root, "/etc/passwd")).toBeNull();
    expect(resolveSafeWorkspacePath(root, "C:\\Windows\\System32\\cmd.exe")).toBeNull();
  });

  it("filters supported source files and ignores node_modules/dist/.git", () => {
    expect(isSupportedSourceFile("src/auth.tsx")).toBe(true);
    expect(isSupportedSourceFile("node_modules/pkg/index.ts")).toBe(false);
    expect(isSupportedSourceFile("dist/main.js")).toBe(false);
    expect(isSupportedSourceFile(".env")).toBe(false);
  });

  it("builds safe GitHub blob URLs and rejects untrusted origins", () => {
    expect(buildGitHubBlobUrl("https://github.com/org/repo", "abc123", "src/auth.ts", 12)).toBe(
      "https://github.com/org/repo/blob/abc123/src/auth.ts#L12",
    );
    expect(buildGitHubBlobUrl("https://evil.example.com/org/repo", "abc", "src/auth.ts")).toBeNull();
    expect(buildGitHubBlobUrl("https://github.com/org/repo", "abc", "../etc/passwd")).toBeNull();
  });

  it("validates webview message shapes strictly", () => {
    expect(parseWebviewMessage({ type: "setMode", mode: "github" })).toEqual({
      type: "setMode",
      mode: "github",
    });
<<<<<<< HEAD
    expect(
      parseWebviewMessage({ type: "selectRepository", fullName: "SarthakNawali/money" }),
    ).not.toBeNull();
=======
    expect(parseWebviewMessage({ type: "diagnoseWithAI" })).toEqual({ type: "diagnoseWithAI" });
    expect(parseWebviewMessage({ type: "cancelAI" })).toEqual({ type: "cancelAI" });
    expect(parseWebviewMessage({ type: "copyTestSuggestion", text: "assert true" })).toEqual({
      type: "copyTestSuggestion",
      text: "assert true",
    });
    expect(parseWebviewMessage({ type: "selectRepository", fullName: "SarthakNawali/money" })).not.toBeNull();
>>>>>>> 557f393d8de5f826df2492518c014a4cea215b70
    expect(parseWebviewMessage({ type: "selectRepository", fullName: "../../evil" })).toBeNull();
    expect(parseWebviewMessage({ type: "selectPullRequest", number: -1 })).toBeNull();
    expect(parseWebviewMessage({ type: "execShell", cmd: "whoami" })).toBeNull();
  });

  it("redacts bearer tokens and credentials from logs", () => {
    const cleaned = redactSensitiveText("Authorization Bearer secret_token_123 and ghp_ABC123xyz");
    expect(cleaned).not.toContain("secret_token_123");
    expect(cleaned).not.toContain("ghp_ABC123xyz");
  });
});

describe("ApiService", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("blocks sending credentials to unconfirmed non-loopback origin", async () => {
    const api = new ApiService();
    await expect(
      api.getJson({
        baseUrl: "https://api.example.org",
        path: "/auth/me",
        bearerToken: "session-secret",
        timeoutMs: 1000,
        confirmRemoteAuth: async () => false,
      }),
    ).rejects.toThrow(DependencyDoctorError);
  });

  it("maps backend error payloads cleanly and never retries POST requests", async () => {
    const fetchMock = vi.fn(async () => ({
      ok: false,
      status: 403,
      text: async () =>
        JSON.stringify({
          error: "github_permission_denied",
          detail: "No access to repository",
        }),
    }));
    vi.stubGlobal("fetch", fetchMock);

    const api = new ApiService();
    await expect(
      api.postJson({
        baseUrl: "http://127.0.0.1:8001",
        path: "/github/analyze",
        bearerToken: "tok",
        body: { owner: "o", repository: "r", pull_request_number: 1 },
        timeoutMs: 1000,
      }),
    ).rejects.toThrow(/No access to repository/);

    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
