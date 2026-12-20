import { useCallback, useEffect, useState } from "react";
import { ExtensionStateSnapshot, WebviewToExtensionMessage } from "../types";

interface VSCodeApi {
  postMessage: (message: WebviewToExtensionMessage) => void;
  getState: () => unknown;
  setState: (state: unknown) => void;
}

declare global {
  function acquireVsCodeApi(): VSCodeApi;
}

let cachedVsCodeApi: VSCodeApi | null = null;

export function getVsCodeApi(): VSCodeApi | null {
  if (cachedVsCodeApi) {
    return cachedVsCodeApi;
  }
  if (typeof acquireVsCodeApi === "function") {
    cachedVsCodeApi = acquireVsCodeApi();
    return cachedVsCodeApi;
  }
  return null;
}

const DEFAULT_SNAPSHOT: ExtensionStateSnapshot = {
  mode: "local",
  trusted: true,
  health: {
    local: { state: "disconnected", url: "http://127.0.0.1:8000" },
    cloud: { state: "disconnected", url: "http://127.0.0.1:8001" },
  },
  auth: { status: "signed_out" },
  workspaces: [],
  repositories: [],
  repositoriesLoading: false,
  pullRequests: [],
  pullRequestsLoading: false,
  pullRequestStateFilter: "open",
  analysisStatus: "idle",
  aiState: { status: "disabled" },
  enableAIDiagnosis: false,
  graphLayout: "hierarchical",
};

export function useVSCodeState(initialOverride?: ExtensionStateSnapshot): {
  state: ExtensionStateSnapshot;
  postMessage: (msg: WebviewToExtensionMessage) => void;
} {
  const [state, setState] = useState<ExtensionStateSnapshot>(initialOverride ?? DEFAULT_SNAPSHOT);

  useEffect(() => {
    const handleMessage = (event: MessageEvent): void => {
      const data = event.data as { type?: string; state?: ExtensionStateSnapshot } | undefined;
      if (data?.type === "stateUpdate" && data.state) {
        setState(data.state);
      }
    };
    window.addEventListener("message", handleMessage);
    getVsCodeApi()?.postMessage({ type: "ready" });
    return () => {
      window.removeEventListener("message", handleMessage);
    };
  }, []);

  const postMessage = useCallback((msg: WebviewToExtensionMessage): void => {
    getVsCodeApi()?.postMessage(msg);
  }, []);

  return { state, postMessage };
}
