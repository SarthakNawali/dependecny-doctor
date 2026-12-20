import { ChevronDown, Wrench } from "lucide-react";
import { DiagnosisFinding } from "../types";

interface SuggestedFixesProps {
  findings: DiagnosisFinding[];
  canReviewInWorkspace: boolean;
  onReviewFix: (finding: DiagnosisFinding) => void;
}

export function SuggestedFixes({ findings, canReviewInWorkspace, onReviewFix }: SuggestedFixesProps) {
  return (
    <section className="suggestions">
      {findings.map((finding, i) => (
        <details key={finding.case_id} open={i === 0} className="disclosure">
          <summary>
            <ChevronDown size={16} />
            {finding.path}
            {finding.line ? `:${finding.line}` : ""}
          </summary>
          <p className="muted">{finding.code.replaceAll("_", " ")}</p>
          <p>{finding.root_cause}</p>
          <h3>Suggested fix</h3>
          <p>{finding.suggested_fix}</p>
          {finding.code_example && <pre className="command">{finding.code_example}</pre>}
          <h3>Regression test</h3>
          <p>{finding.regression_test}</p>
          {canReviewInWorkspace && (
            <button className="action dd-btn-secondary" onClick={() => onReviewFix(finding)}>
              <Wrench size={15} />
              Review in editor
            </button>
          )}
        </details>
      ))}
    </section>
  );
}
