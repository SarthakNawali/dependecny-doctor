import { Sparkles, Wrench } from "lucide-react";
import { DiagnosisFinding } from "../types";

interface SuggestedFixesProps {
  findings: DiagnosisFinding[];
  canReviewInWorkspace: boolean;
  onReviewFix: (finding: DiagnosisFinding) => void;
}

export function SuggestedFixes({
  findings,
  canReviewInWorkspace,
  onReviewFix,
}: SuggestedFixesProps) {
  if (findings.length === 0) {
    return null;
  }

  return (
    <div className="flex flex-col gap-2">
      {findings.map((finding) => (
        <div key={finding.case_id} className="rounded border border-current/20 p-2.5 text-xs">
          <div className="flex items-center justify-between gap-2">
            <span className="flex items-center gap-1 font-semibold text-sky-400">
              <Sparkles className="h-3 w-3 shrink-0" />
              <span>
                {finding.path}
                {finding.line ? `:${finding.line}` : ""}
              </span>
            </span>
            <span className="rounded bg-slate-500/20 px-1.5 py-0.5 text-[10px]">
              {finding.code}
            </span>
          </div>
          <p className="mt-1 text-[11px] opacity-85">{finding.root_cause}</p>
          <p className="mt-1 text-[11px]">
            <span className="font-medium">Suggested Fix:</span> {finding.suggested_fix}
          </p>
          {finding.code_example && (
            <pre className="mt-1 overflow-x-auto rounded bg-black/25 p-1.5 text-[10px]">
              {finding.code_example}
            </pre>
          )}
          <p className="mt-1 text-[11px] opacity-80">
            <span className="font-medium">Test:</span> {finding.regression_test}
          </p>
          {canReviewInWorkspace && (
            <button
              type="button"
              onClick={() => onReviewFix(finding)}
              className="dd-btn-secondary mt-2 inline-flex items-center gap-1 rounded px-2 py-1 text-[11px]"
            >
              <Wrench className="h-3 w-3" />
              <span>Review in Editor</span>
            </button>
          )}
        </div>
      ))}
    </div>
  );
}
