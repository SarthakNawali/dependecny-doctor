import dagre from "@dagrejs/dagre";
import { Edge, Node } from "@xyflow/react";
import {
  GraphLayoutMode,
  NormalizedGraphEdge,
  NormalizedGraphNode,
} from "../types";

export interface PositionedNodeData extends NormalizedGraphNode {
  [key: string]: unknown;
  isSelected?: boolean;
  isRelated?: boolean;
  isDimmed?: boolean;
}

const NODE_WIDTH = 228;
const NODE_HEIGHT = 76;

export function layoutGraph(
  nodes: NormalizedGraphNode[],
  edges: NormalizedGraphEdge[],
  mode: GraphLayoutMode,
  selectedNodeId?: string,
): {
  flowNodes: Node<PositionedNodeData>[];
  flowEdges: Edge[];
} {
  const relatedIds = computeNeighborhoodIds(edges, selectedNodeId);
  const hasSelection = Boolean(selectedNodeId);

  const positions =
    mode === "radial"
      ? computeRadialPositions(nodes)
      : computeDagrePositions(nodes, edges);

  const flowNodes: Node<PositionedNodeData>[] = nodes.map((node) => {
    const pos = positions.get(node.id) ?? { x: 0, y: 0 };
    const isSelected = node.id === selectedNodeId;
    const isRelated = relatedIds.has(node.id);
    const isDimmed = hasSelection && !isSelected && !isRelated;

    return {
      id: node.id,
      type: "dependencyNode",
      position: pos,
      data: {
        ...node,
        isSelected,
        isRelated,
        isDimmed,
      },
      selected: isSelected,
    };
  });

  const flowEdges: Edge[] = edges.map((edge) => {
    const touchesSelected =
      hasSelection && (edge.source === selectedNodeId || edge.target === selectedNodeId);
    const isDimmed = hasSelection && !touchesSelected;

    return {
      id: edge.id,
      source: edge.source,
      target: edge.target,
      type: "dependencyEdge",
      animated: edge.isCycleEdge || touchesSelected,
      data: {
        symbols: edge.symbols,
        importCount: edge.importCount,
        isCycleEdge: edge.isCycleEdge,
        touchesSelected,
        isDimmed,
      },
    };
  });

  return { flowNodes, flowEdges };
}

function computeDagrePositions(
  nodes: NormalizedGraphNode[],
  edges: NormalizedGraphEdge[],
): Map<string, { x: number; y: number }> {
  const positions = new Map<string, { x: number; y: number }>();
  if (nodes.length === 0) {
    return positions;
  }

  const graph = new dagre.graphlib.Graph();
  graph.setDefaultEdgeLabel(() => ({}));
  graph.setGraph({
    rankdir: "LR",
    nodesep: 38,
    ranksep: 88,
    marginx: 24,
    marginy: 24,
  });

  const nodeIdSet = new Set<string>();
  for (const node of nodes) {
    nodeIdSet.add(node.id);
    graph.setNode(node.id, { width: NODE_WIDTH, height: NODE_HEIGHT });
  }

  // Dagre supports multi-edge/cyclic graphs gracefully when multigraph is false (deduplicated source->target).
  const seenEdges = new Set<string>();
  for (const edge of edges) {
    if (!nodeIdSet.has(edge.source) || !nodeIdSet.has(edge.target) || edge.source === edge.target) {
      continue;
    }
    const key = `${edge.source}->${edge.target}`;
    if (seenEdges.has(key)) {
      continue;
    }
    seenEdges.add(key);
    graph.setEdge(edge.source, edge.target);
  }

  dagre.layout(graph);

  for (const node of nodes) {
    const placed = graph.node(node.id);
    if (placed) {
      positions.set(node.id, {
        x: Math.round(placed.x - NODE_WIDTH / 2),
        y: Math.round(placed.y - NODE_HEIGHT / 2),
      });
    }
  }

  return positions;
}

function computeRadialPositions(nodes: NormalizedGraphNode[]): Map<string, { x: number; y: number }> {
  const positions = new Map<string, { x: number; y: number }>();
  const changed = nodes.filter((n) => n.changeStatus !== "unchanged");
  const direct = nodes.filter((n) => n.changeStatus === "unchanged" && n.impactRole === "direct");
  const indirect = nodes.filter((n) => n.changeStatus === "unchanged" && n.impactRole === "indirect");
  const unaffected = nodes.filter(
    (n) => n.changeStatus === "unchanged" && n.impactRole === "unaffected",
  );

  const rings: Array<{ items: NormalizedGraphNode[]; radius: number }> = [
    { items: changed, radius: 0 },
    { items: direct, radius: 260 },
    { items: indirect, radius: 480 },
    { items: unaffected, radius: 680 },
  ];

  for (const ring of rings) {
    if (ring.items.length === 0) {
      continue;
    }
    if (ring.radius === 0) {
      ring.items.forEach((node, idx) => {
        positions.set(node.id, { x: 0, y: idx * 105 });
      });
      continue;
    }
    ring.items.forEach((node, idx) => {
      const angle = (2 * Math.PI * idx) / ring.items.length;
      positions.set(node.id, {
        x: Math.round(Math.cos(angle) * ring.radius),
        y: Math.round(Math.sin(angle) * ring.radius),
      });
    });
  }

  return positions;
}

export function computeNeighborhoodIds(
  edges: NormalizedGraphEdge[],
  selectedNodeId?: string,
): Set<string> {
  const related = new Set<string>();
  if (!selectedNodeId) {
    return related;
  }
  for (const edge of edges) {
    if (edge.source === selectedNodeId) {
      related.add(edge.target);
    }
    if (edge.target === selectedNodeId) {
      related.add(edge.source);
    }
  }
  return related;
}
