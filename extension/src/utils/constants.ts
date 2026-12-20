export const EXTENSION_NAME = "Dependency Doctor";
export const EXTENSION_PUBLISHER = "dependency-doctor";
export const EXTENSION_ID = `${EXTENSION_PUBLISHER}.dependency-doctor`;
export const CONFIG_NAMESPACE = "dependencyDoctor";

export const SECRET_SESSION_TOKEN_KEY = "dependencyDoctor.sessionToken";

export const DEFAULT_LOCAL_BACKEND_URL = "http://127.0.0.1:8000";
export const DEFAULT_CLOUD_BACKEND_URL = "http://127.0.0.1:8001";
export const DEFAULT_REQUEST_TIMEOUT_MS = 120_000;
export const DEFAULT_ANALYSIS_DEBOUNCE_MS = 1_500;

export const VIEW_IDS = {
  SIDEBAR: "dependencyDoctor.sidebarView",
  GRAPH_PANEL: "dependencyDoctor.graphPanel",
} as const;

export const COMMAND_IDS = {
  CONNECT_GITHUB: "dependencyDoctor.connectGithub",
  DISCONNECT_GITHUB: "dependencyDoctor.disconnectGithub",
  ANALYZE_LOCAL: "dependencyDoctor.analyzeLocal",
  ANALYZE_PULL_REQUEST: "dependencyDoctor.analyzePullRequest",
  OPEN_GRAPH: "dependencyDoctor.openGraph",
  REFRESH_ANALYSIS: "dependencyDoctor.refreshAnalysis",
  CLEAR_ANALYSIS: "dependencyDoctor.clearAnalysis",
  DIAGNOSE_AI: "dependencyDoctor.diagnoseWithAI",
  PREVIEW_FIX: "dependencyDoctor.previewFix",
  APPLY_FIX: "dependencyDoctor.applyFix",
  CHECK_BACKEND: "dependencyDoctor.checkBackend",
} as const;

export const FIX_PREVIEW_SCHEME = "dd-fix-preview";

export const SUPPORTED_SOURCE_EXTENSIONS = [
  ".ts",
  ".tsx",
  ".d.ts",
  ".mts",
  ".cts",
  ".js",
  ".jsx",
  ".mjs",
  ".cjs",
] as const;

export const IGNORED_PATH_SEGMENTS = new Set([
  "node_modules",
  ".git",
  "dist",
  "build",
  ".next",
  "coverage",
  ".venv",
  "__pycache__",
]);
