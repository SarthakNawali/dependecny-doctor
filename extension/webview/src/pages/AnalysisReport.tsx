import { AIDiagnosis } from "../components/AIDiagnosis";
import { ChangedFiles } from "../components/ChangedFiles";
import { ImpactSummary } from "../components/ImpactSummary";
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
  return (
    <div className="flex flex-col gap-2.5">
      <ImpactSummary analysis={analysis} onOpenGraph={onOpenGraph} showGraphButton />

      {analysis.warnings.length > 0 && (
        <div className="rounded border border-amber-500/40 bg-amber-500/10 p-2 text-[11px] text-amber-300">
          <div className="font-semibold">Warnings ({analysis.warnings.length})</div>
          <ul className="mt-1 list-disc pl-4">
            {analysis.warnings.slice(0, 4).map((w, idx) => (
              <li key={idx}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      <ChangedFiles
        analysis={analysis}
        selectedNodeId={selectedNodeId}
        onSelectNode={onSelectNode}
        onOpenFile={onOpenFile}
      />

      <AIDiagnosis
        diagnosis={analysis.aiDiagnosis}
        enableAIDiagnosis={enableAIDiagnosis}
        canReviewInWorkspace={analysis.source === "local"}
        onReviewFix={onReviewFix}
      />

      <button
        type="button"
        onClick={onClear}
        className="dd-btn-secondary rounded px-3 py-1.5 text-xs"
      >
        Clear Results
      </button>
    </div>
  );
}
