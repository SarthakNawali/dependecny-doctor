import { ChevronDown, RefreshCw, Square } from "lucide-react";
import { BackendStatus } from "./components/BackendStatus";
import { ErrorState, LoadingState } from "./components/ErrorState";
import { ModeSelector } from "./components/ModeSelector";
import { useAIDiagnosis } from "./hooks/useAIDiagnosis";
import { useAnalysis } from "./hooks/useAnalysis";
import { useVSCodeState } from "./hooks/useVSCode";
import { AnalysisReport } from "./pages/AnalysisReport";
import { Dashboard } from "./pages/Dashboard";
import { GithubAnalysis } from "./pages/GithubAnalysis";
import { LocalAnalysis } from "./pages/LocalAnalysis";
import { ExtensionStateSnapshot } from "./types";

interface AppProps {
  surfaceOverride?: "sidebar" | "graph";
  initialSnapshot?: ExtensionStateSnapshot;
}

export function App({ surfaceOverride, initialSnapshot }: AppProps) {
  const { state, postMessage } = useVSCodeState(initialSnapshot);
  const analysis = useAnalysis(state, postMessage);
<<<<<<< HEAD
  const surface = surfaceOverride ?? document.body.dataset.surface;
=======
  const ai = useAIDiagnosis(state, postMessage);
  const surface =
    surfaceOverride ??
    (document.body.getAttribute("data-surface") === "graph" ? "graph" : "sidebar");
>>>>>>> 557f393d8de5f826df2492518c014a4cea215b70

  if (surface === "graph") {
    return <Dashboard state={state} postMessage={postMessage} />;
  }

  const Setup = state.mode === "local" ? LocalAnalysis : GithubAnalysis;
  const setup = <Setup state={state} isAnalyzing={analysis.isAnalyzing} postMessage={postMessage} />;
  const result = analysis.result;
  return (
    <main className="sidebar">
      <ModeSelector mode={state.mode} onChange={analysis.setMode} />
      {result ? (
        <div className="source-actions">
          <details className="disclosure" key={result.id}>
            <summary>
              <ChevronDown size={16} />
              {state.mode === "local" ? "Change workspace" : "Change pull request"}
            </summary>
            {setup}
          </details>
          <button
            className="text-action"
            onClick={analysis.isAnalyzing ? analysis.cancelAnalysis : analysis.refreshAnalysis}
          >
            {analysis.isAnalyzing ? (
              <>
                <Square size={14} />
                Cancel
              </>
            ) : (
              <>
                <RefreshCw size={14} />
                Refresh
              </>
            )}
          </button>
        </div>
      ) : (
        setup
      )}

      {analysis.isAnalyzing && <LoadingState message={analysis.stage} />}
      {analysis.error && <ErrorState message={analysis.error} onRetry={analysis.refreshAnalysis} />}

      {result && (
        <AnalysisReport
<<<<<<< HEAD
          key={result.id}
          analysis={result}
          enableAIDiagnosis={state.enableAIDiagnosis}
=======
          analysis={analysis.result}
          aiState={ai.aiState}
          enableAIDiagnosis={ai.enableAIDiagnosis}
>>>>>>> 557f393d8de5f826df2492518c014a4cea215b70
          selectedNodeId={analysis.selectedNodeId}
          onOpenGraph={analysis.openGraph}
          onSelectNode={analysis.selectNode}
          onOpenFile={analysis.openFile}
          onDiagnoseWithAI={ai.diagnoseWithAI}
          onCancelAI={ai.cancelAI}
          onOpenAISettings={ai.openAISettings}
          onPreviewFix={ai.previewFix}
          onApplyFix={ai.applyFix}
          onCopyTest={ai.copyTestSuggestion}
          onClear={analysis.clearAnalysis}
        />
      )}
      <BackendStatus health={state.health} onRefresh={() => postMessage({ type: "checkBackend" })} />
    </main>
  );
}

export default App;
