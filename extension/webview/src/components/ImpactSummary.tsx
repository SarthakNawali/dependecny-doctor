import { ExternalLink, FolderGit2, GitPullRequest, Network } from "lucide-react";
import { AnalysisViewModel } from "../types";
import { RiskBadge } from "./RiskBadge";

export function ReportTitle({ analysis }: { analysis: AnalysisViewModel }) {
  const Icon = analysis.source === "github" ? GitPullRequest : FolderGit2;
  return (
    <div className="report-title">
      <h1 title={analysis.pullRequestTitle || analysis.repository}>
        <Icon
          size={19}
          aria-label={analysis.source === "github" ? "GitHub pull request" : "Local repository"}
        />
        <span>
          {analysis.repository}
          {analysis.pullRequestNumber ? ` #${analysis.pullRequestNumber}` : ""}
        </span>
      </h1>
      <RiskBadge risk={analysis.riskLevel} />
    </div>
  );
}

interface ImpactSummaryProps {
  analysis: AnalysisViewModel;
  onOpenGraph?: () => void;
  onOpenFile: (path: string, line?: number) => void;
}

export function ImpactSummary({ analysis, onOpenGraph, onOpenFile }: ImpactSummaryProps) {
  const finding = analysis.impactedFiles.find((impact) => impact.evidence.length);
  const evidence = finding?.evidence[0];
  const updated = new Date(analysis.analyzedAt);
  return (
    <section className="impact" aria-label="Analysis summary">
      {onOpenGraph && <ReportTitle analysis={analysis} />}
      <div className="impact-line">
        <strong>
          {analysis.blastRadius} {analysis.blastRadius === 1 ? "file" : "files"} affected
        </strong>
        <span>{analysis.directFiles.length} direct</span>
        <span>{analysis.indirectFiles.length} indirect</span>
        <span>{analysis.changedFiles.length} changed</span>
        <time dateTime={analysis.analyzedAt} title={updated.toLocaleString()}>
          {analysis.stale && <strong className="warning">Out of date · </strong>}
          Updated {updated.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
        </time>
      </div>
      {finding && evidence ? (
        <p className="impact-reason" title={analysis.riskReason}>
          <button
            className="text-action"
            onClick={() => onOpenFile(finding.path, evidence.line)}
            title={`Open ${finding.path} at line ${evidence.line}`}
          >
            {finding.path.split("/").pop()}:{evidence.line}
            <ExternalLink size={13} />
          </button>{" "}
          {evidence.message}
        </p>
      ) : (
        <p>{analysis.riskReason}</p>
      )}
      {onOpenGraph && (
        <button className="action dd-btn-primary" onClick={onOpenGraph}>
          <Network size={16} /> Open Dependency Graph
        </button>
      )}
    </section>
  );
}
