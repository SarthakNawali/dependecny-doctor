import { Check, Eye, Wrench } from "lucide-react";
import { NormalizedAIFinding, SuggestedFixModel } from "../types";

interface SuggestedFixesProps {
  fixes: SuggestedFixModel[];
  findings: NormalizedAIFinding[];
  onPreviewFix: (finding: NormalizedAIFinding) => void;
  onApplyFix: (finding: NormalizedAIFinding) => void;
}

export function SuggestedFixes({
  fixes,
  findings,
  onPreviewFix,
  onApplyFix,
}: SuggestedFixesProps) {
  if (fixes.length === 0) {
    return null;
  }

  const findingById = new Map(findings.map((f) => [f.id, f]));

  return (
    <div className="dd-card flex flex-col gap-2 rounded-md p-3 text-xs">
      <div className="font-semibold">Suggested Fixes ({fixes.length})</div>
      {fixes.map((fix) => {
        const related = findingById.get(fix.findingId);
        return (
          <div key={fix.id} className="rounded border border-current/20 p-2.5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold text-sky-400">{fix.title}</span>
              <span className="font-mono text-[10px] opacity-80">
                {fix.filePath}
                {fix.line ? `:${fix.line}` : ""}
              </span>
            </div>
            <p className="mt-1 text-[11px] opacity-90">{fix.description}</p>
            {fix.codeExample && (
              <pre className="mt-1.5 overflow-x-auto rounded bg-black/25 p-1.5 text-[10px]">
                {fix.codeExample}
              </pre>
            )}
            {fix.readOnlyReason && (
              <p className="mt-1 text-[10px] opacity-70">{fix.readOnlyReason}</p>
            )}
            {related && (
              <div className="mt-2 flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => onPreviewFix(related)}
                  className="dd-btn-secondary inline-flex items-center gap-1 rounded px-2 py-1 text-[11px]"
                >
                  <Eye className="h-3 w-3" />
                  <span>Preview Fix</span>
                </button>
                {fix.canAutoApply && (
                  <button
                    type="button"
                    onClick={() => onApplyFix(related)}
                    className="dd-btn-primary inline-flex items-center gap-1 rounded px-2 py-1 text-[11px]"
                  >
                    <Check className="h-3 w-3" />
                    <span>Apply Fix</span>
                  </button>
                )}
                {!fix.canAutoApply && (
                  <span className="inline-flex items-center gap-1 text-[10px] opacity-70">
                    <Wrench className="h-3 w-3" />
                    Manual edit required
                  </span>
                )}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
