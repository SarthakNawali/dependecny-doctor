import { ChevronDown, Sparkles, Trash2 } from "lucide-react";
import { AIDiagnosis } from "../components/AIDiagnosis";
import { ChangedFiles } from "../components/ChangedFiles";
import { ImpactSummary } from "../components/ImpactSummary";
<<<<<<< HEAD
import { reportWarnings, WarningLabel, Warnings } from "../components/Warnings";
import { AnalysisViewModel, DiagnosisFinding } from "../types";
=======
import { AIStateSnapshot, AnalysisViewModel, NormalizedAIFinding } from "../types";
>>>>>>> 557f393d8de5f826df2492518c014a4cea215b70

interface AnalysisReportProps {
  analysis: AnalysisViewModel;
  aiState: AIStateSnapshot;
  enableAIDiagnosis: boolean;
  selectedNodeId?: string;
  onOpenGraph: () => void;
  onSelectNode: (nodeId: string) => void;
  onOpenFile: (nodeId: string, line?: number) => void;
  onDiagnoseWithAI: () => void;
  onCancelAI: () => void;
  onOpenAISettings: () => void;
  onPreviewFix: (finding: NormalizedAIFinding) => void;
  onApplyFix: (finding: NormalizedAIFinding) => void;
  onCopyTest: (text: string) => void;
  onClear: () => void;
}

export function AnalysisReport({
  analysis,
  aiState,
  enableAIDiagnosis,
  selectedNodeId,
  onOpenGraph,
  onSelectNode,
  onOpenFile,
  onDiagnoseWithAI,
  onCancelAI,
  onOpenAISettings,
  onPreviewFix,
  onApplyFix,
  onCopyTest,
  onClear,
}: AnalysisReportProps) {
  const warnings = reportWarnings(analysis);
  return (
    <section className="sidebar-report">
      <ImpactSummary analysis={analysis} onOpenGraph={onOpenGraph} onOpenFile={onOpenFile} />
      {(!analysis.complete || warnings.length > 0) && (
        <details className="disclosure">
          <summary className="warning">
            <ChevronDown size={16} />
            <WarningLabel complete={analysis.complete} count={warnings.length} />
          </summary>
          <Warnings analysis={analysis} warnings={warnings} onOpenFile={onOpenFile} />
        </details>
      )}
      <ChangedFiles
        analysis={analysis}
        selectedNodeId={selectedNodeId}
        inline
        onSelectNode={onSelectNode}
        onOpenFile={onOpenFile}
      />
<<<<<<< HEAD
      <details className="disclosure">
        <summary>
          <ChevronDown size={16} />
          <Sparkles size={15} />
          AI diagnosis
          {!!analysis.aiDiagnosis?.findings.length && (
            <span className="count">{analysis.aiDiagnosis.findings.length}</span>
          )}
        </summary>
        <AIDiagnosis
          diagnosis={analysis.aiDiagnosis}
          enableAIDiagnosis={enableAIDiagnosis}
          canReviewInWorkspace={analysis.source === "local"}
          onReviewFix={onReviewFix}
        />
      </details>
      <button className="clear-action" onClick={onClear}>
        <Trash2 size={14} />
        Clear results
=======

      <AIDiagnosis
        analysis={analysis}
        aiState={aiState}
        enableAIDiagnosis={enableAIDiagnosis}
        selectedNodeId={selectedNodeId}
        onDiagnose={onDiagnoseWithAI}
        onCancel={onCancelAI}
        onOpenSettings={onOpenAISettings}
        onHighlightNode={(nodeId) => {
          onSelectNode(nodeId);
          onOpenGraph();
        }}
        onOpenFile={onOpenFile}
        onPreviewFix={onPreviewFix}
        onApplyFix={onApplyFix}
        onCopyTest={onCopyTest}
      />

      <button
        type="button"
        onClick={onClear}
        className="dd-btn-secondary rounded px-3 py-1.5 text-xs"
      >
        Clear Results
>>>>>>> 557f393d8de5f826df2492518c014a4cea215b70
      </button>
    </section>
  );
}
