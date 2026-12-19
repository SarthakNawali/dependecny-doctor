import { AlertTriangle, Network } from "lucide-react";
import { AnalysisViewModel } from "../types";
import { RiskBadge } from "./RiskBadge";

interface ImpactSummaryProps {
  analysis: AnalysisViewModel;
  onOpenGraph?: () => void;
  showGraphButton?: boolean;
}

export function ImpactSummary({
  analysis,
  onOpenGraph,
  showGraphButton = true,
}: ImpactSummaryProps) {
  return (
    <div className="dd-card flex flex-col gap-2.5 rounded-md p-3 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <div className="truncate font-semibold">
            {analysis.repository}
            {analysis.pullRequestNumber ? ` #${analysis.pullRequestNumber}` : ""}
          </div>
          <div className="text-[10px] opacity-70">
            Analyzed {new Date(analysis.analyzedAt).toLocaleTimeString()}
            {analysis.stale ? " • May be stale" : ""}
          </div>
        </div>
        <RiskBadge risk={analysis.riskLevel} />
      </div>

      <p className="text-[11px] leading-snug opacity-85">{analysis.riskReason}</p>

      {!analysis.complete && (
        <div className="flex items-start gap-1.5 rounded border border-amber-500/40 bg-amber-500/10 p-2 text-[11px] text-amber-300">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>Snapshot or parse coverage was marked incomplete. Review warnings below.</span>
        </div>
      )}

      <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
        <div className="rounded border border-current/15 p-2">
          <div className="text-[10px] opacity-70">Changed</div>
          <div className="text-sm font-semibold">{analysis.changedFiles.length}</div>
        </div>
        <div className="rounded border border-current/15 p-2">
          <div className="text-[10px] opacity-70">Direct Impact</div>
          <div className="text-sm font-semibold text-orange-400">{analysis.directFiles.length}</div>
        </div>
        <div className="rounded border border-current/15 p-2">
          <div className="text-[10px] opacity-70">Indirect Impact</div>
          <div className="text-sm font-semibold text-amber-300">{analysis.indirectFiles.length}</div>
        </div>
        <div className="rounded border border-current/15 p-2">
          <div className="text-[10px] opacity-70">Blast Radius</div>
          <div className="text-sm font-semibold">{analysis.blastRadius}</div>
        </div>
      </div>

      {showGraphButton && onOpenGraph && (
        <button
          type="button"
          onClick={onOpenGraph}
          className="dd-btn-secondary flex w-full items-center justify-center gap-1.5 rounded px-3 py-1.5 text-xs font-medium"
        >
          <Network className="h-3.5 w-3.5" />
          <span>Open Dependency Graph</span>
        </button>
      )}
    </div>
  );
}
