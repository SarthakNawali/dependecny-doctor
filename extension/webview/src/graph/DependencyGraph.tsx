import { useEffect, useMemo, useState } from "react";
import {
  Background,
  Controls,
  MarkerType,
  MiniMap,
  ReactFlow,
  useEdgesState,
  useNodesState,
} from "@xyflow/react";
import { AnalysisViewModel, GraphLayoutMode } from "../types";
import { CustomEdge } from "./CustomEdge";
import { CustomNode } from "./CustomNode";
import { GraphControls, ImpactFilter } from "./GraphControls";
import { GraphLegend } from "./GraphLegend";
import { layoutGraph } from "./graphLayout";

const nodeTypes = { dependencyNode: CustomNode };
const edgeTypes = { dependencyEdge: CustomEdge };

const MAX_RENDERED_NODES = 250;

interface DependencyGraphProps {
  analysis: AnalysisViewModel;
  defaultLayout: GraphLayoutMode;
  selectedNodeId?: string;
  onSelectNode: (nodeId?: string) => void;
}

export function DependencyGraph({
  analysis,
  defaultLayout,
  selectedNodeId,
  onSelectNode,
}: DependencyGraphProps) {
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<ImpactFilter>("all");
  const [showUnaffected, setShowUnaffected] = useState(analysis.nodes.length <= 80);
  const [layoutMode, setLayoutMode] = useState<GraphLayoutMode>(defaultLayout);

  const filteredData = useMemo(() => {
    const query = search.trim().toLowerCase();
    const matchingNodes = analysis.nodes.filter((node) => {
      if (query && !node.id.toLowerCase().includes(query)) {
        return false;
      }
      if (!showUnaffected && node.changeStatus === "unchanged" && node.impactRole === "unaffected") {
        return false;
      }
      if (filter === "affected") {
        return node.changeStatus !== "unchanged" || node.impactRole !== "unaffected";
      }
      if (filter === "changed") {
        return node.changeStatus !== "unchanged";
      }
      if (filter === "direct") {
        return node.impactRole === "direct";
      }
      if (filter === "indirect") {
        return node.impactRole === "indirect";
      }
      return true;
    });

    const truncated = matchingNodes.length > MAX_RENDERED_NODES;
    const boundedNodes = truncated ? matchingNodes.slice(0, MAX_RENDERED_NODES) : matchingNodes;
    const visibleIds = new Set(boundedNodes.map((n) => n.id));
    const visibleEdges = analysis.edges.filter(
      (e) => visibleIds.has(e.source) && visibleIds.has(e.target),
    );

    return { boundedNodes, visibleEdges, truncated, totalMatching: matchingNodes.length };
  }, [analysis, search, filter, showUnaffected]);

  const computed = useMemo(
    () =>
      layoutGraph(
        filteredData.boundedNodes,
        filteredData.visibleEdges,
        layoutMode,
        selectedNodeId,
      ),
    [filteredData, layoutMode, selectedNodeId],
  );

  const [nodes, setNodes, onNodesChange] = useNodesState(computed.flowNodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState(computed.flowEdges);

  useEffect(() => {
    setNodes(computed.flowNodes);
    setEdges(
      computed.flowEdges.map((edge) => ({
        ...edge,
        markerEnd: { type: MarkerType.ArrowClosed, width: 14, height: 14 },
      })),
    );
  }, [computed, setNodes, setEdges]);

  return (
    <div className="flex h-full flex-col gap-2">
      <GraphControls
        search={search}
        onSearchChange={setSearch}
        filter={filter}
        onFilterChange={setFilter}
        showUnaffected={showUnaffected}
        onToggleUnaffected={setShowUnaffected}
        layout={layoutMode}
        onLayoutChange={setLayoutMode}
        visibleCount={filteredData.boundedNodes.length}
        totalCount={analysis.nodes.length}
        onReset={() => {
          setSearch("");
          setFilter("all");
          setShowUnaffected(analysis.nodes.length <= 80);
          setLayoutMode(defaultLayout);
          onSelectNode(undefined);
        }}
      />

      {filteredData.truncated && (
        <div className="rounded border border-amber-500/50 bg-amber-500/10 px-3 py-1.5 text-xs text-amber-300">
          Graph capped at {MAX_RENDERED_NODES} of {filteredData.totalMatching} matching nodes for responsiveness. Narrow the filter or uncheck unaffected files to focus on impacted dependencies.
        </div>
      )}

      <div className="dd-card relative min-h-[420px] flex-1 overflow-hidden rounded-md">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes}
          fitView
          onNodeClick={(_, node) => onSelectNode(node.id)}
          onPaneClick={() => onSelectNode(undefined)}
        >
          <Background gap={18} size={1} />
          <Controls />
          <MiniMap pannable zoomable />
        </ReactFlow>
      </div>

      <GraphLegend />
    </div>
  );
}
