import { useEffect, useMemo, useState } from "react";
import {
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
} from "@xyflow/react";
import { AnalysisViewModel, GraphLayoutMode } from "../types";
import { CustomEdge } from "./CustomEdge";
import { CustomNode } from "./CustomNode";
import { GraphControls, ImpactFilter } from "./GraphControls";
import { GraphLegend } from "./GraphLegend";
import { layoutGraph, PositionedNodeData } from "./graphLayout";

const nodeTypes = { dependencyNode: CustomNode };
const edgeTypes = { dependencyEdge: CustomEdge };

const MAX_RENDERED_NODES = 250;

function detectVSCodeColorMode(): "light" | "dark" {
  if (typeof document === "undefined") {
    return "dark";
  }
  return document.body.classList.contains("vscode-light") ? "light" : "dark";
}

function minimapNodeColor(nodeData: PositionedNodeData | undefined): string {
  if (!nodeData) {
    return "#64748b";
  }
  if (nodeData.changeStatus === "modified" || nodeData.changeStatus === "removed") {
    return "#ef4444";
  }
  if (nodeData.changeStatus === "added") {
    return "#38bdf8";
  }
  if (nodeData.changeStatus === "renamed") {
    return "#a855f7";
  }
  if (nodeData.impactRole === "direct") {
    return "#f97316";
  }
  if (nodeData.impactRole === "indirect") {
    return "#f59e0b";
  }
  return "#64748b";
}

interface DependencyGraphProps {
  analysis: AnalysisViewModel;
  defaultLayout: GraphLayoutMode;
  selectedNodeId?: string;
  onSelectNode: (nodeId?: string) => void;
}

function GraphCanvas({
  analysis,
  defaultLayout,
  selectedNodeId,
  onSelectNode,
}: DependencyGraphProps) {
  const { fitView } = useReactFlow();
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<ImpactFilter>("all");
  const [showUnaffected, setShowUnaffected] = useState(analysis.nodes.length <= 80);
  const [layoutMode, setLayoutMode] = useState<GraphLayoutMode>(defaultLayout);
  const [colorMode, setColorMode] = useState<"light" | "dark">(detectVSCodeColorMode);

  useEffect(() => {
    setColorMode(detectVSCodeColorMode());
    const observer = new MutationObserver(() => {
      setColorMode(detectVSCodeColorMode());
    });
    observer.observe(document.body, { attributes: true, attributeFilter: ["class"] });
    return () => observer.disconnect();
  }, []);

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
    setEdges(computed.flowEdges);
  }, [computed, setNodes, setEdges]);

  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      void fitView({ padding: 0.16, duration: 180 });
    });
    return () => cancelAnimationFrame(frame);
  }, [analysis.id, layoutMode, filter, showUnaffected, filteredData.boundedNodes.length, fitView]);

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
        visibleEdgeCount={filteredData.visibleEdges.length}
        totalEdgeCount={analysis.edges.length}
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

      {filteredData.boundedNodes.length > 0 && filteredData.visibleEdges.length === 0 && (
        <div className="dd-card rounded border border-current/20 px-3 py-1.5 text-[11px] opacity-80">
          No local TypeScript/JavaScript import edges were resolved between the visible files (files may use external packages, stylesheets, or tsconfig path aliases).
        </div>
      )}

      <div className="dd-card relative min-h-[440px] flex-1 overflow-hidden rounded-md">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes}
          colorMode={colorMode}
          fitView
          fitViewOptions={{ padding: 0.16 }}
          onNodeClick={(_, node) => onSelectNode(node.id)}
          onPaneClick={() => onSelectNode(undefined)}
        >
          <Background
            gap={20}
            size={1}
            color={colorMode === "light" ? "rgba(15, 23, 42, 0.14)" : "rgba(148, 163, 184, 0.16)"}
          />
          <Controls />
          <MiniMap
            pannable
            zoomable
            bgColor={colorMode === "light" ? "#f3f4f6" : "#18181b"}
            maskColor={
              colorMode === "light" ? "rgba(226, 232, 240, 0.65)" : "rgba(9, 9, 11, 0.72)"
            }
            nodeColor={(n) => minimapNodeColor(n.data as PositionedNodeData | undefined)}
            nodeStrokeWidth={2}
            style={{
              backgroundColor: "var(--vscode-editorWidget-background, #18181b)",
              border: "1px solid var(--vscode-panel-border, #3f3f46)",
            }}
          />
        </ReactFlow>
      </div>

      <GraphLegend />
    </div>
  );
}

export function DependencyGraph(props: DependencyGraphProps) {
  return (
    <ReactFlowProvider>
      <GraphCanvas {...props} />
    </ReactFlowProvider>
  );
}
