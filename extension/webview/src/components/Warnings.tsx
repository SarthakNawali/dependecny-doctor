import { AlertTriangle, ChevronDown, ExternalLink } from "lucide-react";
import { AnalysisViewModel, Issue } from "../types";

// The adapter includes issue messages in the flat warning list as well.
export function reportWarnings(analysis: AnalysisViewModel): Issue[] {
  const known = new Set(analysis.issues.map((issue) => issue.message));
  return [
    ...analysis.issues,
    ...[...new Set(analysis.warnings)]
      .filter((message) => !known.has(message))
      .map((message) => ({
        code: "snapshot",
        message,
      })),
  ];
}

export function WarningLabel({ complete, count }: { complete: boolean; count: number }) {
  return (
    <>
      <AlertTriangle size={16} />
      {complete ? "Warnings" : "Partial analysis"}
      {count > 0 && <span className="count">{count}</span>}
    </>
  );
}

export function Warnings({
  analysis,
  warnings,
  onOpenFile,
}: {
  analysis: AnalysisViewModel;
  warnings: Issue[];
  onOpenFile: (path: string, line?: number) => void;
}) {
  const groups = new Map<string, Issue[]>();
  for (const issue of warnings) {
    const path = issue.path ?? "";
    if (!groups.has(path)) groups.set(path, []);
    groups.get(path)!.push(issue);
  }
  const removed = new Set(
    analysis.changedFiles.filter((f) => f.status === "removed").map((f) => f.path),
  );
  return (
    <section className="warnings">
      <h2>{analysis.complete ? "Analysis warnings" : "Some dependencies may be missing"}</h2>
      {!analysis.complete && (
        <p className="muted">
          The analyzer couldn’t check every dependency. The impact count may be incomplete.
        </p>
      )}
      {[...groups].map(([path, items], index) => (
        <details key={path} open={index === 0} className="disclosure">
          <summary>
            <ChevronDown size={16} />
            {path || "Repository"} <span className="count">{items.length}</span>
          </summary>
          <ul>
            {items.map((issue, i) => (
              <li key={i}>
                <div className="issue-meta">
                  {issue.code.replaceAll("_", " ")}
                  {issue.revision === "base" && " · base revision"}
                  {issue.line && " · line " + issue.line}
                </div>
                <p>{issue.message}</p>
                {path && !removed.has(path) && issue.revision !== "base" && (
                  <button
                    className="text-action"
                    onClick={() => onOpenFile(path, issue.line ?? undefined)}
                  >
                    <ExternalLink size={14} />{" "}
                    {analysis.source === "github" ? "Open on GitHub" : "Open file"}
                  </button>
                )}
              </li>
            ))}
          </ul>
        </details>
      ))}
    </section>
  );
}
