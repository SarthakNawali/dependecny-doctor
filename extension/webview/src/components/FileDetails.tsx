import { ChevronDown, ExternalLink, FileCode2, X } from "lucide-react";
import { AnalysisViewModel, NormalizedGraphEdge } from "../types";

interface FileDetailsProps {
  analysis: AnalysisViewModel;
  nodeId?: string;
  onOpenFile: (nodeId: string, line?: number) => void;
  onSelectNode?: (nodeId?: string) => void;
  inline?: boolean;
}

export function FileDetails({ analysis, nodeId, onOpenFile, onSelectNode, inline }: FileDetailsProps) {
  if (!nodeId) return <p className="muted">Select a file to see its imports and findings.</p>;
  const node = analysis.nodes.find((n) => n.id === nodeId);
  const change = analysis.changedFiles.find((c) => c.path === nodeId);
  const impacts = analysis.impactedFiles
    .filter((i) => i.path === nodeId)
    .sort((a, b) => b.evidence.length - a.evidence.length);
  const openLine = impacts[0]?.evidence[0]?.line ?? change?.symbols[0]?.head_line ?? undefined;
  const risk = node?.risk ?? impacts[0]?.risk ?? change?.risk;
  const canOpen = analysis.source === "github" || change?.status !== "removed";
  const connections = (label: string, edges: NormalizedGraphEdge[], end: "source" | "target") => (
    <details className="disclosure" open={!inline && edges.length <= 5}>
      <summary>
        <ChevronDown size={16} />
        {label} <span className="count">{edges.length}</span>
      </summary>
      {!edges.length && <p className="muted">None in this graph</p>}
      <ul>
        {edges.map((edge) => (
          <li key={edge.id}>
            <button
              className="connection"
              title={edge[end]}
              onClick={() => (onSelectNode ? onSelectNode(edge[end]) : onOpenFile(edge[end]))}
            >
              <FileCode2 size={15} />
              <span>
                {edge[end]}
                {edge.symbols.length > 0 && <small>{edge.symbols.join(", ")}</small>}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </details>
  );

  return (
    <section className="file-details" aria-label={`Details for ${nodeId}`}>
      {!inline && (
        <div className="field-label">
          <h2>
            <FileCode2 size={17} />
            {node?.fileName ?? nodeId.split("/").pop()}
          </h2>
          {onSelectNode && (
            <button
              aria-label="Close file details"
              className="icon-action"
              onClick={() => onSelectNode()}
            >
              <X size={16} />
            </button>
          )}
        </div>
      )}
      <p className="muted">
        {nodeId}
        {risk && <span className={`risk-${risk}`}> · {risk} risk</span>}
      </p>
      {node?.inCycle && <p className="warning">Part of a circular dependency</p>}
      {impacts.map((impact, index) => (
        <div className="detail-block" key={index}>
          <h3>{impact.relation === "direct" ? "Direct" : "Indirect"} impact</h3>
          {impact.evidence.map((item, i) => (
            <button key={i} className="evidence" onClick={() => onOpenFile(nodeId, item.line)}>
              <span>
                Line {item.line} <ExternalLink size={13} />
              </span>
              {item.message}
            </button>
          ))}
          <p className="muted">
            {impact.chain.length > 2 ? impact.chain.join(" → ") : `From ${impact.source}`}
          </p>
          {!impact.evidence.length && <p>{impact.reason}</p>}
        </div>
      ))}
      {change && (
        <div className="detail-block">
          <h3 className="capitalize">{change.status}</h3>
          {change.previous_path && <p className="muted">Previously {change.previous_path}</p>}
          <p>{change.reason}</p>
          {change.symbols.map((s, i) => (
            <div className="symbol" key={i}>
              <code>{s.name}</code>{" "}
              <span className="muted">
                {s.kind} · {s.status}
              </span>
              {!!s.removed_fields.length && (
                <p className="negative">Removed {s.removed_fields.join(", ")}</p>
              )}
              {!!s.added_fields.length && <p className="positive">Added {s.added_fields.join(", ")}</p>}
            </div>
          ))}
        </div>
      )}
      {!inline && canOpen && (
        <button className="action dd-btn-secondary" onClick={() => onOpenFile(nodeId, openLine)}>
          <ExternalLink size={15} />
          {analysis.source === "github" ? "Open on GitHub" : "Open file"}
        </button>
      )}
      {connections(
        "Imports",
        analysis.edges.filter((e) => e.source === nodeId),
        "target",
      )}
      {connections(
        "Imported by",
        analysis.edges.filter((e) => e.target === nodeId),
        "source",
      )}
    </section>
  );
}
