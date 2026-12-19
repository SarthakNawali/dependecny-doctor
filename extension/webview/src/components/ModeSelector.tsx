import { FolderGit2, GitPullRequest } from "lucide-react";
import { AnalysisMode } from "../types";

interface ModeSelectorProps {
  mode: AnalysisMode;
  onChange: (mode: AnalysisMode) => void;
}

export function ModeSelector({ mode, onChange }: ModeSelectorProps) {
  return (
    <div className="dd-card grid grid-cols-2 gap-1 rounded-md p-1" role="tablist" aria-label="Analysis mode">
      <button
        type="button"
        role="tab"
        aria-selected={mode === "local"}
        onClick={() => onChange("local")}
        className={`flex items-center justify-center gap-1.5 rounded px-2 py-1.5 text-xs font-medium transition ${
          mode === "local" ? "dd-btn-primary" : "opacity-75 hover:opacity-100"
        }`}
      >
        <FolderGit2 className="h-3.5 w-3.5" />
        <span>Local</span>
      </button>
      <button
        type="button"
        role="tab"
        aria-selected={mode === "github"}
        onClick={() => onChange("github")}
        className={`flex items-center justify-center gap-1.5 rounded px-2 py-1.5 text-xs font-medium transition ${
          mode === "github" ? "dd-btn-primary" : "opacity-75 hover:opacity-100"
        }`}
      >
        <GitPullRequest className="h-3.5 w-3.5" />
        <span>GitHub PR</span>
      </button>
    </div>
  );
}
