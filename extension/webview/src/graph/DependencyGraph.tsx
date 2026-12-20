import { useEffect, useMemo, useRef, useState } from "react";
import {
  Background,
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
import { GraphControls } from "./GraphControls";
import { GraphLegend, fitOptions as fit } from "./GraphLegend";
import { layoutGraph } from "./graphLayout";
import { graphContext, MAX_RENDERED_NODES, Scope, visibleGraph } from "./graphScope";

const nodeTypes = { dependencyNode: CustomNode };
const edgeTypes = { dependencyEdge: CustomEdge };

interface DependencyGraphProps {
  analysis: AnalysisViewModel;
  defaultLayout: GraphLayoutMode;
  selectedNodeId?: string;
  onSelectNode: (nodeId?: string) => void;
}

function GraphCanvas({ analysis, defaultLayout, selectedNodeId, onSelectNode }: DependencyGraphProps) {
  const { fitView } = useReactFlow();
  const pane = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const [search, setSearch] = useState("");
  const [map, setMap] = useState(false);
  const [layout, setLayout] = useState(defaultLayout);
  const context = useMemo(() => graphContext(analysis), [analysis]);
  const hasSelection = !!selectedNodeId && analysis.nodes.some((n) => n.id === selectedNodeId);
  const [filter, setFilter] = useState<Scope>(() =>
    !hasSelection
      ? context.defaultScope
      : context.edges.some((e) => e.source === selectedNodeId || e.target === selectedNodeId)
        ? "near"
        : "all",
  );
  const query = search.trim().toLowerCase();
  const scope = filter === "near" && (!hasSelection || query) ? "all" : filter;
  const vertical = size.width > 0 && size.width < 590 && layout === "hierarchical";

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      setSize({ width, height });
    });
    if (pane.current) observer.observe(pane.current);
    return () => observer.disconnect();
  }, []);

  const filtered = useMemo(
    () => visibleGraph(analysis, context, scope, selectedNodeId, query),
    [analysis, context, query, scope, selectedNodeId],
  );
  const visibleKey = JSON.stringify([...filtered.ids]);
  const computed = useMemo(
    () => layoutGraph(filtered.nodes, filtered.edges, layout, selectedNodeId, vertical),
    [filtered, layout, selectedNodeId, vertical],
  );
  const [nodes, setNodes, onNodesChange] = useNodesState(computed.flowNodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState(computed.flowEdges);

  useEffect(() => {
    setNodes(computed.flowNodes);
    setEdges(computed.flowEdges);
  }, [computed, setNodes, setEdges]);

  useEffect(() => {
    const frame = requestAnimationFrame(() => void fitView(fit));
    return () => cancelAnimationFrame(frame);
  }, [visibleKey, size, layout, fitView]);

  const reset = () => {
    setSearch("");
    setFilter("all");
    setLayout(defaultLayout);
    setMap(false);
    onSelectNode(undefined);
    void fitView(fit);
  };
  const select = (id: string) => {
    if (query) {
      setSearch("");
      setFilter("near");
    }
    onSelectNode(id);
  };

  return (
    <section className="graph" aria-label="Dependency graph">
      <GraphControls
        search={search}
        onSearchChange={setSearch}
        filter={scope}
        onFilterChange={(next) => {
          setFilter(next);
          if (next === "near") setSearch("");
        }}
        hasSelection={hasSelection}
        layout={layout}
        onLayoutChange={setLayout}
        map={map}
        onToggleMap={() => setMap(!map)}
        onReset={reset}
      />
      {filtered.count > MAX_RENDERED_NODES && (
        <p className="warning" role="status">
          Showing {MAX_RENDERED_NODES} of {filtered.count} matches. Search to narrow the graph.
        </p>
      )}
      {filtered.nodes.length > 0 && !filtered.edges.length && (
        <p className="graph-note">No imports between the visible files.</p>
      )}
      <div className="canvas" ref={pane}>
        {!filtered.nodes.length ? (
          <div className="empty">
            <h2>{analysis.nodes.length ? "No matching files" : "No files in this analysis"}</h2>
            {!!analysis.nodes.length && (
              <button className="text-action" onClick={reset}>
                Show all files
              </button>
            )}
          </div>
        ) : (
          <ReactFlow
            key={String(vertical)}
            nodes={nodes}
            edges={edges}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            nodeTypes={nodeTypes}
            edgeTypes={edgeTypes}
            fitView
            fitViewOptions={fit}
            minZoom={0.1}
            maxZoom={2}
            nodesConnectable={false}
            deleteKeyCode={null}
            onNodeClick={(_, node) => select(node.id)}
            onPaneClick={() => onSelectNode(undefined)}
            onKeyDown={(event) => {
              const id = (event.target as HTMLElement)
                .closest(".react-flow__node")
                ?.getAttribute("data-id");
              if (id && (event.key === "Enter" || event.key === " ")) {
                event.preventDefault();
                select(id);
              }
              if (event.key === "Escape") onSelectNode(undefined);
            }}
          >
            <Background gap={22} size={1} color="var(--dots)" />
            {map && (
              <MiniMap
                pannable
                zoomable
                bgColor="var(--panel)"
                nodeColor="var(--accent)"
                maskColor="var(--mask)"
                style={{ width: Math.min(150, size.width * 0.34), height: 96 }}
              />
            )}
          </ReactFlow>
        )}
      </div>
      <GraphLegend
        visible={filtered.nodes.length}
        total={analysis.nodes.length}
        edges={filtered.edges.length}
        totalEdges={context.edges.length}
        broken={filtered.edges.some((edge) => edge.broken)}
      />
    </section>
  );
}

export function DependencyGraph(props: DependencyGraphProps) {
  return (
    <ReactFlowProvider>
      <GraphCanvas {...props} />
    </ReactFlowProvider>
  );
}
