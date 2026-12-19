import { memo } from "react";
import {
  BaseEdge,
  EdgeLabelRenderer,
  EdgeProps,
  getSmoothStepPath,
} from "@xyflow/react";

interface CustomEdgeData {
  symbols?: string[];
  importCount?: number;
  isCycleEdge?: boolean;
  touchesSelected?: boolean;
  relationToSelected?: "dependency" | "dependent";
  isDimmed?: boolean;
}

export const CustomEdge = memo(function CustomEdge({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  data,
  markerEnd,
}: EdgeProps) {
  const edgeData = (data ?? {}) as CustomEdgeData;
  const [edgePath, labelX, labelY] = getSmoothStepPath({
    sourceX,
    sourceY,
    targetX,
    targetY,
    sourcePosition,
    targetPosition,
  });

  const stroke = edgeData.isCycleEdge
    ? "#f59e0b"
    : edgeData.relationToSelected === "dependency"
      ? "#38bdf8"
      : edgeData.relationToSelected === "dependent"
        ? "#fb923c"
        : "#94a3b8";

  return (
    <>
      <BaseEdge
        id={id}
        path={edgePath}
        markerEnd={markerEnd}
        style={{
          stroke,
          strokeWidth: edgeData.touchesSelected ? 2.6 : 1.8,
          opacity: edgeData.isDimmed ? 0.22 : 0.92,
          strokeDasharray: edgeData.isCycleEdge ? "5 4" : undefined,
        }}
      />
      {edgeData.touchesSelected && edgeData.symbols && edgeData.symbols.length > 0 && (
        <EdgeLabelRenderer>
          <div
            style={{
              transform: `translate(-50%, -50%) translate(${labelX}px,${labelY}px)`,
              backgroundColor: "var(--vscode-editorWidget-background, #1e293b)",
              color: "var(--vscode-editor-foreground, #e2e8f0)",
              borderColor: "var(--vscode-panel-border, #475569)",
            }}
            className="nodrag nopan pointer-events-none absolute rounded border px-1.5 py-0.5 text-[10px] shadow"
          >
            {edgeData.symbols.slice(0, 2).join(", ")}
            {edgeData.symbols.length > 2 ? ` +${edgeData.symbols.length - 2}` : ""}
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  );
});
