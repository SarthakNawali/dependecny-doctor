import { Copy, FlaskConical } from "lucide-react";
import { RecommendedTestModel } from "../types";

interface RecommendedTestsProps {
  tests: RecommendedTestModel[];
  onCopyTest: (text: string) => void;
}

export function RecommendedTests({ tests, onCopyTest }: RecommendedTestsProps) {
  if (tests.length === 0) {
    return null;
  }

  return (
    <div className="dd-card flex flex-col gap-2 rounded-md p-3 text-xs">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 font-semibold">
          <FlaskConical className="h-3.5 w-3.5 text-emerald-400" />
          <span>Recommended Regression Tests ({tests.length})</span>
        </div>
        <span className="text-[10px] opacity-70">AI suggestions (not executed)</span>
      </div>

      {tests.map((test) => (
        <div key={test.id} className="rounded border border-current/20 p-2.5">
          <div className="flex items-center justify-between gap-2 text-[11px]">
            <span className="font-mono font-medium text-emerald-300">{test.targetFile}</span>
            <button
              type="button"
              onClick={() => onCopyTest(`${test.targetFile}: ${test.description}`)}
              className="dd-btn-secondary inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10px]"
            >
              <Copy className="h-3 w-3" />
              <span>Copy</span>
            </button>
          </div>
          <p className="mt-1 text-[11px] opacity-90">{test.description}</p>
        </div>
      ))}
    </div>
  );
}
