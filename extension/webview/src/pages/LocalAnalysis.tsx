import { RefreshCw } from "lucide-react";
import { AnalyzeButton } from "../components/AnalyzeButton";
import { ExtensionStateSnapshot, WebviewToExtensionMessage } from "../types";

interface LocalAnalysisProps {
  state: ExtensionStateSnapshot;
  isAnalyzing: boolean;
  postMessage: (msg: WebviewToExtensionMessage) => void;
}

export function LocalAnalysis({ state, isAnalyzing, postMessage }: LocalAnalysisProps) {
  const selected = state.workspaces.find((w) => w.path === state.selectedWorkspacePath);
  const local = state.health.local;
  const ready = local.state === "connected";
  const checking = local.state === "connecting" || local.state === "disconnected";
  return (
    <section className="setup">
      <div className="field">
        <div className="field-label">
          <label htmlFor="workspace">Workspace</label>
          <button
            className="icon-action"
            onClick={() => postMessage({ type: "refreshWorkspaces" })}
            title="Refresh workspace folders"
            aria-label="Refresh workspace folders"
          >
            <RefreshCw size={15} />
          </button>
        </div>
        <select
          id="workspace"
          className="dd-input"
          value={selected?.path ?? ""}
          disabled={!state.workspaces.length || isAnalyzing}
          onChange={(e) => postMessage({ type: "selectWorkspace", path: e.target.value })}
        >
          {!selected && (
            <option disabled value="">
              {state.workspaces.length ? "Choose a folder" : "No folder open"}
            </option>
          )}
          {state.workspaces.map((ws) => (
            <option key={ws.id} value={ws.path}>
              {ws.name}
              {!ws.isGitRepo && " (no Git repository)"}
            </option>
          ))}
        </select>
        {!state.trusted ? (
          <p className="warning">Trust this workspace to analyze it locally, or switch to GitHub PR.</p>
        ) : !selected?.isGitRepo ? (
          <p className="muted">Open a Git repository in VS Code to analyze changes.</p>
        ) : selected.hasUnsavedFiles ? (
          <p className="warning">Some edits are unsaved. You can save them when you start analysis.</p>
        ) : (
          <p className="muted">Compare saved changes with the last commit.</p>
        )}
      </div>
      {checking && (
        <p className="muted" role="status">
          Checking the local service…
        </p>
      )}
      {!ready && !checking && (
        <div className="warning" role="alert">
          <p>Local service offline. Run this in the Dependency Doctor project, then recheck below.</p>
          <code className="command">python -m backend.main</code>
          <details>
            <summary>Connection details</summary>
            {local.url} {local.detail}
          </details>
        </div>
      )}
      <AnalyzeButton
        label="Analyze local changes"
        disabled={!state.trusted || !selected?.isGitRepo || !ready}
        isAnalyzing={isAnalyzing}
        onAnalyze={() => postMessage({ type: "analyzeLocal" })}
        onCancel={() => postMessage({ type: "cancelAnalysis" })}
      />
    </section>
  );
}
