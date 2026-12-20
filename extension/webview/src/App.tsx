import { ErrorState, LoadingState } from "./components/ErrorState";
import { Header } from "./components/Header";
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
  const ai = useAIDiagnosis(state, postMessage);
  const surface =
    surfaceOverride ??
    (document.body.getAttribute("data-surface") === "graph" ? "graph" : "sidebar");

  if (surface === "graph") {
    return <Dashboard state={state} postMessage={postMessage} />;
  }

  return (
    <div className="flex min-h-screen flex-col gap-2.5 p-2.5">
      <Header
        compact
        mode={state.mode}
        health={state.health}
        onCheckBackend={() => postMessage({ type: "checkBackend" })}
      />

      <ModeSelector mode={state.mode} onChange={analysis.setMode} />

      {state.mode === "local" ? (
        <LocalAnalysis state={state} isAnalyzing={analysis.isAnalyzing} postMessage={postMessage} />
      ) : (
        <GithubAnalysis state={state} isAnalyzing={analysis.isAnalyzing} postMessage={postMessage} />
      )}

      {analysis.isAnalyzing && <LoadingState message={analysis.stage} />}

      {analysis.error && (
        <ErrorState message={analysis.error} onRetry={analysis.refreshAnalysis} />
      )}

      {analysis.result && (
        <AnalysisReport
          analysis={analysis.result}
          aiState={ai.aiState}
          enableAIDiagnosis={ai.enableAIDiagnosis}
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
    </div>
  );
}

export default App;
