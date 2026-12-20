import dagre from "@dagrejs/dagre";
import { Edge, MarkerType, Node } from "@xyflow/react";
import { GraphLayoutMode, NormalizedGraphEdge, NormalizedGraphNode } from "../types";

export interface PositionedNodeData extends NormalizedGraphNode {
  [key: string]: unknown;
  vertical?: boolean;
  isSelected?: boolean;
  isRelated?: boolean;
  relationToSelected?: "dependency" | "dependent";
  isDimmed?: boolean;
}

export const NODE_WIDTH = 184;
export const NODE_HEIGHT = 68;

export function layoutGraph(
  nodes: NormalizedGraphNode[],
  edges: NormalizedGraphEdge[],
  mode: GraphLayoutMode,
  selectedNodeId?: string,
  vertical = false,
): {
  flowNodes: Node<PositionedNodeData>[];
  flowEdges: Edge[];
} {
  const { dependencies, dependents } = computeNeighborhoodRoles(edges, selectedNodeId);
  const hasSelection = nodes.some((node) => node.id === selectedNodeId);

  const width = vertical ? 144 : NODE_WIDTH;
  const positions =
    mode === "radial"
      ? computeRadialPositions(nodes)
      : computeDagrePositions(nodes, edges, vertical, width);

  const flowNodes: Node<PositionedNodeData>[] = nodes.map((node) => {
    const pos = positions.get(node.id) ?? { x: 0, y: 0 };
    const isSelected = node.id === selectedNodeId;
    const isDependency = dependencies.has(node.id);
    const isDependent = dependents.has(node.id);
    const isRelated = isDependency || isDependent;
    const isDimmed = hasSelection && !isSelected && !isRelated;

    return {
      id: node.id,
      type: "dependencyNode",
      width,
      height: NODE_HEIGHT,
      ariaLabel: [node.id, node.changeStatus, node.impactRole].join(", "),
      ariaRole: "button",
      position: pos,
      data: {
        ...node,
        vertical,
        isSelected,
        isRelated,
        relationToSelected: isDependency ? "dependency" : isDependent ? "dependent" : undefined,
        isDimmed,
      },
      selected: isSelected,
    };
  });

  const flowEdges: Edge[] = edges.map((edge) => {
    const isOutgoingFromSelected = hasSelection && edge.source === selectedNodeId;
    const isIncomingToSelected = hasSelection && edge.target === selectedNodeId;
    const touchesSelected = isOutgoingFromSelected || isIncomingToSelected;
    const isDimmed = hasSelection && !touchesSelected;

    const strokeColor = edge.broken
      ? "var(--negative)"
      : edge.isCycleEdge
        ? "var(--warning)"
        : touchesSelected
          ? "var(--accent)"
          : "var(--edge)";

    return {
      id: edge.id,
      source: edge.source,
      target: edge.target,
      type: "dependencyEdge",
      selectable: false,
      focusable: false,
      markerEnd: {
        type: MarkerType.ArrowClosed,
        width: 16,
        height: 16,
        color: strokeColor,
      },
      data: {
        strokeColor,
        broken: edge.broken,
        symbols: edge.symbols,
        importCount: edge.importCount,
        isCycleEdge: edge.isCycleEdge,
        touchesSelected,
        relationToSelected: isOutgoingFromSelected
          ? "dependency"
          : isIncomingToSelected
            ? "dependent"
            : undefined,
        isDimmed,
      },
    };
  });

  return { flowNodes, flowEdges };
}

function computeDagrePositions(
  nodes: NormalizedGraphNode[],
  edges: NormalizedGraphEdge[],
  vertical: boolean,
  width: number,
): Map<string, { x: number; y: number }> {
  const positions = new Map<string, { x: number; y: number }>();
  if (nodes.length === 0) {
    return positions;
  }

  const nodeIdSet = new Set(nodes.map((n) => n.id));
  const connectedIds = new Set<string>();
  const layoutEdges: NormalizedGraphEdge[] = [];
  const seenEdges = new Set<string>();

  for (const edge of edges) {
    if (!nodeIdSet.has(edge.source) || !nodeIdSet.has(edge.target) || edge.source === edge.target) {
      continue;
    }
    connectedIds.add(edge.source);
    connectedIds.add(edge.target);
    const key = `${edge.source}->${edge.target}`;
    if (!seenEdges.has(key)) {
      seenEdges.add(key);
      layoutEdges.push(edge);
    }
  }

  const connectedNodes = nodes.filter((n) => connectedIds.has(n.id));
  const isolatedNodes = nodes.filter((n) => !connectedIds.has(n.id));

  let maxConnectedBottom = 0;

  if (connectedNodes.length > 0) {
    const graph = new dagre.graphlib.Graph();
    graph.setDefaultEdgeLabel(() => ({}));
    graph.setGraph({
      rankdir: vertical ? "TB" : "LR",
      nodesep: vertical ? 14 : 38,
      ranksep: vertical ? 50 : 60,
      marginx: 24,
      marginy: 24,
    });

    for (const node of connectedNodes) {
      graph.setNode(node.id, { width, height: NODE_HEIGHT });
    }
    for (const edge of layoutEdges) {
      graph.setEdge(edge.source, edge.target);
    }

    dagre.layout(graph);

    for (const node of connectedNodes) {
      const placed = graph.node(node.id);
      if (placed) {
        const x = Math.round(placed.x - width / 2);
        const y = Math.round(placed.y - NODE_HEIGHT / 2);
        positions.set(node.id, { x, y });
        maxConnectedBottom = Math.max(maxConnectedBottom, y + NODE_HEIGHT);
      }
    }
  }

  // Arrange disconnected nodes in a balanced grid instead of a single vertical column.
  if (isolatedNodes.length > 0) {
    const columns =
      isolatedNodes.length <= 2
        ? isolatedNodes.length
        : Math.min(vertical ? 2 : 4, Math.ceil(Math.sqrt(isolatedNodes.length)));
    const colStep = width + 48;
    const rowStep = NODE_HEIGHT + 36;
    const startY = connectedNodes.length > 0 ? maxConnectedBottom + 64 : 24;

    isolatedNodes.forEach((node, idx) => {
      const col = idx % columns;
      const row = Math.floor(idx / columns);
      positions.set(node.id, {
        x: 24 + col * colStep,
        y: startY + row * rowStep,
      });
    });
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

  let radius = 0;
  for (const ring of [changed, direct, indirect, unaffected]) {
    if (!ring.length) continue;
    // The minimum chord length accommodates each node even on crowded rings.
    const diameter = Math.hypot(NODE_WIDTH, NODE_HEIGHT) + 16;
    if (ring.length > 1) radius = Math.max(radius, diameter / (2 * Math.sin(Math.PI / ring.length)));
    ring.forEach((node, idx) => {
      const angle = (2 * Math.PI * idx) / ring.length;
      positions.set(node.id, {
        x: Math.round(Math.cos(angle) * radius),
        y: Math.round(Math.sin(angle) * radius),
      });
    });
    radius += diameter;
  }

  return positions;
}

export function computeNeighborhoodIds(
  edges: NormalizedGraphEdge[],
  selectedNodeId?: string,
): Set<string> {
  const { dependencies, dependents } = computeNeighborhoodRoles(edges, selectedNodeId);
  return new Set([...dependencies, ...dependents]);
}

export function computeNeighborhoodRoles(
  edges: NormalizedGraphEdge[],
  selectedNodeId?: string,
): {
  dependencies: Set<string>;
  dependents: Set<string>;
} {
  const dependencies = new Set<string>();
  const dependents = new Set<string>();
  if (!selectedNodeId) {
    return { dependencies, dependents };
  }
  for (const edge of edges) {
    if (edge.source === selectedNodeId && edge.target !== selectedNodeId) {
      dependencies.add(edge.target);
    }
    if (edge.target === selectedNodeId && edge.source !== selectedNodeId) {
      dependents.add(edge.source);
    }
  }
  return { dependencies, dependents };
}
