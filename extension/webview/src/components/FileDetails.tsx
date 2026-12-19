import { ExternalLink, FileCode2 } from "lucide-react";
import { AnalysisViewModel } from "../types";

interface FileDetailsProps {
  analysis: AnalysisViewModel;
  nodeId?: string;
  onOpenFile: (nodeId: string, line?: number) => void;
}

export function FileDetails({ analysis, nodeId, onOpenFile }: FileDetailsProps) {
  if (!nodeId) {
    return (
      <div className="dd-card rounded-md p-3 text-xs opacity-75">
        Click any file node in the dependency graph or file list to inspect its dependencies, dependents, and breaking-change evidence.
      </div>
    );
  }

  const node = analysis.nodes.find((n) => n.id === nodeId);
  const change = analysis.changedFiles.find((c) => c.path === nodeId);
  const impacts = analysis.impactedFiles.filter((i) => i.path === nodeId);
  const dependencies = analysis.edges
    .filter((e) => e.source === nodeId)
    .map((e) => e.target);
  const dependents = analysis.edges
    .filter((e) => e.target === nodeId)
    .map((e) => e.source);

  const primaryLine = impacts[0]?.evidence[0]?.line ?? change?.symbols[0]?.head_line ?? undefined;

  return (
    <div className="dd-card flex flex-col gap-3 rounded-md p-3 text-xs">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 font-semibold">
            <FileCode2 className="h-4 w-4 shrink-0 text-sky-400" />
            <span className="truncate" title={nodeId}>
              {node?.fileName ?? nodeId}
            </span>
          </div>
          <div className="truncate text-[11px] opacity-70" title={nodeId}>
            {nodeId}
          </div>
        </div>
        <button
          type="button"
          onClick={() => onOpenFile(nodeId, primaryLine)}
          className="dd-btn-secondary inline-flex shrink-0 items-center gap-1 rounded px-2 py-1 text-[11px]"
        >
          <span>{analysis.source === "github" ? "Open on GitHub" : "Open File"}</span>
          <ExternalLink className="h-3 w-3" />
        </button>
      </div>

      {node && (
        <div className="flex flex-wrap gap-1.5 text-[10px]">
          <span className="rounded border border-current/20 px-1.5 py-0.5 uppercase">
            Change: {node.changeStatus}
          </span>
          <span className="rounded border border-current/20 px-1.5 py-0.5 uppercase">
            Impact: {node.impactRole}
          </span>
          {node.risk && (
            <span className="rounded border border-current/20 px-1.5 py-0.5 uppercase">
              Risk: {node.risk}
            </span>
          )}
        </div>
      )}

      {change && (
        <div className="rounded border border-current/15 p-2">
          <div className="font-semibold">Change Details</div>
          <p className="mt-0.5 text-[11px] opacity-85">{change.reason}</p>
          {change.symbols.length > 0 && (
            <ul className="mt-1.5 flex flex-col gap-1 text-[11px]">
              {change.symbols.map((sym, idx) => (
                <li key={`${sym.name}-${idx}`} className="rounded bg-black/15 px-2 py-1">
                  <span className="font-medium">{sym.name}</span> ({sym.kind}, {sym.status})
                  {sym.removed_fields.length > 0 && (
                    <span className="block text-red-400">
                      Removed fields: {sym.removed_fields.join(", ")}
                    </span>
                  )}
                  {sym.added_fields.length > 0 && (
                    <span className="block text-emerald-400">
                      Added fields: {sym.added_fields.join(", ")}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {impacts.length > 0 && (
        <div className="rounded border border-current/15 p-2">
          <div className="font-semibold">Impact & Evidence</div>
          {impacts.map((imp, idx) => (
            <div key={`${imp.source}-${idx}`} className="mt-1 text-[11px]">
              <div className="opacity-85">
                {imp.relation.toUpperCase()} via <span className="font-medium">{imp.source}</span>
              </div>
              <div className="text-[10px] opacity-65">Chain: {imp.chain.join(" → ")}</div>
              {imp.evidence.map((ev, eIdx) => (
                <button
                  key={`${ev.code}-${eIdx}`}
                  type="button"
                  onClick={() => onOpenFile(nodeId, ev.line)}
                  className="mt-1 block w-full rounded bg-orange-500/10 px-2 py-1 text-left text-orange-300 hover:bg-orange-500/20"
                >
                  Line {ev.line} [{ev.code}]: {ev.message}
                </button>
              ))}
            </div>
          ))}
        </div>
      )}

      <div className="grid grid-cols-2 gap-2 text-[11px]">
        <div className="rounded border border-current/15 p-2">
          <div className="font-semibold">Imports ({dependencies.length})</div>
          <ul className="mt-1 flex flex-col gap-0.5 opacity-80">
            {dependencies.length === 0 ? (
              <li>None</li>
            ) : (
              dependencies.map((dep) => (
                <li key={dep} className="truncate" title={dep}>
                  {dep}
                </li>
              ))
            )}
          </ul>
        </div>
        <div className="rounded border border-current/15 p-2">
          <div className="font-semibold">Imported By ({dependents.length})</div>
          <ul className="mt-1 flex flex-col gap-0.5 opacity-80">
            {dependents.length === 0 ? (
              <li>None</li>
            ) : (
              dependents.map((dep) => (
                <li key={dep} className="truncate" title={dep}>
                  {dep}
                </li>
              ))
            )}
          </ul>
        </div>
      </div>
    </div>
  );
}
