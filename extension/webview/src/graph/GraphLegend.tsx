import { useReactFlow } from "@xyflow/react";
import { ArrowRight, Maximize, Minus, Plus } from "lucide-react";

export const fitOptions = { padding: 0.12, maxZoom: 1.15 };

export function GraphLegend({
  visible,
  total,
  edges,
  totalEdges,
  broken,
}: {
  visible: number;
  total: number;
  edges: number;
  totalEdges: number;
  broken: boolean;
}) {
  const { zoomIn, zoomOut, fitView } = useReactFlow();
  return (
    <footer className="graph-legend">
      <span role="status" title={`${edges} of ${totalEdges} connections shown`}>
        {visible} of {total} files
      </span>
      <span>
        Importer <ArrowRight size={15} /> dependency
      </span>
      {broken && (
        <span className="negative">
          <i />
          Broken import
        </span>
      )}
      <span>
        {edges} {edges === 1 ? "connection" : "connections"}
      </span>
      <div className="zoom-actions">
        <button
          className="icon-action"
          disabled={!visible}
          title="Zoom out"
          aria-label="Zoom out"
          onClick={() => void zoomOut()}
        >
          <Minus size={16} />
        </button>
        <button
          className="icon-action"
          disabled={!visible}
          title="Zoom in"
          aria-label="Zoom in"
          onClick={() => void zoomIn()}
        >
          <Plus size={16} />
        </button>
        <button
          className="icon-action"
          disabled={!visible}
          title="Fit graph"
          aria-label="Fit graph"
          onClick={() => void fitView(fitOptions)}
        >
          <Maximize size={15} />
        </button>
      </div>
    </footer>
  );
}
