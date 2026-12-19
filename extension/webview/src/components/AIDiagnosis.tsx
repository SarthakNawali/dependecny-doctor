import { Sparkles } from "lucide-react";
import { Diagnosis, DiagnosisFinding } from "../types";
import { SuggestedFixes } from "./SuggestedFixes";

interface AIDiagnosisProps {
  diagnosis?: Diagnosis;
  enableAIDiagnosis: boolean;
  canReviewInWorkspace: boolean;
  onReviewFix: (finding: DiagnosisFinding) => void;
}

export function AIDiagnosis({
  diagnosis,
  enableAIDiagnosis,
  canReviewInWorkspace,
  onReviewFix,
}: AIDiagnosisProps) {
  const unavailable =
    !diagnosis ||
    diagnosis.status === "disabled" ||
    diagnosis.status === "unavailable" ||
    diagnosis.status === "timeout" ||
    diagnosis.status === "invalid_response";

  return (
    <div className="dd-card flex flex-col gap-2 rounded-md p-3 text-xs">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-1.5 font-semibold">
          <Sparkles className="h-3.5 w-3.5 text-sky-400" />
          <span>AI Diagnosis</span>
        </div>
        {diagnosis && (
          <span className="rounded border border-current/20 px-1.5 py-0.5 text-[10px] uppercase">
            {diagnosis.status}
          </span>
        )}
      </div>

      {unavailable ? (
        <p className="text-[11px] opacity-80">
          {enableAIDiagnosis
            ? "AI diagnosis is unavailable right now. Static dependency analysis is ready."
            : "AI diagnosis is not enabled. Static dependency analysis is ready (enable dependencyDoctor.enableAIDiagnosis in Settings when Bedrock is configured)."}
        </p>
      ) : diagnosis.status === "no_changes" ? (
        <p className="text-[11px] opacity-80">No breaking changes required AI diagnosis.</p>
      ) : (
        <SuggestedFixes
          findings={diagnosis.findings}
          canReviewInWorkspace={canReviewInWorkspace}
          onReviewFix={onReviewFix}
        />
      )}
    </div>
  );
}
