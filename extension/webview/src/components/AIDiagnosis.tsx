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
  if (diagnosis?.status === "ok" && diagnosis.findings.length) {
    return (
      <SuggestedFixes
        findings={diagnosis.findings}
        canReviewInWorkspace={canReviewInWorkspace}
        onReviewFix={onReviewFix}
      />
    );
  }
  if (diagnosis?.status === "no_changes" || diagnosis?.status === "ok") {
    return <p className="muted">No findings need an AI diagnosis.</p>;
  }
  return (
    <div className="ai-note">
      <h2>{enableAIDiagnosis ? "AI diagnosis is unavailable right now." : "AI diagnosis is off"}</h2>
      <p>
        Static dependency analysis is ready.{" "}
        {enableAIDiagnosis ? (
          "Refresh the analysis to try again."
        ) : (
          <>
            To use Bedrock, configure it and enable <code>dependencyDoctor.enableAIDiagnosis</code> in
            Settings.
          </>
        )}
      </p>
    </div>
  );
}
