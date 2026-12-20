import { FolderGit2, GitPullRequest } from "lucide-react";
import { AnalysisMode } from "../types";

export function ModeSelector({
  mode,
  onChange,
}: {
  mode: AnalysisMode;
  onChange: (mode: AnalysisMode) => void;
}) {
  return (
    <div className="tabs mode-selector" role="group" aria-label="Analysis mode">
      <button aria-pressed={mode === "local"} onClick={() => onChange("local")}>
        <FolderGit2 size={16} />
        Local
      </button>
      <button aria-pressed={mode === "github"} onClick={() => onChange("github")}>
        <GitPullRequest size={16} />
        GitHub PR
      </button>
    </div>
  );
}
