import { ExternalLink, Network } from "lucide-react";
import { NormalizedAIFinding } from "../types";
import { RiskBadge } from "./RiskBadge";

interface AIFindingProps {
  finding: NormalizedAIFinding;
  isSelectedNode: boolean;
  canHighlightInGraph: boolean;
  onHighlightNode: (nodeId: string) => void;
  onOpenFile: (nodeId: string, line?: number) => void;
}

export function AIFinding({
  finding,
  isSelectedNode,
  canHighlightInGraph,
  onHighlightNode,
  onOpenFile,
}: AIFindingProps) {
  return (
    <article
      className={`rounded border p-2.5 text-xs ${
        isSelectedNode ? "border-sky-400 bg-sky-500/10" : "border-current/20"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <RiskBadge risk={finding.severity} />
          <span className="font-semibold">{finding.title}</span>
        </div>
        <span className="rounded border border-current/20 px-1.5 py-0.5 font-mono text-[10px]">
          {finding.code}
        </span>
      </div>

      <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[11px] opacity-85">
        <span>
          Source: <code className="font-mono">{finding.source}</code> → Target:{" "}
          <code className="font-mono">
            {finding.path}
            {finding.line ? `:${finding.line}` : ""}
          </code>
        </span>
      </div>

      <p className="mt-1.5 text-[11px] leading-relaxed">{finding.rootCause}</p>

      <div className="mt-1.5 rounded bg-black/15 px-2 py-1 text-[10px] opacity-85">
        <span className="font-semibold">Static Evidence:</span> {finding.evidence}
        {finding.chain.length > 1 && (
          <div className="mt-0.5 opacity-80">
            Dependency chain: {finding.chain.join(" → ")}
          </div>
        )}
      </div>

      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        {canHighlightInGraph && (
          <button
            type="button"
            onClick={() => onHighlightNode(finding.path)}
            className="dd-btn-secondary inline-flex items-center gap-1 rounded px-2 py-1 text-[11px]"
          >
            <Network className="h-3 w-3" />
            <span>Highlight in Graph</span>
          </button>
        )}
        <button
          type="button"
          onClick={() => onOpenFile(finding.path, finding.line ?? undefined)}
          className="dd-btn-secondary inline-flex items-center gap-1 rounded px-2 py-1 text-[11px]"
        >
          <ExternalLink className="h-3 w-3" />
          <span>Open Location</span>
        </button>
      </div>
    </article>
  );
}
