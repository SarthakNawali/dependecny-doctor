import { ChevronDown, Sparkles, Trash2 } from "lucide-react";
import { AIDiagnosis } from "../components/AIDiagnosis";
import { ChangedFiles } from "../components/ChangedFiles";
import { ImpactSummary } from "../components/ImpactSummary";
import { reportWarnings, WarningLabel, Warnings } from "../components/Warnings";
import { AnalysisViewModel, DiagnosisFinding } from "../types";

interface AnalysisReportProps {
  analysis: AnalysisViewModel;
  enableAIDiagnosis: boolean;
  selectedNodeId?: string;
  onOpenGraph: () => void;
  onSelectNode: (nodeId: string) => void;
  onOpenFile: (nodeId: string, line?: number) => void;
  onReviewFix: (finding: DiagnosisFinding) => void;
  onClear: () => void;
}

export function AnalysisReport({
  analysis,
  enableAIDiagnosis,
  selectedNodeId,
  onOpenGraph,
  onSelectNode,
  onOpenFile,
  onReviewFix,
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
      </button>
    </section>
  );
}
