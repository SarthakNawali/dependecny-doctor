import { memo } from "react";
import { Handle, NodeProps, Position } from "@xyflow/react";
import { FileCode2, GitCommitHorizontal, RefreshCw } from "lucide-react";
import { PositionedNodeData } from "./graphLayout";

function getNodeStyling(data: PositionedNodeData): {
  borderClass: string;
  badgeText: string;
  badgeClass: string;
} {
  if (data.changeStatus === "modified") {
    return {
      borderClass: "border-red-500/80",
      badgeText: "MODIFIED",
      badgeClass: "bg-red-500/20 text-red-400 border-red-500/40",
    };
  }
  if (data.changeStatus === "added") {
    return {
      borderClass: "border-sky-500/80",
      badgeText: "ADDED",
      badgeClass: "bg-sky-500/20 text-sky-400 border-sky-500/40",
    };
  }
  if (data.changeStatus === "removed") {
    return {
      borderClass: "border-red-500/60 border-dashed",
      badgeText: "DELETED",
      badgeClass: "bg-red-500/15 text-red-300 border-red-500/40",
    };
  }
  if (data.changeStatus === "renamed") {
    return {
      borderClass: "border-purple-500/80",
      badgeText: "RENAMED",
      badgeClass: "bg-purple-500/20 text-purple-300 border-purple-500/40",
    };
  }
  if (data.impactRole === "direct") {
    return {
      borderClass: "border-orange-500/80",
      badgeText: "DIRECT IMPACT",
      badgeClass: "bg-orange-500/20 text-orange-400 border-orange-500/40",
    };
  }
  if (data.impactRole === "indirect") {
    return {
      borderClass: "border-amber-500/80",
      badgeText: "INDIRECT IMPACT",
      badgeClass: "bg-amber-500/20 text-amber-300 border-amber-500/40",
    };
  }
  return {
    borderClass: "border-slate-500/60",
    badgeText: "UNAFFECTED",
    badgeClass: "bg-slate-500/15 text-slate-400 border-slate-500/30",
  };
}

export const CustomNode = memo(function CustomNode({ data }: NodeProps) {
  const nodeData = data as PositionedNodeData;
  const style = getNodeStyling(nodeData);

  const highlightRing = nodeData.isSelected
    ? "ring-2 ring-sky-400"
    : nodeData.relationToSelected === "dependency"
      ? "ring-1 ring-sky-400/80"
      : nodeData.relationToSelected === "dependent"
        ? "ring-1 ring-orange-400/80"
        : "";

  return (
    <div
      className={[
        "w-[232px] rounded-md border-2 px-3 py-2 shadow-sm transition-opacity",
        style.borderClass,
        highlightRing,
        nodeData.isDimmed ? "opacity-35" : "opacity-100",
      ].join(" ")}
      style={{
        backgroundColor: "var(--vscode-editorWidget-background, #252526)",
        color: "var(--vscode-editor-foreground, #e2e8f0)",
      }}
    >
      <Handle type="target" position={Position.Left} className="!h-2.5 !w-2.5 !border-0 !bg-slate-400" />
      <div className="flex items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-1.5">
          <FileCode2 className="h-3.5 w-3.5 shrink-0 opacity-75" />
          <span className="truncate text-xs font-semibold" title={nodeData.id}>
            {nodeData.fileName}
          </span>
        </div>
        {nodeData.inCycle && (
          <span title="Part of circular dependency" className="text-amber-400">
            <RefreshCw className="h-3 w-3" />
          </span>
        )}
      </div>
      <div className="mt-0.5 truncate text-[10px] opacity-65" title={nodeData.directory}>
        {nodeData.directory}
      </div>
      <div className="mt-2 flex items-center justify-between gap-1">
        <span className={`rounded border px-1.5 py-0.5 text-[9px] font-medium ${style.badgeClass}`}>
          {style.badgeText}
        </span>
        <div className="flex items-center gap-1.5">
          {nodeData.relationToSelected && (
            <span
              className={`text-[9px] font-medium uppercase ${
                nodeData.relationToSelected === "dependency" ? "text-sky-400" : "text-orange-400"
              }`}
            >
              {nodeData.relationToSelected}
            </span>
          )}
          {(nodeData.evidenceCount > 0 || nodeData.diagnosticsCount > 0) && (
            <span className="flex items-center gap-0.5 text-[10px] text-orange-400">
              <GitCommitHorizontal className="h-3 w-3" />
              {nodeData.evidenceCount + nodeData.diagnosticsCount}
            </span>
          )}
        </div>
      </div>
      <Handle type="source" position={Position.Right} className="!h-2.5 !w-2.5 !border-0 !bg-slate-400" />
    </div>
  );
});
