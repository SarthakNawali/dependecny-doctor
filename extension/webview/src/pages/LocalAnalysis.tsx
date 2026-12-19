import { FolderGit2, RefreshCw, ShieldAlert } from "lucide-react";
import { AnalyzeButton } from "../components/AnalyzeButton";
import { ExtensionStateSnapshot, WebviewToExtensionMessage } from "../types";

interface LocalAnalysisProps {
  state: ExtensionStateSnapshot;
  isAnalyzing: boolean;
  postMessage: (msg: WebviewToExtensionMessage) => void;
}

export function LocalAnalysis({ state, isAnalyzing, postMessage }: LocalAnalysisProps) {
  const selected = state.workspaces.find((w) => w.path === state.selectedWorkspacePath);
  const localState = state.health.local.state;
  const localConnected = localState === "connected";
  const localChecking = localState === "connecting" || localState === "disconnected";
  const canAnalyze = Boolean(state.trusted && selected?.isGitRepo && localConnected);

  return (
    <div className="flex flex-col gap-2.5">
      {!state.trusted && (
        <div className="flex items-start gap-2 rounded border border-amber-500/50 bg-amber-500/10 p-2.5 text-[11px] text-amber-300">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
          <span>Local analysis is disabled in untrusted workspaces. Trust the workspace or switch to GitHub PR mode.</span>
        </div>
      )}

      <div className="dd-card flex flex-col gap-2 rounded-md p-2.5 text-xs">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-1.5 font-semibold">
            <FolderGit2 className="h-3.5 w-3.5" />
            <span>Workspace</span>
          </div>
          <button
            type="button"
            onClick={() => postMessage({ type: "refreshWorkspaces" })}
            title="Refresh workspace folders"
            className="dd-btn-secondary rounded p-1"
          >
            <RefreshCw className="h-3 w-3" />
          </button>
        </div>

        <select
          aria-label="Select local workspace"
          value={state.selectedWorkspacePath ?? ""}
          onChange={(e) => {
            if (e.target.value) {
              postMessage({ type: "selectWorkspace", path: e.target.value });
            }
          }}
          className="dd-input w-full rounded px-2 py-1.5 text-xs"
        >
          {state.workspaces.length === 0 ? (
            <option value="">No open workspace folder</option>
          ) : (
            state.workspaces.map((ws) => (
              <option key={ws.id} value={ws.path}>
                {ws.name} {ws.isGitRepo ? "" : "(Not a Git repo)"}
              </option>
            ))
          )}
        </select>

        {selected && !selected.isGitRepo && (
          <p className="text-[11px] text-amber-400">
            Selected folder does not contain a .git directory.
          </p>
        )}

        {selected?.hasUnsavedFiles && (
          <p className="text-[11px] text-amber-300">
            Unsaved editor edits detected. Analysis covers saved files against Git HEAD.
          </p>
        )}

        {localChecking && (
          <p className="text-[11px] text-amber-300">
            Checking local analysis backend ({state.health.local.url})...
          </p>
        )}

        {!localConnected && !localChecking && (
          <p className="text-[11px] text-amber-400">
            Local analysis backend ({state.health.local.url}) is offline. Start with{" "}
            <code>python -m backend.main</code>.
            {state.health.local.detail ? ` (${state.health.local.detail})` : ""}
          </p>
        )}
      </div>

      <AnalyzeButton
        label="Analyze Local Changes"
        disabled={!canAnalyze}
        isAnalyzing={isAnalyzing}
        onAnalyze={() => postMessage({ type: "analyzeLocal" })}
        onCancel={() => postMessage({ type: "cancelAnalysis" })}
      />
    </div>
  );
}
