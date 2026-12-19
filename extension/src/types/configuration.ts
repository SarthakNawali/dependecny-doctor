import * as vscode from "vscode";

export type GraphLayoutMode = "hierarchical" | "radial";

export interface ExtensionConfig {
  localBackendUrl: string;
  cloudBackendUrl: string;
  autoAnalyzeOnSave: boolean;
  analysisDebounceMs: number;
  requestTimeoutMs: number;
  showInlineDiagnostics: boolean;
  enableAIDiagnosis: boolean;
  graphLayout: GraphLayoutMode;
}

export function validateBackendUrl(raw: string, fallback: string): string {
  const trimmed = (raw || "").trim();
  if (!trimmed) {
    return fallback;
  }
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      return fallback;
    }
    return parsed.toString().replace(/\/+$/, "");
  } catch {
    return fallback;
  }
}

export function isLoopbackUrl(rawUrl: string): boolean {
  try {
    const parsed = new URL(rawUrl);
    const host = parsed.hostname.toLowerCase();
    return host === "127.0.0.1" || host === "localhost" || host === "::1" || host === "[::1]";
  } catch {
    return false;
  }
}

export function readExtensionConfig(
  cfg: vscode.WorkspaceConfiguration = vscode.workspace.getConfiguration("dependencyDoctor"),
): ExtensionConfig {
  const localBackendUrl = validateBackendUrl(
    cfg.get<string>("localBackendUrl", "http://127.0.0.1:8000"),
    "http://127.0.0.1:8000",
  );
  const cloudBackendUrl = validateBackendUrl(
    cfg.get<string>("cloudBackendUrl", "http://127.0.0.1:8001"),
    "http://127.0.0.1:8001",
  );
  const debounce = cfg.get<number>("analysisDebounceMs", 1500);
  const timeout = cfg.get<number>("requestTimeoutMs", 120_000);
  const layout = cfg.get<string>("graphLayout", "hierarchical");

  return {
    localBackendUrl,
    cloudBackendUrl,
    autoAnalyzeOnSave: Boolean(cfg.get<boolean>("autoAnalyzeOnSave", false)),
    analysisDebounceMs: Math.min(10_000, Math.max(250, Number.isFinite(debounce) ? debounce : 1500)),
    requestTimeoutMs: Math.min(600_000, Math.max(5_000, Number.isFinite(timeout) ? timeout : 120_000)),
    showInlineDiagnostics: Boolean(cfg.get<boolean>("showInlineDiagnostics", true)),
    enableAIDiagnosis: Boolean(cfg.get<boolean>("enableAIDiagnosis", false)),
    graphLayout: layout === "radial" ? "radial" : "hierarchical",
  };
}
