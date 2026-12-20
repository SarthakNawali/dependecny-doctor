import { memo } from "react";
import { Handle, NodeProps, Position } from "@xyflow/react";
import { AlertCircle, FileCode2, RefreshCw } from "lucide-react";
import { PositionedNodeData } from "./graphLayout";

export const CustomNode = memo(function CustomNode({ data }: NodeProps) {
  const file = data as PositionedNodeData;
  const { changeStatus, impactRole, evidenceCount, diagnosticsCount } = file;
  const role =
    changeStatus !== "unchanged"
      ? changeStatus
      : impactRole !== "unaffected"
        ? `${impactRole} impact`
        : "";
  const label = [file.directory === "." ? "" : file.directory, role].filter(Boolean).join(" · ");
  return (
    <div
      className={`file-node role-${changeStatus !== "unchanged" ? changeStatus : impactRole}`}
      data-related={file.isRelated}
      data-selected={file.isSelected}
      data-muted={file.isDimmed}
      title={file.id}
    >
      <Handle type="target" position={file.vertical ? Position.Top : Position.Left} />
      <div className="node-title">
        {evidenceCount ? (
          <AlertCircle size={17} className="negative" aria-label="Breaking change evidence" />
        ) : (
          <FileCode2 size={17} className={changeStatus === "unchanged" ? "muted" : "accent"} />
        )}
        <strong>{file.fileName}</strong>
        {file.inCycle && <RefreshCw size={14} className="warning" aria-label="Circular dependency" />}
        {!!diagnosticsCount && (
          <AlertCircle size={14} className="warning" aria-label={`${diagnosticsCount} diagnostics`} />
        )}
      </div>
      <div className="node-directory">{label || "Unchanged"}</div>
      <Handle type="source" position={file.vertical ? Position.Bottom : Position.Right} />
    </div>
  );
});
