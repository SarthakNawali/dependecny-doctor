import * as http from "http";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AnalysisService } from "../../src/services/analysisService";
import { AnalysisStateService } from "../../src/services/analysisStateService";
import { ApiService } from "../../src/services/apiService";
import { AuthenticationService } from "../../src/services/authenticationService";
import { BackendHealthService } from "../../src/services/backendHealthService";
import { DependencyDoctorController } from "../../src/services/controller";
import { GithubService } from "../../src/services/githubService";
import { WorkspaceService } from "../../src/services/workspaceService";
import { BackendHealthSnapshot } from "../../src/types/analysis";

function startJsonServer(
  handler: (req: http.IncomingMessage, res: http.ServerResponse) => void,
): Promise<{ server: http.Server; port: number }> {
  return new Promise((resolve, reject) => {
    const server = http.createServer(handler);
    server.on("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const addr = server.address();
      if (!addr || typeof addr === "string") {
        reject(new Error("Missing server address"));
        return;
      }
      resolve({ server, port: addr.port });
    });
  });
}

function closeServer(server: http.Server): Promise<void> {
  return new Promise((resolve) => server.close(() => resolve()));
}

describe("BackendHealthService real loopback regression tests", () => {
  const servers: http.Server[] = [];
  const origHttpProxy = process.env.http_proxy;
  const origHttpsProxy = process.env.https_proxy;

  afterEach(async () => {
    process.env.http_proxy = origHttpProxy;
    process.env.https_proxy = origHttpsProxy;
    vi.restoreAllMocks();
    while (servers.length > 0) {
      const s = servers.pop();
      if (s) {
        await closeServer(s);
      }
    }
  });

  it("connects to exact local and cloud /health contracts even when http_proxy is set", async () => {
    process.env.http_proxy = "http://127.0.0.1:9";
    process.env.https_proxy = "http://127.0.0.1:9";

    const local = await startJsonServer((req, res) => {
      expect(req.url).toBe("/health");
      expect(req.headers.authorization).toBeUndefined();
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(
        JSON.stringify({
          status: "ok",
          service: "DependencyDoctor Analysis API",
          version: "1.0.0",
        }),
      );
    });
    servers.push(local.server);

    const cloud = await startJsonServer((req, res) => {
      expect(req.url).toBe("/health");
      expect(req.headers.authorization).toBeUndefined();
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(
        JSON.stringify({
          status: "ok",
          service: "dependency-doctor-cloud",
          version: "0.1.0",
          github_app_configured: true,
          oauth_configured: true,
        }),
      );
    });
    servers.push(cloud.server);

    const healthService = new BackendHealthService(new ApiService());
    const result = await healthService.checkAll({
      localBackendUrl: `http://127.0.0.1:${local.port}`,
      cloudBackendUrl: `http://localhost:${cloud.port}`,
      autoAnalyzeOnSave: false,
      analysisDebounceMs: 1500,
      requestTimeoutMs: 5000,
      showInlineDiagnostics: true,
      enableAIDiagnosis: false,
      graphLayout: "hierarchical",
    });

    expect(result.local.state).toBe("connected");
    expect(result.local.service).toBe("DependencyDoctor Analysis API");
    expect(result.local.version).toBe("1.0.0");

    expect(result.cloud.state).toBe("connected");
    expect(result.cloud.service).toBe("dependency-doctor-cloud");
    expect(result.cloud.githubAppConfigured).toBe(true);
    expect(result.cloud.oauthConfigured).toBe(true);
  });

  it("manages local and cloud states independently and flags unexpected payloads as error", async () => {
    const local = await startJsonServer((_req, res) => {
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ status: "ok", service: "local", version: "1.0.0" }));
    });
    servers.push(local.server);

    const badCloud = await startJsonServer((_req, res) => {
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ status: "degraded" }));
    });
    servers.push(badCloud.server);

    const healthService = new BackendHealthService(new ApiService());
    const result = await healthService.checkAll({
      localBackendUrl: `http://127.0.0.1:${local.port}`,
      cloudBackendUrl: `http://127.0.0.1:${badCloud.port}`,
      autoAnalyzeOnSave: false,
      analysisDebounceMs: 1500,
      requestTimeoutMs: 5000,
      showInlineDiagnostics: true,
      enableAIDiagnosis: false,
      graphLayout: "hierarchical",
    });

    expect(result.local.state).toBe("connected");
    expect(result.cloud.state).toBe("error");
    expect(result.cloud.detail).toContain("degraded");
  });

  it("transitions through connecting -> connected in controller and disposes timer cleanly", async () => {
    const observed: BackendHealthSnapshot[] = [];
    const state = new AnalysisStateService();
    state.onDidChange((snap) => observed.push(snap.health));

    const api = new ApiService();
    const healthService = new BackendHealthService(api);
    vi.spyOn(healthService, "checkAll").mockResolvedValue({
      local: { state: "connected", url: "http://127.0.0.1:8000", service: "local", version: "1.0.0" },
      cloud: { state: "unavailable", url: "http://127.0.0.1:8001", detail: "Connection refused" },
    });

    const secrets = {
      get: vi.fn(async () => undefined),
      store: vi.fn(async () => undefined),
      delete: vi.fn(async () => undefined),
      keys: vi.fn(async () => []),
      onDidChange: vi.fn(() => ({ dispose: vi.fn() })),
    };
    const auth = new AuthenticationService(secrets as never, api);
    const controller = new DependencyDoctorController(
      state,
      healthService,
      auth,
      new GithubService(api, auth),
      new AnalysisService(api, auth),
      new WorkspaceService(),
    );

    await controller.checkBackendHealth(true);
    expect(observed[0].local.state).toBe("connecting");
    expect(observed[observed.length - 1].local.state).toBe("connected");
    expect(observed[observed.length - 1].cloud.state).toBe("unavailable");

    controller.startPeriodicHealthChecks(60_000);
    controller.dispose();
  });
});
