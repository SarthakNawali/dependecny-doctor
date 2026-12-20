import { useState } from "react";
import { RefreshCw, Trash2 } from "lucide-react";
import { AIDiagnosis } from "../components/AIDiagnosis";
import { ChangedFiles } from "../components/ChangedFiles";
import { ErrorState, LoadingState } from "../components/ErrorState";
import { FileDetails } from "../components/FileDetails";
import { Header } from "../components/Header";
import { ImpactSummary } from "../components/ImpactSummary";
import { DependencyGraph } from "../graph/DependencyGraph";
import { useAIDiagnosis } from "../hooks/useAIDiagnosis";
import { useAnalysis } from "../hooks/useAnalysis";
import { ExtensionStateSnapshot, WebviewToExtensionMessage } from "../types";

interface DashboardProps {
  state: ExtensionStateSnapshot;
  postMessage: (msg: WebviewToExtensionMessage) => void;
}

export function Dashboard({ state, postMessage }: DashboardProps) {
  const analysis = useAnalysis(state, postMessage);
  const ai = useAIDiagnosis(state, postMessage);
  const [activeTab, setActiveTab] = useState<"graph" | "files" | "ai">("graph");

  return (
    <div className="flex h-screen flex-col gap-3 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex-1">
          <Header
            mode={state.mode}
            health={state.health}
            onCheckBackend={() => postMessage({ type: "checkBackend" })}
          />
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={analysis.refreshAnalysis}
            disabled={analysis.isAnalyzing}
            className="dd-btn-secondary inline-flex items-center gap-1 rounded px-2.5 py-1.5 text-xs disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${analysis.isAnalyzing ? "animate-spin" : ""}`} />
            <span>Refresh</span>
          </button>
          <button
            type="button"
            onClick={analysis.clearAnalysis}
            className="dd-btn-secondary inline-flex items-center gap-1 rounded px-2.5 py-1.5 text-xs"
          >
            <Trash2 className="h-3.5 w-3.5" />
            <span>Clear</span>
          </button>
        </div>
      </div>

      {analysis.isAnalyzing && <LoadingState message={analysis.stage} />}
      {analysis.error && (
        <ErrorState message={analysis.error} onRetry={analysis.refreshAnalysis} />
      )}

      {!analysis.result ? (
        <div className="dd-card flex flex-1 flex-col items-center justify-center gap-2 rounded-md p-6 text-center text-xs opacity-80">
          <p className="text-sm font-semibold">No Analysis Loaded</p>
          <p className="max-w-md opacity-75">
            Run Local Repository Analysis or GitHub Pull Request Analysis from the Dependency Doctor sidebar or Command Palette to visualize impacted dependencies.
          </p>
        </div>
      ) : (
        <div className="flex min-h-0 flex-1 flex-col gap-2.5">
          <ImpactSummary analysis={analysis.result} showGraphButton={false} />

          <div className="flex items-center gap-1 border-b border-current/20 pb-1 text-xs">
            <button
              type="button"
              onClick={() => setActiveTab("graph")}
              className={`rounded px-2.5 py-1 font-medium ${activeTab === "graph" ? "dd-btn-primary" : "dd-btn-secondary"}`}
            >
              Dependency Graph ({analysis.result.nodes.length})
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("files")}
              className={`rounded px-2.5 py-1 font-medium ${activeTab === "files" ? "dd-btn-primary" : "dd-btn-secondary"}`}
            >
              Changed & Impacted Files
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("ai")}
              className={`rounded px-2.5 py-1 font-medium ${activeTab === "ai" ? "dd-btn-primary" : "dd-btn-secondary"}`}
            >
              AI Diagnosis
              {ai.result?.findings.length ? ` (${ai.result.findings.length})` : ""}
            </button>
          </div>

          {activeTab === "graph" && (
            <div className="grid min-h-0 flex-1 grid-cols-1 gap-3 lg:grid-cols-3">
              <div className="h-[520px] min-h-[440px] lg:col-span-2 lg:h-full">
                <DependencyGraph
                  analysis={analysis.result}
                  defaultLayout={state.graphLayout}
                  selectedNodeId={analysis.selectedNodeId}
                  onSelectNode={analysis.selectNode}
                />
              </div>
              <div className="flex flex-col gap-2.5 overflow-y-auto">
                <FileDetails
                  analysis={analysis.result}
                  nodeId={analysis.selectedNodeId}
                  onOpenFile={analysis.openFile}
                />
                {analysis.result.issues.length > 0 && (
                  <div className="rounded border border-amber-500/40 bg-amber-500/10 p-2.5 text-xs">
                    <div className="font-semibold text-amber-300">
                      Coverage & Parser Diagnostics ({analysis.result.issues.length})
                    </div>
                    <ul className="mt-1.5 flex flex-col gap-1 text-[11px] opacity-90">
                      {analysis.result.issues.map((issue, idx) => (
                        <li key={`${issue.code}-${idx}`} className="rounded bg-black/20 px-2 py-1">
                          <span className="font-mono text-[10px] text-amber-300">[{issue.code}]</span>{" "}
                          {issue.path ? <span className="font-medium">{issue.path}{issue.line ? `:${issue.line}` : ""} — </span> : null}
                          <span>{issue.message}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            </div>
          )}

          {activeTab === "files" && (
            <div className="grid min-h-0 flex-1 grid-cols-1 gap-3 overflow-y-auto lg:grid-cols-2">
              <ChangedFiles
                analysis={analysis.result}
                selectedNodeId={analysis.selectedNodeId}
                onSelectNode={(id) => {
                  analysis.selectNode(id);
                }}
                onOpenFile={analysis.openFile}
              />
              <FileDetails
                analysis={analysis.result}
                nodeId={analysis.selectedNodeId}
                onOpenFile={analysis.openFile}
              />
            </div>
          )}

          {activeTab === "ai" && (
            <div className="overflow-y-auto">
              <AIDiagnosis
                analysis={analysis.result}
                aiState={ai.aiState}
                enableAIDiagnosis={ai.enableAIDiagnosis}
                selectedNodeId={analysis.selectedNodeId}
                onDiagnose={ai.diagnoseWithAI}
                onCancel={ai.cancelAI}
                onOpenSettings={ai.openAISettings}
                onHighlightNode={(nodeId) => {
                  analysis.selectNode(nodeId);
                  setActiveTab("graph");
                }}
                onOpenFile={analysis.openFile}
                onPreviewFix={ai.previewFix}
                onApplyFix={ai.applyFix}
                onCopyTest={ai.copyTestSuggestion}
              />
            </div>
          )}
        </div>
      )}
    </div>
  );
}
