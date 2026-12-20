import { memo } from "react";
import { BaseEdge, EdgeProps, getBezierPath } from "@xyflow/react";

export const CustomEdge = memo(function CustomEdge(props: EdgeProps) {
  const { id, data, markerEnd, source, target, sourceX, sourceY, targetX, targetY } = props;
  const [curve] = getBezierPath(props);
  // Keep a circular self-import visible outside the file instead of crossing its label.
  const loop =
    sourceX === targetX
      ? `M${sourceX} ${sourceY} C${sourceX + 155} ${sourceY + 44}, ${targetX + 155} ${targetY - 44}, ${targetX} ${targetY}`
      : `M${sourceX} ${sourceY} C${sourceX + 56} ${sourceY - 78}, ${targetX - 56} ${targetY - 78}, ${targetX} ${targetY}`;
  return (
    <BaseEdge
      id={id}
      path={source === target ? loop : curve}
      markerEnd={markerEnd}
      style={{
        stroke: String(data?.strokeColor),
        strokeWidth: data?.touchesSelected ? 2 : 1.5,
        opacity: data?.isDimmed ? 0.38 : 0.95,
        strokeDasharray: data?.broken || data?.isCycleEdge ? "5 4" : undefined,
      }}
    />
  );
});
