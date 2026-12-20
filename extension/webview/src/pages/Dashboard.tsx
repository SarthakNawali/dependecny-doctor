import { useState, useSyncExternalStore } from "react";
import { Files, Network, RefreshCw, Sparkles, Square, Trash2 } from "lucide-react";
import { AIDiagnosis } from "../components/AIDiagnosis";
import { ChangedFiles } from "../components/ChangedFiles";
import { ErrorState, LoadingState } from "../components/ErrorState";
import { FileDetails } from "../components/FileDetails";
import { Header } from "../components/Header";
import { ImpactSummary } from "../components/ImpactSummary";
import { reportWarnings, WarningLabel, Warnings } from "../components/Warnings";
import { DependencyGraph } from "../graph/DependencyGraph";
import { useAIDiagnosis } from "../hooks/useAIDiagnosis";
import { useAnalysis } from "../hooks/useAnalysis";
import { ExtensionStateSnapshot, WebviewToExtensionMessage } from "../types";

interface DashboardProps {
  state: ExtensionStateSnapshot;
  postMessage: (msg: WebviewToExtensionMessage) => void;
}

function subscribe(resize: () => void) {
  window.addEventListener("resize", resize);
  return () => window.removeEventListener("resize", resize);
}

export function Dashboard({ state, postMessage }: DashboardProps) {
<<<<<<< HEAD
  const actions = useAnalysis(state, postMessage);
  const { result, isAnalyzing, selectedNodeId, openFile, selectNode } = actions;
  const [tab, setTab] = useState<"graph" | "files" | "ai" | "warnings">("graph");
  const compact = useSyncExternalStore(subscribe, () => window.innerWidth < 880);
  const warnings = result ? reportWarnings(result) : [];
  const hasWarnings = !!result && (!result.complete || warnings.length > 0);
  const active = tab === "warnings" && !hasWarnings ? "graph" : tab;
  const showDetails = selectedNodeId && (active === "graph" || (active === "files" && !compact));
=======
  const analysis = useAnalysis(state, postMessage);
  const ai = useAIDiagnosis(state, postMessage);
  const [activeTab, setActiveTab] = useState<"graph" | "files" | "ai">("graph");
>>>>>>> 557f393d8de5f826df2492518c014a4cea215b70

  return (
    <main className="dashboard">
      <Header
        analysis={result}
        health={state.health}
        onCheckBackend={() => postMessage({ type: "checkBackend" })}
      >
        {(result || isAnalyzing) && (
          <div className="report-actions">
            <button
              className="action dd-btn-secondary"
              onClick={isAnalyzing ? actions.cancelAnalysis : actions.refreshAnalysis}
            >
              {isAnalyzing ? (
                <>
                  <Square size={14} />
                  Cancel
                </>
              ) : (
                <>
                  <RefreshCw size={15} />
                  Refresh
                </>
              )}
            </button>
            <button
              className="icon-action"
              title="Clear results"
              aria-label="Clear results"
              disabled={isAnalyzing}
              onClick={actions.clearAnalysis}
            >
<<<<<<< HEAD
              <Trash2 size={16} />
=======
              Changed & Impacted Files
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("ai")}
              className={`rounded px-2.5 py-1 font-medium ${activeTab === "ai" ? "dd-btn-primary" : "dd-btn-secondary"}`}
            >
              AI Diagnosis
              {ai.result?.findings.length ? ` (${ai.result.findings.length})` : ""}
>>>>>>> 557f393d8de5f826df2492518c014a4cea215b70
            </button>
          </div>
        )}
      </Header>
      {isAnalyzing && <LoadingState message={actions.stage} />}
      {actions.error && <ErrorState message={actions.error} onRetry={actions.refreshAnalysis} />}

      {!result ? (
        !isAnalyzing &&
        !actions.error && (
          <div className="empty">
            <Network size={28} />
            <h2>Run an analysis to see dependencies</h2>
            <p>Choose a workspace or pull request in the Dependency Doctor sidebar.</p>
          </div>
        )
      ) : (
        <>
          <ImpactSummary analysis={result} onOpenFile={openFile} />
          <div className="views" role="group" aria-label="Report view">
            <button aria-pressed={active === "graph"} onClick={() => setTab("graph")}>
              <Network size={16} />
              Graph
            </button>
            <button aria-pressed={active === "files"} onClick={() => setTab("files")}>
              <Files size={16} />
              Files
            </button>
            <button aria-pressed={active === "ai"} onClick={() => setTab("ai")}>
              <Sparkles size={16} />
              AI diagnosis
            </button>
            {hasWarnings && (
              <button
                className="warning"
                aria-pressed={active === "warnings"}
                onClick={() => setTab("warnings")}
              >
                <WarningLabel complete={result.complete} count={warnings.length} />
              </button>
            )}
          </div>
          <div
            key={result.id}
            className={
              active === "graph"
                ? "workspace"
                : active === "files"
                  ? "workspace file-workspace"
                  : "reading-pane"
            }
          >
            {active === "graph" && (
              <DependencyGraph
                analysis={result}
                defaultLayout={state.graphLayout}
                selectedNodeId={selectedNodeId}
                onSelectNode={selectNode}
              />
            )}
            {active === "files" && (
              <ChangedFiles
                analysis={result}
                selectedNodeId={selectedNodeId}
                onSelectNode={selectNode}
                onOpenFile={openFile}
                inline={compact}
              />
            )}
            {showDetails && (
              <aside className="file-details" key={selectedNodeId}>
                <FileDetails
                  analysis={result}
                  nodeId={selectedNodeId}
                  onSelectNode={selectNode}
                  onOpenFile={openFile}
                />
              </aside>
            )}
            {active === "warnings" && (
              <Warnings analysis={result} warnings={warnings} onOpenFile={openFile} />
            )}
            {active === "ai" && (
              <AIDiagnosis
<<<<<<< HEAD
                diagnosis={result.aiDiagnosis}
                enableAIDiagnosis={state.enableAIDiagnosis}
                canReviewInWorkspace={result.source === "local"}
                onReviewFix={(finding) => postMessage({ type: "applyFix", finding })}
=======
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
>>>>>>> 557f393d8de5f826df2492518c014a4cea215b70
              />
            )}
          </div>
        </>
      )}
    </main>
  );
}
